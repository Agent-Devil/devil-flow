"""A picture with words on it, for a post: a web page that becomes a 1080 x 1080 picture.

The words are typed by code, never drawn by an image model: models misspell, and Indian scripts most of all. A picture without
words can lie behind them. ``card()`` makes the page and says what is wrong with it; ``picture()`` turns the page into a PNG.

Code can't see a spelling mistake. So a card that isn't in English is not ready before a person who reads the language has read
exactly these words. A changed letter needs a new reading.

``picture()`` is optional: it needs ``pip install playwright`` and a Chromium, and a font for the script on that computer.
"""
from __future__ import annotations

import hashlib
import re
from html import escape
from importlib.util import find_spec

LOOK = {"ground": "#101828", "ink": "#ffffff", "accent": "#7cc4ff"}
PARTS = ("title", "text", "footer")
SCRIPTS = {"Devanagari": ("0900", "097f"), "Bengali": ("0980", "09ff"), "Gurmukhi": ("0a00", "0a7f"), "Gujarati": ("0a80", "0aff"),
           "Odia": ("0b00", "0b7f"), "Tamil": ("0b80", "0bff"), "Telugu": ("0c00", "0c7f"), "Kannada": ("0c80", "0cff"),
           "Malayalam": ("0d00", "0d7f"), "Arabic": ("0600", "06ff")}
_DATA = re.compile(r"data:image/(png|jpeg|webp);base64,[A-Za-z0-9+/]+={0,2}")
SHADE = 0.82    # how much of the ground covers a picture behind the words
CONTRAST = 4.5  # WCAG 2.2, for text of any size

_PAGE = """<!doctype html>
<html lang="{lang}"><head><meta charset="utf-8"><title>{name}</title><style>
*{{box-sizing:border-box;margin:0}}
html,body{{width:{wide}px;height:{high}px;overflow:hidden}}
body{{background:{ground};color:{ink};font-family:"Noto Sans","Nirmala UI",system-ui,sans-serif}}
#behind{{position:absolute;inset:0;width:100%;height:100%;object-fit:cover}}
#shade{{position:absolute;inset:0;background:{ground};opacity:{shade}}}
main{{position:relative;height:100%;padding:8%;display:flex;flex-direction:column;gap:4%;overflow-wrap:break-word}}
#logo{{align-self:flex-start;max-width:30%;max-height:12%}}
h1{{font-size:calc(88px*var(--size,1));line-height:1.25;font-weight:700;margin-top:auto}}
#text{{font-size:calc(44px*var(--size,1));line-height:1.45;white-space:pre-line}}
footer{{margin-top:auto;padding-top:3%;border-top:6px solid {accent};font-size:32px;line-height:1.4}}
</style></head><body>{behind}<main>{logo}{words}</main></body></html>
"""
# letters that no font here has are drawn as the same box as U+10FFFF, which nobody has
_BOXES = """() => { const c = document.createElement('canvas'); c.width = c.height = 80;
  const g = c.getContext('2d', {willReadFrequently: true}), body = getComputedStyle(document.body).fontFamily;
  const draw = s => { g.clearRect(0, 0, 80, 80); g.font = '40px ' + body; g.fillText(s, 10, 55); return g.getImageData(0, 0, 80, 80).data.join() };
  const box = draw('\\u{10FFFF}');
  return [...new Set(document.querySelector('main').innerText)].filter(s => s.trim() && draw(s) === box) }"""
_FITS = """n => { document.documentElement.style.setProperty('--size', n); const m = document.querySelector('main');
  return m.scrollHeight <= m.clientHeight + 1 && m.scrollWidth <= m.clientWidth + 1 }"""


class CardError(ValueError):
    pass


def available() -> bool:
    return find_spec("playwright") is not None


def _light(colour: str) -> float:
    parts = [int(colour[i:i + 2], 16) / 255 for i in (1, 3, 5)]
    r, g, b = (c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4 for c in parts)
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def contrast(one: str, two: str) -> float:
    a, b = sorted((_light(one), _light(two)), reverse=True)
    return (a + 0.05) / (b + 0.05)


def hardest(ground: str, ink: str) -> float:
    """The contrast where the picture behind shines through the shade the most: it can be white or black anywhere."""
    def over(under: int) -> str:
        return "#" + "".join(f"{round(int(ground[i:i + 2], 16) * SHADE + under * (1 - SHADE)):02x}" for i in (1, 3, 5))
    return min(contrast(over(0), ink), contrast(over(255), ink))


def scripts(text: str) -> list[str]:
    return [name for name, (a, b) in SCRIPTS.items() if re.search(rf"[\u{a}-\u{b}]", text)]


def mark(words: dict) -> str:
    """Stands for exactly these words. A reader's yes is saved with it."""
    return hashlib.sha256("\x1f".join(str(words.get(k) or "").strip() for k in PARTS).encode()).hexdigest()[:16]


