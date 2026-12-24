"""Keep a table as files: rows go into a Delta table, in an S3 bucket or in the client's own folder.

A Delta table is ordinary Parquet files plus a log that says which files count. That log lets a row be replaced, so
an order that changed is stored once, with its latest values. The loading is done by dlt (dlthub.com, Apache-2.0),
which is an optional install: pip install "devil-flow[files]".

What dlt does not look after, this step does (each has a test in tests/test_table_files.py):
  * the same id twice in one batch: dlt would keep both, we keep the last (or the newest, with newest_by)
  * a late retry that carries older values than the ones stored: left out when newest_by is set
  * two servers making the same new table at once: dlt would add both batches without matching them, so the empty table
    is made first, which only one of them can do
  * a bucket that is not there (a typing mistake): dlt would create it, we stop
  * dlt's usage reports to its makers: switched off
  * the server's own AWS login: never used, a client's bucket is opened only with that client's keys
"""
from __future__ import annotations

import datetime as dt
import os
import re
import tempfile
import threading

from ..errors import DataError, PermanentError, TransientError
from ..security import client_file
from .base import StepType

COLUMN_KINDS = {"text": "text", "number": "double", "whole number": "bigint", "yes or no": "bool", "time": "timestamp"}
INSTALL = 'this server cannot write table files yet: pip install "devil-flow[files]"'


def _dlt():
    os.environ["RUNTIME__DLTHUB_TELEMETRY"] = "false"  # read when dlt is first imported and at every run
    try:
        import deltalake  # noqa: F401
        import dlt
        import pyarrow  # noqa: F401
    except ImportError as e:
        raise PermanentError(INSTALL, missing=e.name, not_applied=True) from None
    return dlt


def _causes(e: BaseException | None):
    seen = set()
    while e is not None and id(e) not in seen:
        seen.add(id(e))
        yield e
        e = e.__cause__ or e.__context__


def _sorted_out(e: Exception):
    """A failure from dlt, S3 or Delta as one of our three kinds of error."""
    from dlt.common.configuration.exceptions import ConfigurationException
    from dlt.common.schema.exceptions import DataValidationError

    chain = list(_causes(e))
    said = str(chain[-1]).strip()[:300]
    for c in chain:
        if isinstance(c, DataValidationError):
            return DataError(f"column '{c.column_name}' got a value of another kind than the ones stored, nothing was saved "
                             "(a column that can hold parts, like a price, should be set as a number in columns before the first save)",
                             body=str(c)[:300], not_applied=True)
        if isinstance(c, (PermissionError, ConfigurationException)):
            return PermanentError("the storage does not let us in (check the keys and the bucket's rules)", body=said)
        if isinstance(c, FileNotFoundError):
            return PermanentError("the bucket or folder does not exist", body=said)
    return TransientError(f"could not save to the storage: {type(chain[-1]).__name__}", body=said)


def _moment(value):
    """A newest_by value in a form that compares rightly: times written as text become times (no zone means UTC)."""
    if isinstance(value, str):
        try:
            value = dt.datetime.fromisoformat(value.strip())
        except ValueError:
            return value
    if isinstance(value, dt.datetime):
        return value if value.tzinfo else value.replace(tzinfo=dt.timezone.utc)
    if isinstance(value, dt.date):
        return dt.datetime(value.year, value.month, value.day, tzinfo=dt.timezone.utc)
    return value


def _older(a, b) -> bool:
    """Whether a is older than b. A row without a value counts as older than one that has it."""
    if a is None or b is None:
        return a is None and b is not None
    return _moment(a) < _moment(b)


