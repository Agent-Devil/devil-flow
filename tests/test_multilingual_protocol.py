"""Offline behaviour and prompt wiring. These are not live speech or LLM accuracy results."""
import datetime as dt
import json

import pytest

from devil_flow import agents
from devil_flow.discovery import prompts, replies, sample, sarvam
from devil_flow.discovery.interviewer import Interview
from devil_flow.discovery.when import IST, read
from devil_flow.steps.skills import ClassifyStep


class Prepared:
    def __init__(self, line):
        self.line = line
        self.calls = []

    def chat(self, system, messages, note=None):
        self.calls.append((system, messages, note))
        return self.line

    def ask(self, task, system, payload, schema):
        assert task == "tech_heard"
        return {"named": ["Excel"], "answered": ["data"]}


def start(line="What happened next?", language="English"):
    person = {**sample.PEOPLE[0], "language": language}
    session = Interview(Prepared(line), {"company": sample.COMPANY, "person": person, "spoken": True})
    session.start()
    return session


@pytest.mark.parametrize("role", agents.names())
def test_protocol_comes_before_role_skills_once(role):
    for guide in agents.guides(role) or [None]:
        system = agents.instructions(role, guide)
        assert system.count("Read for meaning before answering") == 1
        assert system.index("<rules>") < system.index("Read for meaning") < system.index("</rules>")
        assert system.index("</rules>") < system.index("<skill ")


@pytest.mark.parametrize("stop", ["STOP!", "Please stop.", "बंद करो।", "ఆపండి", "interview aapandi", "நிறுத்துங்கள்",
                                 "ನಿಲ್ಲಿಸಿ", "നിർത്തൂ", "थांबा", "থামুন", "બંધ કરો", "ਬੰਦ ਕਰੋ", "No thanks", "नहीं", "వద్దు"])
def test_stop_or_declining_consent_needs_no_model(stop):
    session = start()
    assert "?" not in session.reply(stop)
    assert not session.open and session.state["ended_by"] == "person" and not session.model.calls


@pytest.mark.parametrize("words", ["We stop work at five", "आर्डर बंद करो फिर हिसाब करो", "Don't stop",
                                  "సాయంత్రం పని ఆపండి అని చెప్పారు", "Stop the payment, not the interview"])
def test_stopping_a_task_is_not_an_interview_control(words):
    session = start()
    session.reply(words)
    assert session.open and len(session.model.calls) == 1
    assert session.model.calls[0][1][-1]["content"] == words


@pytest.mark.parametrize("lang", sorted(sarvam.VOICES))
def test_opening_retains_context_and_asks_before_collecting_details(lang):
    session = start(language=lang)
    text = session.messages[0]["content"]
    assert sarvam.language_of(text, lang) == lang
    assert all(part in text for part in (sample.COMPANY["name"], sample.COMPANY["nominated_by"],
                                        sample.PEOPLE[0]["name"].split()[0], "Devil.ai", "40"))
    assert text.count("?") == 1 and "{" not in text and not session.model.calls


@pytest.mark.parametrize("lang", sorted(sarvam.VOICES))
def test_tools_and_stop_remain_local_after_resume(lang):
    session = start("OK. " + prompts.END, lang)
    first = session.reply("Yes")
    assert sarvam.language_of(first, lang) == lang
    assert prompts.END not in first
    resumed = Interview.load(session.model, session.setup, json.loads(json.dumps(session.state)))
    assert sarvam.language_of(resumed.reply("Excel"), lang) == lang
    assert "?" not in resumed.reply("stop")
    assert not resumed.open and len(resumed.model.calls) == 1


@pytest.mark.parametrize("unknown", ["I don't know", "skip", "తెలియదు", "मुझे नहीं पता", "ತಿಳಿಯದು", "জানি না"])
def test_unknown_does_not_settle_connections(unknown):
    session = start("ధన్యవాదాలు. " + prompts.END)
    assert "సాధనాల" in session.reply("అవును")
    assert "ఆటోమేటిక్" in session.reply("Excel")
    assert "ఖర్చ" in session.reply(unknown)
    assert "connections" not in session.state["tech_asked"]
    assert session.state["tech_unanswered"] == ["connections"]
    session.reply("500")
    assert not session.open


def test_no_is_a_real_answer_after_consent():
    session = start("Thank you. " + prompts.END)
    session.reply("Yes")
    session.reply("Excel")
    session.reply("No")
    assert session.open and "connections" in session.state["tech_asked"]


@pytest.mark.parametrize("phrase", ["refund नहीं चाहिए", "refund వద్దు", "refund வேண்டாம்", "refund ಬೇಡ",
                                    "refund വേണ്ട", "refund नको", "refund না", "refund નહીં", "refund ਨਹੀਂ",
                                    "refund vaddu", "refund nahi chahiye", "refund and tracking"])
def test_keyword_rule_does_not_act_on_negation_or_a_tie(phrase):
    result = ClassifyStep().run(None, {"item": phrase, "labels": ["refund", "tracking"], "min_confidence": 0})
    assert result["label"] is None and result["needs_human"]


@pytest.mark.parametrize("term", ["రిఫండ్", "भुगतान", "திருப்பிச்", "ಪಾವತಿ", "വിതരണം", "પાર્સલ", "বিতরণ"])
def test_native_keywords_preserve_marks(term):
    result = ClassifyStep().run(None, {"item": term + "!", "labels": [{"label": "wanted", "keywords": [term]}, "other"]})
    assert result["label"] == "wanted" and not result["needs_human"]


@pytest.mark.parametrize("text", ["tomorrow 4 pm వద్దు", "कल 4 pm नहीं", "4 pm కాదు", "now नहीं", "4 pm కుదరదు",
                                  "tomorrow 4 pm nahi", "ಸೋಮವಾರ 4 pm", "4 pm வேண்டாம்", "कल 4 pm"])
def test_mixed_time_does_not_book_when_unclear(text):
    wish = read(text, dt.datetime(2026, 12, 23, 11, tzinfo=IST))
    assert not wish.exact and not wish.now


@pytest.mark.parametrize("text", ["రేపు 4 pm", "repu 4 pm", "நாளை 4 pm", "ನಾಳೆ 4 pm", "उद्या ४ pm", "আগামীকাল ৪ pm"])
def test_unambiguous_day_and_time(text):
    wish = read(text, dt.datetime(2026, 12, 23, 11, tzinfo=IST))
    assert wish.exact and wish.day == dt.date(2026, 12, 24) and wish.minute == 960


def test_mixed_transcript_is_passed_verbatim_to_spoken_interview(monkeypatch):
    words = "రోజుకు 50 కాదు, 15 orders. टीम का total."
    service = sarvam.Sarvam("practice")

    def answer(path, body, ctype):
        assert path == "/speech-to-text" and b"codemix" in body
        return json.dumps({"transcript": words}, ensure_ascii=False).encode()

    monkeypatch.setattr(service, "_post", answer)
    session = start()
    session.reply(service.hear(b"stand-in", "te-IN"))
    system, messages, _ = session.model.calls[0]
    assert "Sarvam" in system and messages[-1]["content"] == words


def test_invalid_speech_response_is_not_an_answer(monkeypatch):
    service = sarvam.Sarvam("practice")
    monkeypatch.setattr(service, "_post", lambda *args: b'{"transcript": 123}')
    with pytest.raises(sarvam.VoiceError):
        service.hear(b"stand-in", "hi-IN")


def test_ambiguous_invitation_never_implies_consent():
    assert replies.invitation("Why do you need it?") == "unknown"
    assert replies.invitation("not now") == "later"
    assert replies.invitation("No thanks") == "no"