def card(words: dict, look: dict | None = None, lang: str = "en", read: dict | None = None, size: tuple[int, int] = (1080, 1080)) -> dict:
    """{"page", "ready", "problems", "reader", "mark"}.

    words   title, text, footer
    look    ground, ink, accent (#rrggbb); behind and logo: pictures as data:image/...;base64 links
    lang    the language the words are in, as on the web: en, hi, te, hi-Latn
    read    the reading by a person: {"by": who, "mark": the mark of what they read}
    reader  what the person who still has to read it must be able to read, or None
    """
    look, wrong = {**LOOK, **(look or {})}, []
    if not re.fullmatch(r"[A-Za-z]{2,3}(-[A-Za-z0-9]{2,8})*", lang):
        raise CardError(f"'{lang}' is not a language as the web writes it, like en or te")
    for k in LOOK:
        if not re.fullmatch(r"#[0-9a-fA-F]{6}", str(look[k])):
            raise CardError(f"{k} must be a colour like {LOOK[k]}")
    for k in ("behind", "logo"):
        if look.get(k) and not _DATA.fullmatch(look[k]):
            raise CardError(f"{k} must be the picture itself (data:image/png;base64,...), not a link to it")
    said = {k: str(words.get(k) or "").strip() for k in PARTS}
    if not said["title"]:
        wrong.append("The card has no title.")
    clear = hardest(look["ground"], look["ink"]) if look.get("behind") else contrast(look["ground"], look["ink"])
    if clear < CONTRAST:
        wrong.append(f"The words are hard to read: {look['ink']} on {look['ground']}{' over a picture' if look.get('behind') else ''} "
                     f"has a contrast of {clear:.1f}, and {CONTRAST} is the least.")
    stamp, used = mark(said), scripts(" ".join(said.values()))
    reader = None
    if used or not lang.lower().startswith("en"):
        seen = isinstance(read, dict) and str(read.get("by") or "").strip() and read.get("mark") == stamp
        reader = None if seen else " and ".join(filter(None, [f"the language '{lang}'" if not lang.lower().startswith("en") else "",
                                                              f"{', '.join(used)} script" if used else ""]))
        if reader:
            wrong.append(f"A person who reads {reader} has to read these words first.")
    tag = {"title": "h1", "text": 'p id="text"', "footer": "footer"}
    inner = "".join(f"<{tag[k]}>{escape(v)}</{tag[k].split()[0]}>" for k, v in said.items() if v)
    behind = f'<img id="behind" alt="" src="{look["behind"]}"><div id="shade"></div>' if look.get("behind") else ""
    logo = f'<img id="logo" alt="" src="{look["logo"]}">' if look.get("logo") else ""
    page = _PAGE.format(lang=lang, name=escape(said["title"]), wide=int(size[0]), high=int(size[1]), behind=behind, logo=logo, words=inner, shade=SHADE,
                        **{k: look[k] for k in LOOK})
    return {"page": page, "ready": not wrong, "problems": wrong, "reader": reader, "mark": stamp}


def _fonts(tab) -> set[str]:
    """The fonts that the words are really drawn with."""
    cdp = tab.context.new_cdp_session(tab)
    cdp.send("DOM.enable")
    cdp.send("CSS.enable")
    root = cdp.send("DOM.getDocument")["root"]["nodeId"]
    nodes = cdp.send("DOM.querySelectorAll", {"nodeId": root, "selector": "h1, #text, footer"})["nodeIds"]
    return {f["familyName"] for n in nodes for f in cdp.send("CSS.getPlatformFontsForNode", {"nodeId": n})["fonts"]}


def picture(page: str) -> bytes:
    """The PNG of a card's page. The words shrink until they fit; words that still don't fit, or that no font here can write, are refused."""
    from playwright.sync_api import sync_playwright

    wide, high = map(int, re.search(r"width:(\d+)px;height:(\d+)px", page).groups())
    with sync_playwright() as pw:
        browser = pw.chromium.launch(args=["--no-proxy-server", "--host-resolver-rules=MAP * ~NOTFOUND"])
        try:
            tab = browser.new_page(viewport={"width": wide, "height": high})
            tab.set_content(page, wait_until="load", timeout=20_000)
            lost = tab.evaluate(_BOXES)
            if lost:
                raise CardError(f"no font on this computer can write: {' '.join(lost[:10])}")
            rough = [f for f in _fonts(tab) if re.search("unifont|last ?resort|fallback", f, re.I)]
            if rough:
                raise CardError(f"this computer has only the rough font {rough[0]} for these letters; install one such as Noto Sans")
            if not any(tab.evaluate(_FITS, n / 20) for n in range(20, 9, -1)):
                raise CardError("there are too many words for one card")
            return tab.screenshot(type="png")
        finally:
            browser.close()
