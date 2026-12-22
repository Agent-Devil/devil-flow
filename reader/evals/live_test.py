"""Test a DEPLOYED Reader over HTTP: accuracy, speed, cost, concurrency and limits.

python3 evals/live_test.py https://your-app.onrender.com --token XXX [--engine rules|claude]
       [--set testset/out] [--concurrency 4] [--skip-limits]

Writes live-results/<time>-<engine>/report.md and raw.json. Use a freshly started server for the accuracy
pass: the duplicate check lives in server memory (a restart forgets it, which is itself a finding).
"""
import argparse
import concurrent.futures as cf
import io
import json
import os
import statistics
import sys
import time

import httpx
import numpy as np
from PIL import Image

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from evals.run_eval import FIELDS, SCORED_FLAGS, got_value, same  # noqa: E402

PRICES = {  # USD per million tokens (input, output); check https://www.anthropic.com/pricing before quoting
    "claude-opus-5-5": (4.0, 20.0), "claude-sonnet-5-5": (2.0, 10.0), "claude-haiku-5-5": (0.10, 0.50)}


def post(client, url, token, engine, name, data):
    t0 = time.time()
    try:
        r = client.post(f"{url}/read", params={"engine": engine}, files={"file": (name, data)},
                        headers={"Authorization": f"Bearer {token}"} if token else {})
        body = r.json() if r.headers.get("content-type", "").startswith("application/json") else {"raw": r.text[:300]}
        return {"status": r.status_code, "seconds": round(time.time() - t0, 3), "body": body}
    except Exception as e:
        return {"status": "error", "seconds": round(time.time() - t0, 3), "body": {"error": f"{type(e).__name__}: {e}"}}


def pct(xs, p):
    return round(float(np.percentile(xs, p)), 2) if xs else None


def cost_of(body):
    u = (body.get("source") or {}).get("usage")
    m = (body.get("source") or {}).get("model") or ""
    if not u:
        return 0.0
    pin, pout = next((v for k, v in PRICES.items() if m.startswith(k)), PRICES["claude-opus-5-5"])
    return u["input_tokens"] * pin / 1e6 + u["output_tokens"] * pout / 1e6


def limit_files(tmp_bill):
    """Edge cases a real client will send sooner or later."""
    import pymupdf
    out = {}
    img = Image.open(tmp_bill).convert("RGB")
    big = img.resize((img.width * 5, img.height * 5))
    b = io.BytesIO(); big.save(b, "JPEG", quality=95); out["huge_photo_6k_px.jpg"] = b.getvalue()
    b = io.BytesIO(); Image.new("RGB", (800, 1100), (250, 250, 250)).save(b, "PNG"); out["blank_page.png"] = b.getvalue()
    noise = Image.fromarray(np.random.default_rng(1).integers(0, 255, (1600, 1200, 3), dtype=np.uint8))
    b = io.BytesIO(); noise.save(b, "JPEG", quality=80); out["not_a_bill_noise.jpg"] = b.getvalue()
    doc = pymupdf.open()
    for i in range(30):
        pg = doc.new_page()
        pg.insert_text((72, 72), f"Page {i+1} of a long statement. Invoice No: LONG-{i}  Total 1,000.00")
    out["thirty_pages.pdf"] = doc.tobytes()
    out["corrupt.pdf"] = b"%PDF-1.4 this is not really a pdf"
    out["too_big_25mb.jpg"] = b"\xff\xd8" + os.urandom(25 * 1024 * 1024)
    out["empty.jpg"] = b""
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("url")
    ap.add_argument("--token", default=os.environ.get("READER_TOKEN"))
    ap.add_argument("--engine", default="rules")
    ap.add_argument("--set", default=os.path.join(os.path.dirname(__file__), "..", "testset", "out"))
    ap.add_argument("--concurrency", type=int, default=4)
    ap.add_argument("--skip-limits", action="store_true")
    a = ap.parse_args()
    url = a.url.rstrip("/")
    outdir = os.path.join("live-results", time.strftime("%Y%m%d-%H%M%S") + "-" + a.engine)
    os.makedirs(outdir, exist_ok=True)
    client = httpx.Client(timeout=300)
    raw = {"url": url, "engine": a.engine}

    t0 = time.time(); h = client.get(f"{url}/health"); raw["health"] = {"status": h.status_code, "seconds": round(time.time() - t0, 2), "body": h.json()}
    print("health", raw["health"])

    truths = [json.load(open(os.path.join(a.set, "truth", f))) for f in sorted(os.listdir(os.path.join(a.set, "truth")))]
    # 1) accuracy pass, one at a time, in order
    rows = []
    for t in truths:
        data = open(os.path.join(a.set, t["file"]), "rb").read()
        res = post(client, url, a.token, a.engine, os.path.basename(t["file"]), data)
        b = res["body"]
        row = {"id": t["id"], "format": t["format"], "status": res["status"], "seconds": res["seconds"],
               "server_seconds": b.get("server_seconds"), "cost_usd": round(cost_of(b), 5)}
        if res["status"] == 200:
            row["wrong"] = [k for k in FIELDS if not same(k, t[k], got_value(b, k))]
            exp, raised = set(t["expected_flags"]), set(b["flags"]) & SCORED_FLAGS
            row.update(missed=sorted(exp - raised), false=sorted(raised - exp), needs_human=b["needs_human"],
                       silent_error=bool(row["wrong"]) and not b["needs_human"], usage=(b.get("source") or {}).get("usage"))
        else:
            row["error"] = b
        rows.append(row)
        print(t["id"], res["status"], res["seconds"], "s", ",".join(row.get("wrong", [])) or "", flush=True)
    raw["accuracy"] = rows

    # 2) concurrency: all bills again, N at a time
    jobs = [(os.path.basename(t["file"]).replace("BILL", "CONC"), open(os.path.join(a.set, t["file"]), "rb").read()) for t in truths]
    t0 = time.time()
    with cf.ThreadPoolExecutor(a.concurrency) as ex:
        conc = list(ex.map(lambda j: post(client, url, a.token, a.engine, j[0], j[1]), jobs))
    wall = time.time() - t0
    raw["concurrency"] = {"n": len(jobs), "parallel": a.concurrency, "wall_seconds": round(wall, 1),
                          "bills_per_minute": round(len(jobs) / wall * 60, 1),
                          "statuses": {str(s): sum(1 for c in conc if c["status"] == s) for s in {c["status"] for c in conc}},
                          "p50": pct([c["seconds"] for c in conc], 50), "p95": pct([c["seconds"] for c in conc], 95)}
    print("concurrency", raw["concurrency"])

    # 3) limits
    if not a.skip_limits:
        lim = {}
        for name, data in limit_files(os.path.join(a.set, "bills", "BILL-010.jpg")).items():
            r = post(client, url, a.token, a.engine, name, data)
            b = r["body"]
            lim[name] = {"size_mb": round(len(data) / 1048576, 2), "status": r["status"], "seconds": r["seconds"],
                         "outcome": (b.get("detail") or b.get("error") or
                                     ("needs review: " + "; ".join(b.get("human_reasons", [])[:2]) if b.get("needs_human") else "passed"))}
            print("limit", name, lim[name], flush=True)
        raw["limits"] = lim

    json.dump(raw, open(os.path.join(outdir, "raw.json"), "w"), indent=2, default=str)
    write_report(raw, os.path.join(outdir, "report.md"))
    print("wrote", outdir)


