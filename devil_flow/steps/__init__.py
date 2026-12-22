from .base import FunctionStep, Registry, StepType
from .core import (ApprovalGateStep, ClaimKeyStep, FailStep, HttpGetStep, HttpPostStep, HumanTaskStep,
                   SetStep)
from .india import (GstChecksStep, NotifyStep, PayablesPlanStep, PayoutStep, ReaderStep, TallyVoucherStep,
                    gstin_valid)
from .learn import RecallStep, RememberStep


def default_registry() -> Registry:
    r = Registry()
    for cls in (SetStep, FailStep, ClaimKeyStep, HumanTaskStep, ApprovalGateStep, HttpGetStep, HttpPostStep,
                ReaderStep, GstChecksStep, PayablesPlanStep, TallyVoucherStep, PayoutStep, NotifyStep,
                RecallStep, RememberStep):
        r.add(cls())
    return r


__all__ = ["Registry", "StepType", "FunctionStep", "default_registry", "gstin_valid"]
