"""Rows kept as files (steps/table_files.py), in a client's folder and in a pretend S3 bucket (moto, on this computer).
Nothing here reaches AWS."""
import json
import os
import threading

import pytest

pytest.importorskip("deltalake")

from devil_flow import FlowInvalid
from devil_flow.errors import TransientError
from devil_flow.practice import PracticeServer
from devil_flow.steps import table_files

FLOWS = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "flows")
PEOPLE = {"ops": {"address": "+910000000015", "channel": "console"}}


@pytest.fixture
def folder(tmp_path, monkeypatch):
    monkeypatch.setenv("DEVIL_FLOW_FILES_DIR", str(tmp_path))
    return tmp_path


@pytest.fixture(scope="module")
def s3():
    pytest.importorskip("moto")
    import boto3
    from moto.server import ThreadedMotoServer

    srv = ThreadedMotoServer(ip_address="127.0.0.1", port=0)
    srv.start()
    url = "http://%s:%s" % srv.get_host_and_port()
    client = boto3.client("s3", endpoint_url=url, region_name="ap-south-1", aws_access_key_id="practice-key", aws_secret_access_key="practice-secret")
    client.create_bucket(Bucket="acme-data", CreateBucketConfiguration={"LocationConstraint": "ap-south-1"})
    yield url
    srv.stop()


def stored(path, options=None):
    from deltalake import DeltaTable
    rows = DeltaTable(str(path), storage_options=options).to_pyarrow_dataset().to_table().to_pylist()
    return sorted(rows, key=lambda r: str(r["id"]))


class Saver:
    """One-step flows, a new case for every batch."""

    def __init__(self, engine):
        self.engine, self.n = engine, 0

    def __call__(self, rows, tenant="acme", **params):
        self.n += 1
        fid, _ = self.engine.publish({"flow": "save", "case_key": "=trigger.n", "steps": {"save": {
            "type": "storage.table", "params": {"url": "lake", "table": "orders", "key": "id", "rows": "=trigger.rows", **params}}}, "edges": []})
        cid, _ = self.engine.start_case(fid, {"n": self.n, "rows": rows}, tenant=tenant)
        self.engine.run_until_idle()
        self.case = cid
        status = self.engine.case(cid)["status"]
        return self.engine.state(cid).outputs["save"] if status == "completed" else status

    def why(self):
        return [e["data"] for e in self.engine.journal(self.case) if e["kind"] in ("step_failed", "step_retry_scheduled")][-1]


@pytest.fixture
def save(engine):
    return Saver(engine)


def test_a_changed_order_is_replaced_and_a_repeat_is_not_doubled(save, folder):
    assert save([{"id": "a", "total": 10}, {"id": "b", "total": 20}])["saved"] == 2
    save([{"id": "b", "total": 25}, {"id": "c", "total": 30}])
    save([{"id": "b", "total": 25}, {"id": "c", "total": 30}])
    assert stored(folder / "acme/lake/orders") == [
        {"id": "a", "total": 10}, {"id": "b", "total": 25}, {"id": "c", "total": 30}]


def test_the_same_order_twice_in_one_batch_is_stored_once(save, folder):
    out = save([{"id": "a", "total": 1}, {"id": "a", "total": 2}])
    assert (out["received"], out["repeated"], out["saved"]) == (2, 1, 1)
    assert stored(folder / "acme/lake/orders") == [{"id": "a", "total": 2}]
    save([{"id": "a", "total": 9, "at": "2026-12-22T11:00Z"}, {"id": "a", "total": 8, "at": "2026-12-22T12:00+05:30"}], newest_by="at")
    assert stored(folder / "acme/lake/orders")[0]["total"] == 9


def test_old_values_do_not_come_back(save, folder):
    row = lambda total, at: {"Order Id": "a", "id": "a", "total": total, "updatedAt": at}  # noqa: E731
    save([row(2, "2026-12-22T12:00:00+05:30")], newest_by="updatedAt")
    assert save([row(1, "2026-12-22T06:00:00+00:00")], newest_by="updatedAt")["older_left_out"] == 1  # 11:30 in India
    assert stored(folder / "acme/lake/orders")[0]["total"] == 2
    assert save([row(3, "2026-12-22T07:00:00Z")], newest_by="updatedAt")["saved"] == 1  # 12:30 in India
    assert save([row(4, None)], newest_by="updatedAt")["older_left_out"] == 1
    assert stored(folder / "acme/lake/orders")[0]["total"] == 3
    save([{"id": "n", "v": 5}], table="counted", newest_by="v")
    assert save([{"id": "n", "v": 4}, {"id": "m", "v": 1}], table="counted", newest_by="v")["saved"] == 1
    assert save([{"id": "n", "v": "soon"}], table="counted", newest_by="v") == "needs_human"


