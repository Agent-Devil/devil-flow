"""Getting messages through: try again after an outage, never lose one quietly, and hear when Meta could not deliver it.

* A message that could not be sent for a passing reason stays 'pending' and is tried again after 30 seconds, then after
  one minute, two, four, up to an hour apart. After TRIES tries, or at once for a lasting reason (wrong number, no
  WhatsApp, not set up), it is 'failed': the case's record says so and the client's ops contact is told.
* When something is wrong with the client's WhatsApp account (key expired, bill not paid, not set up), nothing is wrong
  with the message. It waits up to ACCOUNT_FOR seconds and is tried every ACCOUNT_WAIT. A warning by the same WhatsApp
  would not arrive either, so our own team reads it in the server's log.
* WhatsApp first says yes to a message and may report minutes later that it did not arrive. That report counts like a
  failed try.
* Whoever sends takes the message first, for HOLD seconds. Two senders never send the same one, and if a sender dies the
  message is free again. WhatsApp cannot tell a repeat from a new message, so after a crash or a timeout the person may
  get it twice. That is better than never: a button works only once.
* A request that was answered in the meantime, or a task that is over, is not sent again.
* A booking chat goes out in order and only makes sense while it is fresh, so its messages wait for each other and are
  given up after CHAT_FOR seconds.

After fixing the reason: ``python -m devil_flow messages resend <client> [message id]``.
"""
from __future__ import annotations

from dataclasses import dataclass

from .contacts import contact, ops
from .morning import STALE
from .store import loads

TRIES = 10  # about four hours in all
FIRST_WAIT = 30
LONGEST_WAIT = 3600
HOLD = 120
CHAT_FOR = 1800
ACCOUNT_WAIT = 600
ACCOUNT_FOR = 3 * 86400

# Meta's error codes that pass by themselves: too many messages (4, 80007, 130429, 131056) and trouble on their side.
# https://developers.facebook.com/documentation/business-messaging/whatsapp/support/error-codes
PASSING = {2, 4, 80007, 130429, 131000, 131016, 131056, 131057, 133004}
# Trouble with the account: the key, its rights, a restriction, the bill, the registration of the number.
ACCOUNT = {0, 3, 10, 190, *range(200, 300), 368, 131005, 131031, 131037, 131042, 131045, 133010}


class SendError(RuntimeError):
    """A message that did not go out, and why: "passing", "account", or "lasting" when trying again can't help."""

    def __init__(self, message: str, why: str = "lasting"):
        super().__init__(message)
        self.why = why


def why_not(status: int | None, code: int | None) -> str:
    """What Meta's answer means. `status` is None in a report that comes later."""
    if code in PASSING:
        return "passing"
    if code in ACCOUNT or (code is None and status in (401, 403)):
        return "account"
    return "passing" if status is not None and (status in (408, 429) or status >= 500) else "lasting"


@dataclass
class Turn:
    n: int  # the how-many-eth try this is
    until: float  # the message is ours until then
    ref: str


