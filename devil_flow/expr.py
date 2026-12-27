"""Safe expression language for Devil Flow.

Expressions map data between steps. They are deliberately small: field paths,
arithmetic, comparisons, boolean logic and a fixed list of functions. There are
no loops, no assignments, no attribute access on Python objects and no way to
call anything outside the function table below.

Two ways to use them inside a flow's params:

* A string that starts with ``=`` is one whole expression: ``"=read.amounts.total"``.
  The result keeps its type (number, list, dict ...).
* Any other string may contain ``{{ ... }}`` parts, which are evaluated and
  pasted in as text: ``"Bill {{ read.bill_no }} from {{ read.vendor.name }}"``.

Grammar, lowest precedence first::

    expr     := or
    or       := and ("or" and)*
    and      := not ("and" not)*
    not      := "not" not | compare
    compare  := add (("==" | "!=" | "<" | "<=" | ">" | ">=" | "in" | "not in") add)?
    add      := mul (("+" | "-") mul)*
    mul      := unary (("*" | "/" | "%") unary)*
    unary    := "-" unary | postfix
    postfix  := primary ("." NAME | "[" expr "]")*
    primary  := NUMBER | STRING | "true" | "false" | "null"
              | NAME "(" args ")"          (only names in FUNCTIONS)
              | NAME                       (a root: trigger, case, config, a step id)
              | "(" expr ")" | "[" list "]"
"""
from __future__ import annotations

import datetime as _dt
import math
import re
from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal
from typing import Any, Callable


class ExprError(Exception):
    """A syntax error, or an error while evaluating (division by zero, bad types)."""


# --------------------------------------------------------------------------- tokens

_TOKEN = re.compile(
    r"""
    (?P<ws>\s+)
  | (?P<num>\d+(?:\.\d+)?)
  | (?P<str>'(?:[^'\\]|\\.)*'|"(?:[^"\\]|\\.)*")
  | (?P<name>[A-Za-z_][A-Za-z0-9_]*)
  | (?P<op>==|!=|<=|>=|[-+*/%<>()\[\].,])
    """,
    re.VERBOSE,
)

KEYWORDS = {"and", "or", "not", "in", "true", "false", "null"}


@dataclass
class Tok:
    kind: str  # num, str, name, op, kw, end
    value: Any
    pos: int


def _unescape(body: str) -> str:
    return re.sub(r"\\(.)", lambda m: {"n": "\n", "t": "\t"}.get(m.group(1), m.group(1)), body)


def tokenize(src: str) -> list[Tok]:
    out: list[Tok] = []
    i = 0
    while i < len(src):
        m = _TOKEN.match(src, i)
        if not m:
            raise ExprError(f"unexpected character {src[i]!r} at {i} in {src!r}")
        kind = m.lastgroup
        text = m.group(kind)
        if kind == "num":
            out.append(Tok("num", float(text) if "." in text else int(text), i))
        elif kind == "str":
            out.append(Tok("str", _unescape(text[1:-1]), i))
        elif kind == "name":
            out.append(Tok("kw" if text in KEYWORDS else "name", text, i))
        elif kind == "op":
            out.append(Tok("op", text, i))
        i = m.end()
    out.append(Tok("end", None, len(src)))
    return out


# --------------------------------------------------------------------------- AST

@dataclass
class Lit:
    value: Any


@dataclass
class Name:
    name: str


@dataclass
class Attr:
    obj: Any
    name: str


@dataclass
class Index:
    obj: Any
    key: Any


@dataclass
class Call:
    fn: str
    args: list


@dataclass
class ListLit:
    items: list


@dataclass
class Unary:
    op: str
    arg: Any


@dataclass
class Binary:
    op: str
    left: Any
    right: Any


