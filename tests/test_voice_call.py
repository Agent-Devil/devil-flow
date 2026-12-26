"""The spoken interview, with the practice Sarvam. Nothing here says how well the real one hears or sounds."""
import base64
import contextlib
import io
import json
import math
import struct
import threading
import urllib.error
import urllib.parse
import urllib.request
import wave
from http.server import ThreadingHTTPServer

import pytest

from devil_flow.api import Api
from devil_flow.discovery import sample
from devil_flow.discovery.booking import Booking, BookingError
from devil_flow.discovery.sarvam import VOICES, Sarvam, VoiceError, clip_seconds, language_of
from devil_flow.discovery.service import Discovery
from devil_flow.discovery.standin import ScriptedStaff, StandIn

from test_wingman import connected, make, status, world  # noqa: F401


def clip(seconds=1.0, rate=16000, channels=1):
    out = io.BytesIO()
    with wave.open(out, "wb") as w:
        w.setnchannels(channels), w.setsampwidth(2), w.setframerate(rate)
        w.writeframes(b"".join(struct.pack("<h", int(8000 * math.sin(i / 6))) for i in range(int(seconds * rate) * channels)))
    return out.getvalue()


def post(url, body, ctype="application/x-www-form-urlencoded"):
    if ctype != "audio/wav":
        body = urllib.parse.urlencode({"said": body}).encode()
    req = urllib.request.Request(url, body, {"Accept": "application/json", "Content-Type": ctype})
    try:
        with urllib.request.urlopen(req) as r:
            return r.status, json.loads(r.read())
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read())


@contextlib.contextmanager
def serve(engine, voice=None):
    srv = ThreadingHTTPServer(("127.0.0.1", 0), Api(engine, "t0ken", interviewer=StandIn(), voice=voice).handler())
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{srv.server_address[1]}"
    srv.shutdown()


@pytest.fixture
def engine(store, world):  # noqa: F811
    return make(store, world, voice="sarvam")


@pytest.fixture
def sarvam(world):  # noqa: F811
    return Sarvam("practice", world.config()["sarvam"]["api_base"])


@pytest.fixture
def call(engine, world, sarvam):  # noqa: F811
    """An open link on a server whose calls use the practice Sarvam."""
    with serve(engine, voice=sarvam) as web:
        yield connected(engine, world, web)[1]


def test_a_whole_call(call, engine, world):  # noqa: F811
    page = urllib.request.urlopen(call).read().decode()
    assert "Sarvam AI" in page and "practice" not in page.split("<script>")[0]  # says who hears it; the key is not in it
    assert world.world.sarvam["spoken"] == []  # opening the link costs nothing
    staff = ScriptedStaff(sample.PEOPLE[0])
    staff.lines.pop(0)
    code, talk = post(call, "")
    assert code == 200 and base64.b64decode(talk["audio"])[:4] == b"RIFF"
    while talk["open"]:
        world.world.sarvam["hears"].append(staff.answer(talk["text"]))
        code, heard = post(call, clip(), "audio/wav")
        assert code == 200
        code, talk = post(call, heard["heard"])
        assert talk["audio"]  # the goodbye is spoken too
    assert status(engine)["status"] == "done"
    assert {c["mode"] for c in world.world.sarvam["clips"]} == {"codemix"}
    d = Discovery(engine.store, "kaveri", StandIn(), engine.clock)
    [row] = engine.store.all("SELECT session_id, setup FROM discovery_interviews")
    assert json.loads(row["setup"])["spoken"] and d.write_record(row["session_id"])["status"] == "complete"


def test_when_sarvam_fails_the_talk_goes_on(call, world, capfd):  # noqa: F811
    post(call, "")
    for path, times in (("/sarvam/speech-to-text", 1), ("/sarvam/text-to-speech", 1)):
        world.world.faults.append({"path": path, "status": 402, "times": times})
    code, a = post(call, clip(), "audio/wav")
    assert code == 503 and "heard" not in a
    assert post(call, clip(), "audio/wav") == (200, {"heard": "practice words"})
    code, a = post(call, "Yes, happy to")
    assert code == 200 and a["audio"] is None and a["text"]  # shown, not spoken
    log = "".join(capfd.readouterr())
    assert "402 (out of credit)" in log and "happy to" not in log


