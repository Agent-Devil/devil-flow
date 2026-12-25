"""Brief -> questions, or a design that was checked by code and judged by a critic who did not make it."""
from __future__ import annotations

import json
import posixpath

from ..agents import guides, instructions
from ..architect.prompt import _STR, _STRS, _list, _obj
from ..privacy import Masker
from .checks import check_design, problems

# kind of job -> the guide it needs
KINDS = {"page": "designing-pages", "screen": "designing-screens"}
GOOD = 8  # every part of the critic's score has to reach this
PARTS = ("idea", "craft", "use", "words")

SCHEMA = _obj(
    outcome={"type": "string", "enum": ["questions", "design"]},
    questions=_STRS,
    ideas=_list(comes_from=_STR, idea=_STR, works_for_a_competitor={"type": "boolean"}),
    plan=_obj(chosen=_STR, moment=_STR, colours=_STR, type=_STR, left_out=_STR),
    files=_list(path=_STR, text=_STR),
    invented=_STRS,
    not_checked=_STRS,
)
_SCORE = {"type": ["integer", "null"]}
VERDICT = _obj(
    first_three_seconds=_STR,
    scores=_obj(**{p: _SCORE for p in PARTS}),
    problems=_list(where=_STR, what=_STR, change=_STR),
    looks_like=_STR,
    not_seen=_STR,
)


class Studio:
    def __init__(self, brain, look=None, max_attempts: int = 3, critic=None):
        """brain, critic: anything with ``complete(system, message, schema)`` (architect/brain.py). The critic is the same
        model by default, in a conversation of its own that never sees the plan.
        look: ``look.look`` or a stand-in that returns {"pictures", "problems"}. None when there is no browser.
        max_attempts: how often the design may be made, the first time included. Each one costs a call to the model."""
        self.brain, self.critic, self.look, self.max_attempts = brain, critic or brain, look, max_attempts

    def make(self, brief: str, kind: str, facts: str = "", files: dict[str, bytes] | None = None,
             answers: list[dict] | None = None, changes: list[str] | None = None, last: dict | None = None,
             masker: Masker | None = None) -> dict:
        """facts: what the person gave besides the brief: prices, names, texts. files: pictures and fonts the design may use.
        answers: [{question, answer}] to what it asked before. changes: what the person asked to have changed, oldest first.
        last: the {"plan", "files"} those changes are about.
        masker: hides this client's names and secrets from the model. Phone numbers and the like are hidden without it too,
        and put back in the finished files.

        Returns {"outcome": questions | design | failed, "files", "plan", "ideas", "questions", "problems", "verdict",
        "invented", "not_checked", "attempts", "usage"}. "failed" means code still finds something wrong; ``problems``
        says what. A design below GOOD is still handed over, with the critic's words, because taste is for a person."""
        if kind not in KINDS:
            raise ValueError(f"kind must be one of {', '.join(KINDS)}")
        if not brief.strip():
            raise ValueError("describe what you need first")
        given, answers, changes = files or {}, answers or [], changes or []
        hide = masker or Masker()
        told = "\n".join([brief, facts, *(str(a["answer"]) for a in answers), *changes])
        brief = hide.text(brief)
        head = "\n\n".join([f'<guide kind="{kind}">\n{guides("designer")[KINDS[kind]]["text"]}\n</guide>',
                            f"<brief>\n{brief}\n</brief>", f"<facts>\n{hide.text(facts)}\n</facts>",
                            *([f"<answers>\n{json.dumps(hide.mask(answers), ensure_ascii=False)}\n</answers>"] if answers else []),
                            f"<files_you_may_use>\n{json.dumps(sorted(given))}\n</files_you_may_use>"])
        # sent in every round, so that fixing one thing does not undo what the person asked for
        wish = ("<changes_the_person_asked_for>\n" + json.dumps(hide.mask(changes), ensure_ascii=False, indent=1)
                + "\n</changes_the_person_asked_for>") if changes else ""
        usage: dict = {"model": None, "input_tokens": 0, "output_tokens": 0, "cached_tokens": 0}
        reply, wrong, verdict, tail = {}, [], None, "<attempt>1</attempt>"
        if last:
            files_now = [{"path": n, "text": hide.known(t)} for n, t in last["files"].items()]
            tail = _last({"plan": hide.mask(last["plan"]), "files": files_now}) + "\n\nHand over every file again, whole."
        best: tuple | None = None
        attempt = 0
        while attempt < self.max_attempts:
            attempt += 1
            reply = self._ask(self.brain, instructions("designer"), [head, "\n\n".join(x for x in (wish, tail) if x)], SCHEMA, usage)
            if reply["outcome"] == "questions" and any(q.strip() for q in reply["questions"]):
                return self._out("questions", hide.unmask(reply), [], None, attempt, usage)
            made, wrong = _files(reply)  # with the stand-ins still in it: this is what the models see
            seen = None
            if made:
                wrong += problems(check_design(hide.unmask(made), kind, told + "\n" + "\n".join(reply["invented"])))
                if self.look and any(n.endswith(".html") for n in made):
                    seen = self.look({**given, **{n: hide.shapes(t) for n, t in made.items()}}, kind)
                    wrong += seen["problems"]
            if wrong:
                tail = _again(reply, hide.mask(wrong), None)
                continue
            verdict = self._judge(kind, brief, made, seen, usage)
            score = _lowest(verdict)
            if best is None or score > best[0]:  # a later attempt can be worse
                best = (score, reply, verdict)
            if score >= GOOD or not verdict["problems"]:
                break
            tail = _again(reply, [], verdict)
        if best:
            return self._out("design", hide.unmask(best[1]), [], hide.unmask(best[2]), attempt, usage)
        return self._out("failed", hide.unmask(reply), hide.unmask(wrong), None, attempt, usage)

    def _judge(self, kind: str, brief: str, made: dict[str, str], seen: dict | None, usage: dict) -> dict:
        """The critic gets the brief and the result, never the maker's reasons."""
        parts: list = [f"<kind>{kind}</kind>\n<brief>\n{brief}\n</brief>"]
        pictures = (seen or {}).get("pictures") or []
        parts += [x for p in pictures for x in (f"<pictures>{p['name']}</pictures>", {k: p[k] for k in ("media_type", "data")})]
        if not pictures:
            parts.append("<pictures>none: nobody could open it</pictures>")
        parts.append("<files>\n" + json.dumps(made, ensure_ascii=False) + "\n</files>")
        return self._ask(self.critic, instructions("design-critic"), parts, VERDICT, usage)

    @staticmethod
    def _ask(brain, system: str, message: list, schema: dict, usage: dict) -> dict:
        reply, used = brain.complete(system, message, schema)
        usage["model"] = used["model"]
        for k in ("input_tokens", "output_tokens", "cached_tokens"):
            usage[k] += used.get(k, 0)
        return reply

    def _out(self, outcome: str, reply: dict, wrong: list[str], verdict: dict | None, attempts: int, usage: dict) -> dict:
        unseen = [] if self.look else ["Nobody has opened it in a browser yet."]
        return {"outcome": outcome, "files": _files(reply)[0] if outcome != "questions" else {}, "plan": reply["plan"],
                "ideas": reply["ideas"], "questions": reply["questions"] if outcome == "questions" else [], "problems": wrong,
                "verdict": verdict, "invented": reply["invented"], "not_checked": reply["not_checked"] + unseen,
                "attempts": attempts, "usage": usage}


