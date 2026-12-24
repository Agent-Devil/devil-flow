"""The data sync against stand-ins that are as strict as Shopify and WooCommerce about names, keys and times."""
import base64
import json
import os
import re
from urllib.parse import parse_qs, urlsplit

import pytest
from test_first_flows import Runner, world  # noqa: F401 - world is a fixture
from test_outgoing import run, sites  # noqa: F401 - sites is a fixture

from devil_flow import demo
from devil_flow.schedule import EARLY, Timers

ISO = re.compile(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(Z|[+-]\d\d:\d\d)")  # WordPress refuses a time without seconds
SHOPIFY = {"auth_as": "X-Shopify-Access-Token: {key}", "query_names": {"since": "updated_at_min", "until": "updated_at_max"},
           "query_always": {"status": "any", "limit": 250}, "total": "total_price"}
WOO = {"auth_as": "basic", "query_names": {"since": "modified_after", "until": "modified_before"},
       "query_always": {"dates_are_gmt": True, "per_page": 100, "orderby": "id", "order": "asc"}, "list": "."}
KEYS = {"shopify": ("shpat_abc", "x-shopify-access-token", "shpat_abc"),
        "woo": ("ck_1:cs_2", "authorization", "Basic " + base64.b64encode(b"ck_1:cs_2").decode())}


def shop(kind, orders):
    """Answers like the real one: only its own names, its own key header, full times, and its own small page when not asked for more."""
    settings = {"shopify": SHOPIFY, "woo": WOO}[kind]
    since, until = settings["query_names"].values()
    _, header, key = KEYS[kind]

    def reply(path, headers):
        q = {k: v[0] for k, v in parse_qs(urlsplit(path).query).items()}
        if headers.get(header) != key:
            return 401, {}, b'{"errors": "Invalid API key or access token"}'
        page = int(q.pop("page", 1))
        if set(q) != {since, until, *settings["query_always"]}:
            return 400, {}, json.dumps({"message": f"unknown names {sorted(q)}"}).encode()
        if not all(ISO.fullmatch(q[k]) for k in (since, until)):
            return 400, {}, b'{"message": "Invalid date."}'
        if kind == "woo":  # its bounds leave out the moment itself
            rows, size = [o for o in orders if q[since] < o["at"] < q[until]], int(q.get("per_page", 10))
        else:
            rows, size = [o for o in orders if q[since] <= o["at"] <= q[until]], int(q.get("limit", 50))
        part, more = rows[(page - 1) * size:page * size], len(rows) > page * size
        link = {"Link": f'<{urlsplit(path).path}?{urlsplit(path).query.split("&page=")[0]}&page={page + 1}>; rel="next"'} if more else {}
        return 200, link, json.dumps({"orders": part} if kind == "shopify" else part).encode()
    return reply


def orders(kind, times):
    total = "total_price" if kind == "shopify" else "total"
    return [{"id": i, "at": at, total: "10.50"} for i, at in enumerate(times)]


@pytest.mark.parametrize("kind", ["shopify", "woo"])
def test_an_hourly_sync_from_a_shop_with_its_own_words(engine, clock, world, sites, kind):
    r = Runner(engine, clock, world)
    a, _ = sites
    # more than one page in the first hour, one order exactly on the hour, one after it
    have = orders(kind, [f"2026-01-01T00:{i % 60:02d}:{i // 60:02d}Z" for i in range(1, 301)] + ["2026-01-01T01:00:00Z", "2026-01-01T01:30:00Z"])
    settings = {"shopify": SHOPIFY, "woo": WOO}[kind]
    reply = shop(kind, have)
    a.reply = lambda path: reply(path, a.got[-1][2])
    engine.secrets.put(demo.TENANT, "shop_token", KEYS[kind][0])
    config = demo.config(world)
    config["shop"] = {"orders_url": a.url + "/orders.json", **settings}
    clock.t = 1767225600  # 2026-01-01T00:00:00Z
    Timers(engine).add(demo.TENANT, "data_sync", 60, config)
    for _ in range(3 * 6):
        clock.advance(600)
        engine.tick()
        engine.run_until_idle()
    assert {c["status"] for c in engine.cases()} == {"completed"}
    got = [o["id"] for o in r.world.tables["orders"]]
    assert sorted(got) == list(range(302))  # none missed at the turn of the hour, none twice
    first = min(engine.cases(), key=lambda c: c["created_at"])["case_id"]
    assert engine.state(first).outputs["batch"]["total"] >= 3150


def test_a_shop_that_answers_without_its_list_stops_the_case(engine, clock, world, sites):
    r = Runner(engine, clock, world)
    a, _ = sites
    a.reply = lambda path: (200, {}, b'{"code": "rest_no_route"}')
    config = demo.config(world)
    config["shop"] = {"orders_url": a.url + "/orders", **WOO}
    cid, _ = engine.start_case("data_sync", {"window": "w", "since": "2026-01-01T00:00:00Z", "until": "2026-01-01T01:00:00Z"},
                               tenant=demo.TENANT, config=config)
    engine.secrets.put(demo.TENANT, "shop_token", "a:b")
    r.run()
    assert "orders" not in r.world.tables
    assert engine.case(cid)["status"] == "needs_human"


def test_names_and_fixed_values_of_a_question(engine, sites):
    a, _ = sites
    a.reply = lambda path: (200, {}, b'[{"id": 1}]')
    cid = run(engine, "http.get", {"url": a.url + "/x", "query": {"since": "s", "until": "u", "page_size": 5, "none": None},
                                   "query_names": {"since": "from", "until": None}, "query_always": {"page_size": 100, "gmt": True, "old": False},
                                   "pages": {"list": ".", "as_list": "rows"}})
    assert parse_qs(urlsplit(a.got[0][1]).query) == {"from": ["s"], "page_size": ["5"], "gmt": ["true"], "old": ["false"]}
    assert engine.state(cid).outputs["s"]["json"] == {"rows": [{"id": 1}]}


def test_the_time_given_to_a_flow():
    from devil_flow.schedule import stamp
    assert stamp(0) == "1970-01-01T00:00Z" and ISO.fullmatch(stamp(0, True)) and EARLY > 60


def test_settings_most_shops_leave_empty_are_not_brought_up(engine, world):
    from devil_flow.ready import Check
    demo.prepare(engine)
    eng = engine.for_tenant(demo.TENANT)
    found = " ".join(t for _, t in Check(eng, eng.flow("data_sync"), demo.config(world)).run())
    assert "query_names" not in found and "auth_as" not in found and "config.shop.list" not in found


@pytest.mark.parametrize("kind", ["shopify", "woo"])
def test_amounts_sent_as_text_become_numbers_in_the_files(engine, world, sites, tmp_path, monkeypatch, kind):
    deltalake = pytest.importorskip("deltalake")
    monkeypatch.setenv("DEVIL_FLOW_FILES_DIR", str(tmp_path))
    a, _ = sites
    settings = {"shopify": SHOPIFY, "woo": WOO}[kind]
    have = [{**o, "total_tax": "1.25", "phone": "0987"} for o in orders(kind, ["2026-01-01T00:10:00Z", "2026-01-01T00:20:00Z"])]
    reply = shop(kind, have)
    a.reply = lambda path: reply(path, a.got[-1][2])
    engine.secrets.put(demo.TENANT, "shop_token", KEYS[kind][0])
    with open(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "flows", "data_sync_files.json"), encoding="utf-8") as fh:
        fid, _ = engine.publish(json.load(fh))
    config = {**demo.config(world), "shop": {"orders_url": a.url + "/orders", **settings}, "lake": {"url": "lake", "columns": {"total_tax": "number"}}}
    cid, _ = engine.start_case(fid, {"window": "w", "since": "2026-01-01T00:00:00Z", "until": "2026-01-01T01:00:00Z"},
                               tenant=demo.TENANT, config=config)
    engine.run_until_idle()
    assert engine.case(cid)["status"] == "completed"
    rows = deltalake.DeltaTable(str(tmp_path / demo.TENANT / "lake" / "orders")).to_pyarrow_dataset().to_table().to_pylist()
    amount = settings.get("total", "total")
    assert sorted((r["id"], r[amount], r["total_tax"], r["phone"]) for r in rows) == [(0, 10.5, 1.25, "0987"), (1, 10.5, 1.25, "0987")]
