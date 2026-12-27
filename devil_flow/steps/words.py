"""Look at the words of a draft before a person is asked to approve it: claims, stock phrases, repeats and scripts.

This finds wording, not truth. A claim said in other words gets through, so a person still reads the text; and a claim
the company can prove is stopped until the company lists its wording in `allowed`.

    text.check   ok is false for a claim that is not allowed or a text nearly the same as an older one; stock phrases only warn
"""
from __future__ import annotations

import difflib
import re
import unicodedata

from .base import StepType

LETTER = r"\w\u0300-\u036f\u0900-\u0dff"  # with the vowel signs of Indian scripts, which \w leaves out
_CLIENTS = r"(?:clients?|customers?)"
_FIRST = r"most trusted|top[- ]rated|number one|no\.? ?1|#1"
_BEST = rf"(?:best|biggest|largest|fastest|cheapest|leading|finest|safest|{_FIRST})"
_MONTH = r"(?:january|february|march|april|may|june|july|august|september|october|november|december|summer|winter)"
_MANY = r"(?:(?<![\d,])\d[\d,]{0,12}\+?|(?:hundreds|thousands|dozens) of)"
_WHO = rf"(?:{_CLIENTS}|companies|businesses|brands|teams|firms|shops|stores|factories|clinics|schools|hotels|restaurants|users)"
_FEW = rf"(?:[{LETTER}-]+ ){{0,2}}"  # up to two words in between: "10,000 very happy users"
_RESULT = r"(?:results?|returns?|savings?|success|growth|profits?|sales|leads|satisfaction|delivery)"

# (what it looks like, why it is stopped). Matched without regard to capitals, except inside (?-i:...)
_PROMISE, _PERFECT = "it promises a result", "it promises that nothing can go wrong"
_ABOVE, _HAS = "it says better than all others, which needs proof", "it says that there are clients"
CLAIMS = [
    (rf"guaranteed|(?:we|i) (?:[a-z]+ly |always |can |will |do )?guarantee|guarantees? (?:you |your |a |an |the )?{_RESULT}|{_RESULT} guarantee|"
     r"assured (?:results?|returns?|savings?)|(?:or|get|have) your money back|money[- ]back guarantee", _PROMISE),
    (rf"(?:double|triple|\d{{1,3}} ?x) (?:your|the) (?:[{LETTER}-]+ )?(?:sales|revenue|leads|profits?|income|followers|growth|business|output)|"
     r"you(?:'ll| will) (?:definitely|certainly|surely) [a-z]+", _PROMISE),
    (r"zero (?:errors?|mistakes?|downtime|defects?|risk)|zero-risk|risk[- ]free|never fails?|fool ?proof", _PERFECT),
    (r"(?:100 ?(?:%|per ?cent)|(?:one |a )?hundred per ?cent) (?:safe|secure|accurate|accuracy|reliable|satisfaction|satisfied|success|results?|effective)", _PERFECT),
    (rf"{_BEST}(?: (?!time\b|way\b|day\b|month\b)[{LETTER}-]+){{0,4}} (?:(?:in|across|of) (?:all (?:of )?)?(?:the|this|our) "
     rf"(?:world|country|market|industry|city|state|region|town)|(?:(?:in|across)(?: all(?: of)?)?|of all(?: of)?) (?!{_MONTH}\b)(?-i:[A-Z])\w+)", _ABOVE),
    (rf"(?:india|asia|world|country|market|industry|city|state|region)'s (?:very )?(?:top|{_BEST})|rank(?:ed|s|ing) (?:first|top|{_FIRST})", _ABOVE),
    (rf"(?:{_FIRST}) (?:company|agency|platform|provider|tool|app|service|brand|choice)", _ABOVE),
    (rf"our {_FEW}{_CLIENTS}|{_CLIENTS} of ours|{_CLIENTS} (?:love|trust|choose|adore|recommend) (?:us|our)|{_MANY} {_CLIENTS} can't be wrong", _HAS),
    (rf"(?:we|i)(?:'ve| have)? (?:now |already |currently |proudly )?(?:serve|help|support|work with)(?:d|ed)? {_FEW}{_MANY} {_FEW}{_WHO}|"
     rf"(?:we|i)(?:'ve| have)? worked with {_FEW}{_MANY} {_FEW}{_WHO}|join {_FEW}{_MANY} {_FEW}{_WHO}", _HAS),
    (rf"(?:trusted|loved|chosen) by (?:[{LETTER}+,-]+ ){{0,3}}(?:{_WHO}|people)|used by {_FEW}{_MANY} {_FEW}{_WHO}", _HAS),
    (rf"(?<![\d,])\d[\d,]{{0,12}}(?:\+ (?:[{LETTER}]+ )?| (?:happy|satisfied|paying) ){_CLIENTS}", _HAS),
    (r"(?:clinically|scientifically|medically) proven", "it says that there is proof"),
]
_NOT = re.compile(r"(?:\b(?:no|not|never|cannot|without)|n't)(?: (?:a|any|be|give|offer|promise))?\s$", re.I)  # "it is not guaranteed"
_NOTHING = re.compile(r" (?:nothing|no)\b", re.I)  # "we guarantee nothing"

