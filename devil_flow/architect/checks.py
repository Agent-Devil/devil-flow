"""Design checks: the design rules that code can decide, on top of the engine's validator.

The model proposes; these checks decide. Every problem is one plain sentence that says what to change, because
it is sent back to the model for repair and shown to a person when repair fails.
"""
from __future__ import annotations

import json
import re

from .. import expr
from ..errors import FlowInvalid
from ..flow import Flow, advice, parse_flow, validate
from .company import Company, dig

PLACEHOLDER = re.compile(r"\b(TODO|TBD|FIXME|lorem ipsum)\b|example\.(com|org)|<[a-z_ ]+>|your[_-](api|token|url)", re.I)
GATE_OUTPUT = {"approved": True, "approvers": [], "rejected_by": None, "note": None, "decided_at": None}
MESSAGE_STEPS = {"notify.message": "to", "human.task": "assignee"}


# ----------------------------------------------------------------- reading expressions

def paths(src: str) -> list[tuple[str, tuple]]:
    """Every value an expression reads, as (root, fields): 'trigger.a.b' -> ('trigger', ('a', 'b'))."""
    out: list[tuple[str, tuple]] = []

    def walk(n):
        fields = []
        cur = n
        while type(cur) is expr.Attr:
            fields.insert(0, cur.name)
            cur = cur.obj
        if type(cur) is expr.Name:
            out.append((cur.name, tuple(fields)))
            return
        if cur is not n:
            walk(cur)
            return
        for child in _children(n):
            walk(child)

    walk(expr.parse(src))
    return out


def _children(n) -> list:
    t = type(n)
    if t is expr.Index:
        return [n.obj, n.key]
    if t is expr.Call:
        return n.args
    if t is expr.ListLit:
        return n.items
    if t is expr.Unary:
        return [n.arg]
    if t is expr.Binary:
        return [n.left, n.right]
    return []


def _reads(value) -> set[tuple[str, tuple]]:
    out = set()
    for src in expr.expressions_in(value):
        try:
            out.update(paths(src))
        except expr.ExprError:
            pass  # the engine's validator reports the syntax error
    return out


def _is_expr(v) -> bool:
    return isinstance(v, str) and (v.startswith("=") or "{{" in v)


def _requires_approval(when, gate: str) -> bool:
    """True when an edge is taken only if the gate approved: '=gate.approved', alone or joined with 'and'."""
    if not (isinstance(when, str) and when.startswith("=")):
        return False
    try:
        node = expr.parse(when[1:])
    except expr.ExprError:
        return False

    def ok(n):
        if type(n) is expr.Binary and n.op == "and":
            return ok(n.left) or ok(n.right)
        return type(n) is expr.Attr and n.name == "approved" and type(n.obj) is expr.Name and n.obj.name == gate

    return ok(node)


# ----------------------------------------------------------------- which connected action a step uses

def action_for(step, company: Company) -> tuple[str | None, str | None]:
    """(action name, problem) for a step that reaches another system."""
    candidates = {n: a for n, a in company.actions.items() if a["step"] == step.type}
    if not candidates:
        return None, (f"step '{step.id}': no connected system offers '{step.type}'; if the job needs one, "
                      "report it as missing")
    st = company.registry.get(step.type)
    if st.connector != "http":
        # several actions can share one step type; assume the strictest
        return sorted(candidates, key=lambda n: (not candidates[n]["needs_approval"], n))[0], None
    url = step.params.get("url")
    for name, a in candidates.items():
        path = re.escape("config." + a["url"])
        if isinstance(url, str) and (re.fullmatch(rf"=\s*{path}\s*", url)
                                     or re.fullmatch(rf"\{{\{{\s*{path}\s*\}}\}}([/?].*)?", url, re.S)):
            return name, None
    return None, (f"step '{step.id}': url must be the url_param of a connected action for {step.type} "
                  f"({', '.join('=config.' + a['url'] for a in candidates.values())}), optionally as a "
                  "{{ }} template followed by ?query or /path; no other address may be used")


# ----------------------------------------------------------------- the checks

class Report:
    def __init__(self):
        self.problems: list[str] = []
        self.unchecked: list[str] = []
        self.actions: dict[str, str] = {}   # step id -> connected action it uses
        self.gated: set[str] = set()        # step ids that must never run without approval


