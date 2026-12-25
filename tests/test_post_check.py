"""A post is looked at before anybody is asked to approve it (post.check)."""
import socket
import ssl
import struct
import threading
import urllib.error

import pytest
from test_first_flows import Runner, post, world  # noqa: F401 - world is a fixture
from test_pages import out
from test_outgoing import last_error, run, sites  # noqa: F401 - sites is a fixture

from devil_flow import outgoing
from devil_flow.steps.posts import look_at

RULES = {"most_letters": 2200, "most_hashtags": 30, "most_names": 20, "kinds": ["JPEG"], "most_mb": 8, "narrowest": 0.8, "widest": 1.91}


def jpeg(wide, high, before=b"\xff\xe0\x00\x10" + b"JFIF\0" + bytes(9), size=0):
    frame = b"\xff\xc2\x00\x11\x08" + struct.pack(">HH", high, wide) + b"\x03" + bytes(9)
    return b"\xff\xd8" + before + frame + b"\xff\xd9" + bytes(size)


def png(wide, high):
    return b"\x89PNG\r\n\x1a\n" + struct.pack(">I", 13) + b"IHDR" + struct.pack(">II", wide, high) + bytes(9)


@pytest.fixture
def pictures(sites, monkeypatch):  # noqa: F811
    """https://pics.shop.in is a server of this test."""
    site, real = sites[0], outgoing.fetch

    def fetch(method, url, headers, data, timeout, public=False, **kw):
        if url.startswith("https://pics.shop.in"):
            assert public  # a link that somebody typed in may not lead into the server's own network
            return real(method, site.url + url[len("https://pics.shop.in"):], headers, data, timeout, **kw)
        return real(method, url, headers, data, timeout, public, **kw)
    monkeypatch.setattr(outgoing, "fetch", fetch)
    return site


def check(engine, key="1", **p):
    cid = run(engine, "post.check", {"rules": RULES, **p}, key)
    return out(engine, cid)


@pytest.mark.parametrize("raw, seen", [
    (jpeg(1080, 1350), ("JPEG", 1080, 1350)),
    (jpeg(640, 480, before=b"\xff\xff\xe1\x00\x04ab\xff\xc4\x00\x03x\xff\x01"), ("JPEG", 640, 480)),
    (jpeg(5, 6)[:12], ("JPEG", 0, 0)), (b"\xff\xd8\xff\xe0\x00\x00" * 9, ("JPEG", 0, 0)),
    (png(300, 200), ("PNG", 300, 200)), (b"GIF89a" + struct.pack("<HH", 7, 8), ("GIF", 7, 8)),
    (b"RIFF\0\0\0\0WEBPVP8 ", ("WebP", 0, 0)), (b"\0\0\0\x18ftypheic", ("HEIC", 0, 0)),
    (b"<!doctype html>", (None, 0, 0)), (b"", (None, 0, 0))])
def test_the_kind_and_size_are_read_from_the_file(raw, seen):
    assert look_at(raw) == seen


@pytest.mark.parametrize("raw, problem", [
    (jpeg(1080, 1350), None), (jpeg(1200, 628), None), (jpeg(320, 320), None),
    (jpeg(1152, 2496), "The picture is too tall (1152 x 2496). For this width it may be at most 1440 high."),
    (jpeg(2000, 1000), "The picture is too wide (2000 x 1000). For this height it may be at most 1910 wide."),
    (png(1080, 1080), "The picture is a PNG file; it must be JPEG."),
    (b"\0\0\0\x18ftypheic", "The picture is a HEIC file; it must be JPEG."),
    (jpeg(900, 900, size=8_100_000), "The picture has 8.1 MB; at most 8 are allowed."),
    (jpeg(900, 900)[:12], "The picture file is broken."),
    (b"some words", "The link does not lead to a picture.")])
def test_a_picture_the_site_would_refuse_is_named(engine, pictures, raw, problem):
    pictures.reply = (200, {"Content-Type": "image/jpeg"}, raw)
    got = check(engine, picture="https://pics.shop.in/a.jpg")
    assert got["problems"] == ([problem] if problem else []) and got["ok"] is (problem is None)


@pytest.mark.parametrize("reply, problem", [
    ((200, {"Content-Type": "text/html; charset=utf-8"}, b"<html>Sign in"), "The link opens a web page, not the picture itself."),
    ((404, {}, b""), "There is no picture at this link (HTTP 404).")])
