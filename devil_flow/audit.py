"""Audit report for one case: what happened, who decided, what was posted or paid, and whether the record
is intact. Written as Markdown so a CA can read it or print it to PDF."""
from __future__ import annotations

import datetime as dt
import json


def _ts(t: float) -> str:
    ist = dt.timezone(dt.timedelta(hours=5, minutes=30))
    return dt.datetime.fromtimestamp(t, ist).strftime("%d %b %Y %H:%M:%S IST")


def _short(v, n=90) -> str:
    s = v if isinstance(v, str) else json.dumps(v, ensure_ascii=False, default=str)
    return s if len(s) <= n else s[: n - 1] + "…"


SUMMARY = {
    "case_started": lambda d: f"Case started from flow {d.get('flow')} v{d.get('version')}",
    "trigger_deduped": lambda d: "Same trigger arrived again; no new case",
    "step_scheduled": lambda d: f"Queued ({d.get('type')})",
    "step_started": lambda d: f"Attempt {d.get('attempt')} on {d.get('worker')}",
    "step_succeeded": lambda d: "Done: " + _short(d.get("output")),
    "step_skipped": lambda d: f"Skipped: {d.get('reason')}",
    "step_waiting": lambda d: f"Waiting: {d.get('reason')}",
    "step_retry_scheduled": lambda d: f"{d.get('error')}; retry in {d.get('delay_s')} s",
    "admin_key_used": lambda d: f"{d.get('did')}: done with the key of our own {d.get('key')}",
    "step_failed": lambda d: f"Failed ({d.get('kind')}): {d.get('error')}",
    "step_resolved": lambda d: f"Resolved by hand ({d.get('action')}): {d.get('note')}",
    "system_away": lambda d: f"{d.get('system')} is away. Steps waiting for it: {d.get('waiting')}",
    "lease_expired": lambda d: f"Worker {d.get('previous_worker')} stopped answering; step taken over",
    "effect_intent": lambda d: f"About to: {d.get('effect')} (key {str(d.get('idem_key'))[:12]}…)",
    "effect_committed": lambda d: f"Did: {d.get('effect')}" + (" (confirmed after a restart)" if d.get("reconciled") else ""),
    "effect_reused": lambda d: f"Already done earlier, not repeated: {d.get('effect')}",
    "effect_abandoned": lambda d: f"Did not happen: {d.get('effect')}",
    "approval_requested": lambda d: f"Approval asked of {', '.join(d.get('approvers', []))} (needs {d.get('quorum')})"
                          + (f". Failed checks: {'; '.join(d['failed'])}" if d.get("failed") else ""),
    "approval_given": lambda d: f"{d.get('decision', '').title()}" + (f" for {d['for']}" if d.get("for") else "") + (f" {d['via']}" if str(d.get("via") or "").startswith("on ") else "") + (f' with the lock of "{d["lock"]}"' if d.get("lock") else "") + (f": {d.get('note')}" if d.get("note") else ""),
    "approval_timed_out": lambda d: f"Approval round {d.get('round')} expired",
    "clock_failed": lambda d: (d.get("error") or "Something keeps failing") + (". Our team was told" if d.get("told") else ""),
    "new_date": lambda d: f"Will be done by {d.get('day')}" + (f": {d.get('note')}" if d.get("note") else ""),
    "cannot_do": lambda d: f"Can't do it: {d.get('note')}",
    "question_asked": lambda d: f"Asked {d.get('to')} a question",
    "question_later": lambda d: f"Will answer {d.get('to')} on another day",
    "question_answered": lambda d: f"Answered a question from {d.get('to')}",
    "point_ticked": lambda d: (f"Said that point {d.get('n')} does not apply: {d['reason']}" if d.get("reason")
                               else f"{'Ticked' if d.get('done') else 'Unticked'} point {d.get('n')}"),
    "photo_not_needed": lambda d: "Said that it can be finished without a photo",
    "original_added": lambda d: "Added " + {"words": "a message", "picture": "a photo", "sound": "a recording", "pdf": "a PDF"}.get(d.get("what"), "something"),
    "original_erased": lambda d: "Erased something they or a colleague had added",
    "words_erased": lambda d: f"Erased {d.get('count')} of the messages, files and questions about this",
    "passed_to_stand_in": lambda d: f"{d.get('to')} was asked instead of {d.get('from')}",
    "reminded": lambda d: f"Reminded {d.get('who')}",
    "late": lambda d: f"The time is over and {d.get('who')} has not answered",
    "message_queued": lambda d: f"Message to {d.get('to')} by {d.get('channel')} ({d.get('kind')})",
    "message_failed": lambda d: f"Message to {d.get('to')} by {d.get('channel')} ({d.get('kind')}) did not arrive: {d.get('error')}",
    "message_again": lambda d: f"Message to {d.get('to')} by {d.get('channel')} ({d.get('kind')}) is sent again",
    "case_status": lambda d: f"Case is now {d.get('status')}",
    "at_place": lambda d: f"This was done at a shared phone: {d.get('place')}",
    "case_completed": lambda d: "Case completed",
    "case_cancelled": lambda d: f"Case cancelled: {d.get('reason')}",
    "note": lambda d: d.get("message", ""),
}


def report(engine, case_id: str) -> str:
    case = engine.case(case_id)
    ok, problems = engine.verify_chain(case_id)
    events = engine.journal(case_id)
    approvals = engine.approvals(case_id)
    effects = engine.store.all("SELECT * FROM effects WHERE case_id = ? ORDER BY created_at", (case_id,))
    out = [
        f"# Audit record: case {case_id}",
        "",
        f"- Flow: **{case['flow_id']}** version {case['version']}",
        f"- Client (tenant): {case['tenant']}",
        f"- Case key: `{case['case_key']}`",
        f"- Status: **{case['status']}**",
        f"- Started: {_ts(case['created_at'])}; last change: {_ts(case['updated_at'])}",
        f"- Events: {len(events)}; last hash `{case['last_hash'][:16]}…`",
        "",
        "## Integrity",
        "",
        ("The hash chain is intact: no event was changed, inserted or removed after it was written."
         if ok else "**The hash chain is broken.** Problems found:\n\n" + "\n".join(f"- {p}" for p in problems)),
        "",
        "## Approvals",
        "",
    ]
    if approvals:
        out += ["| Approver | Round | Status | Decided at | Note |", "| --- | --- | --- | --- | --- |"]
        for a in approvals:
            out.append(f"| {a['approver']} | {a['round']} | {a['status']} | "
                       f"{_ts(a['decided_at']) if a['decided_at'] else ''} | {a['note'] or ''} |")
    else:
        out.append("No approvals in this case.")
    out += ["", "## Side effects (things done in other systems)", ""]
    if effects:
        out += ["| Step | Effect | Status | Result |", "| --- | --- | --- | --- |"]
        for e in effects:
            out.append(f"| {e['step_id']} | {e['name']} | {e['status']} | {_short(json.loads(e['result']) if e['result'] else '', 70)} |")
    else:
        out.append("None.")
    out += ["", "## Timeline", "", "| # | Time | Step | Event | By | Detail |", "| --- | --- | --- | --- | --- | --- |"]
    for e in events:
        detail = SUMMARY.get(e["kind"], lambda d: _short(d))(e["data"]).replace("|", "/")
        out.append(f"| {e['n']} | {_ts(e['ts'])} | {e['step_id'] or ''} | {e['kind']} | {e['actor'] or ''} | {detail} |")
    out += ["", f"_Generated by Devil Flow on {_ts(engine.clock.now())}._", ""]
    return "\n".join(out)