def check(doc: dict, company: Company, trigger: dict, person_enters: dict) -> Report:
    """trigger: an example of what starts the flow. person_enters: {human step id: example of what they fill in}."""
    r = Report()
    try:
        validate(doc, company.registry)
    except FlowInvalid as e:
        r.problems.extend(e.problems)
    except Exception as e:  # noqa: BLE001 - a malformed draft can break the validator itself
        r.problems.append(f"the flow is malformed: {type(e).__name__}: {e}")
        return r
    flow = parse_flow(doc)
    if any(e.src not in flow.steps or e.dst not in flow.steps for e in flow.edges):
        return r

    if not flow.case_key:
        r.problems.append("case_key is missing: say which trigger field makes two triggers the same case")
    if set(flow.config) - {"settings"}:
        r.problems.append("the flow's own config may only contain 'settings'; people and systems come from the company")

    for sid, step in flow.steps.items():
        st = company.registry.get(step.type)
        if st is None:
            continue
        _check_text(step, r)
        _check_people(step, company, r)
        if st.connector is not None:
            name, problem = action_for(step, company)
            if problem:
                r.problems.append(problem)
                if st.side_effect in ("write", "money"):
                    r.gated.add(sid)
                continue
            r.actions[sid] = name
            _check_action(step, company.actions[name], name, r)
            if company.actions[name]["needs_approval"]:
                r.gated.add(sid)
        elif st.side_effect == "money":
            r.gated.add(sid)
        if step.type == "notify.message" and step.params.get("to") not in company.people:
            r.gated.add(sid)

    _check_reads(flow, company, trigger, person_enters, r)
    for sid in sorted(r.gated):
        _check_gated(flow, sid, r)
    r.unchecked += [a[0].upper() + a[1:] + "." for a in advice(flow, company.registry)]
    return r


def _check_text(step, r: Report):
    text = json.dumps(step.params, ensure_ascii=False)
    m = PLACEHOLDER.search(text)
    if m:
        r.problems.append(f"step '{step.id}': contains the placeholder '{m.group(0)}'; use real values or ask for them")


def _check_people(step, company: Company, r: Report):
    known = ", ".join(sorted(company.people))
    p = step.params
    ch = p.get("channel")
    if ch is not None and ch not in company.channels:
        r.problems.append(f"step '{step.id}': channel must be one of {company.channels}")
    if step.type == "approval.gate":
        policy = p.get("policy")
        if not isinstance(policy, dict):
            r.problems.append(f"step '{step.id}': policy must be written out, not computed")
            return
        ids = list(p.get("escalate_to") or []) if isinstance(p.get("escalate_to") or [], list) else ["?"]
        for b in policy.get("bands") or []:
            who = b.get("approvers") if isinstance(b, dict) else None
            ids += who if isinstance(who, list) else ["?"]
        for pid in ids:
            if pid not in company.people:
                r.problems.append(f"step '{step.id}': approver '{pid}' is not a known person ({known})")
    field = MESSAGE_STEPS.get(step.type)
    who = p.get(field) if field else None
    if who is None or who in company.people:
        return
    if step.type == "human.task" or not _is_expr(who):
        r.problems.append(f"step '{step.id}': {field} '{who}' is not a known person ({known})")


def _check_action(step, act: dict, name: str, r: Report):
    st_params = step.params
    if act["step"].startswith("http."):
        if st_params.get("auth_secret") != act.get("secret"):
            want = f"must be '{act['secret']}'" if act.get("secret") else "must be left out"
            r.problems.append(f"step '{step.id}': auth_secret {want} for {name}")
        if st_params.get("auth_as") != act.get("secret_as"):
            want = f"must be '{act['secret_as']}'" if act.get("secret_as") else "must be left out"
            r.problems.append(f"step '{step.id}': auth_as {want} for {name}")
        if st_params.get("headers"):
            r.problems.append(f"step '{step.id}': custom headers are not allowed in a draft")
        body, sends = st_params.get("json"), act.get("sends")
        if sends and body is not None:
            if not isinstance(body, dict):
                r.problems.append(f"step '{step.id}': json must be an object with the fields {sends}")
            elif set(body) - set(sends):
                r.problems.append(f"step '{step.id}': {name} does not accept {sorted(set(body) - set(sends))}; "
                                  f"it accepts {sends}")
        elif body is not None:
            r.unchecked.append(f"The fields {act['system']} accepts are not on record, so check step '{step.id}'.")
    if act.get("returns") is None and act["step"] == "http.get":
        r.unchecked.append(f"No sample answer from {act['system']} is on record, so the fields read from step "
                           f"'{step.id}' are a guess.")


