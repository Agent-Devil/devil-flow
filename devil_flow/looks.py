"""How the app looks for a company and for one person in it: a style, a colour, the order of the buttons.

The owner sets the company's look, with its name and logo. Each person may change their own view on top of it, and go
back. It is only looks: no right, number or notice depends on it, and only the pictures named in HIDDEN can be hidden,
so nothing that waits for someone disappears. The page works out readable shades from any colour; here only the form
is checked.

A logo is a small PNG. Only the parts that make the picture are kept, so what a file says about its maker or a place
is not stored, and neither is anything put behind the picture.
"""
from __future__ import annotations

import base64
import re
import secrets
import struct
import zlib

from .errors import AccessDenied
from .rooms import text
from .signin import SignIn
from .store import dumps, loads

CHOICES = {"style": ("network", "signal", "core"), "light": ("auto", "light", "dark"), "corners": ("round", "sharp"), "motion": ("full", "off")}
COLOURS = ("ocean", "violet", "emerald", "amber", "orchid", "graphite")
TABS = ("chats", "analytics", "news", "organisation")
MIDDLE = "work"
OWN = ("style", "colour")  # what a company can keep people from changing
HIDDEN = ("picture", "chart", "calendar")
LOGO_BYTES, LOGO_SIDE = 100_000, 256
COMPANY = ""  # the company's own row; nobody's user_id is empty
_PNG = b"\x89PNG\r\n\x1a\n"
_SAMPLES = {0: 1, 2: 3, 3: 1, 4: 2, 6: 4}
_DEPTHS = {0: (1, 2, 4, 8, 16), 2: (8, 16), 3: (1, 2, 4, 8), 4: (8, 16), 6: (8, 16)}  # by the PNG's kind of colour


def _several(value, name: str, allowed: tuple) -> list[str]:
    if not isinstance(value, list) or not all(isinstance(v, str) and v in allowed for v in value) or len(set(value)) != len(value):
        raise ValueError(f"{name} must be a list of {', '.join(allowed)}, each at most once")
    return value


def check(look, tabs: tuple = TABS, middle: str = MIDDLE) -> dict:
    """The fields that a person and a company both have. Anything else is refused."""
    if not isinstance(look, dict):
        raise ValueError("look must be a JSON object")
    out = {}
    for name, value in look.items():
        if name in CHOICES:
            if not isinstance(value, str) or value not in CHOICES[name]:
                raise ValueError(f"{name} must be one of {', '.join(CHOICES[name])}")
        elif name == "colour":
            if not isinstance(value, str) or (value not in COLOURS and not re.fullmatch(r"#[0-9a-fA-F]{6}", value)):
                raise ValueError(f"colour must be one of {', '.join(COLOURS)}, or written like #1f66e0")
            value = value.lower()
        elif name == "tabs":
            if len(_several(value, name, tabs)) != len(tabs):
                raise ValueError(f"tabs must have each of {', '.join(tabs)} once")
        elif name == "first":
            if not isinstance(value, str) or value not in (*tabs, middle):
                raise ValueError(f"first must be one of {', '.join((*tabs, middle))}")
        elif name == "hide":
            _several(value, name, HIDDEN)
        else:
            raise ValueError(f"there is nothing called '{str(name)[:40]}' to set")
        out[name] = value
    return out


def still_fits(look: dict, tabs: tuple = TABS, middle: str = MIDDLE) -> dict:
    """A page or a style can get another name later. What was saved before then falls back to the usual, quietly."""
    def fits(name: str, value) -> bool:
        try:
            return name in ("name", "own_colours") or bool(check({name: value}, tabs, middle))
        except ValueError:
            return False

    return {k: v for k, v in look.items() if fits(k, v)}