class _Parser:
    def __init__(self, src: str):
        self.src = src
        self.toks = tokenize(src)
        self.i = 0

    def peek(self) -> Tok:
        return self.toks[self.i]

    def next(self) -> Tok:
        t = self.toks[self.i]
        self.i += 1
        return t

    def accept(self, kind: str, value: Any = None) -> Tok | None:
        t = self.peek()
        if t.kind == kind and (value is None or t.value == value):
            self.i += 1
            return t
        return None

    def expect(self, kind: str, value: Any = None) -> Tok:
        t = self.accept(kind, value)
        if t is None:
            got = self.peek()
            want = value if value is not None else kind
            raise ExprError(f"expected {want!r} at {got.pos} in {self.src!r}, got {got.value!r}")
        return t

    def parse(self):
        node = self.or_()
        if self.peek().kind != "end":
            t = self.peek()
            raise ExprError(f"unexpected {t.value!r} at {t.pos} in {self.src!r}")
        return node

    def or_(self):
        node = self.and_()
        while self.accept("kw", "or"):
            node = Binary("or", node, self.and_())
        return node

    def and_(self):
        node = self.not_()
        while self.accept("kw", "and"):
            node = Binary("and", node, self.not_())
        return node

    def not_(self):
        if self.accept("kw", "not"):
            return Unary("not", self.not_())
        return self.compare()

    def compare(self):
        node = self.add()
        t = self.peek()
        if t.kind == "op" and t.value in ("==", "!=", "<", "<=", ">", ">="):
            self.next()
            return Binary(t.value, node, self.add())
        if self.accept("kw", "in"):
            return Binary("in", node, self.add())
        if t.kind == "kw" and t.value == "not" and self.toks[self.i + 1].value == "in":
            self.i += 2
            return Unary("not", Binary("in", node, self.add()))
        return node

    def add(self):
        node = self.mul()
        while True:
            t = self.peek()
            if t.kind == "op" and t.value in ("+", "-"):
                self.next()
                node = Binary(t.value, node, self.mul())
            else:
                return node

    def mul(self):
        node = self.unary()
        while True:
            t = self.peek()
            if t.kind == "op" and t.value in ("*", "/", "%"):
                self.next()
                node = Binary(t.value, node, self.unary())
            else:
                return node

    def unary(self):
        if self.accept("op", "-"):
            return Unary("-", self.unary())
        return self.postfix()

    def postfix(self):
        node = self.primary()
        while True:
            if self.accept("op", "."):
                node = Attr(node, self.expect("name").value)
            elif self.accept("op", "["):
                key = self.or_()
                self.expect("op", "]")
                node = Index(node, key)
            else:
                return node

    def primary(self):
        t = self.next()
        if t.kind in ("num", "str"):
            return Lit(t.value)
        if t.kind == "kw" and t.value in ("true", "false", "null"):
            return Lit({"true": True, "false": False, "null": None}[t.value])
        if t.kind == "op" and t.value == "(":
            node = self.or_()
            self.expect("op", ")")
            return node
        if t.kind == "op" and t.value == "[":
            items = []
            if not self.accept("op", "]"):
                items.append(self.or_())
                while self.accept("op", ","):
                    items.append(self.or_())
                self.expect("op", "]")
            return ListLit(items)
        if t.kind == "name":
            if self.accept("op", "("):
                if t.value not in FUNCTIONS:
                    raise ExprError(f"unknown function {t.value!r} in {self.src!r}")
                args = []
                if not self.accept("op", ")"):
                    args.append(self.or_())
                    while self.accept("op", ","):
                        args.append(self.or_())
                    self.expect("op", ")")
                return Call(t.value, args)
            return Name(t.value)
        raise ExprError(f"unexpected {t.value!r} at {t.pos} in {self.src!r}")


_CACHE: dict[str, Any] = {}


def parse(src: str):
    node = _CACHE.get(src)
    if node is None:
        node = _Parser(src).parse()
        if len(_CACHE) < 5000:
            _CACHE[src] = node
    return node


# --------------------------------------------------------------------------- functions

def _num(x):
    if x is None:
        return 0
    if isinstance(x, bool):
        return int(x)
    if isinstance(x, (int, float)):
        return x
    try:
        s = str(x).replace(",", "").replace("₹", "").strip()
        return float(s) if "." in s else int(s)
    except ValueError as e:
        raise ExprError(f"not a number: {x!r}") from e


def _round(x, places=2):
    q = Decimal(1).scaleb(-int(places))
    return float(Decimal(str(_num(x))).quantize(q, rounding=ROUND_HALF_UP))


def _format_inr(x):
    """Indian digit grouping: 1234567.5 -> '₹12,34,567.50'."""
    v = _round(x, 2)
    neg = v < 0
    whole, frac = f"{abs(v):.2f}".split(".")
    if len(whole) > 3:
        head, tail = whole[:-3], whole[-3:]
        parts = []
        while len(head) > 2:
            parts.insert(0, head[-2:])
            head = head[:-2]
        if head:
            parts.insert(0, head)
        whole = ",".join(parts + [tail])
    return f"{'-' if neg else ''}₹{whole}.{frac}"