STOCK = [
    (r"(?:it|this|that)(?:'s| is) not (?:just |only |about )?[^.!?\n]{2,60}?[,;.\u2014-]+ ?(?:it|this|that)(?:'s| is)", "It's not X, it's Y"),
    (r"here(?:'s| is) (?:why|the thing|what most people)", "Here's why"),
    (r"game[- ]?chang(?:er|ing)", "game-changer"),
    (r"(?:ever|fast)[- ](?:evolving|changing|paced) (?:world|landscape|market)|in today's (?:[\w-]+ ){0,3}(?:world|landscape)", "in today's fast-paced world"),
    (r"delv(?:e|es|ing) into", "delve into"),
    (r"let that sink in|read that again", "let that sink in"),
    (r"unlock(?:s|ing)? (?:the|your|new) (?:full )?(?:power|potential|growth|value)", "unlock the potential"),
    (r"take (?:your|it|this) (?:[\w-]+ )?to the next level", "to the next level"),
    (r"seamless(?:ly)?|cutting[- ]edge|revolutioni[sz](?:e|es|ing)", "seamless, cutting-edge, revolutionise"),
    (r"best[- ]in[- ]class|world[- ]class|unbeatable|second to none|(?:nobody|no one) does it better", "world-class, unbeatable"),
    (r"the only (?:[\w-]+ ){1,2}(?:you(?:'ll| will)? )(?:ever )?need", "the only one you will ever need"),
]
_ARROWS = re.compile(r"^\s*(?:[\u2190-\u21ff\u27a1\u2794\u279c]|->|=>)", re.M)

SCRIPTS = {"Devanagari": (0x900, 0x97F), "Bengali": (0x980, 0x9FF), "Gurmukhi": (0xA00, 0xA7F), "Gujarati": (0xA80, 0xAFF),
           "Odia": (0xB00, 0xB7F), "Tamil": (0xB80, 0xBFF), "Telugu": (0xC00, 0xC7F), "Kannada": (0xC80, 0xCFF),
           "Malayalam": (0xD00, 0xD7F), "Arabic": (0x600, 0x6FF)}

_SMALL = set("a an and are as at be been but by for from had has have he her his i in is it its me my of on or our she so that the their "
             "them then there they this to too us was we were what when which who will with you your".split())