def _unpacked(width: int, height: int, bits: int, laced: int) -> int:
    """How many bytes the points of a PNG are: each row has one byte in front, and a laced picture comes in seven steps."""
    steps = ((0, 0, 8, 8), (4, 0, 8, 8), (0, 4, 4, 8), (2, 0, 4, 4), (0, 2, 2, 4), (1, 0, 2, 2), (0, 1, 1, 2)) if laced else ((0, 0, 1, 1),)
    sizes = [((width - x + right - 1) // right, (height - y + down - 1) // down) for x, y, right, down in steps]
    return sum(h * (1 + (w * bits + 7) // 8) for w, h in sizes if w > 0)


def _colours_fit(kind: bytes, size: int, colour: int, depth: int, palette: int) -> bool:
    """The list of colours, and which of them are see-through: only as long as this kind of picture can use."""
    if kind == b"PLTE":
        return size % 3 == 0 and 3 <= size <= 3 * (2 ** depth if colour == 3 else 256) and colour not in (0, 4)
    return size == {0: 2, 2: 6}.get(colour) or (colour == 3 and 1 <= size <= palette)


def picture(value) -> bytes:
    """A PNG written in base64, taken apart and put together again from the parts that are the picture."""
    if not isinstance(value, str) or len(value) > LOGO_BYTES * 4 // 3 + 4:
        raise ValueError(f"the logo must be a PNG of at most {LOGO_BYTES // 1000} kB")
    try:
        data = base64.b64decode(value, validate=True)
        if len(data) > LOGO_BYTES or not data.startswith(_PNG):
            raise ValueError
        at, kept, pixels, sides, seen, palette = len(_PNG), [], [], None, [], 0
        while True:
            size, kind = struct.unpack_from(">I4s", data, at)
            part, end = data[at + 8:at + 8 + size], at + 12 + size
            if end > len(data) or zlib.crc32(kind + part) != struct.unpack_from(">I", data, end - 4)[0] or (sides is None) != (kind == b"IHDR"):
                raise ValueError
            if kind == b"IHDR":
                *sides, depth, colour, packing, filtering, lacing = struct.unpack(">IIBBBBB", part)
                if depth not in _DEPTHS.get(colour, ()) or packing or filtering or lacing > 1:
                    raise ValueError
            elif kind in (b"PLTE", b"tRNS"):
                if kind in seen or pixels or (kind == b"PLTE" and b"tRNS" in seen) or not _colours_fit(kind, size, colour, depth, palette):
                    raise ValueError
                palette = size // 3 if kind == b"PLTE" else palette
            elif kind == b"IDAT":
                if pixels and seen[-1] != b"IDAT":
                    raise ValueError
                pixels.append(part)
            elif kind == b"IEND" and (size or (colour == 3 and not palette)):
                raise ValueError
            seen.append(kind)
            if kind in (b"IHDR", b"PLTE", b"tRNS", b"IDAT", b"IEND"):
                kept.append(data[at:end])
            elif not kind[0] & 0x20:  # a part that a reader must know, and we don't
                raise ValueError
            at = end
            if kind == b"IEND":
                break
    except (ValueError, struct.error):
        raise ValueError(f"the logo must be a PNG of at most {LOGO_BYTES // 1000} kB") from None
    if not all(1 <= side <= LOGO_SIDE for side in sides):
        raise ValueError(f"the logo can be at most {LOGO_SIDE} by {LOGO_SIDE} points")
    whole = _unpacked(*sides, depth * _SAMPLES[colour], lacing)
    unpack = zlib.decompressobj()
    try:
        there = unpack.decompress(b"".join(pixels), whole + 1)
    except zlib.error:
        there = b""
    if len(there) != whole or not unpack.eof or unpack.unused_data:
        raise ValueError("this picture is damaged")
    return _PNG + b"".join(kept)


def forget_person(store, tenant: str, user_id: str) -> None:
    store.run("DELETE FROM looks WHERE tenant = ? AND user_id = ?", (tenant, user_id))


class Looks:
    """`engine` is the one for all clients, because a client's own role may only read these tables."""

    def __init__(self, engine, user):
        self.engine, self.store, self.user = engine, engine.store, user

    def _read(self, user_id: str) -> dict:
        row = self.store.one("SELECT look FROM looks WHERE tenant = ? AND user_id = ?", (self.user.tenant, user_id))
        return still_fits(loads(row["look"])) if row else {}

    def _write(self, user_id: str, look: dict) -> None:
        if look:
            self.store.run("INSERT INTO looks (tenant, user_id, look) VALUES (?, ?, ?) ON CONFLICT (tenant, user_id) DO UPDATE SET look = excluded.look",
                           (self.user.tenant, user_id, dumps(look)))
        else:
            forget_person(self.store, self.user.tenant, user_id)

    def _logo(self) -> dict | None:
        return self.store.one("SELECT logo_id FROM logos WHERE tenant = ?", (self.user.tenant,))

    def show(self) -> dict:
        company, logo = self._read(COMPANY), self._logo()
        mine = {} if self.user.role == "engineer" else self._read(self.user.user_id)
        if company.get("own_colours") is False:  # kept, so that they are back when the company allows it again
            mine = {k: v for k, v in mine.items() if k not in OWN}
        return {"company": {**company, "logo": logo["logo_id"] if logo else None}, "mine": mine, "may_set": self.user.role == "owner"}

    def logo(self) -> tuple[bytes, str]:
        row = self.store.one("SELECT content FROM logos WHERE tenant = ?", (self.user.tenant,))
        if row is None:
            raise KeyError("there is no logo")
        return base64.b64decode(row["content"]), "image/png"

    def save(self, look) -> None:
        """This person's own view, the whole of it. {} goes back to the company's."""
        if self.user.role == "engineer":
            raise AccessDenied("this is for the people of the company")
        look = check(look)
        with self.store.tx():
            if self._read(COMPANY).get("own_colours") is False:  # the page didn't get these two, so it can't send them back
                kept = {k: v for k, v in self._read(self.user.user_id).items() if k in OWN}
                look = {**{k: v for k, v in look.items() if k not in OWN}, **kept}
            self._write(self.user.user_id, look)

    def save_company(self, look) -> None:
        """The company's, the whole of it. `logo` is a new picture, or the id of the one that is there to keep it."""
        if self.user.role != "owner":
            raise AccessDenied("only the owner can change how the company looks")
        if not isinstance(look, dict):
            raise ValueError("look must be a JSON object")
        ours = {k: look[k] for k in ("name", "own_colours") if k in look}
        out = check({k: v for k, v in look.items() if k not in ("name", "own_colours", "logo")})
        if "name" in ours:
            out["name"] = text(ours["name"], 40)
            if "\n" in out["name"] or "\t" in out["name"]:
                raise ValueError("the name must be on one line")
        if "own_colours" in ours:
            if not isinstance(ours["own_colours"], bool):
                raise ValueError("own_colours must be true or false")
            out["own_colours"] = ours["own_colours"]
        logo, tenant = look.get("logo"), self.user.tenant
        keep = isinstance(logo, str) and logo.startswith("logo_")  # "_" is never in base64
        content = None if logo is None or keep else base64.b64encode(picture(logo)).decode()
        with self.store.tx():
            if keep:
                there = self._logo()
                if there is None or there["logo_id"] != logo:
                    raise ValueError("the logo was changed meanwhile; open this again")
            elif content is None:
                self.store.run("DELETE FROM logos WHERE tenant = ?", (tenant,))
            else:
                self.store.run("INSERT INTO logos (tenant, logo_id, content) VALUES (?, ?, ?) ON CONFLICT (tenant) DO UPDATE SET logo_id = excluded.logo_id, content = excluded.content",
                               (tenant, "logo_" + secrets.token_hex(10), content))
            self._write(COMPANY, out)
            SignIn(self.engine).log(tenant, self.user.user_id, "look", self.user.user_id)
