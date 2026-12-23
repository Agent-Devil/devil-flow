"""What to ask a person for when they finish a task, read from the flow itself.

A `human.task` step does not list the answers it expects. The later steps show it: if one uses `call.outcome`,
the person who finishes `call` must give an outcome. So the screen can offer the right boxes for any flow.
"""
from __future__ import annotations

from . import expr

TOO_COMPLEX = None  # a later step uses the whole answer or something inside it, which a simple form cannot give


def _uses(src: str, step: str):
    """Yield (field, kind, optional) for each use of the step's output; field None when it is not a plain field."""
    found = []

    def walk(n, kind="text", optional=False):
        t = type(n)
        if t is expr.Name:
            if n.name == step:
                found.append((None, kind, optional))
        elif t is expr.Attr:
            if type(n.obj) is expr.Name and n.obj.name == step:
                found.append((n.name, kind, optional))
            else:
                walk(n.obj)  # step.a.b reaches here as step.a, which must then be an object
                if type(n.obj) is expr.Attr and type(n.obj.obj) is expr.Name and n.obj.obj.name == step:
                    found.append((None, kind, optional))
        elif t is expr.Index:
            before = len(found)
            walk(n.obj)
            if len(found) > before:
                found.append((None, kind, optional))
            walk(n.key)
        elif t is expr.Call:
            for a in n.args:
                walk(a, "text", optional or n.fn == "coalesce")
        elif t is expr.ListLit:
            for a in n.items:
                walk(a)
        elif t is expr.Unary:
            walk(n.arg, "yesno" if n.op == "not" else "number")
        elif t is expr.Binary:
            sides = (n.left, n.right)
            if n.op in ("and", "or"):
                k = "yesno"
            elif any(type(s) is expr.Lit and type(s.value) in (int, float) for s in sides):
                k = "number"
            elif any(type(s) is expr.Lit and type(s.value) is bool for s in sides):
                k = "yesno"
            else:
                k = "text"
            for s in sides:
                walk(s, k, optional)

    walk(expr.parse(src))
    return found


def fields(flow, step: str, data=None) -> list[dict] | None:
    """The boxes to show: [{name, kind, required, value}], or TOO_COMPLEX. `data` is what the person was sent with
    the task; an answer of the same name starts filled in with it, so they only change what is wrong."""
    data = data if isinstance(data, dict) else {}
    uses = []
    for s in flow.steps.values():
        for src in expr.expressions_in(s.params):
            uses += _uses(src, step)
    for e in flow.edges:
        if e.when is not None:
            src = e.when[1:] if isinstance(e.when, str) and e.when.startswith("=") else str(e.when)
            uses += [(f, "yesno" if k == "text" and type(expr.parse(src)) is expr.Attr else k, o) for f, k, o in _uses(src, step)]
    out: dict[str, dict] = {}
    for name, kind, optional in uses:
        if name is None:
            return TOO_COMPLEX
        f = out.setdefault(name, {"name": name, "kind": kind, "required": False, "value": data.get(name)})
        f["required"] = f["required"] or not optional
        if f["kind"] == "text":
            f["kind"] = kind
    for f in out.values():
        v = f["value"]
        if isinstance(v, (dict, list)):
            return TOO_COMPLEX
        if isinstance(v, bool):
            f["kind"] = "yesno"
        elif isinstance(v, (int, float)):
            f["kind"] = "number"
        elif f["kind"] == "yesno" and v is not None:
            f["value"] = None
    return list(out.values())