def plain(text: str) -> str:
    """The same words however they were typed: curly quotes, wide letters, odd spaces and invisible signs."""
    text = unicodedata.normalize("NFKC", text or "")
    text = re.sub(r"[\u2018\u2019\u02bc\u2032]", "'", re.sub(r"[\u201c\u201d]", '"', text))
    text = "".join(c for c in text if c == "\n" or c in "\u200c\u200d" or unicodedata.category(c) != "Cf")
    text = re.sub(r"(?<=[A-Za-z])[\u200c\u200d](?=[A-Za-z])", "", text)  # these two join letters only in Indian scripts
    return "\n".join(" ".join(re.sub(r"[\u2010-\u2012]", "-", line).split()) for line in text.splitlines())


def _find(pattern: str, text: str):
    return re.finditer(rf"(?<![{LETTER}])(?:{pattern})(?![{LETTER}])", text, re.I)


def _phrase(words: str) -> str:
    """A listed phrase as a pattern: any space, dash or line break may stand between its words."""
    return r"[\s-]+".join(re.escape(w) for w in re.split(r"[\s-]+", plain(words).strip()) if w)


def claims(text: str, banned=(), allowed=()) -> list[dict]:
    """[{words, why}]: each wording that may not go out. `banned`: phrases, or {words, why}. `allowed`: phrases with proof."""
    text = re.sub(r"\s+", " ", plain(text))
    fine = [m.span() for a in allowed if _phrase(a) for m in _find(_phrase(a), text)]
    own = [(b, "the company does not say this") if isinstance(b, str) else (b["words"], b.get("why") or "the company does not say this")
           for b in banned]
    seen = {}
    for listed, (pattern, why) in [(True, (_phrase(w), y)) for w, y in own if _phrase(w)] + [(False, c) for c in CLAIMS]:
        for m in _find(pattern, text):
            a, z = m.span()
            if any(fa <= a and z <= fz for fa, fz in fine) or (
                    not listed and (_NOT.search(text[max(0, a - 24):a]) or _NOTHING.match(text, z))):
                continue
            if not any(a < oz and oa < z for oa, oz in seen):  # one wording is reported once
                seen[(a, z)] = {"words": m[0], "why": why}
    return [seen[k] for k in sorted(seen)]


def stock(text: str, more=()) -> list[str]:
    text = plain(text)
    flat = re.sub(r"\s+", " ", text)
    found = [name for pattern, name in STOCK if next(_find(pattern, flat), None)]
    found += [w for w in more if _phrase(w) and next(_find(_phrase(w), flat), None)]
    return found + (["arrows as bullets"] if len(_ARROWS.findall(text)) >= 2 else [])


def _tokens(text: str) -> list[str]:
    text = re.sub(r"https?://\S+", " ", plain(text).casefold())
    return re.findall(rf"[{LETTER}]+(?:'[a-z]+)?", text)


def _stem(w: str) -> str:
    return re.sub(r"(?:ing|ed|es|s)$", "", w) if len(w) > 4 and w.isascii() else w


def alike(a: str, b: str) -> float:
    """0 to 1: how much of the shorter text stands in the other, by its telling words and by its runs of three words."""
    ta, tb = _tokens(a), _tokens(b)
    wa, wb = ({_stem(w) for w in t if w not in _SMALL} for t in (ta, tb))
    if min(len(wa), len(wb)) < 5:
        return 1.0 if ta and ta == tb else 0.0
    ra, rb = ({tuple(t[i:i + 3]) for i in range(len(t) - 2)} for t in (ta, tb))
    return round(max(len(wa & wb) / min(len(wa), len(wb)), len(ra & rb) / min(len(ra), len(rb))), 2)


def shared(a: str, b: str) -> str:
    """The longest run of words that both have, as it stands in `a`."""
    ta, tb = _tokens(a), _tokens(b)
    m = difflib.SequenceMatcher(None, ta, tb, autojunk=False).find_longest_match()
    return " ".join(ta[m.a:m.a + m.size])


def scripts(text: str) -> list[str]:
    return [n for n, (lo, hi) in SCRIPTS.items() if any(lo <= ord(c) <= hi and c not in "\u0964\u0965" for c in text)]


