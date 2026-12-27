"""The Marketer's part that is code: what it is asked, and what of its answer is kept.

The agent, its rules and its skills are files (agents/marketer, skills with `for: marketer`). What must not depend on a model is
here: a quote has to be in the text it names, confidence is counted, the interview ends, no draft comes before the
fact sheet is approved, and a line may only rest on facts that are in it. Nothing here posts or sends.

`company` is what is known about one company, and the only place for it: {about, key_messages, facts, languages, voice}.
`model` is a discovery.llm.Model, so private details are hidden before anything is sent. NOT RUN AGAINST REAL CLAUDE YET.
"""
from __future__ import annotations

from .agents import instructions
from .discovery.schema import STR, STRS, _list, _obj
from .errors import DataError
from .listening import said
from .steps.words import claims

MOST_QUESTIONS, FEWEST_SAMPLES = 6, 10
FEWEST_TRAITS, MOST_TRAITS = 3, 6

TOPICS = _obj(topics=_list(_obj(topic=STR, reader=STR, problem=STR, next_step=STR, adds=STR, key_message=STR,
                                finds=_list(_obj(find={"type": "number"}, quote=STR)))), dropped=STRS)
VOICE = _obj(traits=_list(_obj(trait=STR, means=STR, does_not_mean=STR, sample={"type": "number"}, line=STR)))
POST = _obj(outcome={"type": "string", "enum": ["refused", "questions", "facts", "draft"]}, why=STR, instead=STRS, questions=STRS,
            facts=_list(_obj(fact=STR, quote=STR)), lines=_list(_obj(text=STR, facts=_list({"type": "number"}))), left_out=STRS)


def _numbered(texts) -> list[dict]:
    return [{"n": n, **(t if isinstance(t, dict) else {"text": t})} for n, t in enumerate(texts, 1)]


def _key(value) -> str:
    """The same name or sentence, whatever its capitals, spaces and last full stop. For comparing only, never for a quote."""
    return " ".join(value.casefold().split()).rstrip(" .") if isinstance(value, str) else ""


def topics(model, company: dict, finds: list[dict]) -> dict:
    """finds: [{text, source}], what people really said. Returns {topics, dropped}. Each topic rests on at least one real quote;
    its confidence is high with three separate sources, medium with two, otherwise low. Sources are told apart by their names, so
    one person under two names counts twice, and a find without a source counts for nothing. A topic has to carry one of the
    company's key messages; without any, nobody is asked."""
    finds = _numbered(finds)
    if not finds:
        return {"topics": [], "dropped": ["There is nothing yet that people said. Interviews come first."]}
    messages = company.get("key_messages") or []
    if not isinstance(messages, (list, tuple)):
        raise ValueError("key_messages must be a list")
    messages = {_key(m): m for m in messages if _key(m)}
    if not messages:
        return {"topics": [], "dropped": ["The company has no key message yet. The owner has to say first what it stands for."]}
    answer = model.ask("topics", instructions("marketer", "topic-research"), {"task": "topics", "company": company, "finds": finds}, TOPICS)
    by, kept, dropped = {f["n"]: f for f in finds}, [], list(answer["dropped"])
    for t in answer["topics"]:
        real = [q for q in t["finds"] if q["find"] in by and said(q["quote"], by[q["find"]]["text"])]
        if not real or not t["adds"].strip():
            dropped.append(f"{t['topic']}: " + ("nobody said this" if not real else "it adds nothing new"))
            continue
        message = messages.get(_key(t["key_message"]))
        if not message:
            dropped.append(f"{t['topic']}: it fits none of the company's key messages")
            continue
        apart = len({_key(by[q["find"]].get("source")) for q in real} - {""})
        kept.append({**t, "key_message": message, "finds": real,
                     "confidence": "high" if apart >= 3 else "medium" if apart == 2 else "low"})
    return {"topics": kept, "dropped": dropped}


