import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault("DEVIL_FLOW_MASTER_KEY", "dGVzdC1tYXN0ZXIta2V5LW9ubHktZm9yLXRlc3RzLTAwMDAwMDAwMDA")

os.environ.setdefault("DEVIL_FLOW_MONEY_LOCK", "off")  # most tests are not about the phone's lock; test_safe_defaults.py has it on
os.environ.setdefault("DEVIL_FLOW_PRIVATE_OK", "127.0.0.0/8, ::1")  # the stand-ins for outside systems run here

from devil_flow import Engine, FakeClock, SQLiteStore, default_registry  # noqa: E402


def _stores():
    out = ["sqlite"]
    if os.environ.get("DEVIL_FLOW_TEST_PG"):
        out.append("postgres")
    return out


@pytest.fixture(params=_stores())
def store(request):
    if request.param == "sqlite":
        s = SQLiteStore(":memory:")
        yield s
        return
    from devil_flow import PostgresStore
    import psycopg

    dsn = os.environ["DEVIL_FLOW_TEST_PG"]
    with psycopg.connect(dsn, autocommit=True) as c:
        c.execute("DROP SCHEMA public CASCADE; CREATE SCHEMA public;")
    s = PostgresStore(dsn)
    yield s
    s.close()


@pytest.fixture
def clock():
    return FakeClock()


@pytest.fixture
def registry():
    return default_registry()


@pytest.fixture
def engine(store, registry, clock):
    return Engine(store, registry, clock, worker_id="w1", seed=7)