def test_new_fields_are_added_and_lists_stay_in_the_row(save, folder):
    save([{"id": "a", "total": 1}])
    save([{"id": "b", "total": 2, "city": "పుణె", "items": [{"sku": "tea", "qty": 2}]}])
    a, b = stored(folder / "acme/lake/orders")
    assert a["city"] is None and b["city"] == "పుణె" and json.loads(b["items"]) == [{"sku": "tea", "qty": 2}]
    assert sorted(os.listdir(folder / "acme/lake"))[-1] == "orders"  # no second table for the items


def test_wrong_rows_go_to_a_person_and_change_nothing(save, folder):
    save([{"id": "a", "total": 1.5}])
    assert save([{"id": "b", "total": 2.0}, {"id": "a", "total": "twelve"}]) == "needs_human"
    assert "total" in save.why()["error"]
    assert save([{"id": "b", "total": 2.0}, {"total": 3.0}]) == "needs_human"
    assert "row 2 has no id" in save.why()["error"]
    assert stored(folder / "acme/lake/orders") == [{"id": "a", "total": 1.5}]
    assert save([])["saved"] == 0


def test_a_price_that_starts_whole_can_get_parts_later(save, folder):
    save([{"id": "a", "total": 100}], columns={"total": "number"})
    save([{"id": "b", "total": 99.5}], columns={"total": "number"})
    assert [r["total"] for r in stored(folder / "acme/lake/orders")] == [100.0, 99.5]
    with pytest.raises(FlowInvalid, match="columns.total"):
        save([{"id": "a"}], columns={"total": "money"})


def test_a_client_cannot_write_outside_its_folder(save, folder, monkeypatch):
    save([{"id": "a"}], tenant="acme")
    for url in ("../acme/lake", "/etc/lake", str(folder / "acme" / "lake")):
        assert save([{"id": "x"}], tenant="other", url=url) == "blocked" or "own folder" in json.dumps(save.why())
    for url in ("file:///tmp/lake", "gs://bucket/x", "s3://acme-data/x"):  # the last one without keys
        assert save([{"id": "x"}], tenant="other", url=url) == "blocked"
    assert stored(folder / "acme/lake/orders") == [{"id": "a"}]
    monkeypatch.delenv("DEVIL_FLOW_FILES_DIR")
    assert save([{"id": "x"}]) != "completed" and not os.path.exists("lake")


def test_without_the_extra_install_it_says_so(save, folder, monkeypatch):
    monkeypatch.setitem(__import__("sys").modules, "deltalake", None)
    assert save([{"id": "a"}]) == "blocked"
    assert "devil-flow[files]" in save.why()["error"]


def test_what_cannot_be_kept_rightly_goes_to_a_person_at_once(save, folder):
    save([{"id": "a", "total": 1.5, "at": "2026-12-24T10:00Z"}], newest_by="at")
    for rows, words, extra in (
            ([{"id": "b", "orderId": 1, "OrderID": 2}], "one column", {}),
            ([{"id": "b", "order id": 1, "order_id": 2}], "one column", {}),
            ([{"id": "b", "Total": 2.0}], "one column", {}),  # beside the stored total
            ([{"id": "b", "n": 2**70}], "too big", {}),
            ([{"id": "b", "n": 1}, {"id": "c", "n": "x"}], "another kind", {}),
            ([{"id": 7}], "another kind", {}),  # stored ids are text: 7 and "7" would be two orders
            ([{"id": "b", "at": "24/12/2026"}, {"id": "c", "at": "01/01/2027"}], "must be a time", {"newest_by": "at"}),
            ([{"id": "b", "at": "2026-12-24T10:00Z"}, {"id": "c", "at": 5}], "must be a time", {"newest_by": "at"}),
            ([{"id": "b", "at": float("nan")}], "must be a time", {"newest_by": "at"}),
            ([{"id": "b", "total": 2.0}], "no row has updated_at", {"newest_by": "updated_at"})):
        assert save(rows, **extra) == "needs_human", rows
        assert words in save.why()["error"] and save.why()["kind"] == "data", save.why()
    assert [r["id"] for r in stored(folder / "acme/lake/orders")] == ["a"]


def test_two_names_that_only_look_alike_are_both_kept(save, folder):
    save([{"id": "a", "orderId": 1, "order_id": 2, "ordre – é": 3}])
    assert stored(folder / "acme/lake/orders") == [{"id": "a", "orderId": 1, "order_id": 2, "ordre_–_é": 3}]


def test_a_field_left_out_is_emptied(save, folder):
    save([{"id": "a", "total": 1.0, "city": "Pune"}])
    save([{"id": "a", "total": 2.0}])
    assert stored(folder / "acme/lake/orders") == [{"id": "a", "total": 2.0, "city": None}]