def _date(x) -> _dt.date:
    if isinstance(x, _dt.date):
        return x
    try:
        return _dt.date.fromisoformat(str(x)[:10])
    except ValueError as e:
        raise ExprError(f"not a date (YYYY-MM-DD): {x!r}") from e


def _gst_split(amount, rate, inter_state=False):
    tax = _round(_num(amount) * _num(rate) / 100, 2)
    if inter_state:
        return {"cgst": 0.0, "sgst": 0.0, "igst": tax}
    half = _round(tax / 2, 2)
    return {"cgst": half, "sgst": half, "igst": 0.0}


def _get(obj, key, default=None):
    if isinstance(obj, dict):
        return obj.get(key, default)
    if isinstance(obj, list) and isinstance(key, int) and -len(obj) <= key < len(obj):
        return obj[key]
    return default


def _phone(x, country="91") -> str:
    """One spelling for one number: '98480 12345', '098480-12345' and '+91 98480 12345' all give '+919848012345'.
    country is added to ten-digit numbers. Text that cannot be a phone number comes back trimmed, as typed."""
    text = str(x or "").strip()
    digits = re.sub(r"[^0-9]", "", text)
    if not text.startswith("+"):
        international = digits.startswith("00")
        digits = digits.lstrip("0")
        if (len(digits) == 10 or str(country) == "91" and re.fullmatch(r"18[06]0\d{7}", digits)) and not international:  # 1800 and 1860: India's free lines
            digits = str(country) + digits
    return "+" + digits if 11 <= len(digits) <= 15 else text


FUNCTIONS: dict[str, Callable] = {
    "len": lambda x: len(x) if x is not None else 0,
    "sum": lambda xs: sum(_num(v) for v in (xs or [])),
    "min": lambda *a: min(a[0] if len(a) == 1 else a),
    "max": lambda *a: max(a[0] if len(a) == 1 else a),
    "abs": lambda x: abs(_num(x)),
    "round": _round,
    "round_inr": lambda x: _round(x, 2),
    "format_inr": _format_inr,
    "lower": lambda s: str(s or "").lower(),
    "upper": lambda s: str(s or "").upper(),
    "trim": lambda s: str(s or "").strip(),
    "phone": _phone,
    "contains": lambda a, b: (b in a) if a is not None else False,
    "startswith": lambda s, p: str(s or "").startswith(str(p)),
    "coalesce": lambda *a: next((v for v in a if v not in (None, "")), None),
    "if": lambda c, a, b=None: a if c else b,
    "str": lambda x: "" if x is None else str(x),
    "num": _num,
    "int": lambda x: int(_num(x)),
    "bool": bool,
    "pluck": lambda xs, f: [_get(x, f) for x in (xs or [])],
    "any": lambda xs: any(xs or []),
    "all": lambda xs: all(xs or []),
    "keys": lambda d: list((d or {}).keys()),
    "get": _get,
    "join": lambda xs, sep=", ": str(sep).join("" if x is None else str(x) for x in (xs or [])),
    "date_add": lambda d, days: (_date(d) + _dt.timedelta(days=int(_num(days)))).isoformat(),
    "days_between": lambda a, b: (_date(b) - _date(a)).days,
    "gst_split": _gst_split,
    # today() and now() are filled in from the engine clock at evaluation time
    "today": None,
    "now": None,
}


# --------------------------------------------------------------------------- evaluation

def _truthy(v) -> bool:
    return bool(v)


