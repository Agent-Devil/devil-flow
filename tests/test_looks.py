"""The company's look is the owner's, a person's own is theirs, and nothing strange is stored as either."""
import base64
import json
import struct
import zlib

import pytest

from devil_flow import AccessDenied, Users, looks
from devil_flow.api import Api
from devil_flow.looks import LOGO_BYTES, picture
from devil_flow.signin import SignIn
from test_api import call, serve

A, B = "kaveri", "other"
ALL = {"style": "signal", "colour": "#1F66E0", "light": "dark", "corners": "sharp", "motion": "off", "tabs": ["news", "chats", "organisation", "analytics"],
       "first": "news", "hide": ["chart", "picture"]}


def part(kind, data=b""):
    return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))


def png(w=8, h=8, extra=b"", pixels=None, end=b"", depth=8, colour=6):
    pixels = zlib.compress((b"\0" + bytes(4 * w)) * h) if pixels is None else pixels
    return b"\x89PNG\r\n\x1a\n" + part(b"IHDR", struct.pack(">IIBBBBB", w, h, depth, colour, 0, 0, 0)) + extra + part(b"IDAT", pixels) + part(b"IEND") + end


def b64(data):
    return base64.b64encode(data).decode()


@pytest.fixture
def people(engine):
    users = Users(engine)
    return {who: users.login(users.add(t, who, role)) for t, who, role in
            ((A, "kavya", "owner"), (A, "ravi", "manager"), (A, "asha", "member"), (A, "dev", "engineer"), (B, "omar", "owner"))}


def test_everyone_starts_with_the_same_look_and_can_go_back(people):
    asha = people["asha"].looks
    start = {"company": {"logo": None}, "mine": {}, "may_set": False}
    assert asha.show() == start and people["kavya"].looks.show() == {**start, "may_set": True}
    asha.save(ALL)
    assert asha.show()["mine"] == {**ALL, "colour": "#1f66e0"} and people["ravi"].looks.show() == start
    asha.save({"light": "light"})
    assert asha.show()["mine"] == {"light": "light"}  # the whole of it, not added to
    asha.save({})
    assert asha.show() == start


def test_only_the_owner_sets_the_company_look_and_only_for_theirs(engine, people):
    for who in ("ravi", "asha", "dev"):
        with pytest.raises(AccessDenied):
            people[who].looks.save_company({"style": "core"})
    with pytest.raises(AccessDenied):
        people["dev"].looks.save({"style": "core"})
    people["kavya"].looks.save_company({"style": "core", "name": " Kaveri Foods ", "logo": b64(png())})
    for who in ("ravi", "asha", "dev"):
        got = people[who].looks.show()
        assert got["company"]["name"] == "Kaveri Foods" and got["company"]["style"] == "core" and got["mine"] == {} and not got["may_set"]
        assert people[who].looks.logo() == (png(), "image/png")
    assert people["omar"].looks.show()["company"] == {"logo": None}
    with pytest.raises(KeyError):
        people["omar"].looks.logo()
    log = SignIn(engine).logged(A)[0]
    assert (log["by"], log["what"], log["detail"]) == ("kavya", "look", None)


def test_the_company_can_keep_its_colours(people):
    kavya, asha = people["kavya"].looks, people["asha"].looks
    asha.save(ALL)
    kavya.save_company({"colour": "amber", "own_colours": False})
    assert asha.show()["mine"] == {k: v for k, v in ALL.items() if k not in ("style", "colour")}
    asha.save({"light": "light", "style": "core"})  # not theirs to change now, and what they had comes back later
    assert asha.show()["mine"] == {"light": "light"}
    kavya.save_company({"own_colours": True})
    assert asha.show()["mine"] == {"light": "light", "style": "signal", "colour": "#1f66e0"}
    asha.save(ALL)
    assert asha.show()["mine"]["style"] == "signal" and "colour" not in asha.show()["company"]


def test_the_logo_is_kept_replaced_and_taken_away(people):
    kavya = people["kavya"].looks
    kavya.save_company({"logo": b64(png())})
    first = kavya.show()["company"]["logo"]
    kavya.save_company({"name": "Kaveri", "logo": first})
    assert kavya.show()["company"] == {"name": "Kaveri", "logo": first} and kavya.logo()[0] == png()
    kavya.save_company({"logo": b64(png(9, 9))})
    second = kavya.show()["company"]
    assert second["logo"] != first and "name" not in second
    with pytest.raises(ValueError, match="changed meanwhile"):
        kavya.save_company({"name": "Late", "logo": first})
    assert kavya.show()["company"] == second
    kavya.save_company({})
    assert kavya.show()["company"] == {"logo": None}


@pytest.mark.parametrize("look", [
    None, [], "x", {"style": "muggu"}, {"style": ["core"]}, {"style": None}, {"colour": "red"}, {"colour": "#12345"}, {"colour": "#1f66e0;}"}, {"colour": "#1f66e0\n"}, {"light": True},
    {"tabs": ["chats"]}, {"tabs": ["chats", "chats", "news", "organisation"]}, {"tabs": ["chats", "analytics", "news", "work"]}, {"tabs": "chats"}, {"tabs": [["chats"], 1, 2, 3]},
    {"first": "people"}, {"first": {}}, {"hide": ["queue"]}, {"hide": ["chart", "chart"]}, {"hide": "chart"}, {"hide": [{}]}, {"size": 1}])
def test_anything_else_is_refused(people, look):
    for save in (people["asha"].looks.save, people["kavya"].looks.save_company):
        with pytest.raises(ValueError):
            save(look)
    assert people["asha"].looks.show()["mine"] == {} and people["kavya"].looks.show()["company"] == {"logo": None}


