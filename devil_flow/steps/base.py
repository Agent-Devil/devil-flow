"""Step types: the plugin interface every step implements, and the registry."""
from __future__ import annotations

from typing import Any, Callable

NOT_DONE = object()  # what reconcile returns when the outside system is certain the effect did not happen


class StepType:
    """One kind of step. Subclass it and register an instance.

    name         unique type name, e.g. "tally.voucher"
    version      bumped when behaviour changes; old flows keep the version they were published with
    side_effect  pure (no outside effect), read (reads outside systems), write (changes them), money (moves money)
    connector    name of the outside system, for the circuit breaker, e.g. "tally"; None for pure steps. If it
                 depends on the params, override line()
    params       {name: {"type": string|number|bool|object|list|any, "required": bool, "choices": [...]}}
    open_params  True to allow params not listed above
    agent_fills  for a read step that an agent may look with (steps/agent.py): the params the agent may fill. None: not for agents
    usual_empty  params most clients leave empty: the check before going live (ready.py) does not bring them up
    """

    name = ""
    version = 1
    side_effect = "pure"
    connector: str | None = None
    params: dict[str, dict] = {}
    open_params = False
    usual_empty: tuple = ()
    agent_fills: tuple | None = None
    description = ""

    def run(self, ctx, p: dict) -> dict:
        """Do the work. Return a dict (the step's data). Raise errors from devil_flow.errors."""
        raise NotImplementedError

    def line(self, p: dict) -> str | None:
        """The system that a run with these params calls. While it is away only the steps that need it wait."""
        return self.connector

    def settles(self, params: dict) -> bool:
        """After a call without a clear answer, can the step go on without a person: by asking what happened, or by simply
        calling again? `params` are as written in the flow, so they can hold expressions; when in doubt, False."""
        return self.side_effect not in ("write", "money") or type(self).reconcile is not StepType.reconcile

    def simulate(self, ctx, p: dict) -> dict:
        """Dry runs call this instead of run() for write and money steps."""
        return {"simulated": True, "would_do": self.name, "params": p}

    def reconcile(self, ctx, idem_key: str, effect: str) -> dict | None:
        """After a crash between 'intent' and 'committed', ask the outside system whether the effect happened.
        Return its result if it did, NOT_DONE if it certainly did not (it is then done now), None if unknown
        (a person then checks). Raise TransientError to ask again later."""
        return None

    def check(self, step, flow) -> list[str]:
        """Extra validation for this step type. Return problems as strings."""
        return []

    # Gates (approval, human task) override these.
    def on_decision(self, ctx, decision: dict) -> dict | None:
        return None

    def on_timeout(self, ctx, approvals: list[dict]) -> dict | None:
        return None


class Registry:
    def __init__(self):
        self._types: dict[str, StepType] = {}

    def add(self, st: StepType) -> StepType:
        if not st.name:
            raise ValueError("step type needs a name")
        if st.side_effect not in ("pure", "read", "write", "money"):
            raise ValueError(f"{st.name}: bad side_effect {st.side_effect}")
        self._types[st.name] = st
        return st

    def get(self, name: str) -> StepType | None:
        return self._types.get(name)

    def names(self) -> list[str]:
        return sorted(self._types)

    def found_later(self) -> set[str]:
        """Connectors that say little about the system: which one it is comes from the params (StepType.line)."""
        return {t.connector for t in self._types.values() if type(t).line is not StepType.line and t.connector}

    def describe(self) -> list[dict]:
        return [
            {"type": t.name, "version": t.version, "side_effect": t.side_effect, "connector": t.connector,
             "params": t.params, "description": t.description}
            for t in sorted(self._types.values(), key=lambda t: t.name)
        ]


class FunctionStep(StepType):
    """Wrap a plain function as a step type (handy for tests and one-off client logic)."""

    def __init__(self, name: str, fn: Callable[[Any, dict], dict], side_effect: str = "pure",
                 connector: str | None = None, params: dict | None = None, reconcile=None, simulate=None):
        self.name = name
        self.fn = fn
        self.side_effect = side_effect
        self.connector = connector
        self.params = params or {}
        self.open_params = params is None
        self._reconcile = reconcile
        self._simulate = simulate

    def run(self, ctx, p):
        return self.fn(ctx, p)

    def settles(self, params):
        return self.side_effect not in ("write", "money") or bool(self._reconcile)

    def reconcile(self, ctx, idem_key, effect):
        return self._reconcile(ctx, idem_key, effect) if self._reconcile else None

    def simulate(self, ctx, p):
        return self._simulate(ctx, p) if self._simulate else super().simulate(ctx, p)