class TableFilesStep(StepType):
    name = "storage.table"
    side_effect = "write"
    connector = "storage"
    params = {
        "url": {"type": "string", "required": True},
        "table": {"type": "string", "required": True},
        "key": {"type": "string", "required": True},
        "rows": {"type": "list", "required": True},
        "newest_by": {"type": "string"},
        "columns": {"type": "object"},
        "access_key_secret": {"type": "string"},
        "secret_key_secret": {"type": "string"},
        "region": {"type": "string"},
        "endpoint_url": {"type": "string"},
    }
    description = ("Save rows into a table kept as files (Delta) in an S3 bucket (url s3://bucket/folder, with the names of the two "
                   "stored AWS keys) or in the client's own folder. A row whose key is already there replaces it, so sending rows "
                   "again never doubles them. Rows must be complete: a field left out is emptied. Set newest_by to a field like "
                   "updated_at so that older values never replace newer ones. Set columns, like {total: number}, for a column whose "
                   "first values do not show its kind (prices that happen to be whole).")

    def check(self, step, flow):
        columns = step.params.get("columns")
        if columns is None or isinstance(columns, str):  # nothing, or worked out when it runs
            return []
        if not isinstance(columns, dict):
            return ["columns must look like {total: number}"]
        return [f"columns.{c}: the kind must be one of {', '.join(COLUMN_KINDS)}" for c, kind in columns.items() if kind not in COLUMN_KINDS]

    def simulate(self, ctx, p):
        return {"simulated": True, "would_do": self.name, "table": p["table"], "rows": len(p["rows"])}

    def run(self, ctx, p):
        # Sending again is safe: rows are matched on their key, and what was half written is not in Delta's log.
        return ctx.effect("save_rows", lambda _key: self._save(ctx, p), resend_safe=True)

    def _save(self, ctx, p) -> dict:
        if not re.fullmatch(r"[a-z][a-z0-9_]{0,62}", p["table"]) or "__" in p["table"]:
            raise PermanentError("the table's name may have small letters, digits and single _ only", not_applied=True)
        rows, repeats = self._one_each(p)
        done = {"table": p["table"], "received": len(p["rows"]), "repeated": repeats}
        if not rows:
            return {**done, "saved": 0, "older_left_out": 0}
        try:
            columns = {c: {"data_type": COLUMN_KINDS[kind]} for c, kind in (p.get("columns") or {}).items()}
        except KeyError as e:
            raise PermanentError(f"columns: no such kind as {e}; use one of {', '.join(COLUMN_KINDS)}", not_applied=True) from None
        dlt = _dlt()
        place, folder, login = self._place(ctx, p, dlt)
        # one at a time per place in this process; between processes Delta's own log refuses clashing writes
        with ctx.memory.setdefault(("storage.table", p["url"]), threading.Lock()):
            with tempfile.TemporaryDirectory(prefix="devil-flow-") as work:  # nothing half done is left for the next run
                try:
                    pipe = dlt.pipeline("devil_flow", destination=place, dataset_name="tables", pipelines_dir=work)
                    fresh = self._not_older(pipe, p, rows) if p.get("newest_by") else rows
                    if fresh:
                        with pipe.destination_client() as client:
                            client.initialize_storage()
                        self._make_table(f"{folder.rstrip('/')}/tables/{p['table']}", login)
                        pipe.run(dlt.resource(
                            fresh, name=p["table"], primary_key=p["key"], columns=columns or None, table_format="delta", max_table_nesting=0,
                            write_disposition={"disposition": "merge", "strategy": "upsert"},
                            schema_contract={"tables": "evolve", "columns": "evolve", "data_type": "freeze"}))
                except (DataError, PermanentError):
                    raise
                except Exception as e:  # noqa: BLE001 - dlt wraps every failure in its own
                    raise _sorted_out(e) from None
        return {**done, "saved": len(fresh), "older_left_out": len(rows) - len(fresh)}

    @staticmethod
    def _one_each(p) -> tuple[list[dict], int]:
        key, newest, kept = p["key"], p.get("newest_by"), {}
        for n, r in enumerate(p["rows"], 1):
            if not isinstance(r, dict) or r.get(key) in (None, ""):
                raise DataError(f"row {n} has no {key}, nothing was saved", not_applied=True)
            k = str(r[key])
            try:
                if k in kept and newest and _older(r.get(newest), kept[k].get(newest)):
                    continue
            except TypeError:
                raise DataError(f"row {n}: {newest} cannot be compared with the other rows, nothing was saved", not_applied=True) from None
            kept[k] = r
        return list(kept.values()), len(p["rows"]) - len(kept)

    @staticmethod
    def _place(ctx, p, dlt):
        url = p["url"]
        if not url.startswith("s3://"):
            if "://" in url:
                raise PermanentError("the storage must be s3://bucket/folder or a folder of this client", not_applied=True)
            folder = client_file(ctx.tenant, url, required=True)
            return dlt.destinations.filesystem(folder), folder, None
        from dlt.common.configuration.specs import AwsCredentials
        if not (p.get("access_key_secret") and p.get("secret_key_secret") and p.get("region")):
            raise PermanentError("an S3 bucket needs access_key_secret, secret_key_secret and region", not_applied=True)
        login = AwsCredentials(
            aws_access_key_id=ctx.secret(p["access_key_secret"]), aws_secret_access_key=ctx.secret(p["secret_key_secret"]),
            region_name=p["region"], endpoint_url=p.get("endpoint_url"))
        import s3fs
        try:
            s3fs.S3FileSystem(**login.to_s3fs_credentials(), skip_instance_cache=True).call_s3("head_bucket", Bucket=url[5:].split("/")[0])
        except Exception as e:  # noqa: BLE001
            raise _sorted_out(e) from None
        return dlt.destinations.filesystem(url, credentials=login), url, login

    @staticmethod
    def _make_table(url: str, login) -> None:
        """An empty table, if there is none. It has the two columns dlt puts in every table; dlt adds the others."""
        import pyarrow as pa
        from deltalake import DeltaTable
        from deltalake.exceptions import CommitFailedError, DeltaError
        from dlt.common.libs.deltalake import deltalake_storage_options

        options = deltalake_storage_options(login) if login else None
        if DeltaTable.is_deltatable(url, storage_options=options):
            return
        try:
            DeltaTable.create(url, pa.schema([("_dlt_load_id", pa.string()), ("_dlt_id", pa.string())]), mode="error", storage_options=options)
        except (CommitFailedError, DeltaError):
            if not DeltaTable.is_deltatable(url, storage_options=options):  # not because someone else just made it
                raise

    @staticmethod
    def _not_older(pipe, p, rows) -> list[dict]:
        """Without the rows that are older than what is stored."""
        from dlt.common.libs.deltalake import get_delta_tables
        from dlt.common.normalizers.naming.snake_case import NamingConvention

        pipe.sync_destination()
        if not pipe.schema_names or p["table"] not in pipe.default_schema.tables:
            return rows
        key, newest = (NamingConvention().normalize_identifier(p[k]) for k in ("key", "newest_by"))
        table = get_delta_tables(pipe, p["table"])[p["table"]]
        if newest not in {f.name for f in table.schema().fields}:
            return rows
        wanted = {str(r[p["key"]]) for r in rows}
        stored = {}
        for batch in table.to_pyarrow_dataset().to_batches(columns=[key, newest]):
            for k, v in zip(batch.column(0).to_pylist(), batch.column(1).to_pylist()):
                if str(k) in wanted:
                    stored[str(k)] = v
        try:
            return [r for r in rows if not _older(r.get(p["newest_by"]), stored.get(str(r[p["key"]])))]
        except (TypeError, ValueError):
            raise DataError(f"{p['newest_by']} cannot be compared with the stored rows, nothing was saved", not_applied=True) from None