def test_a_link_that_leads_elsewhere(engine, pictures, reply, problem):
    pictures.reply = reply
    assert check(engine, picture="https://pics.shop.in/a.jpg")["problems"] == [problem]


def test_a_site_that_only_refuses_us_does_not_stop_the_post(engine, pictures):
    pictures.reply = (403, {}, b"")
    got = check(engine, picture="https://pics.shop.in/a.jpg")
    assert got == {"ok": True, "problems": [], "video": False, "picture": "could not be looked at: its site answered HTTP 403", "link": "https://pics.shop.in/a.jpg", "links": []}


def test_a_site_that_is_away_is_asked_again(engine, pictures):
    pictures.reply = (503, {}, b"")
    assert engine.case(run(engine, "post.check", {"rules": RULES, "picture": "https://pics.shop.in/a.jpg"}))["status"] == "running"


def test_a_site_that_does_not_exist(engine, monkeypatch):
    def fetch(*a, **k):
        raise urllib.error.URLError(socket.gaierror(socket.EAI_NONAME, "Name or service not known"))
    monkeypatch.setattr(outgoing, "fetch", fetch)
    assert check(engine, picture="https://pisc.shop.in/a.jpg")["problems"] == ["The link to the picture names a site that does not exist."]


@pytest.mark.parametrize("link, asked", [("https://pics.shop.in/फोटो 1.jpg?v=é&w=%20a", "/%E0%A4%AB%E0%A5%8B%E0%A4%9F%E0%A5%8B%201.jpg?v=%C3%A9&w=%20a"),
                                         ("https://pics.shop.in/a b.jpg", "/a%20b.jpg")])
def test_letters_outside_english_and_spaces(engine, pictures, link, asked):
    pictures.reply = (200, {}, jpeg(900, 900))
    got = check(engine, picture=link)
    assert got["ok"] and pictures.got[0][1] == asked and got["link"] == "https://pics.shop.in" + asked


@pytest.mark.parametrize("url, as_written", [
    ("https://x.in/a?b=[1]#c", None), ("https://दुकान.भारत:8443/चाय", "https://xn--11b7ah1gn.xn--h2brj9c:8443/%E0%A4%9A%E0%A4%BE%E0%A4%AF"),
    ("http://ü:p%40@x.in/é", "http://%C3%BC:p%40@x.in/%C3%A9")])
def test_addresses_as_the_web_writes_them(url, as_written):
    assert outgoing.written(url) == (as_written or url)


@pytest.mark.parametrize("link", ["https://" + "क" * 70 + ".in/a.jpg", "https://क..in/a.jpg", "https://pics.shop.in/a\n.jpg", "https://"])
def test_a_link_that_can_not_be_one(engine, link):
    got = check(engine, picture=link)
    assert not got["ok"] and "can't be used" in got["problems"][0]


@pytest.mark.parametrize("answer", [b"what?\r\n\r\n", b"HTTP/1.1 200 OK\r\nTransfer-Encoding: chunked\r\n\r\nff\r\nabc", b"HTTP/1.1 200 OK\r\nContent-Length: 99\r\n\r\nabc", b""])
@pytest.mark.parametrize("step", ["http.get", "post.check"])
def test_nonsense_or_half_an_answer_is_asked_again(engine, monkeypatch, answer, step):
    door, real = socket.create_server(("127.0.0.1", 0)), outgoing.fetch
    monkeypatch.setattr(outgoing, "fetch", lambda m, u, h, d, t, public=False: real(m, url, h, d, t))
    url = f"http://127.0.0.1:{door.getsockname()[1]}/"

    def once():
        c, _ = door.accept()
        c.recv(9999)
        c.sendall(answer)
        c.close()
    threading.Thread(target=once, daemon=True).start()
    cid = run(engine, step, {"url": url} if step == "http.get" else {"rules": RULES, "picture": "https://pics.shop.in/a.jpg"})
    door.close()
    assert engine.case(cid)["status"] == "running"


def test_an_expired_certificate_goes_to_the_writer(engine, monkeypatch):
    def fetch(*a, **k):
        raise urllib.error.URLError(ssl.SSLCertVerificationError(1, "certificate has expired"))
    monkeypatch.setattr(outgoing, "fetch", fetch)
    assert "certificate" in check(engine, picture="https://pics.shop.in/a.jpg")["problems"][0]