def _eval(node, env: dict, fns: dict):
    t = type(node)
    if t is Lit:
        return node.value
    if t is Name:
        return env.get(node.name)
    if t is Attr:
        obj = _eval(node.obj, env, fns)
        return obj.get(node.name) if isinstance(obj, dict) else None
    if t is Index:
        obj = _eval(node.obj, env, fns)
        key = _eval(node.key, env, fns)
        if isinstance(obj, dict):
            return obj.get(key)
        if isinstance(obj, (list, str)) and isinstance(key, int) and not isinstance(key, bool):
            return obj[key] if -len(obj) <= key < len(obj) else None
        return None
    if t is ListLit:
        return [_eval(x, env, fns) for x in node.items]
    if t is Call:
        fn = fns[node.fn]
        args = [_eval(a, env, fns) for a in node.args]
        try:
            return fn(*args)
        except ExprError:
            raise
        except Exception as e:  # noqa: BLE001 - turn any function error into an expression error
            raise ExprError(f"{node.fn}(): {e}") from e
    if t is Unary:
        v = _eval(node.arg, env, fns)
        if node.op == "not":
            return not _truthy(v)
        return -_num(v)
    if t is Binary:
        op = node.op
        if op == "and":
            left = _eval(node.left, env, fns)
            return _eval(node.right, env, fns) if _truthy(left) else left
        if op == "or":
            left = _eval(node.left, env, fns)
            return left if _truthy(left) else _eval(node.right, env, fns)
        a = _eval(node.left, env, fns)
        b = _eval(node.right, env, fns)
        try:
            if op == "+":
                if isinstance(a, str) or isinstance(b, str):
                    return ("" if a is None else str(a)) + ("" if b is None else str(b))
                if isinstance(a, list) and isinstance(b, list):
                    return a + b
                return _num(a) + _num(b)
            if op == "-":
                return _num(a) - _num(b)
            if op == "*":
                return _num(a) * _num(b)
            if op == "/":
                d = _num(b)
                if d == 0:
                    raise ExprError("division by zero")
                return _num(a) / d
            if op == "%":
                return math.fmod(_num(a), _num(b))
            if op == "==":
                return a == b
            if op == "!=":
                return a != b
            if op == "in":
                return a in b if b is not None else False
            if a is None or b is None:
                return False
            if op == "<":
                return a < b
            if op == "<=":
                return a <= b
            if op == ">":
                return a > b
            if op == ">=":
                return a >= b
        except TypeError as e:
            raise ExprError(f"cannot apply {op} to {a!r} and {b!r}") from e
    raise ExprError(f"bad node {node!r}")


def evaluate(src: str, env: dict, now: _dt.datetime | None = None):
    """Evaluate one expression (without the leading '=')."""
    now = now or _dt.datetime.now(_dt.timezone.utc)
    fns = dict(FUNCTIONS)
    fns["today"] = lambda: now.date().isoformat()
    fns["now"] = lambda: now.isoformat()
    return _eval(parse(src), env, fns)


_TEMPLATE = re.compile(r"\{\{(.*?)\}\}", re.S)


def render(value, env: dict, now: _dt.datetime | None = None):
    """Resolve a params value: '=expr' strings, '{{ }}' templates, and nested dicts/lists."""
    if isinstance(value, str):
        if value.startswith("="):
            return evaluate(value[1:], env, now)
        if "{{" in value:
            def sub(m):
                v = evaluate(m.group(1).strip(), env, now)
                return "" if v is None else (format(v, "g") if isinstance(v, float) else str(v))
            return _TEMPLATE.sub(sub, value)
        return value
    if isinstance(value, dict):
        return {k: render(v, env, now) for k, v in value.items()}
    if isinstance(value, list):
        return [render(v, env, now) for v in value]
    return value


# --------------------------------------------------------------------------- static analysis

def expressions_in(value) -> list[str]:
    """Every expression inside a params value, for the validator."""
    out: list[str] = []
    if isinstance(value, str):
        if value.startswith("="):
            out.append(value[1:])
        else:
            out.extend(m.group(1).strip() for m in _TEMPLATE.finditer(value))
    elif isinstance(value, dict):
        for v in value.values():
            out.extend(expressions_in(v))
    elif isinstance(value, list):
        for v in value:
            out.extend(expressions_in(v))
    return out


def roots(src: str) -> set[str]:
    """The root names an expression reads (trigger, config, step ids ...). Parses, so raises on bad syntax."""
    found: set[str] = set()

    def walk(n):
        t = type(n)
        if t is Name:
            found.add(n.name)
        elif t is Attr:
            walk(n.obj)
        elif t is Index:
            walk(n.obj)
            walk(n.key)
        elif t is Call:
            for a in n.args:
                walk(a)
        elif t is ListLit:
            for a in n.items:
                walk(a)
        elif t is Unary:
            walk(n.arg)
        elif t is Binary:
            walk(n.left)
            walk(n.right)

    walk(parse(src))
    return found