class Deliveries:
    """For the sender, which works for all clients. Don't give it an engine for one client."""

    def __init__(self, engine):
        engine._all_clients_only("sending messages")
        self.engine = engine
        self.store = engine.store

    # ---------------------------------------------------------------- sending

    def due(self, limit: int) -> list[dict]:
        now = self.engine.clock.now()
        rows = self.store.all(
            "SELECT o.* FROM outbox o LEFT JOIN deliveries d ON d.msg_id = o.msg_id "
            "WHERE o.status = 'pending' AND o.channel <> 'tally_bridge' AND COALESCE(d.next_at, 0) <= ? "
            # not the rest of a chat whose earlier message is waiting: it would take up the places of others
            "AND NOT (o.case_id IS NULL AND o.body LIKE ? AND EXISTS (SELECT 1 FROM outbox e JOIN deliveries w ON w.msg_id = e.msg_id "
            "WHERE e.status = 'pending' AND e.case_id IS NULL AND e.tenant = o.tenant AND e.channel = o.channel AND e.recipient = o.recipient "
            "AND e.created_at < o.created_at AND w.next_at > ?)) "
            "ORDER BY o.created_at LIMIT ?", (now, '%"booking"%', now, limit))
        for r in rows:
            r["body"] = loads(r["body"])
        return rows

    def take(self, m: dict) -> Turn | None:
        """Make this message ours for a while. None when another sender has it, or when there is no point any more."""
        now = self.engine.clock.now()
        with self.store.tx():
            if self._is_chat(m) and self._earlier_waits(m):
                return None
            self.store.run("INSERT INTO deliveries (tenant, msg_id) VALUES (?, ?) ON CONFLICT DO NOTHING", (m["tenant"], m["msg_id"]))
            if not self.store.run("UPDATE deliveries SET tries = tries + 1, next_at = ? WHERE msg_id = ? AND next_at <= ?",
                                  (now + HOLD, m["msg_id"], now)):
                return None
            if self._row(m["msg_id"])["status"] != "pending":  # it was sent after we made our list
                return None
            n = self.store.one("SELECT tries FROM deliveries WHERE msg_id = ?", (m["msg_id"],))["tries"]
            if (n > 1 or self._body(m).get("kind") == "morning") and self._over(m):
                self._close(m["msg_id"], "dropped", "no longer needed")
                return None
        return Turn(n, now + HOLD, f"{m['msg_id']}.{n}")

    def sent(self, m: dict, turn: Turn, their_id: str | None = None) -> None:
        """`their_id` is what the channel calls this message."""
        with self.store.tx():
            self.store.run("UPDATE deliveries SET their_id = ? WHERE msg_id = ? AND tries = ?", (their_id, m["msg_id"], turn.n))
            if self._still_ours(m, turn):  # else Meta's report that it failed was faster than we are
                self._close(m["msg_id"], "sent", None)

    def failed(self, m: dict, turn: Turn, error: str, why: str) -> None:
        with self.store.tx():
            if self._still_ours(m, turn):
                self._not_through(m, turn.n, error, why)

    # ---------------------------------------------------------------- what Meta reports later

    def reports(self, payload: dict) -> int:
        """Read Meta's reports about messages we sent. Returns how many of ours did not arrive."""
        ours = 0
        for entry in payload.get("entry") or []:
            for change in entry.get("changes") or []:
                for s in (change.get("value") or {}).get("statuses") or []:
                    if s.get("status") == "failed":
                        ours += self._reported(s)
        return ours

    def _reported(self, s: dict) -> bool:
        msg_id, _, n = str(s.get("biz_opaque_callback_data") or "").rpartition(".")
        if not msg_id and s.get("id"):  # Meta promises our own name back for sent, delivered and read, not in so many words for failed
            row = self.store.one("SELECT msg_id, tries FROM deliveries WHERE their_id = ?", (str(s["id"]),))
            msg_id, n = (row["msg_id"], str(row["tries"])) if row else ("", "")
        if not msg_id or not n.isdecimal():
            return False
        e = (s.get("errors") or [{}])[0]
        code = e.get("code") if isinstance(e.get("code"), int) else None
        details = (e.get("error_data") or {}).get("details") or e.get("message") or e.get("title") or "no reason given"
        with self.store.tx():
            # each try is judged once: Meta may send the same report several times
            if not self.store.run("UPDATE deliveries SET heard = ? WHERE msg_id = ? AND tries = ? AND heard < ?", (int(n), msg_id, int(n), int(n))):
                return False
            m = self._row(msg_id)
            if m["status"] not in ("pending", "sent"):
                return False
            self._not_through(m, int(n), f"WhatsApp error {code}: {details}"[:500], why_not(None, code))
        return True

    # ---------------------------------------------------------------- by hand

    def resend(self, tenant: str, msg_id: str | None = None) -> int:
        """After somebody fixed the reason: send a client's failed messages again, or one of them, with TRIES new tries.
        Those that still wait for their next try go out now."""
        rows = self.store.all("SELECT * FROM outbox WHERE tenant = ? AND (status = 'failed' OR (status = 'pending' AND error IS NOT NULL)) "
                              "ORDER BY created_at", (tenant,))
        n = 0
        for m in rows:
            if msg_id not in (None, m["msg_id"]):
                continue
            with self.store.tx():
                if not self.store.run("UPDATE outbox SET status = 'pending', error = NULL WHERE msg_id = ? AND status = ?", (m["msg_id"], m["status"])):
                    continue
                if self._over(m):
                    self._close(m["msg_id"], "dropped", "no longer needed")
                    continue
                # the count goes on, so that a late report about an old try is not taken for one about a new try
                self.store.run("UPDATE deliveries SET before = tries, next_at = 0 WHERE msg_id = ?", (m["msg_id"],))
                if m["case_id"] and m["status"] == "failed":
                    self.engine._append(m["case_id"], "message_again", None, self._about(m))
            n += 1
        return n

    def problems(self, tenant: str | None = None) -> list[dict]:
        """Messages that failed, and those that are being tried again."""
        sql = ("SELECT o.tenant, o.msg_id, o.case_id, o.channel, o.recipient, o.status, o.error, o.created_at, d.tries, d.next_at "
               "FROM outbox o LEFT JOIN deliveries d ON d.msg_id = o.msg_id WHERE (o.status = 'failed' OR (o.status = 'pending' AND o.error IS NOT NULL))")
        return self.store.all(sql + (" AND o.tenant = ?" if tenant else "") + " ORDER BY o.created_at", (tenant,) if tenant else ())

    # ---------------------------------------------------------------- inside

    def _row(self, msg_id: str) -> dict:
        return self.store.one("SELECT * FROM outbox WHERE msg_id = ?", (msg_id,))

    def _still_ours(self, m: dict, turn: Turn) -> bool:
        return bool(self.store.run("UPDATE deliveries SET next_at = next_at WHERE msg_id = ? AND tries = ? AND heard < ?",
                                   (m["msg_id"], turn.n, turn.n)))

    def _close(self, msg_id: str, status: str, error: str | None) -> None:
        self.store.run("UPDATE outbox SET status = ?, sent_at = ?, error = ? WHERE msg_id = ?", (status, self.engine.clock.now(), error, msg_id))

    def _not_through(self, m: dict, n: int, error: str, why: str) -> None:
        now = self.engine.clock.now()
        n -= self.store.one("SELECT before FROM deliveries WHERE msg_id = ?", (m["msg_id"],))["before"]
        if why == "account":
            at, until = now + ACCOUNT_WAIT, m["created_at"] + ACCOUNT_FOR
            self._tell_us(m, error)
        else:
            at, until = now + min(LONGEST_WAIT, FIRST_WAIT * 2 ** min(n - 1, 20)), float("inf")
        if self._is_chat(m):
            until = m["created_at"] + CHAT_FOR
        if at <= until and (why == "account" or (why == "passing" and n < TRIES)):
            self.store.run("UPDATE deliveries SET next_at = ? WHERE msg_id = ?", (at, m["msg_id"]))
            self.store.run("UPDATE outbox SET status = 'pending', error = ? WHERE msg_id = ?", (error, m["msg_id"]))
            return
        self._close(m["msg_id"], "failed", error)
        if m["case_id"]:
            self.engine._append(m["case_id"], "message_failed", None, {**self._about(m), "error": error})
            self._warn(m, error)

    @staticmethod
    def _body(m: dict) -> dict:
        return m["body"] if isinstance(m["body"], dict) else loads(m["body"])

    def _is_chat(self, m: dict) -> bool:
        return self._body(m).get("kind") == "booking"

    def _about(self, m: dict) -> dict:
        return {"msg_id": m["msg_id"], "channel": m["channel"], "to": m["recipient"], "kind": self._body(m).get("kind")}

    def _tell_us(self, m: dict, error: str) -> None:
        """One line in the server's log for each client and reason, not one for each message. The part before the colon
        is the reason; behind it Meta puts the time and a number of its own, which differ each time."""
        if not any(e["error"].split(":")[0] == error.split(":")[0] for e in self.store.all(
                "SELECT error FROM outbox WHERE tenant = ? AND channel = ? AND status = 'pending' AND error IS NOT NULL", (m["tenant"], m["channel"]))):
            print(f"client {m['tenant']}: no {m['channel']} message gets out until somebody fixes this: {error}", flush=True)

    def _warn(self, m: dict, error: str) -> None:
        """Tell the client's ops contact, unless it is they whom we can't reach."""
        to = ops(self.engine.case(m["case_id"])["config"])
        if to and to != (m["channel"], m["recipient"]):
            self.engine.enqueue_message(m["case_id"], *to, {
                "kind": "alert", "case_id": m["case_id"],
                "text": f"Case {m['case_id']}: a message to {m['recipient']} by {m['channel']} did not arrive: {error}"})

    def _earlier_waits(self, m: dict) -> bool:
        return any(self._is_chat(e) for e in self.store.all(
            "SELECT body FROM outbox WHERE tenant = ? AND channel = ? AND recipient = ? AND case_id IS NULL AND status = 'pending' "
            "AND created_at < ?", (m["tenant"], m["channel"], m["recipient"], m["created_at"])))

    def _over(self, m: dict) -> bool:
        """Has the request been answered, or the task been done or handed to someone else, while the message was waiting?"""
        body = self._body(m)
        if body.get("kind") == "approval_request":
            row = self.store.one("SELECT status FROM approvals WHERE approval_id = ?", (body.get("approval_id"),))
            return row is not None and row["status"] != "pending"
        if body.get("kind") == "human_task":
            row = self.store.one("SELECT status FROM tasks WHERE case_id = ? AND step_id = ?", (body.get("case_id"), body.get("step")))
            return row is not None and (row["status"] in ("done", "skipped", "cancelled") or self._handed_on(m, body))
        return body.get("kind") == "morning" and self.engine.clock.now() - m["created_at"] > STALE

    def _handed_on(self, m: dict, body: dict) -> bool:
        """The newest "waiting" entry in the record names who has the task now."""
        row = self.store.one("SELECT data FROM journal WHERE case_id = ? AND step_id = ? AND kind = 'step_waiting' ORDER BY n DESC LIMIT 1",
                             (body.get("case_id"), body.get("step")))
        holder = loads(row["data"]).get("assignee") if row else None
        if not holder:
            return False
        reach = contact(self.engine.case(body["case_id"])["config"], holder) or {}
        return reach.get("address", holder) != m["recipient"]


def add_commands(add, make_engine) -> None:
    def messages(a):
        post = Deliveries(make_engine(a))
        if a.action == "resend":
            if not a.tenant:
                raise SystemExit("say which client")
            print(f"{post.resend(a.tenant, a.message)} message(s) will be sent again")
            return
        for m in post.problems(a.tenant):
            print(f"{m['tenant']:<16} {m['msg_id']}  {m['channel']} -> {m['recipient']}  "
                  + ("gave up" if m["status"] == "failed" else "trying again") + f" after {m['tries'] or 1}: {m['error']}")

    sp = add("messages", messages, "messages that did not get through, and sending them again")
    sp.add_argument("action", choices=["list", "resend"])
    sp.add_argument("tenant", nargs="?")
    sp.add_argument("message", nargs="?", help="one message id; without it, all failed messages of this client")
