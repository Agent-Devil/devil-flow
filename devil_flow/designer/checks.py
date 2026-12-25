"""Reads a finished design as text and lists what is wrong with it. No browser and no model is needed.

Two kinds of finding:

* ``must``  the design fails somebody: text too pale to read, no way to use it by keyboard, a claim nobody made
* ``tell``  a sign that nobody made a choice. One may have a reason. ``TELLS_ALLOWED`` or more together look machine-made

It cannot say whether an idea is good. That takes the critic and a person.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from html.parser import HTMLParser
from pathlib import PurePosixPath

TELLS_ALLOWED = 1
_VOID = {"img", "input", "br", "hr", "meta", "link", "source", "track", "area", "base", "col", "embed", "wbr"}


@dataclass(frozen=True)
class Finding:
    level: str  # must | tell
    code: str
    message: str
    file: str

    def __str__(self) -> str:
        return f"{self.file}: {self.message}"


# -------------------------------------------------------------------- reading the files

class _Page(HTMLParser):
    def __init__(self, text: str):
        super().__init__(convert_charrefs=True)
        self.tags: list[tuple[str, dict]] = []
        self.words: list[str] = []  # what a visitor reads
        self.css: list[str] = []
        self.js: list[str] = []
        self.title = ""
        self.buttons: list[str] = []
        self.links: list[str] = []
        self.ticked: list[str] = []  # what stands beside a box that is ticked from the start
        self._label = ""
        self._boxes = 0  # ticked boxes in the label that is open
        self._ids: list[str] = []  # ticked boxes whose label stands elsewhere
        self._inside: list[str] = []
        self.feed(text)
        self.close()

    def handle_starttag(self, tag, attrs):
        a = {k: v or "" for k, v in attrs}
        self.tags.append((tag, a))
        if a.get("style"):
            self.css.append(f"[inline]{{{a['style']}}}")
        self.js += [v for k, v in a.items() if k.startswith("on")]
        if tag not in _VOID:
            self._inside.append(tag)
        if tag == "button":
            self.buttons.append(a.get("aria-label", "") or a.get("title", ""))
        elif tag == "a" and "href" in a:
            self.links.append(a.get("aria-label", "") or a.get("title", ""))
        elif tag == "label":
            self._label, self._boxes = "", 0
        self._name(a.get("aria-label", "") or a.get("alt", ""))  # a picture inside a button or a link can name it
        if tag == "input" and a.get("type") == "checkbox" and "checked" in a:
            if "label" in self._inside:
                self._boxes += 1
            elif a.get("id"):
                self._ids.append(a["id"])

    def handle_startendtag(self, tag, attrs):
        self.handle_starttag(tag, attrs)
        if tag not in _VOID:
            self._inside.pop()

    def _name(self, words: str) -> None:
        if "button" in self._inside:
            self.buttons[-1] += words
        if "a" in self._inside and self.links:
            self.links[-1] += words

    def handle_endtag(self, tag):
        if tag == "label":
            owner = next((a.get("for") for t, a in reversed(self.tags) if t == "label"), None)
            if self._boxes or owner in self._ids:
                self.ticked.append(self._label.strip())
        if tag in self._inside:
            while self._inside.pop() != tag:
                pass

    def handle_data(self, data):
        where = self._inside[-1] if self._inside else ""
        if where == "style":
            self.css.append(data)
        elif where == "script":
            self.js.append(data)
        elif where == "title" and "svg" not in self._inside:
            self.title += data
        elif data.strip():
            self.words.append(data.strip())
            self._name(data)
            self._label += data


def _rules(css: str) -> list[tuple[str, dict[str, str]]]:
    """[(selector, {property: value})], also for rules inside @media."""
    css = re.sub(r"/\*.*?\*/", "", css, flags=re.S)
    return [(sel.strip(), {k.strip().lower(): v.strip() for k, _, v in (d.partition(":") for d in body.split(";")) if v})
            for sel, body in re.findall(r"([^{};]+)\{([^{}]*)\}", css)]


# -------------------------------------------------------------------- colours

_NAMED = {"white": (255, 255, 255), "black": (0, 0, 0)}


def _colour(value: str, names: dict[str, str], depth: int = 0) -> tuple[int, int, int] | None:
    """A solid colour, or None for anything see-through or worked out by the browser."""
    v = value.strip().lower()
    if m := re.fullmatch(r"var\(\s*(--[\w-]+)\s*(?:,.*)?\)", v):
        return _colour(names[m[1]], names, depth + 1) if m[1] in names and depth < 8 else None
    if v in _NAMED:
        return _NAMED[v]
    if m := re.fullmatch(r"#([0-9a-f]{3}|[0-9a-f]{6})", v):
        h = m[1] if len(m[1]) == 6 else "".join(c * 2 for c in m[1])
        return int(h[:2], 16), int(h[2:4], 16), int(h[4:], 16)
    if m := re.fullmatch(r"rgb\(\s*(\d+)[\s,]+(\d+)[\s,]+(\d+)\s*\)", v):
        return tuple(min(255, int(x)) for x in m.groups())  # type: ignore[return-value]
    return None


def contrast(a: tuple[int, int, int], b: tuple[int, int, int]) -> float:
    """WCAG 2 contrast, from 1 (the same) to 21 (black on white)."""
    def light(c):
        r, g, b_ = (x / 255 / 12.92 if x <= 10 else ((x / 255 + 0.055) / 1.055) ** 2.4 for x in c)
        return 0.2126 * r + 0.7152 * g + 0.0722 * b_
    hi, lo = sorted((light(a), light(b)), reverse=True)
    return (hi + 0.05) / (lo + 0.05)


def _hue(c: tuple[int, int, int]) -> tuple[float, float]:
    """(hue in degrees, how strong the colour is from 0 to 1)"""
    r, g, b = (x / 255 for x in c)
    hi, lo = max(r, g, b), min(r, g, b)
    if hi == lo:
        return 0.0, 0.0
    d = hi - lo
    h = (g - b) / d % 6 if hi == r else (b - r) / d + 2 if hi == g else (r - g) / d + 4
    return h * 60, d


def _px(value: str) -> float | None:
    m = re.fullmatch(r"(\d*\.?\d+)(px|rem|em|pt)", value.strip().lower())
    return float(m[1]) * {"px": 1, "rem": 16, "em": 16, "pt": 4 / 3}[m[2]] if m else None


# -------------------------------------------------------------------- the check

_FILLER = re.compile(r"lorem ipsum|dolor sit amet|john doe|jane doe|\bacme\b|your (?:text|company|logo) here|coming soon", re.I)
_CLICHE = re.compile(r"\b(?:elevate|unleash|seamless(?:ly)?|supercharge|revolutioni[sz]e|game[- ]chang\w+|next[- ]level|cutting[- ]edge"
                     r"|effortless(?:ly)?|unlock (?:the|your)|transform your|reimagin\w+)\b", re.I)
_EMOJI = re.compile("[\U0001F300-\U0001FAFF\u2600-\u26FF\u2705\u2728\u274C]")
# a big number used as proof: 10,000+ customers, 4.9/5, 99.9%, 3x faster
_CLAIM = re.compile(r"\d[\d,.]*\s*(?:\+|[kKmM]\+|lakh\+|crore\+)|\b\d(?:\.\d)?\s*/\s*5\b|\b\d[\d.]*\s*%|\b\d+(?:\.\d+)?x\b")
# tricks on the visitor (skills/designing-honestly)
_HURRY = re.compile(r"\bhurry\b|only \d+ (?:\w+ )?left|\d+ (?:people|others) (?:are )?(?:viewing|watching|looking)"
                    r"|(?:offer|sale|deal) ends (?:in|soon|today|tonight)", re.I)
_SHAMING = re.compile(r"^no\b.*\bI(?:'m| am|'d| would| do| don't| hate| like| love| prefer)\b", re.I)
_AGREES = re.compile(r"offer|newsletter|update me|marketing|promotion|insurance|donat|\bagree\b|consent|share my|send me", re.I)
# a script that English-speaking software reads out as noise unless it is told the language
_INDIC = re.compile("[\u0900-\u0D7F]")
_INDIC_CODES = re.compile(r"(?:hi|mr|ne|sa|kok|bho|mai|doi|bn|as|mni|pa|gu|or|ta|te|kn|ml|si)\b", re.I)
_COMMON_FONTS = {"inter", "roboto", "poppins", "outfit", "montserrat", "open sans", "lato", "dm sans", "work sans", "space grotesk"}
_PLAIN_FONTS = {"system-ui", "sans-serif", "serif", "monospace", "-apple-system", "blinkmacsystemfont", "segoe ui", "arial",
                "helvetica", "helvetica neue", "georgia", "ui-sans-serif", "ui-monospace", "inherit"}


def check_design(files: dict[str, str], kind: str = "page", facts: str = "") -> list[Finding]:
    """files: {path: text} for the .html, .css and .js of one design. kind: page or screen (see studio.KINDS).
    facts: everything the person said. A number used as proof that is not in it is reported as invented."""
    out: list[Finding] = []

    def add(level, code, message, file):
        if not any(f.code == code and f.file == file and f.message == message for f in out):
            out.append(Finding(level, code, message, file))

    pages = {n: _Page(t) for n, t in files.items() if PurePosixPath(n).suffix in (".html", ".htm")}
    if not pages:
        add("must", "no-page", "there is no HTML file to open", "design")
        return out
    css = {n: "\n".join(p.css) for n, p in pages.items()} | {n: t for n, t in files.items() if n.endswith(".css")}
    js = {n: "\n".join(p.js) for n, p in pages.items()} | {n: t for n, t in files.items() if n.endswith((".js", ".mjs"))}
    all_css, all_js = "\n".join(css.values()), "\n".join(js.values())
    names = {k: v for _, d in _rules(all_css) for k, v in d.items() if k.startswith("--")}

    for n, p in pages.items():
        _check_page(n, p, kind, facts, add)
    fonts: set[str] = set()
    for n, text in css.items():
        _check_css(n, text, names, fonts, add)

    first = next(iter(pages))
    chosen = {f for f in fonts if f not in _PLAIN_FONTS}
    if chosen and chosen <= _COMMON_FONTS:
        add("tell", "common-font", f"the only type is {', '.join(sorted(chosen))}, which every template uses", first)
    moves = re.search(r"requestAnimationFrame|\.animate\(", all_js) or re.search(r"@keyframes|transition\s*:", all_css)
    if moves and "prefers-reduced-motion" not in all_css + all_js:
        add("must", "no-calm-version", "things move, but there is no version for people who ask for less movement "
                                       "(prefers-reduced-motion)", first)
    if len(re.findall(r"IntersectionObserver", all_js)) and re.search(r"opacity\s*:\s*0\b", all_css) \
            and re.search(r"translateY\(|translate\s*:\s*0\s", all_css):
        add("tell", "fade-up", "parts fade and slide up as the page scrolls", first)
    if kind == "page" and re.search(r"""["'](?:wheel|mousewheel|touchmove)["']|\bonwheel\b""", all_js) and "preventDefault" in all_js:
        add("must", "scroll-taken", "the page takes the scroll over; let it scroll in the normal way and follow it", first)
    if re.search(r"outline\s*:\s*(?:none|0)\b", all_css) and ":focus-visible" not in all_css:
        add("must", "no-focus", "the outline that shows where the keyboard is was removed and not replaced (:focus-visible)", first)
    return out


def _check_page(n: str, p: _Page, kind: str, facts: str, add) -> None:
    attrs = {t: a for t, a in reversed(p.tags)}
    text = " ".join(p.words)
    if not attrs.get("html", {}).get("lang"):
        add("must", "no-language", "the page does not say which language it is in (html lang), so screen readers guess", n)
    if not p.title.strip():
        add("must", "no-title", "the page has no title", n)
    if "h1" not in attrs:
        add("must", "no-heading", "there is no main heading (h1) that says what this is", n)
    view = [a.get("content", "") for t, a in p.tags if t == "meta" and a.get("name") == "viewport"]
    if not view:
        add("must", "no-phone-layout", "there is no viewport line, so phones show a tiny desktop page", n)
    elif re.search(r"user-scalable\s*=\s*no|maximum-scale\s*=\s*1\b", view[0]):
        add("must", "no-zoom", "people cannot zoom in", n)
    if _INDIC.search(text) and not any(_INDIC_CODES.match(a.get("lang", "")) for _, a in p.tags):
        add("must", "language-part", "there are words in an Indian script, but nothing says which language they are in (lang)", n)
    labels = {a.get("for") for t, a in p.tags if t == "label"}
    wrapped = any(t == "label" and "for" not in a for t, a in p.tags)
    for t, a in p.tags:
        if t == "img" and "alt" not in a:
            add("must", "no-alt", f"the picture {a.get('src', '')[:60]!r} has no alt text", n)
        if t in ("div", "span", "li", "p") and "onclick" in a and not (a.get("role") and "tabindex" in a):
            add("must", "fake-button", f"a <{t}> is used as a button, so the keyboard cannot reach it", n)
        if t == "a" and a.get("href", "").strip() in ("#", "", "javascript:void(0)"):
            add("must", "dead-link", "a link goes nowhere", n)
        if t in ("input", "select", "textarea") and a.get("type") not in ("hidden", "submit", "button") and not wrapped \
                and not (a.get("aria-label") or a.get("aria-labelledby") or a.get("id") in labels and a.get("id")):
            add("must", "no-label", f"a <{t}> has no label", n)
        if t in ("video", "audio") and "autoplay" in a and "muted" not in a:
            add("must", "noise", "sound starts by itself", n)
        if "false" in a.get("onpaste", "") or "preventDefault" in a.get("onpaste", ""):
            add("must", "no-paste", "people cannot paste into a field", n)
    if any(not b.strip() for b in p.buttons):
        add("must", "silent-button", "a button has no words and no aria-label", n)
    if any(not a.strip() for a in p.links):
        add("must", "silent-link", "a link has no words, and its picture has none either", n)
    if m := _HURRY.search(text):
        if m[0].lower() not in facts.lower():
            add("must", "hurry", f"{m[0]!r} hurries people, and nobody said it is true", n)
    for words in p.buttons + p.links:
        if _SHAMING.search(words.strip()):
            add("must", "shaming", f"{words.strip()[:60]!r} makes people feel bad for saying no", n)
    if m := next((t for t in p.ticked if _AGREES.search(t)), None):
        add("must", "ticked", f"the box {m[:60]!r} is ticked before anyone chose it", n)
    if m := _FILLER.search(text):
        add("must", "filler", f"filler text was left in: {m[0]!r}", n)
    said = re.sub(r"[\s,]", "", facts.lower())
    for m in _CLAIM.finditer(text):
        if re.sub(r"[\s,]", "", m[0].lower()) not in said:
            add("must", "claim", f"{m[0].strip()!r} is not in the brief; take it out, or list it as an example", n)
    if m := _CLICHE.search(text):
        add("tell", "cliche", f"{m[0]!r} could stand on any company's site", n)
    if m := _EMOJI.search(text):
        add("tell", "emoji", f"{m[0]} is used as an icon", n)
    if len({w for w in p.words if re.fullmatch(r"0[1-9][./]?", w)}) >= 3:
        add("tell", "numbered", "sections are numbered 01, 02, 03", n)


def _check_css(n: str, css: str, names: dict[str, str], fonts: set[str], add) -> None:
    purple = glass = 0
    for sel, d in _rules(css):
        if sel.startswith("@font-face"):
            continue
        for prop in ("font-family", "font"):
            if prop in d:
                family = re.sub(r"^.*?\d[\w%.]*(?:/[\w%.]+)?\s+", "", d[prop]) if prop == "font" else d[prop]
                for name in family.split(",")[:1]:
                    fonts.add(name.strip(" '\"").lower())
        back = d.get("background-color") or d.get("background", "")
        fg, bg = _colour(d.get("color", ""), names), _colour(back, names)
        if fg and bg:
            c = contrast(fg, bg)
            size = _px(d.get("font-size", "")) or 16
            if c < (3 if size >= 24 else 4.5):
                add("must", "contrast", f"{sel[:60]!r}: the text is hard to read on its background ({c:.1f} to 1, at least "
                                        f"{'3' if size >= 24 else '4.5'} is needed)", n)
        if (size := _px(d.get("font-size", ""))) and size < 12:
            add("must", "tiny", f"{sel[:60]!r}: text of {size:.0f} px is too small to read", n)
        if size and 12 <= size < 16 and re.search(r"(?:^|[\s,>])(?:input|select|textarea)(?![\w-])[^\s]*\s*(?:,|$)", sel) \
                and not re.search(r"checkbox|radio|range|submit|button", sel):
            add("must", "field-zoom", f"{sel[:60]!r}: an iPhone zooms in on a field with letters smaller than 16 px", n)
        whole = " ".join(d.values())
        if "gradient(" in whole:
            hues = [_hue(c) for c in (_colour(h, names) for h in re.findall(r"#[0-9a-fA-F]{3,6}\b|var\(--[\w-]+\)", whole)) if c]
            if sum(225 <= h <= 325 and s > 0.35 for h, s in hues) >= 2:
                purple += 1
        if "text" in (d.get("background-clip"), d.get("-webkit-background-clip")):
            add("tell", "gradient-text", f"{sel[:60]!r}: the letters are filled with a gradient", n)
        glass += "blur(" in d.get("backdrop-filter", "")
        spacing = re.fullmatch(r"(\d*\.\d+)em", d.get("letter-spacing", ""))
        small = (_px(d.get("font-size", "")) or 99) <= 15
        if d.get("text-transform") == "uppercase" and spacing and float(spacing[1]) >= 0.08 and small:
            add("tell", "eyebrow", f"{sel[:60]!r}: small spaced-out capitals above a heading", n)
        if re.match(r"all\b", d.get("transition", "")):
            add("tell", "transition-all", f"{sel[:60]!r}: 'transition: all' moves things nobody chose to move", n)
        stripe = _px(d.get("border-left", "").split(" ")[0]) if d.get("border-left") else None
        if stripe and 3 <= stripe <= 8 and "border-radius" in d:
            add("tell", "stripe", f"{sel[:60]!r}: a coloured stripe down the side of a round card", n)
    if purple:
        add("tell", "purple", "a purple gradient, the first colour every AI picks", n)
    if glass >= 2:
        add("tell", "glass", "several see-through blurred cards", n)


def problems(findings: list[Finding]) -> list[str]:
    """What has to be fixed: everything that fails somebody, and the tells once there are too many of them."""
    must = [str(f) for f in findings if f.level == "must"]
    tells = [f for f in findings if f.level == "tell"]
    if len({f.code for f in tells}) > TELLS_ALLOWED:
        must += [f"{f} (a sign of a design nobody chose; {len(tells)} of these were found, keep at most {TELLS_ALLOWED} "
                 "and only with a reason)" for f in tells]
    return must
