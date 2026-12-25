"""Stands in for the Designer in the made-up company, so that the Design page can be tried without a key or any cost.

It makes one fixed page and says so on it. A short request gets a question first, so that this can be tried too.
"""
from __future__ import annotations

import html
from pathlib import Path

PAGE = (Path(__file__).parent / "web" / "practice_design.html").read_text(encoding="utf-8")
QUESTION = "Who will open it, and what should they be able to do there?"


class PracticeStudio:
    def make(self, brief, kind, facts="", files=None, answers=None, changes=None, last=None, masker=None) -> dict:
        out = {"outcome": "design", "files": {}, "plan": {"chosen": "a shelf of jars", "moment": "Each jar fills up as you add cases.", "colours": "", "type": "", "left_out": ""},
               "ideas": [], "questions": [], "problems": [], "verdict": None, "attempts": 1, "invented": ["The four spices on the shelf"],
               "not_checked": ["This is a practice design. No AI made it, and it looks the same whatever you ask for."], "usage": {"model": "practice"}}
        if len(brief) < 40 and not answers:
            return {**out, "outcome": "questions", "questions": [QUESTION]}
        asked = " Then: ".join([brief, *(changes or [])])
        page = PAGE.replace("@TITLE@", html.escape(brief.split("\n")[0][:80])).replace("@ASKED@", html.escape(asked))
        return {**out, "files": {"index.html": page}}