def test_two_savers_at_once_lose_nothing(store, folder):
    import threading as t
    from types import SimpleNamespace
    step, errors, shared = table_files.TableFilesStep(), [], {}

    def go(i):
        ctx = SimpleNamespace(tenant="acme", memory=shared, effect=lambda n, fn, resend_safe: fn("k"))
        try:
            step.run(ctx, {"url": "lake", "table": "orders", "key": "id", "rows": [{"id": f"r{i}"}, {"id": "same", "by": i}]})
        except Exception as e:  # noqa: BLE001
            errors.append(e)

    ts = [t.Thread(target=go, args=(i,)) for i in range(4)]
    [x.start() for x in ts]
    [x.join() for x in ts]
    assert not errors
    assert [r["id"] for r in stored(folder / "acme/lake/orders")] == ["r0", "r1", "r2", "r3", "same"]


def _first_save(args):
    """In a process of its own, as on a second server: no lock shared with the others."""
    from types import SimpleNamespace
    s3, place, i = args
    ctx = SimpleNamespace(tenant="acme", memory={}, effect=lambda n, fn, resend_safe: fn("k"), secret=lambda n, place: "practice")
    p = {"url": place, "table": "orders", "key": "id", "rows": [{"id": f"r{i}"}, {"id": "same", "by": i}], "region": "ap-south-1",
         "endpoint_url": s3, "access_key_secret": "a", "secret_key_secret": "b"}
    for _ in range(8):  # the engine tries again after a clash
        try:
            return table_files.TableFilesStep().run(ctx, p)["saved"]
        except TransientError:
            continue


def _newest(args):
    from types import SimpleNamespace
    s3, place, i = args
    ctx = SimpleNamespace(tenant="acme", memory={}, effect=lambda n, fn, resend_safe: fn("k"), secret=lambda n, place: "practice")
    p = {"url": place, "table": "orders", "key": "id", "newest_by": "at", "region": "ap-south-1", "endpoint_url": s3,
         "rows": [{"id": "same", "at": i}, {"id": f"r{i}", "at": i}], "access_key_secret": "a", "secret_key_secret": "b"}
    for _ in range(5):
        try:
            return table_files.TableFilesStep().run(ctx, p)["received"]
        except TransientError:
            continue


def test_the_newest_wins_when_servers_save_at_once(s3):
    import multiprocessing
    with multiprocessing.get_context("spawn").Pool(4) as pool:
        for n in range(10):  # a new table each time, so the making of it is tried too
            place = f"s3://acme-data/newest-{n}"
            assert pool.map(_newest, [(s3, place, i) for i in (4, 3, 2, 1)], chunksize=1) == [2] * 4
            rows = stored(place + "/orders", options(s3))
            assert [(r["id"], r["at"]) for r in rows] == [("r1", 1), ("r2", 2), ("r3", 3), ("r4", 4), ("same", 4)]


def test_two_servers_making_the_same_new_table_double_nothing(s3):
    import multiprocessing
    with multiprocessing.get_context("spawn").Pool(3) as pool:
        for n in range(2):
            place = f"s3://acme-data/both-{n}"
            assert pool.map(_first_save, [(s3, place, i) for i in range(3)]) == [2, 2, 2]
            assert [r["id"] for r in stored(place + "/orders", options(s3))] == ["r0", "r1", "r2", "same"]


# ---------------------------------------------------------------------- the whole flow, into the pretend S3

@pytest.fixture
def world():
    srv = PracticeServer().start()
    yield srv
    srv.stop()


def options(s3):
    return {"AWS_ACCESS_KEY_ID": "practice-key", "AWS_SECRET_ACCESS_KEY": "practice-secret", "AWS_REGION": "ap-south-1",
            "AWS_ENDPOINT_URL": s3, "AWS_ALLOW_HTTP": "true"}


def bucket_names(s3):
    import boto3
    c = boto3.client("s3", endpoint_url=s3, region_name="ap-south-1", aws_access_key_id="practice-key", aws_secret_access_key="practice-secret")
    return [b["Name"] for b in c.list_buckets()["Buckets"]]


def start(engine, world, s3, window, bucket="acme-data", **lake):
    with open(os.path.join(FLOWS, "data_sync_files.json"), encoding="utf-8") as fh:
        fid, _ = engine.publish(json.load(fh))
    trig = {"window": window, "since": "2026-12-22T10:00", "until": "2026-12-22T11:00"}
    cfg = {"people": PEOPLE, **world.config(), "lake": {"url": f"s3://{bucket}/{engine.store.__class__.__name__}-{window}"[:60],
                                                        "region": "ap-south-1", "endpoint_url": s3, **lake}}
    cid, _ = engine.start_case(fid, trig, tenant="acme", config=cfg)
    engine.run_until_idle()
    return cid, cfg["lake"]["url"], world.world.orders(trig["since"], trig["until"])