def test_a_link_into_our_own_network_is_not_followed(sites, monkeypatch):  # noqa: F811
    monkeypatch.setattr(outgoing.urllib.request, "getproxies", dict)
    with pytest.raises(outgoing.NotAllowed):
        outgoing.fetch("GET", sites[0].url, {}, None, 5, public=True)
    assert sites[0].got == [] and outgoing.fetch("GET", sites[0].url, {}, None, 5)[0] == 200


@pytest.mark.parametrize("text, problem", [
    ("Tea #1 at 5, write to us@shop.in " + "#चाय " * 30, None),
    ("#a" * 31, "The text has 31 hashtags; at most 30 are allowed."),
    ("@shop.one " * 21, "The text has 21 @ names; at most 20 are allowed."),
    ("x" * 2201, "The text has 2,201 letters, spaces included; at most 2,200 are allowed."),
    (" \n", "The text is missing."), ("=trigger.nothing", "The text is missing.")])
def test_the_text(engine, text, problem):
    assert check(engine, text=text)["problems"] == ([problem] if problem else [])


@pytest.mark.parametrize("rules, said", [({"most_words": 5}, "unknown rule"), ({"most_mb": "8"}, "must be a number"), ({"kinds": "JPEG"}, "must be a list")])
def test_rules_with_a_mistake_are_not_published(engine, rules, said):
    with pytest.raises(Exception, match=said):
        run(engine, "post.check", {"text": "x", "rules": rules})


def test_the_writer_hears_about_the_picture_before_the_approver_is_asked(engine, clock, world, pictures):  # noqa: F811
    r = Runner(engine, clock, world)
    pictures.reply = lambda path: (200, {}, jpeg(1152, 2496) if path == "/tall.jpg" else jpeg(1080, 1350))
    cid = r.start("instagram_post", post(image_url="https://pics.shop.in/tall.jpg"))
    assert r.steps(cid)["fix"] == "waiting" and r.engine.approvals(cid) == []
    assert "at most 1440 high" in r.texts("human_task")[0]
    r.engine.complete_human(cid, "fix", {"image_url": "https://pics.shop.in/good.jpg"}, actor="asha")
    r.run()
    assert r.engine.approvals(cid)[0]["request"]["facts"]["picture"] == "JPEG, 1080 x 1350"
    r.decide(cid)
    assert r.live()[0]["media_url"] == "https://pics.shop.in/good.jpg"


# ------------------------------------------------------------------ videos

VIDEO = {"video_kinds": ["MP4", "MOV"], "video_most_mb": 3, "shortest_s": 3, "longest_s": 900}


def box(name, content):
    return struct.pack(">I", 8 + len(content)) + name + content


def video(seconds, brand=b"isom", frames=2000, index_first=True, version=0):
    head = b"\x00" * 4 + bytes(8) + struct.pack(">II", 1000, int(seconds * 1000)) if version == 0 else b"\x01" + bytes(19) + struct.pack(">IQ", 1000, int(seconds * 1000))
    index, pictures = box(b"moov", box(b"mvhd", head + bytes(80))), box(b"mdat", bytes(frames))
    return box(b"ftyp", brand + bytes(8)) + (index + pictures if index_first else pictures + index)


def serve(site, raw, ranges=True):
    """A file host: it gives the part that was asked for, or always the whole file."""
    def reply(path):
        asked = site.got[-1][2].get("range")
        if not (ranges and asked):
            return 200, {"Content-Length": str(len(raw))}, raw
        a, b = (int(x) for x in asked[6:].split("-"))
        return 206, {"Content-Range": f"bytes {a}-{min(b, len(raw) - 1)}/{len(raw)}"}, raw[a:b + 1]
    site.reply = reply


@pytest.mark.parametrize("raw, ranges, about, problem", [
    (video(12), True, "MP4 video, 12 seconds, 0.0 MB", None),
    (video(12, b"qt  ", version=1), False, "MOV video, 12 seconds, 0.0 MB", None),
    (video(12, frames=2_000_000, index_first=False), True, "MP4 video, 12 seconds, 2.0 MB", None),  # as phones write it
    (video(12, frames=2_000_000, index_first=False), False, "MP4 video, length not known, 2.0 MB", None),
    (video(2), True, None, "The video is 2.0 seconds long; it must be at least 3."),
    (video(1200), True, None, "The video is 20.0 minutes long; at most 15 are allowed."),
    (video(12, frames=5_000_000), True, None, "The video has 5 MB; at most 3 are allowed."),
    (b"\x1aE\xdf\xa3" + bytes(50), True, None, "The video is a WebM file; it must be MP4 or MOV."),
    (jpeg(900, 900), True, None, "The link does not lead to a video."),
    (video(12)[:30], True, "MP4 video, length not known, 0.0 MB", None)])
