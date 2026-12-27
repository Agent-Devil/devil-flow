"""Work on a website with no other way in, as two steps with a person between them (see website.py).

  website.look   goes through the site and brings back what it read, and the change the last click asked for, not sent
  website.send   does the same steps again and lets out that one change, if the person approved exactly that
"""
from __future__ import annotations

import json
from urllib.parse import urljoin, urlsplit

from .. import website
from ..agents import instructions
from ..errors import DataError, PermanentError
from .base import StepType
from .skills import _CUT_SHORT, call_claude

MODEL = "claude-opus-5-6"
MOST_MOVES = 20
SIGN_IN = {"page", "to", "user_box", "password_box", "button", "user_secret", "password_secret"}
MOVE = {"type": "object", "additionalProperties": False, "required": ["do", "name", "value", "row", "why"], "properties": {
    "do": {"type": "string", "enum": [*website.DOES, "done", "stuck"]}, "name": {"type": "string"}, "value": {"type": "string"},
    "row": {"type": "string"}, "why": {"type": "string"}}}


class _Website(StepType):
    connector = "website"
    params = {"site": {"type": "string", "required": True}, "pages": {"type": "list", "required": True}, "sign_in": {"type": "object"},
              "ignore": {"type": "list"}, "changing": {"type": "list"}}
    usual_empty = ("sign_in", "ignore", "changing")

    def line(self, p):
        a = urlsplit(p["site"])
        return f"{a.scheme}://{a.netloc.rpartition('@')[2]}"

    def check(self, step, flow):
        out, pages, sign_in = [], step.params.get("pages"), step.params.get("sign_in")
        if isinstance(pages, list) and (not pages or not all(isinstance(x, str) and x.startswith(("/", "=")) for x in pages)):
            out.append('pages must list the parts of the site the job needs, like ["/orders", "/orders/*"]')
        out += [f"pages: '{x}' lets everything through" for x in pages or [] if isinstance(pages, list) and isinstance(x, str) and "**" in x]
        if isinstance(sign_in, dict) and set(sign_in) != SIGN_IN:
            out.append(f"sign_in needs {', '.join(sorted(SIGN_IN))}")
        return out

    def _guard(self, p, approved=None):
        sign_in = p.get("sign_in") or {}
        try:
            return website.Guard(p["site"], [*p["pages"], *([sign_in["page"]] if sign_in else [])], approved, p.get("changing") or (),
                                 p.get("ignore") or (), sign_in.get("to"))
        except website.outgoing.NotAllowed as e:
            raise PermanentError(f"the web address can't be used: {e}", not_applied=True) from None

    @staticmethod
    def _enter(ctx, p, tab):
        if s := p.get("sign_in"):
            place = urljoin(p["site"], s["to"])  # where the form sends them
            tab.enter(s, ctx.secret(s["user_secret"], place), ctx.secret(s["password_secret"], place))


