"""Speech for the interview call: Sarvam turns the person's voice into text and our questions into a voice.

Written from Sarvam's documentation (read December 2026) and tested against the practice stand-in only.
The key stays on this server; the person's browser never sees it. Sarvam keeps what it is sent for as long as the
workspace's data policy says, and by default that is forever: set Model APIs to "No retention" before a real interview.
"""
from __future__ import annotations

import io
import json
import os
import re
import textwrap
import urllib.error
import urllib.request
import uuid
import wave

BASE = "https://api.sarvam.ai"
HEARS, SPEAKS = "saaras:v4", "bulbul:v4-flash"
RATE = 16000        # samples a second, one channel, 16 bits: what the call page records
LONGEST_CLIP = 30   # seconds, Sarvam's limit for one request

# One calm voice per language, from the list in Sarvam's own Python package. Nobody has listened to them for us yet.
VOICES = {
    "en-IN": "simran_en_conversation", "hi-IN": "simran_hi_conversation", "te-IN": "kavitha_te_conversation",
    "ta-IN": "gokul_ta_narration", "kn-IN": "chaitra_kn_conversation", "mr-IN": "ishita_mr_conversational",
    "bn-IN": "roopa_bn_conversational", "gu-IN": "pooja_gu_conversational", "pa-IN": "anand_pa_conversation",
    "ml-IN": "simran_en_conversation",  # Malayalam has no voice of its own; Sarvam says any will do
}
# first and last letter of each script -> language
_SCRIPTS = (("\u0900", "\u097f", "hi-IN"), ("\u0980", "\u09ff", "bn-IN"), ("\u0a00", "\u0a7f", "pa-IN"),
            ("\u0a80", "\u0aff", "gu-IN"), ("\u0b80", "\u0bff", "ta-IN"), ("\u0c00", "\u0c7f", "te-IN"),
            ("\u0c80", "\u0cff", "kn-IN"), ("\u0d00", "\u0d7f", "ml-IN"))


class VoiceError(RuntimeError):
    pass


def default_voice() -> "Sarvam | None":
    key = os.environ.get("SARVAM_API_KEY")
    return Sarvam(key) if key else None


def clip_seconds(audio: bytes) -> float:
    """How long a recording from the call page is. Anything else is refused, so the link can't be used to send other files."""
    try:
        with wave.open(io.BytesIO(audio)) as w:
            kind = (w.getnchannels(), w.getsampwidth(), w.getframerate())
            seconds = len(w.readframes(w.getnframes())) / 2 / RATE  # what is there, not what the header claims
    except (wave.Error, EOFError):
        raise ValueError("not a sound recording") from None
    if kind != (1, 2, RATE) or not 0 < seconds <= LONGEST_CLIP:
        raise ValueError("the recording has the wrong shape or length")
    return seconds


def language_of(text: str, usual: str) -> str:
    """The language to read ``text`` in, going by its letters: the interviewer follows the person when they switch."""
    count = {code: sum(a <= ch <= z for ch in text) for a, z, code in _SCRIPTS}
    best = max(count, key=count.get)
    if not count[best]:
        return "en-IN"
    return "mr-IN" if best == "hi-IN" and usual == "mr-IN" else best  # Hindi and Marathi share their letters


class Sarvam:
    def __init__(self, key: str, base: str = BASE, timeout: float = 20):
        self.key, self.base, self.timeout = key, base.rstrip("/"), timeout

    def hear(self, audio: bytes, usual: str) -> str:
        """The words in a recording, each language in its own letters and English words left in English."""
        # someone down as an English speaker may still answer in another language, so let Sarvam work it out
        fields = {"model": HEARS, "mode": "codemix", "language_code": "unknown" if usual == "en-IN" else usual}
        edge = uuid.uuid4().hex
        body = b"".join(f'--{edge}\r\nContent-Disposition: form-data; name="{k}"\r\n\r\n{v}\r\n'.encode() for k, v in fields.items())
        body += (f'--{edge}\r\nContent-Disposition: form-data; name="file"; filename="clip.wav"\r\n'
                 f"Content-Type: audio/wav\r\n\r\n").encode() + audio + f"\r\n--{edge}--\r\n".encode()
        try:
            words = json.loads(self._post("/speech-to-text", body, f"multipart/form-data; boundary={edge}"))["transcript"]
        except (ValueError, KeyError, TypeError):
            raise VoiceError("Sarvam speech-to-text: an answer we can't read") from None
        if not isinstance(words, str):
            raise VoiceError("Sarvam speech-to-text: missing transcript")
        return words.strip()

    def speak(self, text: str, usual: str) -> bytes:
        """MP3."""
        language = language_of(text, usual)
        out = b""
        for part in textwrap.wrap(re.sub(r"\s+", " ", text), 3000):  # the limit is 3,500 characters a request
            out += self._post("/text-to-speech/stream", json.dumps({
                "text": part, "model": SPEAKS, "speaker": VOICES[language], "language_code": language,
                "output_audio_codec": "mp3", "output_audio_bitrate": "64k", "speech_sample_rate": 24000,
                "enable_preprocessing": True}).encode(), "application/json")
        return out

    def _post(self, path: str, body: bytes, ctype: str) -> bytes:
        req = urllib.request.Request(self.base + path, data=body, method="POST",
                                     headers={"api-subscription-key": self.key, "Content-Type": ctype})
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as resp:
                return resp.read()
        except urllib.error.HTTPError as e:
            # the status alone: Sarvam's message could repeat what the person said
            why = {402: " (out of credit)", 403: " (check SARVAM_API_KEY)", 429: " (too many requests)"}.get(e.code, "")
            raise VoiceError(f"Sarvam {path}: {e.code}{why}") from None
        except OSError as e:
            raise VoiceError(f"Sarvam {path}: {type(e).__name__}") from None