def _files(reply: dict) -> tuple[dict[str, str], list[str]]:
    """({path: text}, what is wrong with the paths). A path that leaves the design's own folder is never kept."""
    out, wrong = {}, []
    for f in reply["files"]:
        path = f["path"].strip()
        if not path or path.startswith(("/", "\\", "~")) or "\\" in path or ":" in path or posixpath.normpath(path) != path \
                or path.split("/")[0] == "..":
            wrong.append(f"{path!r} is not a plain file name inside the design's folder")
        elif not path.endswith((".html", ".css", ".js", ".svg", ".json", ".txt")):
            wrong.append(f"{path!r}: write only html, css, js, svg, json or txt files")
        else:
            out[path] = f["text"]
    if not out:
        wrong.append("no file was handed over")
    return out, wrong


def _lowest(verdict: dict) -> int:
    scores = [s for s in verdict["scores"].values() if s is not None]
    return min(scores) if scores else 0


def _last(reply: dict) -> str:
    last = json.dumps({"plan": reply["plan"], "files": reply["files"]}, ensure_ascii=False)
    return f"<your_last_design>\n{last}\n</your_last_design>"


def _again(reply: dict, wrong: list[str], verdict: dict | None) -> str:
    told = (f"<problems>\n{json.dumps(wrong, ensure_ascii=False, indent=1)}\n</problems>" if wrong else
            f"<critic>\n{json.dumps(verdict, ensure_ascii=False, indent=1)}\n</critic>")
    return f"{_last(reply)}\n\n{told}\n\nHand over every file again, whole."