def keys(engine):
    for name, value in (("shop_token", "shop-value"), ("aws_access_key", "practice-key"), ("aws_secret_key", "practice-secret")):
        engine.secrets.put("acme", name, value)


def test_a_busy_hour_ends_up_in_s3_to_the_last_page(engine, world, s3, monkeypatch):
    keys(engine)
    monkeypatch.setattr(world.world, "orders", lambda since, until: [{"id": f"ORD-{i:04d}", "total": 10.0} for i in range(130)])
    cid, url, _ = start(engine, world, s3, "busy")
    assert engine.case(cid)["status"] == "completed" and len(stored(url + "/orders", options(s3))) == 130


def test_the_shops_orders_end_up_in_s3_once(engine, world, s3):
    keys(engine)
    cid, url, orders = start(engine, world, s3, "ten")
    assert engine.case(cid)["status"] == "completed"
    again, _, _ = start(engine, world, s3, "ten-again", url=url)  # the same hours under another name
    assert engine.case(again)["status"] == "completed"
    rows = stored(url + "/orders", options(s3))
    assert [(r["id"], r["total"]) for r in rows] == sorted((o["id"], o["total"]) for o in orders)
    record = json.dumps([e["data"] for c in (cid, again) for e in engine.journal(c)], default=str)
    assert "practice-secret" not in record and "practice-key" not in record


def test_storage_that_is_down_is_tried_again(engine, world, s3, clock):
    keys(engine)
    cid, url, orders = start(engine, world, s3, "down", endpoint_url="http://127.0.0.1:9")
    assert engine.case(cid)["status"] == "running"
    assert [e for e in engine.journal(cid) if e["kind"] == "step_retry_scheduled"]


def test_a_bucket_that_is_not_there_stops_for_us(engine, world, s3):
    keys(engine)
    cid, _, _ = start(engine, world, s3, "nobucket", bucket="not-there")
    assert engine.case(cid)["status"] == "blocked"
    assert "not-there" not in str(bucket_names(s3))


def test_wrong_keys_stop_for_us(engine, world, s3):
    from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

    class No(BaseHTTPRequestHandler):
        def do_GET(self):  # AWS repeats the key it was given
            body = b"<Error><Code>InvalidAccessKeyId</Code><AWSAccessKeyId>practice-key</AWSAccessKeyId></Error>"
            self.send_response(403)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
        do_PUT = do_POST = do_GET

        def log_message(self, *a):
            pass

    srv = ThreadingHTTPServer(("127.0.0.1", 0), No)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    try:
        keys(engine)
        cid, _, _ = start(engine, world, s3, "nokey", endpoint_url=f"http://127.0.0.1:{srv.server_address[1]}")
    finally:
        srv.shutdown()
    assert engine.case(cid)["status"] == "blocked"
    record = json.dumps(engine.journal(cid), default=str)
    assert "does not let us in" in record and "InvalidAccessKeyId" in record and "practice-key" not in record


def test_numbers_sent_as_text_are_kept_as_numbers_when_asked(save, folder):
    kinds = {"columns": {"n": "whole number"}, "numbers": ["total"]}
    assert save([{"id": 1, "total": "10.50", "n": "9007199254740993", "sku": "007"}, {"id": 2, "total": "-3", "n": "4.00", "sku": "8"},
                 {"id": 3, "total": 7, "n": None, "sku": "9"}], **kinds)["saved"] == 3
    assert save([{"id": 4, "total": "0.00", "n": 5, "sku": "10"}], **kinds)["saved"] == 1
    rows = stored(folder / "acme" / "lake" / "orders")
    assert [(r["total"], r["n"]) for r in rows] == [(10.5, 9007199254740993), (-3.0, 4), (7.0, None), (0.0, 5)]
    assert rows[0]["sku"] == "007"  # nobody asked: text stays text


@pytest.mark.parametrize("bad", ["10,50", "nan", "inf", "1e999", "1e3", "9" * 400, "", " 5", "₹10", "1_000", "१०", "5\n", True])
def test_text_that_is_not_plainly_a_number_goes_to_a_person(save, folder, bad):
    assert save([{"id": 1, "total": "1.00"}, {"id": 2, "total": bad}], numbers=["total"]) == "needs_human"
    assert not (folder / "acme" / "lake" / "orders").exists()


def test_a_whole_number_column_refuses_parts_and_too_big(save, folder):
    for bad in ("4.5", str(2**63)):
        assert save([{"id": 1, "n": bad}], columns={"n": "whole number"}) == "needs_human"


def test_columns_goes_before_numbers(save, folder):
    assert save([{"id": 1, "total": "10.50"}], numbers=["total"], columns={"total": "text"})["saved"] == 1
    assert stored(folder / "acme" / "lake" / "orders")[0]["total"] == "10.50"
