import datetime as dt

import pytest

from devil_flow import expr


ENV = {"read": {"amounts": {"total": 33258.0, "cgst": 2536.65}, "lines": [{"q": 2}, {"q": 3}],
                "vendor": {"name": "Golconda Electricals"}, "needs_human": False},
       "trigger": {"path": "/x/BILL-1.pdf"}}


@pytest.mark.parametrize("src,want", [
    ("read.amounts.total", 33258.0),
    ("read.amounts.total > 50000", False),
    ("not read.needs_human and read.amounts.total < 50000", True),
    ("sum(pluck(read.lines, 'q'))", 5),
    ("read.lines[1].q * 10", 30),
    ("read.missing.deep.path", None),
    ("coalesce(read.missing, 'x')", "x"),
    ("'Bill from ' + read.vendor.name", "Bill from Golconda Electricals"),
    ("round(10 / 3, 2)", 3.33),
    ("format_inr(1234567.5)", "₹12,34,567.50"),
    ("gst_split(1000, 18, false)", {"cgst": 90.0, "sgst": 90.0, "igst": 0.0}),
    ("date_add('2026-06-11', 45)", "2026-07-26"),
    ("'Golconda' in read.vendor.name", True),
    ("2 not in [1, 3]", True),
    ("if(read.amounts.total > 10, 'big', 'small')", "big"),
    ("-read.amounts.cgst", -2536.65),
])
def test_evaluate(src, want):
    assert expr.evaluate(src, ENV) == want


def test_render_template_and_whole():
    assert expr.render("=read.amounts.total", ENV) == 33258.0
    assert expr.render("Total {{ format_inr(read.amounts.total) }}", ENV) == "Total ₹33,258.00"
    assert expr.render({"a": ["=trigger.path"]}, ENV) == {"a": ["/x/BILL-1.pdf"]}


def test_today_comes_from_engine_clock():
    now = dt.datetime(2026, 3, 1, tzinfo=dt.timezone.utc)
    assert expr.evaluate("today()", {}, now) == "2026-03-01"


@pytest.mark.parametrize("bad", ["__import__('os')", "open('x')", "a = 1", "1 +", "exec('x')"])
def test_rejects_unsafe_or_broken(bad):
    with pytest.raises(expr.ExprError):
        expr.evaluate(bad, ENV)


def test_attribute_access_never_reaches_python_objects():
    # dunder names are just missing dict keys: no Python attribute is ever read
    assert expr.evaluate("read.amounts.__class__", ENV) is None


def test_division_by_zero_is_an_expression_error():
    with pytest.raises(expr.ExprError):
        expr.evaluate("1 / 0", {})


def test_roots():
    assert expr.roots("read.a + gst.b > config.x") == {"read", "gst", "config"}


@pytest.mark.parametrize("typed, want", [
    ("+91 98480 12345", "+919848012345"), ("98480-12345", "+919848012345"), ("098480 12345", "+919848012345"),
    ("919848012345", "+919848012345"), ("0091 98480 12345", "+919848012345"), (9848012345, "+919848012345"),
    ("+1 415 555 0100", "+14155550100"), ("", ""), (None, ""), (" call the shop ", "call the shop"), ("12345", "12345"),
    ("98480 12345 / 98480 54321", "98480 12345 / 98480 54321")])
def test_phone_numbers_get_one_spelling(typed, want):
    assert expr.evaluate("phone(trigger.p)", {"trigger": {"p": typed}}) == want


def test_phone_takes_another_country():
    assert expr.evaluate("phone('55 1234 5678', '52')", {}) == "+525512345678"
    for free, want in (("1800 123 4567", "+9118001234567"), ("1860-500-1234", "+9118605001234"), ("+1 800 123 4567", "+18001234567"),
                       ("001 800 123 4567", "+18001234567"), ("1 415 555 0100", "+14155550100")):
        assert expr.evaluate(f"phone('{free}')", {}) == want  # India's free lines, not numbers in America