def voice(model, samples: list[str]) -> dict:
    """The profile: {traits, samples, complete}. Each trait shows a line that really stands in one of the samples. The same text
    twice is one sample. With fewer than three traits the profile is not complete: more samples are needed before it is used."""
    different = {}
    for s in samples:
        different.setdefault(_key(s), s)
    different.pop("", None)
    samples = list(different.values())
    if len(samples) < FEWEST_SAMPLES:
        raise ValueError(f"{len(samples)} different texts are too few to learn a voice from; at least {FEWEST_SAMPLES} are needed")
    answer = model.ask("voice", instructions("marketer", "brand-voice"), {"task": "voice", "samples": _numbered(samples)}, VOICE)
    kept = {}
    for t in answer["traits"]:
        shown = t["sample"] in range(1, len(samples) + 1) and said(t["line"], samples[int(t["sample"]) - 1])
        if shown and all(_key(t[k]) for k in ("trait", "means", "does_not_mean")):
            kept.setdefault(_key(t["trait"]), t)
    if not kept:
        raise DataError("no trait came with a line from the samples")
    return {"traits": list(kept.values())[:MOST_TRAITS], "samples": len(samples), "complete": len(kept) >= FEWEST_TRAITS}


def post(model, company: dict, job: str, answers: list[dict] = (), facts: list[str] | None = None, problems: list[str] = (),
         draft: str = "", at_once: int = 1) -> dict:
    """The next step towards one post. `answers`: [{questions, answer}]. `facts`: the sheet as a person approved it, else None.
    `at_once`: how many questions may be put together: one in a talk, more on a form, none (0) when no more may be asked.
    `draft` and `problems`: the last draft and what was wrong with it.

    outcome  refused    why, instead (honest topics)
             questions  questions: put them to the person and call again with the answer
             facts      facts [{fact, quote}]: put the sheet to the person and call again with what they approved
             draft      text, lines [{text, facts}], used: next come text.check, source.check and the account owner
    """
    answers, sheet = list(answers), _numbered(f for f in facts or [] if f.strip())
    asked = sum(len(a.get("questions") or [1]) for a in answers)
    may_ask = 0 if sheet else max(0, min(at_once, MOST_QUESTIONS - asked))
    may = ["refused", "draft"] if sheet else ["refused", "facts", *(["questions"] if may_ask else [])]
    payload = {"task": "post", "company": company, "job": job, "answers": answers, "facts": sheet, "draft": draft, "problems": list(problems),
               "questions_at_most": may_ask, "outcomes_open_now": may}
    a = model.ask("post", instructions("marketer", "post-writing"), payload, POST)
    kind = a["outcome"]
    if kind not in may:
        raise DataError(f"the Marketer answered '{kind}', which is not open now")
    if kind == "refused":
        return {"outcome": kind, "why": a["why"], "instead": [t for t in a["instead"] if t.strip() and not claims(t)][:3]}
    if kind == "questions":
        asks = [q.strip() for q in a["questions"] if q.strip()][:may_ask]
        if not asks:
            raise DataError("the Marketer asked nothing")
        return {"outcome": kind, "questions": asks}
    if kind == "facts":
        known = [str(x.get("answer") or "") for x in answers] + [str(f) for f in company.get("facts") or []]
        real = [f for f in a["facts"] if f["fact"].strip() and any(said(f["quote"], k) for k in known)]
        lost = [f["fact"] for f in a["facts"] if f not in real]
        if not real:
            raise DataError("no fact came with words that somebody said")
        return {"outcome": kind, "facts": real, "left_out": [*a["left_out"], *lost]}
    lines, there = [x for x in a["lines"] if x["text"].strip()], {f["n"] for f in sheet}
    if not lines or not any(x["facts"] for x in lines):
        raise DataError("the draft rests on no approved fact")
    loose = [x["text"] for x in lines if not set(x["facts"]) <= there]
    if loose:
        raise DataError("the draft names facts that are not in the approved sheet", lines=loose)
    return {"outcome": kind, "text": "\n\n".join(x["text"].strip() for x in lines), "lines": lines,
            "used": sorted({int(n) for x in lines for n in x["facts"]}), "left_out": a["left_out"],
            "unproved": [x["text"] for x in lines if not x["facts"]]}
