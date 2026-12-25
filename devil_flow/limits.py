"""How much each person may say yes to, by the rules of a flow."""
from __future__ import annotations


def own_limits(bands: list[dict]) -> dict[str, float | None]:
    """The most each approver may decide. None means any amount."""
    out: dict[str, float | None] = {}
    for b in bands:  # in increasing order, the last one without a limit
        for who in b["approvers"]:
            out[who] = b.get("up_to")
    return out


def may_decide(who: str, amount: float, limits: dict) -> bool:
    """Is this amount, given or taken back, within the person's own limit? Without one there is no limit to keep."""
    most = limits.get(who, 0)
    return most is None or abs(amount) <= most