def test_only_real_clips_get_through(call, world):  # noqa: F811
    assert post(call, clip(), "audio/wav")[0] == 409  # nothing to answer yet
    post(call, "")
    lying = bytearray(clip(1))
    lying[40:44] = struct.pack("<I", 2 ** 31)
    for bad in (b"", b"MThd not sound", clip(31), clip(rate=8000), clip(channels=2)):
        assert post(call, bad, "audio/wav")[0] == 400
    assert clip_seconds(bytes(lying)) == pytest.approx(1)
    assert world.world.sarvam["clips"] == []


def test_empty_transcribed_piece_needs_a_repeat(call, sarvam, monkeypatch):
    post(call, "")
    monkeypatch.setattr(sarvam, "hear", lambda *args: "   ")
    code, response = post(call, clip(), "audio/wav")
    assert code == 422 and "heard" not in response


def test_a_link_cannot_run_up_a_bill(call, engine, world):  # noqa: F811
    post(call, "")
    desk = Booking(engine, "kaveri")
    bid = engine.store.all("SELECT booking_id FROM discovery_bookings WHERE status = 'connected'")[0]["booking_id"]
    assert desk.use_voice(bid, "heard", desk.minutes * 120, desk.minutes * 120)
    used = desk._by_id(bid)["state"]["voice_used"]["spoken"]
    assert desk.use_voice(bid, "spoken", desk.minutes * 1500 - used, desk.minutes * 1500)
    before = len(world.world.sarvam["spoken"])
    code, refused = post(call, clip(), "audio/wav")
    assert code == 429 and "please type" in refused["problem"]  # the page shows this and stops listening
    assert post(call, "")[1]["audio"] is None and post(call, "Yes, happy to")[1]["text"]  # typing still works
    assert world.world.sarvam["clips"] == [] and len(world.world.sarvam["spoken"]) == before


def test_without_a_key_it_is_a_typed_page(engine, world, monkeypatch):  # noqa: F811
    monkeypatch.delenv("SARVAM_API_KEY", raising=False)
    with serve(engine) as web:
        _, url = connected(engine, world, web)
        assert "<script>" not in urllib.request.urlopen(url).read().decode()
        assert post(url, "")[1]["audio"] is None and post(url, clip(), "audio/wav")[0] == 409


def test_unknown_voice_is_refused(engine, world):  # noqa: F811
    with pytest.raises(BookingError):
        make(engine.store, world, voice="elevenlabs")


def test_language_and_voice_follow_the_words(sarvam, world):  # noqa: F811
    for text, usual, want in (("Hello, shall we begin?", "hi-IN", "en-IN"), ("आप ORDER कहाँ लिखते हैं?", "en-IN", "hi-IN"),
                              ("तुम्ही काय करता?", "mr-IN", "mr-IN"), ("మీరు ఏ app వాడతారు?", "hi-IN", "te-IN"), ("12?", "ta-IN", "en-IN")):
        assert language_of(text, usual) == want
        sarvam.speak(text, usual)
        said = world.world.sarvam["spoken"][-1]
        assert (said["language_code"], said["speaker"]) == (want, VOICES[want])
    sarvam.speak("A long sentence. " * 400, "en-IN")  # longer than one request allows
    assert sarvam.hear(clip(), "te-IN") == "practice words" and world.world.sarvam["clips"][-1]["language_code"] == "te-IN"
    sarvam.hear(clip(), "en-IN")
    assert world.world.sarvam["clips"][-1]["language_code"] == "unknown"
    with pytest.raises(VoiceError, match="401"):
        Sarvam("bad", sarvam.base).speak("Hello", "en-IN")