def _example_output(flow: Flow, sid: str, company: Company, person_enters: dict, r: Report):
    """An example of what a step outputs, or None when unknown."""
    step = flow.steps[sid]
    if step.type == "core.set":
        return {k: None for k in step.params}
    if step.type == "approval.gate":
        return GATE_OUTPUT
    if step.type == "core.claim_keys":
        return {"claimed": []}
    if step.type == "human.task":
        return person_enters.get(sid) or {}
    act = company.actions.get(r.actions.get(sid, ""))
    if act and act.get("returns") is not None:
        ret = act["returns"]
        return {"status": 200, "json": ret, "text": None} if act["step"].startswith("http.") else ret
    return None


def _check_reads(flow: Flow, company: Company, trigger: dict, person_enters: dict, r: Report):
    outputs = {sid: _example_output(flow, sid, company, person_enters, r) for sid in flow.steps}
    places = [("case_key", flow.case_key)]
    places += [(f"step '{sid}'", s.params) for sid, s in flow.steps.items()]
    places += [(f"edge {e.src}->{e.dst}", e.when) for e in flow.edges]
    seen = set()
    for where, value in places:
        for root, fields in sorted(_reads(value)):
            if (where, root, fields) in seen:
                continue
            seen.add((where, root, fields))
            dotted = ".".join((root,) + fields)
            if root == "config":
                _check_config_read(where, fields, dotted, flow, company, r)
            elif root == "trigger":
                bad = _missing_field(trigger, fields)
                if bad:
                    r.problems.append(f"{where}: reads {dotted}, but trigger_fields has no '{bad}'")
            elif root in outputs and outputs[root] is not None:
                bad = _missing_field(outputs[root], fields)
                if bad:
                    hint = "; list it in person_enters" if flow.steps[root].type == "human.task" else ""
                    r.problems.append(f"{where}: reads {dotted}, but step '{root}' does not output '{bad}'{hint}")


def _missing_field(example, fields: tuple) -> str | None:
    for f in fields:
        if not isinstance(example, dict):
            return None  # an unknown or plain value: nothing more to compare with
        if f not in example:
            return f
        example = example[f]
    return None


def _check_config_read(where, fields, dotted, flow: Flow, company: Company, r: Report):
    if not fields or fields[0] == "people":
        r.problems.append(f"{where}: may not read {dotted}; name the exact config value it needs")
    elif fields[0] == "settings":
        if dig(flow.config, ".".join(fields)) is None:
            r.problems.append(f"{where}: reads {dotted}, which is not in the flow's config.settings")
    else:
        path = ".".join(fields)
        if path not in {a.get("url") for a in company.actions.values()} and dig(company.config, path) is None:
            r.problems.append(f"{where}: reads {dotted}, which the company profile does not have")


def _check_gated(flow: Flow, sid: str, r: Report):
    """Every way to reach this step must cross an approval, and the approver must have seen what it sends."""
    approvals = {(e.src, e.dst) for e in flow.edges
                 if flow.steps[e.src].type == "approval.gate" and _requires_approval(e.when, e.src)}
    # walk back from the step; stop at each approval crossed
    nearest: set[str] = set()
    seen, stack = {sid}, [(sid, [sid])]
    while stack:
        node, path = stack.pop()
        incoming = flow.incoming(node)
        if not incoming:
            r.problems.append(f"step '{sid}' changes something outside or messages someone outside, but can run without "
                              f"approval: {' -> '.join(reversed(path))}. Put an approval.gate before it and use "
                              "when '=<gate>.approved' on the edge leaving the gate")
            return
        for e in incoming:
            if (e.src, e.dst) in approvals:
                nearest.add(e.src)
            elif e.src not in seen:
                seen.add(e.src)
                stack.append((e.src, path + [e.src]))

    sent = {(root, f) for root, f in _reads(flow.steps[sid].params) if root not in ("config", "case")}
    for gate in sorted(nearest):
        shown = _reads({k: flow.steps[gate].params.get(k) for k in ("message", "facts")})
        hidden = sorted(".".join((root,) + f) for root, f in sent
                        if root != gate and not any(root == sr and f[:len(sf)] == sf for sr, sf in shown))
        if hidden:
            r.problems.append(f"step '{sid}' uses {', '.join(hidden)}, which the approver of '{gate}' is not shown; "
                              f"add it to the gate's facts or message")
