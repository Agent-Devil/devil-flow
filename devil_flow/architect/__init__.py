"""The Architect: a person describes a job in plain words, and it drafts a flow from existing step types.

It writes no code. A draft is a flow document that must pass the engine's validator, the design checks in
checks.py and a practice run before a person is asked to approve it. See docs/architect.md.
"""
from .brain import BrainError, ClaudeBrain, PracticeBrain
from .company import Company, CompanyInvalid
from .core import Architect, job_from_brief
from .desk import ArchitectDesk, DeskError
from .render import to_markdown

__all__ = ["Architect", "ArchitectDesk", "BrainError", "ClaudeBrain", "Company", "CompanyInvalid", "DeskError",
           "PracticeBrain", "job_from_brief", "to_markdown"]