def cut_twice(pairs: list[tuple[str, str]], least: int = 2) -> list[dict]:
    """[{words, times}]: what a person took out of at least `least` drafts, for them to put on the list of banned words or not.
    `pairs`: (draft, the version the person made of it)."""
    seen: dict[str, int] = {}
    for draft, edited in pairs:
        before, after = _tokens(draft), " " + " ".join(_tokens(edited)) + " "
        gone = {" ".join(before[i:i + n]) for n in range(1, 6) for i in range(len(before) - n + 1)}
        for g in gone:
            words = g.split()
            if f" {g} " not in after and words[0] not in _SMALL and words[-1] not in _SMALL and (len(words) > 1 or len(g) > 4):
                seen[g] = seen.get(g, 0) + 1
    often = {g: n for g, n in seen.items() if n >= least}
    longest = [g for g in often if not any(g != o and f" {g} " in f" {o} " and often[o] >= often[g] for o in often)]
    return [{"words": g, "times": often[g]} for g in sorted(longest, key=lambda g: (-often[g], g))]


class TextCheckStep(StepType):
    name = "text.check"
    side_effect = "pure"
    params = {"text": {"type": "string", "required": True}, "banned": {"type": "list"}, "allowed": {"type": "list"},
              "stock": {"type": "list"}, "older": {"type": "list"}, "most_alike": {"type": "number"}}
    usual_empty = ("banned", "allowed", "stock", "older")
    description = ("Check the words of a draft (post, page, message) before a person is asked to approve it. Stops claims such as "
                   "'guaranteed', 'best in India' and 'our clients', the company's own banned phrases (banned: texts, or {words, why}), "
                   "and a text nearly the same as an older one (older: [{name, text}]; most_alike 0 to 1, usually 0.6). allowed: wordings the "
                   "company can prove. stock: more phrases that only warn. Outputs ok, problems and warnings (sentences for the writer), claims "
                   "[{words, why}], repeats [{name, alike, shared}] and scripts (Indian scripts in the text: a person who reads them "
                   "must check it). It finds wording, not truth.")

    def check(self, step, flow):
        most, problems = step.params.get("most_alike"), []
        if isinstance(most, (int, float)) and not isinstance(most, bool) and not 0 < most <= 1:
            problems.append("most_alike must be above 0 and at most 1")
        for name, wanted in (("banned", "words"), ("older", "text")):
            for x in step.params.get(name) or [] if isinstance(step.params.get(name), list) else []:
                if not (isinstance(x, str) and name == "banned" or isinstance(x, dict) and wanted in x or str(x).startswith("=")):
                    problems.append(f"{name}: each entry needs '{wanted}'")
        return problems

    def run(self, ctx, p):
        text = str(p.get("text") or "")
        if not text.strip():
            return {"ok": False, "problems": ["The text is missing."], "warnings": [], "claims": [], "repeats": [], "scripts": []}
        most = 0.6 if p.get("most_alike") is None else float(p["most_alike"])
        found = claims(text, p.get("banned") or [], p.get("allowed") or [])
        repeats = [{"name": str(o.get("name") or "an older text"), "alike": how, "shared": shared(text, str(o.get("text") or ""))}
                   for o in p.get("older") or [] if (how := alike(text, str(o.get("text") or ""))) >= most]
        repeats.sort(key=lambda r: -r["alike"])
        wrong = [f'Please take out "{c["words"]}": {c["why"]}.' for c in found]
        wrong += [f'This is nearly the same as {r["name"]}. Please take another angle.' for r in repeats]
        written = scripts(text)
        warn = [f'This sounds like a stock phrase: "{s}".' for s in stock(text, p.get("stock") or [])]
        warn += [f"Someone who reads {s} must check this text." for s in written]
        return {"ok": not wrong, "problems": wrong, "warnings": warn, "claims": found, "repeats": repeats, "scripts": written}