def write_report(raw, path):
    rows = [r for r in raw["accuracy"]]
    ok = [r for r in rows if r["status"] == 200]
    secs = [r["seconds"] for r in ok]
    srv = [r["server_seconds"] for r in ok if r["server_seconds"] is not None]
    cost = sum(r["cost_usd"] for r in ok)
    L = [f"# Live test: {raw['engine']} engine at {raw['url']}", "",
         f"Health check: HTTP {raw['health']['status']} in {raw['health']['seconds']} s (a slow first answer usually means the server was asleep).", "",
         "| Measure | Result |", "|---|---|",
         f"| Bills answered | {len(ok)} of {len(rows)} |",
         f"| Bills with every field right | {sum(not r['wrong'] for r in ok)} |",
         f"| Planted problems missed | {sum(len(r['missed']) for r in ok)} |",
         f"| False alarms | {sum(len(r['false']) for r in ok)} |",
         f"| Sent to a person | {sum(r['needs_human'] for r in ok)} |",
         f"| **Silent errors** | **{sum(r['silent_error'] for r in ok)}** |",
         f"| Time per bill, round trip (median / 95th pct / max) | {pct(secs,50)} / {pct(secs,95)} / {max(secs) if secs else '-'} s |",
         f"| Time per bill on the server (median) | {pct(srv,50)} s |",
         f"| Claude cost for the run | ${cost:.3f} (${cost/max(1,len(ok)):.4f} per bill) |", ""]
    c = raw["concurrency"]
    L += ["## Many bills at once", "", f"{c['n']} bills, {c['parallel']} at a time: {c['wall_seconds']} s total, "
          f"{c['bills_per_minute']} bills/minute, median {c['p50']} s, 95th pct {c['p95']} s, statuses {c['statuses']}.", ""]
    if raw.get("limits"):
        L += ["## Limits and bad input", "", "| File | Size MB | HTTP | Seconds | What happened |", "|---|---|---|---|---|"]
        for k, v in raw["limits"].items():
            L.append(f"| {k} | {v['size_mb']} | {v['status']} | {v['seconds']} | {str(v['outcome'])[:160]} |")
    L += ["", "## Bills with a problem", ""]
    for r in rows:
        if r["status"] != 200 or r.get("wrong") or r.get("missed") or r.get("false"):
            L.append(f"- {r['id']} ({r['format']}): HTTP {r['status']}; wrong {r.get('wrong')}; missed {r.get('missed')}; false {r.get('false')}")
    open(path, "w").write("\n".join(L) + "\n")


if __name__ == "__main__":
    main()
