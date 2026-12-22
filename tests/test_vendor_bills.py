"""End to end: the vendor-bills flow on the Reader's 50 synthetic test bills.

Skipped unless the Reader demo is present (reader/ in this repo, or DEVIL_READER_DIR)
and Tesseract is installed.
"""
import datetime as dt
import glob
import json
import os
import shutil

import pytest

from devil_flow import Engine, FakeClock
from devil_flow.cli import file_trigger
from devil_flow.security import sign

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
READER = os.environ.get("DEVIL_READER_DIR", os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "reader"))
BILLS = os.path.join(READER, "testset", "out")

pytestmark = pytest.mark.skipif(
    not (os.path.isdir(os.path.join(READER, "devil_reader")) and os.path.isdir(BILLS) and shutil.which("tesseract")),
    reason="Reader demo or tesseract not available")


@pytest.fixture
def setup(store, registry, tmp_path):
    clock = FakeClock(dt.datetime(2026, 12, 14, 10, 0, tzinfo=dt.timezone.utc).timestamp())
    eng = Engine(store, registry, clock, worker_id="w1", seed=3)
    with open(os.path.join(HERE, "flows", "vendor_bills.json")) as fh:
        doc = json.load(fh)
    with open(os.path.join(HERE, "examples", "kaveri_config.json")) as fh:
        cfg = json.load(fh)
    cfg.update({"reader_dir": READER, "reader_config": os.path.join(READER, "config", "client.json"),
                "tally_dir": str(tmp_path / "tally")})
    eng.publish(doc)
    return eng, cfg, clock


def truth(bill_file):
    bid = os.path.splitext(os.path.basename(bill_file))[0]
    with open(os.path.join(BILLS, "truth", bid + ".json")) as fh:
        return json.load(fh)


@pytest.mark.slow
def test_fifty_bills_end_to_end(setup):
    eng, cfg, clock = setup
    files = sorted(glob.glob(os.path.join(BILLS, "bills", "*")))
    assert len(files) == 50
    cases = {}
    for f in files:
        cid, created = eng.start_case("vendor_bills", file_trigger(f), tenant="kaveri", config=cfg)
        assert created
        cases[f] = cid
    eng.run_until_idle()

    # approve every payment request (the owner, and the partner for big ones)
    for _ in range(3):
        for a in eng.approvals(status="pending"):
            eng.decide(a["approval_id"], a["approver"], "approve", sign(a["approval_id"], "approve"), "ok")
        eng.run_until_idle()

    status = {f: eng.case(c)["status"] for f, c in cases.items()}
    reviewed = [f for f, c in cases.items() if eng.tasks(c) and {t["step_id"]: t["status"] for t in eng.tasks(c)}.get("review") == "waiting"]
    completed = [f for f, s in status.items() if s == "completed"]
    print(f"\ncompleted {len(completed)}, waiting for the accountant {len(reviewed)}, other {50 - len(completed) - len(reviewed)}")

    # 1. no silent errors: every bill that was booked in Tally matches the truth
    booked = 0
    for f, cid in cases.items():
        out = eng.state(cid).outputs
        if out.get("book"):
            booked += 1
            b, t = out["bill"]["bill"], truth(f)
            assert b["vendor"]["gstin"] == t["vendor_gstin"], f
            assert b["invoice_number"] == t["invoice_number"], f
            assert b["invoice_date"] == t["invoice_date"], f
            assert abs(b["amounts"]["total"] - t["total"]) < 0.01, f
            assert not t["expected_flags"], f"{f} has a planted problem but was booked"
    # 2. every bill with a planted problem was stopped before Tally
    for f, cid in cases.items():
        if truth(f)["expected_flags"]:
            assert not eng.state(cid).outputs.get("book"), f
    # 3. one Tally file and at most one payout per booked bill, nothing twice
    assert len(glob.glob(os.path.join(cfg["tally_dir"], "*.xml"))) == booked
    payouts = eng.store.all("SELECT * FROM sandbox_payouts")
    assert len(payouts) == len(completed) <= booked
    assert len({p["idem_key"] for p in payouts}) == len(payouts)
    # 4. most bills go straight through (the Reader alone passed 40 of these 50)
    assert len(completed) >= 35
    # 5. every case's record is intact
    for cid in cases.values():
        assert eng.verify_chain(cid)[0]

    # the same files again start nothing new
    for f in files[:5]:
        _, created = eng.start_case("vendor_bills", file_trigger(f), tenant="kaveri", config=cfg)
        assert not created


@pytest.mark.slow
def test_accountant_fixes_a_flagged_bill_and_it_continues(setup):
    eng, cfg, clock = setup
    flagged = [f for f in sorted(glob.glob(os.path.join(BILLS, "bills", "*")))
               if truth(f)["expected_flags"] == [] and f.endswith(".jpg")]
    # find a clean photo bill that the Reader still sent for review
    for f in flagged:
        cid, _ = eng.start_case("vendor_bills", file_trigger(f), tenant="kaveri", config=cfg)
        eng.run_until_idle()
        tasks = {t["step_id"]: t["status"] for t in eng.tasks(cid)}
        if tasks.get("review") == "waiting":
            break
    else:
        pytest.skip("no clean photo bill was sent for review in this run")
    t = truth(f)
    read = eng.state(cid).outputs["read"]
    fixed = json.loads(json.dumps(read))
    fixed["vendor"]["gstin"] = t["vendor_gstin"]
    fixed["invoice_number"] = t["invoice_number"]
    fixed["invoice_date"] = t["invoice_date"]
    fixed["amounts"].update({k: t[k] for k in ("taxable_value", "cgst", "sgst", "igst", "round_off", "total")})
    fixed["line_items"] = t["line_items"]
    eng.complete_human(cid, "review", {"bill": fixed}, actor="accountant")
    eng.run_until_idle()
    tasks = {t["step_id"]: t["status"] for t in eng.tasks(cid)}
    assert tasks["book"] == "done" and tasks["gate"] == "waiting"
    assert eng.state(cid).outputs["bill"]["checked_by"] == "accountant"