def test_a_video_the_site_would_refuse_is_named(engine, pictures, raw, ranges, about, problem):
    serve(pictures, raw, ranges)
    got = check(engine, video="https://pics.shop.in/a.mp4", rules=VIDEO)
    assert got["problems"] == ([problem] if problem else []) and got["video"] is True
    assert about is None or got["picture"] == about


def test_a_real_video_file(tmp_path):
    import shutil
    import subprocess

    from devil_flow.steps.posts import length, video_kind
    if not shutil.which("ffmpeg"):
        pytest.skip("no ffmpeg here")
    for name, more, kind in (("a.mp4", ["-movflags", "+faststart"], "MP4"), ("b.mov", [], "MOV")):
        subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "testsrc=d=4:s=180x320", *more, str(tmp_path / name)], check=True)
        raw = (tmp_path / name).read_bytes()
        assert video_kind(raw) == kind and length(raw) == (4.0, None)


def test_a_video_goes_out_as_a_reel(engine, clock, world, pictures):  # noqa: F811
    r = Runner(engine, clock, world)
    serve(pictures, video(12))
    cid = r.start("instagram_post", {**post(), "image_url": None, "video_url": "https://pics.shop.in/reel.mp4"})
    ask = r.engine.approvals(cid)[0]["request"]
    assert ask["facts"]["picture"].startswith("MP4 video, 12 seconds") and "https://pics.shop.in/reel.mp4" in ask["message"]
    r.decide(cid)
    assert (r.live()[0]["media_type"], r.live()[0]["media_url"]) == ("VIDEO", "https://pics.shop.in/reel.mp4")


def test_a_writer_may_send_a_picture_instead_of_a_bad_video(engine, clock, world, pictures):  # noqa: F811
    r = Runner(engine, clock, world)
    serve(pictures, video(1))
    cid = r.start("instagram_post", {**post(), "image_url": None, "video_url": "https://pics.shop.in/reel.mp4"})
    assert r.steps(cid)["fix"] == "waiting"
    pictures.reply = (200, {}, jpeg(1080, 1350))
    r.engine.complete_human(cid, "fix", {"image_url": "https://pics.shop.in/good.jpg"}, actor="asha")
    r.run()
    r.decide(cid)
    assert (r.live()[0]["media_type"], r.live()[0]["media_url"]) == ("IMAGE", "https://pics.shop.in/good.jpg")


# ------------------------------------------------------------------ several pictures in one post

LINKS = [f"https://pics.shop.in/{n}.jpg" for n in (1, 2, 3)]


def test_each_picture_is_looked_at(engine, pictures):
    pictures.reply = lambda path: (200, {}, png(9, 9) if path == "/2.jpg" else jpeg(1080, 1350))
    got = check(engine, pictures=LINKS)
    assert got["problems"] == ["Picture 2: The picture is a PNG file; it must be JPEG."] and got["links"] == LINKS
    pictures.got.clear()
    got = check(engine, "2", pictures="\n".join(LINKS), rules={**RULES, "most_pictures": 2})  # typed into a form, a line each
    assert got["problems"] == ["The post has 3 pictures; at most 2 are allowed."] and pictures.got == []
    pictures.reply = (200, {}, jpeg(1080, 1350))
    got = check(engine, "3", pictures=LINKS[:1], picture="https://pics.shop.in/other.jpg")
    assert (got["link"], got["links"], got["ok"]) == (LINKS[0], [], True)


def test_several_pictures_go_out_as_one_post(engine, clock, world, pictures):  # noqa: F811
    r = Runner(engine, clock, world)
    pictures.reply = (200, {}, jpeg(1080, 1350))
    cid = r.start("instagram_post", {**post(), "image_url": None, "image_urls": LINKS})
    ask = r.engine.approvals(cid)[0]["request"]
    assert ask["picture"] == LINKS and ask["facts"]["picture"].startswith("3 pictures: JPEG")
    # the second picture's call fails once: the first is not made again
    world.world.faults.append({"path": "/instagram/", "status": 503, "times": 1})
    r.decide(cid)
    for _ in range(6):
        clock.advance(130)
        r.run()
    (live,) = r.live()
    assert live["media_type"] == "CAROUSEL_ALBUM" and live["children"] == LINKS and live["caption"] == post()["caption"]
    assert len(world.world.ig_containers) == 4 and r.engine.case(cid)["status"] == "completed"