class LookStep(_Website):
    name = "website.look"
    side_effect = "read"
    params = {**_Website.params, "steps": {"type": "list"}, "goal": {"type": "string"}, "facts": {"type": "object"}, "model": {"type": "string"}}
    usual_empty = (*_Website.usual_empty, "model")
    description = ("Read a website that has no API, in a browser, and prepare at most one change there WITHOUT sending it. Use http.get when there "
                   "is an API. site is its address, pages the addresses the job may open: \"/orders/*\" is one part more and "
                   "not /orders/7/cancel, and \"/orders?page\" allows ?page=... there. List as few as possible, never one that changes something by being opened. Give steps, a list of "
                   "{do: open|fill|choose|tick|click, name: the words on the page (for open: the path), value, row: words in the same table row}, with "
                   "{date} in a text standing for facts.date. Or give a goal in words with facts, then Claude picks the steps; that is only done when steps is empty. sign_in: {page, to, user_box, password_box, button, "
                   "user_secret, password_secret}. ignore: paths a page sends things to by itself. changing: names of hidden fields that differ "
                   "each time. Outputs text, rows (the first table), answer (for a goal), steps (what was done), said (what pop-ups said), kept_in "
                   "(what was stopped), change: null, or {method, url, fields}, and shown: the steps and the change for the facts of an approval.gate. After a yes change is "
                   "given to website.send.")

    def check(self, step, flow):
        out, steps = super().check(step, flow), step.params.get("steps")
        if not {"steps", "goal"} & set(step.params):
            out.append("give steps or a goal")
        return out + (website.problems(steps) if isinstance(steps, list) else [])

    def run(self, ctx, p):
        guard = self._guard(p)
        with website.visit(guard) as tab:
            self._enter(ctx, p, tab)
            answer = None
            if not p.get("steps"):
                done, answer = self._find_out(ctx, p, tab)
            else:
                done = website.filled(p["steps"], p.get("facts") or {})
                for i, step in enumerate(done, 1):
                    if guard.held:
                        raise DataError(f"step {i - 1} already asks for a change, which needs a yes before step {i} can follow")
                    tab.do(step)
            tab.linger()
            if len(guard.held) > 1:
                raise DataError("one click asks for several changes at once, and a person can only approve one", changes=len(guard.held))
            text = tab.text()
            return {"text": text, "rows": tab.rows(), "answer": answer, "steps": done, "said": tab.said, "kept_in": guard.kept_in,
                    "change": guard.held[0] if guard.held else None, "shown": website.shown(done, guard.held[0] if guard.held else None)}

    @staticmethod
    def _find_out(ctx, p, tab) -> tuple[list, str]:
        """Claude looks at the page and says one move at a time. It can't send anything: its clicks go through the guard, too."""
        def call(masked):
            res = call_claude(ctx, p.get("model") or MODEL, instructions("operator"), json.dumps(masked, ensure_ascii=False), MOVE)
            if res.get("stop_reason") != "end_turn":
                raise DataError(f"no usable move: {_CUT_SHORT.get(res.get('stop_reason'), 'no answer')}")
            try:
                return json.loads("".join(b.get("text", "") for b in res.get("content") or [] if b.get("type") == "text"))
            except ValueError:
                raise DataError("Claude's answer could not be read") from None
        done: list = []
        tab.do(first := {"do": "open", "name": p["site"]})
        done.append(first)
        trouble = ""
        for _ in range(MOST_MOVES):
            move = ctx.ask_model(call, {"goal": p["goal"], "facts": p.get("facts") or {}, "pages": p["pages"], "done": done, "trouble": trouble,
                                        "address": urlsplit(tab.page.url).path, "page": tab.outline()})
            what = move.get("do")
            if what == "done":
                return done, str(move.get("value") or "")
            if what == "stuck":
                raise DataError(f"the Operator could not go on: {str(move.get('why'))[:300]}", steps=done)
            step = {k: move[k] for k in ("do", "name", "value", "row") if move.get(k)}
            ctx.note("the Operator's move", move=step, why=str(move.get("why"))[:300])
            try:
                tab.do(step)
                trouble = ""
            except DataError as e:
                tab.guard.check()  # led off the list: that ends the job
                trouble = e.message
                continue
            done.append(step)
            if tab.guard.held:
                return done, str(move.get("why") or "")
        raise DataError(f"the Operator was not done after {MOST_MOVES} moves", steps=done)


class SendStep(_Website):
    name = "website.send"
    side_effect = "write"
    params = {**_Website.params, "steps": {"type": "list", "required": True}, "change": {"type": "object", "required": True},
              "expect": {"type": "string", "required": True}}
    description = ("After an approval.gate said yes to the change of a website.look: does the same steps again and sends that one change. If the "
                   "page now wants to send anything else, nothing is sent. Give site, pages, sign_in, ignore and changing as in website.look, and its "
                   "steps and change outputs. expect: words the page shows when it worked. Outputs status and text.")

    def check(self, step, flow):
        out = super().check(step, flow)
        if not any(flow.steps[a].type == "approval.gate" for a in flow.ancestors(step.id)):
            out.append("website.send needs an approval.gate before it")
        return out

    def run(self, ctx, p):
        gates = [a for a in ctx.flow.ancestors(ctx.step_id) if ctx.flow.steps[a].type == "approval.gate"]
        if not any((ctx.output(g) or {}).get("approved") is True for g in gates):
            raise PermanentError("nobody approved this change", not_applied=True)
        return ctx.effect("send the approved change", lambda key: self._send(ctx, p))

    def _send(self, ctx, p):
        guard = self._guard(p, p["change"])
        with website.visit(guard) as tab:
            self._enter(ctx, p, tab)
            for step in p["steps"]:
                tab.do(step)
                if guard.held or guard.sent:
                    break
            tab.linger()
            if not guard.sent:
                now = guard.held[0] if guard.held else None
                raise DataError("the website now asks for something else than what was approved, so nothing was sent" if now else
                                "the website no longer asks for the change that was approved, so nothing was sent", now=now, not_applied=True)
            if guard.held:
                raise DataError("the approved change was sent, but the website wanted to send more, and that was stopped: look there", more=guard.held)
            text = tab.text()
            if (tab.answer or 0) >= 400 or p["expect"] not in text:
                raise DataError(f"the change was sent, but the page does not say '{p['expect']}': look there before trying again", status=tab.answer, page=text[:500])
            return {"status": tab.answer, "text": text}
