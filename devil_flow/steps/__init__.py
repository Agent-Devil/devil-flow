from .base import FunctionStep, Registry, StepType
from .core import (ApprovalGateStep, ClaimKeyStep, FailStep, HttpGetStep, HttpPostStep, HumanTaskStep,
                   SetStep)
from .india import (GstChecksStep, NotifyStep, PayablesPlanStep, PayoutStep, ReaderStep, TallyVoucherStep,
                    gstin_valid)
from .learn import RecallStep, RememberStep
from .marketer import MarketerPostStep
from .posts import PostCheckStep
from .results import ResultsCountStep
from .skills import ClassifyStep, MatchStep, ReportStep
from .sources import SourceCheckStep
from .table_files import TableFilesStep
from .website import LookStep, SendStep
from .words import TextCheckStep


def default_registry() -> Registry:
    r = Registry()
    for cls in (SetStep, FailStep, ClaimKeyStep, HumanTaskStep, ApprovalGateStep, HttpGetStep, HttpPostStep,
                ClassifyStep, MatchStep, ReportStep, RecallStep, RememberStep,
                TableFilesStep, PostCheckStep, TextCheckStep, SourceCheckStep, ResultsCountStep, MarketerPostStep, LookStep, SendStep,
                ReaderStep, GstChecksStep, PayablesPlanStep, TallyVoucherStep, PayoutStep, NotifyStep):
        r.add(cls())
    return r


__all__ = ["Registry", "StepType", "FunctionStep", "default_registry", "gstin_valid"]