@pytest.mark.parametrize("late", [0, 1, 2])
def test_it_waits_for_every_picture_not_only_the_last(engine, clock, world, pictures, late):  # noqa: F811
    r = Runner(engine, clock, world)
    pictures.reply = (200, {}, jpeg(1080, 1350))
    world.world.ig_new = "IN_PROGRESS"
    cid = r.start("instagram_post", {**post(), "image_url": None, "image_urls": LINKS})
    r.decide(cid)
    made = list(world.world.ig_containers.values())
    assert len(made) == 3
    world.world.ig_new = "FINISHED"
    for n, c in enumerate(made):
        c["status"] = "IN_PROGRESS" if n == late else "FINISHED"
    clock.advance(130)
    r.run()
    assert r.live() == [] and engine.case(cid)["status"] == "running"
    made[late]["status"] = "FINISHED"
    for _ in range(4):
        clock.advance(130)
        r.run()
    assert r.live()[0]["children"] == LINKS and engine.case(cid)["status"] == "completed"


def test_one_picture_that_failed_is_said_at_once(engine, clock, world, pictures):  # noqa: F811
    r = Runner(engine, clock, world)
    pictures.reply = (200, {}, jpeg(1080, 1350))
    world.world.ig_new = "IN_PROGRESS"
    cid = r.start("instagram_post", {**post(), "image_url": None, "image_urls": LINKS})
    r.decide(cid)
    list(world.world.ig_containers.values())[0]["status"] = "ERROR"  # the others are still being prepared
    clock.advance(130)
    r.run()
    assert r.steps(cid)["album"] in ("needs_human", "failed") and r.live() == []
    assert "could not use one of the pictures" in last_error(engine, cid)["error"]


def test_an_empty_list_in_a_correction_keeps_the_pictures(engine, clock, world, pictures):  # noqa: F811
    r = Runner(engine, clock, world)
    pictures.reply = (200, {}, jpeg(1080, 1350))
    cid = r.start("instagram_post", {**post(), "caption": "x" * 2300, "image_url": None, "image_urls": LINKS})
    engine.complete_human(cid, "fix", {"caption": "Short", "image_urls": []}, "content")
    r.run()
    assert engine.approvals(cid)[0]["request"]["picture"] == LINKS


def test_each_and_item_go_together(engine):
    for c in ({"each": ["a"], "url": "https://x.example/a"}, {"url": "https://x.example/{item}"}):
        with pytest.raises(Exception, match="go together"):
            engine.publish({"flow": "f", "steps": {"s": {"type": "http.post", "params": {"url": "https://x.example", "check_done": {"field": "s", "done": ["y"], **c}}}}})


def test_a_size_with_thousands_of_digits():
    from devil_flow.steps.posts import _whole
    assert _whole({"Content-Range": "bytes 0-1/" + "9" * 5000}) is None and _whole({"Content-Length": "123"}) == 123


def test_each_needs_a_write_that_may_be_sent_again(engine, sites):  # noqa: F811
    with pytest.raises(Exception, match="each needs safe_to_resend"):
        run(engine, "http.post", {"url": sites[0].url, "each": [1], "json": {"x": "{item}"}})


def test_only_the_write_that_failed_is_made_again(engine, clock, sites):  # noqa: F811
    site, answers = sites[0], [(200, {}, b'{"id": 1}'), (503, {}, b""), (200, {}, b'{"id": 2}')]
    site.reply = lambda path: answers.pop(0)
    cid = run(engine, "http.post", {"url": site.url, "each": ["a", "b"], "json": {"x": "{item}"}, "safe_to_resend": True})
    for _ in range(5):
        clock.advance(300)
        engine.run_until_idle()
    keys = [g[2]["idempotency-key"] for g in site.got]
    assert len(keys) == 3 and keys[1] == keys[2] != keys[0]
    assert out(engine, cid) == {"answers": [{"id": 1}, {"id": 2}], "last": {"id": 2}}