def test_what_is_the_companys_is_not_a_persons_and_is_checked(people):
    for look in ({"name": "Me"}, {"logo": None}, {"own_colours": True}):
        with pytest.raises(ValueError):
            people["kavya"].looks.save(look)
    for look in ({"name": "x" * 41}, {"name": " "}, {"name": "a\nb"}, {"name": "a\u202eb"}, {"name": 5}, {"own_colours": 1}, {"logo": 5}, {"logo": "logo_00"}):
        with pytest.raises(ValueError):
            people["kavya"].looks.save_company(look)


def test_a_logo_carries_only_the_picture():
    hidden = part(b"tEXt", b"Author\0Asha") + part(b"eXIf", b"17.38N 78.48E")
    assert picture(b64(png(extra=hidden, end=b"<script>"))) == png()
    small = png(256, 256)
    assert picture(b64(small)) == small


def test_every_kind_of_png_gets_through():
    """Made by another program, laced or not, in all kinds of colour."""
    Image = pytest.importorskip("PIL.Image")
    import io
    for mode in ("1", "L", "P", "RGB", "RGBA", "LA", "I;16"):
        for size in ((1, 1), (3, 5), (17, 9), (256, 200)):
            out = io.BytesIO()
            Image.new(mode, size).save(out, "PNG", **({"transparency": 0} if mode in ("L", "P") else {}))
            assert Image.open(io.BytesIO(picture(b64(out.getvalue())))).size == size


def test_a_laced_picture_gets_through():
    whole = {(1, 1): 5, (2, 2): 3 * 1 + 4 * 4, (8, 8): 15 + 8 * 8 * 4}  # rows in each of the seven steps, and four bytes a point
    for (w, h), size in whole.items():
        data = png(w, h, pixels=zlib.compress(bytes(size)))
        laced = data[:8] + part(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 6, 0, 0, 1)) + data[8 + 25:]
        assert picture(b64(laced)) == laced


@pytest.mark.parametrize("data", [
    b"", b"<svg xmlns='http://www.w3.org/2000/svg'/>", b"\xff\xd8\xff\xe0 a jpeg", png()[:-6], png()[:20], png().replace(b"IHDR", b"IHDX"), png(257, 8), png(8, 300), png(0, 8),
    png(pixels=b"no"), png(pixels=b""), png(pixels=zlib.compress(b"x") + b"behind"), png(pixels=zlib.compress(bytes(60_000_000))[:90_000]), png(pixels=zlib.compress(bytes(3_000_000))),
    png(extra=part(b"PLTE", b"any text " * 2000)), png(extra=part(b"PLTE", b"abcd")), png(extra=part(b"tRNS", b"text")), png(depth=8, colour=3, pixels=zlib.compress(bytes(72))),
    png(colour=3, extra=part(b"PLTE", bytes(6)) + part(b"tRNS", bytes(3)), pixels=zlib.compress(bytes(72))), png(colour=2, extra=part(b"PLTE", bytes(6)) * 2, pixels=zlib.compress(bytes(200))),
    png()[:-12] + part(b"IEND", b"a word"), png(pixels=zlib.compress(bytes(263))), png(pixels=zlib.compress(bytes(265))), png(depth=3), png(colour=5), png(extra=part(b"ABCD")), png(extra=part(b"IHDR", bytes(13))), png(pixels=bytes(LOGO_BYTES)),
    png()[:8] + part(b"IDAT", zlib.compress(b"x")) + part(b"IEND")])
def test_a_broken_or_foreign_logo_is_refused(data):
    with pytest.raises(ValueError):
        picture(b64(data))


def test_a_logo_that_is_not_base64_or_huge_is_refused():
    for value in ("not base64!", "A" * 200_000, "é" * 8, ["x"], {}):
        with pytest.raises(ValueError):
            picture(value)


def test_someone_who_leaves_takes_their_look_along(engine, people):
    people["asha"].looks.save(ALL)
    people["kavya"].looks.save_company({"style": "core"})
    Users(engine).remove(A, "asha")
    assert [r["user_id"] for r in engine.store.all("SELECT * FROM looks")] == [""]


def test_what_no_longer_fits_falls_back(people, monkeypatch):
    people["asha"].looks.save(ALL)
    people["kavya"].looks.save_company({"name": "Kaveri", "first": "news", "own_colours": True})
    monkeypatch.setattr("devil_flow.looks.check", lambda look, *_, real=looks.check: real(look, ("chats", "charts", "news", "organisation")))
    assert set(ALL) - set(people["asha"].looks.show()["mine"]) == {"tabs"} and people["asha"].looks.show()["company"]["name"] == "Kaveri"


def test_over_the_web(engine):
    users = Users(engine)
    kavya, asha = users.add(A, "kavya", "owner"), users.add(A, "asha", "member")
    srv, base = serve(Api(engine, token="t0ken").handler())
    web = lambda key, method, path, body=None: call(base, method, path, body, {"Authorization": f"Bearer {key}"})
    try:
        assert web("wrong", "GET", "/look")[0] == 401 and web(asha, "GET", "/look/logo")[0] == 400
        assert web(asha, "POST", "/look", {"look": {"style": "core"}}) == (200, {"company": {"logo": None}, "mine": {"style": "core"}, "may_set": False})
        assert web(asha, "POST", "/look", {})[0] == 400 and web(asha, "POST", "/look/company", {"look": {}})[0] == 403
        assert web(kavya, "POST", "/look/company", {"look": {"name": "Kaveri", "logo": b64(png())}})[1]["company"]["name"] == "Kaveri"
        assert web(asha, "GET", "/look")[1]["company"]["logo"].startswith("logo_") and web(asha, "GET", "/look/company")[0] == 404
        assert "content" not in json.dumps(web(asha, "GET", "/look")[1])
    finally:
        srv.shutdown()
