"""Starting a new version while the old one is still serving, as every redeploy does."""
import threading

import pytest

from devil_flow import SQLiteStore


@pytest.fixture
def busy(store):
    """A live request of the old version that has written to its tables and not committed yet."""
    if store.kind != "postgres":
        pytest.skip("SQLite has one writer at a time; a redeploy uses Postgres")
    import psycopg
    c = psycopg.connect(store.dsn)
    for table in ("tasks", "journal", "corrections", "savings_baselines"):
        c.execute(f"LOCK TABLE {table} IN ROW EXCLUSIVE MODE")  # the lock an INSERT or UPDATE holds
    yield c
    c.close()


def start(store):
    from devil_flow import PostgresStore
    done = []
    t = threading.Thread(target=lambda: done.append(PostgresStore(store.dsn)), daemon=True)
    t.start()
    return t, done


def indexes(store):
    return {r["indexname"] for r in store.all("SELECT indexname FROM pg_indexes WHERE schemaname = current_schema()")}


def test_a_new_version_starts_without_waiting_for_the_old_one(store, busy):
    t, done = start(store)
    t.join(10)
    assert done, "start-up waited for a live request, so the two can deadlock"
    done[0].close()


def test_a_missing_index_waits_without_blocking_a_live_request(store, busy):
    before = indexes(store)
    busy.rollback()
    store.run("DROP INDEX tasks_ready")
    store.run("DROP INDEX journal_kind")
    busy.execute("LOCK TABLE tasks IN ROW EXCLUSIVE MODE")
    t, done = start(store)
    t.join(1)
    assert not done  # it has to wait for the request to build the index
    busy.execute("SET lock_timeout = '5s'")
    busy.execute("LOCK TABLE journal IN ROW EXCLUSIVE MODE")  # the request's next write goes through meanwhile
    busy.commit()
    t.join(10)
    assert done and indexes(store) == before
    done[0].close()


def test_sqlite_still_gets_every_index(tmp_path):
    path = str(tmp_path / "x.db")
    SQLiteStore(path)
    names = {r["name"] for r in SQLiteStore(path).all("SELECT name FROM sqlite_master WHERE type = 'index'")}
    assert {"tasks_ready", "corrections_lookup", "savings_baselines_lookup", "journal_kind"} <= names


def test_a_memory_database_shows_nobody_half_a_change():
    """All threads share one connection there: a reader must wait until the other's change is complete or taken back."""
    store = SQLiteStore(":memory:")
    store.run("CREATE TABLE seen (n INTEGER)")
    inside, looked, found = threading.Event(), threading.Event(), []

    def look():
        inside.wait(5)
        found.append(store.all("SELECT n FROM seen"))
        looked.set()
    t = threading.Thread(target=look)
    t.start()
    try:
        with store.tx():
            store.run("INSERT INTO seen VALUES (1)")
            inside.set()
            assert not looked.wait(0.3)
            raise RuntimeError
    except RuntimeError:
        pass
    t.join(5)
    assert found == [[]]
