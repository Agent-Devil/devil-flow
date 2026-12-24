"""Tally bridge agent: runs on the client's PC next to Tally Prime.

It connects OUT to the Devil Flow API (no port is opened on the client's network), collects queued vouchers
for its tenant, posts each to Tally's local XML port, and reports what Tally answered. It keeps a small local
SQLite file of jobs it has already posted, so a restart never posts the same voucher twice. Each voucher also
carries a REMOTEID equal to its idempotency key.

    python -m devil_flow bridge --server https://flow.example.in --tenant kaveri \\
        --token-file bridge.token --tally http://localhost:9000

Needs Tally Prime with its XML/HTTP server enabled (F1 > Settings > Connectivity in recent versions).
UNTESTED against a live Tally: run it first against a copy of the client's company.
"""
from __future__ import annotations

import http.client
import json
import sqlite3
import time
import urllib.error
import urllib.request

from .steps.india import parse_tally_response


class Bridge:
    def __init__(self, server: str, tenant: str, token: str, tally_url: str, state_path: str = "bridge_state.db"):
        self.server = server.rstrip("/")
        self.tenant = tenant
        self.token = token
        self.tally_url = tally_url
        self.db = sqlite3.connect(state_path)
        self.db.execute("CREATE TABLE IF NOT EXISTS done (msg_id TEXT PRIMARY KEY, result TEXT, reported INTEGER)")

    def _api(self, method, path, body=None):
        req = urllib.request.Request(self.server + path, method=method,
                                     data=json.dumps(body).encode() if body is not None else None,
                                     headers={"Authorization": f"Bearer {self.token}", "X-Bridge-Tenant": self.tenant,
                                              "Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=60) as resp:
            return json.loads(resp.read().decode())

    def post_to_tally(self, xml: str) -> dict:
        req = urllib.request.Request(self.tally_url, data=xml.encode("utf-8"), method="POST",
                                     headers={"Content-Type": "text/xml"})
        try:
            with urllib.request.urlopen(req, timeout=120) as resp:
                res = parse_tally_response(resp.read().decode("utf-8", "replace"))
            res["ok"] = not (res["errors"] or res["exceptions"])
            return res
        except (OSError, http.client.HTTPException) as e:
            return {"ok": False, "retry": True, "error": f"Tally not reachable: {e}"}

    def once(self) -> int:
        jobs = self._api("GET", "/bridge/jobs")["jobs"]
        handled, refused = 0, []
        for job in jobs:
            row = self.db.execute("SELECT result FROM done WHERE msg_id = ?", (job["msg_id"],)).fetchone()
            if row:
                result = json.loads(row[0])  # already posted before a restart: only report again
            else:
                result = self.post_to_tally(job["xml"])
                if result.get("retry"):
                    continue  # Tally closed or PC busy: try on the next round, nothing was posted
                self.db.execute("INSERT INTO done (msg_id, result, reported) VALUES (?, ?, 0)", (job["msg_id"], json.dumps(result)))
                self.db.commit()
            try:
                self._api("POST", f"/bridge/jobs/{job['msg_id']}", result)
            except urllib.error.HTTPError as e:  # about this one job: the others must not wait behind it
                e.close()
                refused.append(f"{job['msg_id']} (HTTP {e.code})")
                continue
            self.db.execute("UPDATE done SET reported = 1 WHERE msg_id = ?", (job["msg_id"],))
            self.db.commit()
            handled += 1
        if refused:
            print(f"bridge: the server did not take the report on {', '.join(refused)}; it is sent again on the next round")
        return handled

    def forever(self, every_s: float = 15):  # pragma: no cover
        while True:
            try:
                n = self.once()
                if n:
                    print(f"posted {n} voucher(s)")
            except Exception as e:  # noqa: BLE001 - keep running through network blips
                print(f"bridge: {e}")
            time.sleep(every_s)
