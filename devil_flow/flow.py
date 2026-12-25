"""Flow documents: parsing and validation.

A flow is one JSON document::

    {
      "flow": "vendor_bills",            # stable id
      "version": 3,                      # set on publish; a published version never changes
      "name": "Vendor bills to Tally",
      "case_key": "=trigger.file_sha256",  # what makes two triggers the same case
      "config": {...},                   # defaults, merged under the tenant config at case start
      "private": false,                  # true: only the owner and the people involved see its cases
      "steps": {
        "read":  {"type": "reader.extract", "params": {"path": "=trigger.path"}},
        "gate":  {"type": "approval.gate",  "params": {...}},
        "post":  {"type": "tally.voucher",  "params": {...}, "join": "all",
                  "retry": {"max_attempts": 5, "backoff_s": 10, "max_backoff_s": 600}}
      },
      "edges": [
        {"from": "read", "to": "gate", "when": "=not read.needs_human"},
        {"from": "gate", "to": "post", "when": "=gate.approved"}
      ]
    }

Steps are keyed by a stable id (lowercase letters, digits, underscore). Edges may carry a ``when``
expression evaluated on the finished step's data; an edge whose condition is false is "dead" and
the target may be skipped. ``join`` says when a step with several inputs runs: ``all`` (default),
``any``, or ``{"n_of": k}``.
"""
from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass, field
from typing import Any

from . import expr
from .errors import FlowInvalid

RESERVED = {"trigger", "case", "config", "item", "true", "false", "null", "and", "or", "not", "in"}
STEP_ID = re.compile(r"^[a-z][a-z0-9_]{0,47}$")
SIDE_EFFECTS = ("pure", "read", "write", "money")


@dataclass
class Edge:
    src: str
    dst: str
    when: str | None = None


@dataclass
class Step:
    id: str
    type: str
    params: dict = field(default_factory=dict)
    join: Any = "all"
    retry: dict = field(default_factory=dict)
    name: str | None = None
    lease_s: float | None = None


@dataclass
class Flow:
    flow_id: str
    version: int
    name: str
    case_key: str | None
    config: dict
    steps: dict[str, Step]
    edges: list[Edge]
    doc: dict

    @property
    def private(self) -> bool:
        """Only the owner and the people involved may see its cases (sight.py)."""
        return self.doc.get("private") is True

    def incoming(self, step_id: str) -> list[Edge]:
        return [e for e in self.edges if e.dst == step_id]

    def outgoing(self, step_id: str) -> list[Edge]:
        return [e for e in self.edges if e.src == step_id]

    def roots(self) -> list[str]:
        targets = {e.dst for e in self.edges}
        return [s for s in self.steps if s not in targets]

    def ancestors(self, step_id: str) -> set[str]:
        seen: set[str] = set()
        stack = [e.src for e in self.incoming(step_id)]
        while stack:
            s = stack.pop()
            if s not in seen:
                seen.add(s)
                stack.extend(e.src for e in self.incoming(s))
        return seen

    def doc_hash(self) -> str:
        return hashlib.sha256(canonical(self.doc).encode()).hexdigest()


def canonical(doc: Any) -> str:
    return json.dumps(doc, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def parse_flow(doc: dict) -> Flow:
    steps = {}
    for sid, s in (doc.get("steps") or {}).items():
        steps[sid] = Step(
            id=sid,
            type=s.get("type", ""),
            params=s.get("params") or {},
            join=s.get("join", "all"),
            retry=s.get("retry") or {},
            name=s.get("name"),
            lease_s=s.get("lease_s"),
        )
    edges = [Edge(e.get("from"), e.get("to"), e.get("when")) for e in (doc.get("edges") or [])]
    return Flow(
        flow_id=doc.get("flow", ""),
        version=int(doc.get("version") or 0),
        name=doc.get("name") or doc.get("flow", ""),
        case_key=doc.get("case_key"),
        config=doc.get("config") or {},
        steps=steps,
        edges=edges,
        doc=doc,
    )


def _check_param(step: Step, pname: str, spec: dict, value: Any, problems: list[str]):
    if isinstance(value, str) and (value.startswith("=") or "{{" in value):
        return  # an expression: its type is only known at run time
    want = spec.get("type", "any")
    ok = {
        "any": True,
        "string": isinstance(value, str),
        "number": isinstance(value, (int, float)) and not isinstance(value, bool),
        "bool": isinstance(value, bool),
        "object": isinstance(value, dict),
        "list": isinstance(value, list),
    }.get(want, True)
    if not ok:
        problems.append(f"step '{step.id}': param '{pname}' should be {want}, got {type(value).__name__}")
    choices = spec.get("choices")
    if choices and isinstance(value, str) and value not in choices:
        problems.append(f"step '{step.id}': param '{pname}' must be one of {choices}")


def validate(doc: dict, registry) -> Flow:
    """Check a flow before it may be published. Raises FlowInvalid listing every problem found."""
    problems: list[str] = []
    if not isinstance(doc, dict):
        raise FlowInvalid(["flow must be a JSON object"])
    flow = parse_flow(doc)

    if not flow.flow_id or not STEP_ID.match(flow.flow_id):
        problems.append("'flow' must be an id like vendor_bills")
    if not flow.steps:
        problems.append("flow has no steps")
    if not isinstance(doc.get("private", False), bool):
        problems.append("'private' must be true or false")

    # steps and their types
    for sid, step in flow.steps.items():
        if not STEP_ID.match(sid):
            problems.append(f"step id '{sid}' must be lowercase letters, digits or _ (max 48)")
        if sid in RESERVED:
            problems.append(f"step id '{sid}' is a reserved word")
        st = registry.get(step.type)
        if st is None:
            problems.append(f"step '{sid}': unknown type '{step.type}'")
            continue
        for pname, spec in st.params.items():
            if spec.get("required") and pname not in step.params:
                problems.append(f"step '{sid}': missing required param '{pname}'")
            elif pname in step.params:
                _check_param(step, pname, spec, step.params[pname], problems)
        for pname in step.params:
            if pname not in st.params and not st.open_params:
                problems.append(f"step '{sid}': unknown param '{pname}' for type '{step.type}'")
        j = step.join
        if not (j in ("all", "any") or (isinstance(j, dict) and isinstance(j.get("n_of"), int) and j["n_of"] >= 1)):
            problems.append(f"step '{sid}': join must be 'all', 'any' or {{\"n_of\": k}}")
        if isinstance(j, dict) and j.get("n_of", 0) > len(flow.incoming(sid)):
            problems.append(f"step '{sid}': n_of {j['n_of']} is more than its {len(flow.incoming(sid))} inputs")
        r = step.retry
        if r and not isinstance(r.get("max_attempts", 1), int):
            problems.append(f"step '{sid}': retry.max_attempts must be a whole number")

    # edges
    seen_edges = set()
    for e in flow.edges:
        if e.src not in flow.steps:
            problems.append(f"edge from unknown step '{e.src}'")
        if e.dst not in flow.steps:
            problems.append(f"edge to unknown step '{e.dst}'")
        if e.src == e.dst:
            problems.append(f"edge from '{e.src}' to itself")
        if (e.src, e.dst) in seen_edges:
            problems.append(f"two edges from '{e.src}' to '{e.dst}'; combine their conditions")
        seen_edges.add((e.src, e.dst))
    if problems:
        raise FlowInvalid(problems)

    # cycles (loops are not supported in this version: use one case per item instead)
    order = topo_order(flow)
    if order is None:
        raise FlowInvalid(["flow has a cycle; loops are not supported, start one case per item instead"])

    # expressions: syntax, and they may only read trigger/case/config and steps that run before
    def check_expr(src: str, where: str, allowed: set[str]):
        try:
            names = expr.roots(src)
        except expr.ExprError as e:
            problems.append(f"{where}: {e}")
            return
        for n in names - allowed - {"trigger", "case", "config"}:
            if n in flow.steps:
                problems.append(f"{where}: reads step '{n}', which does not always run before it")
            else:
                problems.append(f"{where}: unknown name '{n}'")

    if flow.case_key is not None:
        if not (isinstance(flow.case_key, str) and flow.case_key.startswith("=")):
            problems.append("case_key must be an expression starting with '='")
        else:
            check_expr(flow.case_key[1:], "case_key", set())
    for sid, step in flow.steps.items():
        anc = flow.ancestors(sid)
        for src in expr.expressions_in(step.params):
            check_expr(src, f"step '{sid}' params", anc)
    for e in flow.edges:
        if e.when is not None:
            if not (isinstance(e.when, str) and e.when.startswith("=")):
                problems.append(f"edge {e.src}->{e.dst}: 'when' must be an expression starting with '='")
            else:
                check_expr(e.when[1:], f"edge {e.src}->{e.dst} when", flow.ancestors(e.src) | {e.src})

    # money safety: every path from a root to a money step must pass an approval gate
    gates = {sid for sid, s in flow.steps.items() if s.type == "approval.gate"}
    for sid, step in flow.steps.items():
        st = registry.get(step.type)
        if st and st.side_effect == "money":
            unguarded = _path_avoiding(flow, sid, gates)
            if unguarded:
                problems.append(
                    f"step '{sid}' moves money but this path reaches it without an approval gate: "
                    + " -> ".join(unguarded)
                )
            for e in flow.incoming(sid):
                if e.src in gates and not (e.when and "approved" in e.when):
                    problems.append(
                        f"edge {e.src}->{sid}: a gate feeding a money step needs when '={e.src}.approved'"
                    )

    for sid, step in flow.steps.items():
        st = registry.get(step.type)
        if st:
            problems.extend(f"step '{sid}': {p}" for p in st.check(step, flow))

    if problems:
        raise FlowInvalid(problems)
    return flow


def no_amount(flow: Flow) -> list[str]:
    """Approval steps that are not told an amount from the request, so no limit for amounts can count for them."""
    return [sid for sid, s in flow.steps.items() if s.type == "approval.gate" and not isinstance(s.params.get("amount"), str)]


def advice(flow: Flow, registry) -> list[str]:
    """What is allowed, but probably not meant. For whoever publishes the flow; nothing is refused because of it."""
    pays = [sid for sid, s in flow.steps.items() if (st := registry.get(s.type)) and st.side_effect == "money"]
    before = {a for sid in pays for a in flow.ancestors(sid)}
    out = [f"step '{sid}' asks for a yes before money moves, but is not given the amount as `amount`, so the "
           "owner's limit for the phone's lock doesn't count here" for sid in no_amount(flow) if sid in before]
    for sid in flow.steps:
        cases = [_IS_ONE_OF.fullmatch(e.when) if isinstance(e.when, str) else None for e in flow.outgoing(sid)]
        if len(cases) > 1 and all(cases) and len({m[1] for m in cases}) == 1 and len({m[2] for m in cases}) == len(cases) and not {m[2] for m in cases} >= {"true", "false"}:
            out.append(f"after step '{sid}' nothing happens when {cases[0][1]} is none of {', '.join(m[2] for m in cases)}: the request "
                       "ends and nobody is asked. Add a way for everything else")
    return out


_IS_ONE_OF = re.compile(r"=\s*([\w.]+)\s*==\s*('[^']*'|\"[^\"]*\"|[\w.]+)\s*")


def topo_order(flow: Flow) -> list[str] | None:
    indeg = {s: 0 for s in flow.steps}
    for e in flow.edges:
        indeg[e.dst] += 1
    ready = sorted(s for s, d in indeg.items() if d == 0)
    order = []
    while ready:
        s = ready.pop(0)
        order.append(s)
        for e in flow.outgoing(s):
            indeg[e.dst] -= 1
            if indeg[e.dst] == 0:
                ready.append(e.dst)
    return order if len(order) == len(flow.steps) else None


def _path_avoiding(flow: Flow, target: str, blockers: set[str]) -> list[str] | None:
    """A path from any root to target that passes through none of blockers, or None."""
    for root in flow.roots():
        if root in blockers:
            continue
        stack = [(root, [root])]
        while stack:
            node, path = stack.pop()
            if node == target:
                return path
            for e in flow.outgoing(node):
                if e.dst not in blockers and e.dst not in path:
                    stack.append((e.dst, path + [e.dst]))
    return None
