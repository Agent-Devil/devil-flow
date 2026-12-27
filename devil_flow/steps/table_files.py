"""Keep a table as files: rows go into a Delta table, in an S3 bucket or in the client's own folder.

A Delta table is ordinary Parquet files plus a log that says which files count. That log lets a row be replaced, so
an order that changed is stored once, with its latest values. It also decides who was first when two servers save at
the same moment: the second is refused, reads the table again and tries again.

This uses the deltalake library directly (delta-rs, Apache-2.0), an optional install: pip install "devil-flow[files]".
The first version went through dlt. dlt writes without a way to say "only if it is newer", so with two servers an
older value could replace a newer one, and most of the code was there to work around it.
"""
from __future__ import annotations

import datetime as dt
import json
import math
import random
import re
import threading
import time

from .. import outgoing
from ..errors import DataError, PermanentError, TransientError
from ..security import client_file
from .base import StepType

INSTALL = 'this server cannot write table files yet: pip install "devil-flow[files]"'
KINDS = ("text", "number", "whole number", "yes or no", "time")
TRIES = 6  # when another server saved in between; after that the engine tries again later


def _delta():
    try:
        import deltalake
        import pyarrow
    except ImportError as e:
        raise PermanentError(INSTALL, missing=e.name, not_applied=True) from None
    return deltalake, pyarrow


def _sorted_out(e: Exception):
    """A failure of the storage as one of our kinds of error. The library gives them as text only."""
    full = re.sub(r"\x1b\[\d+m|↳", "", str(e))
    said = " ".join(full.split())[-400:]  # the reason comes last
    if re.search(r"NoSuchBucket|bucket does not exist", full, re.I):
        return PermanentError("the bucket does not exist", body=said)
    if re.search(r"AccessDenied|InvalidAccessKeyId|SignatureDoesNotMatch|Forbidden|Unauthorized|Unauthenticated|PermissionDenied|Permission denied", full, re.I):
        return PermanentError("the storage does not let us in (check the keys and the bucket's rules)", body=said)
    return TransientError(f"could not save to the storage: {type(e).__name__}", body=said)


def _refuse(why: str):
    return DataError(f"{why}, nothing was saved", not_applied=True)


# ---------------------------------------------------------------------- values

def _time(value) -> dt.datetime:
    """An ISO time, like 2026-12-24T10:00+05:30. Without a zone it means UTC. Anything else is a ValueError."""
    if not isinstance(value, str):
        raise ValueError
    at = dt.datetime.fromisoformat(value.strip())
    return (at if at.tzinfo else at.replace(tzinfo=dt.timezone.utc)).astimezone(dt.timezone.utc)


def _kind(values: list) -> str | None:
    """The one kind these values have. None when there are none, ValueError when they are mixed."""
    kinds = set()
    for v in values:
        kinds.add("yes or no" if isinstance(v, bool) else "whole number" if isinstance(v, int) else
                  "number" if isinstance(v, float) else "text")  # lists and objects are kept as JSON text
    if kinds == {"whole number", "number"}:
        return "number"
    if len(kinds) > 1:
        raise ValueError
    return kinds.pop() if kinds else None


def _as(kind: str, value, asked: bool):
    """The value as this kind, or ValueError. asked: the flow named the kind, so a number may become text, and text
    that is plainly a number ("10.50", as shops send amounts) that number. "10,50", "1e999", "nan" and "" are not plain."""
    if value is None:
        return None
    if asked and kind in ("number", "whole number") and isinstance(value, str) and re.fullmatch(r"-?[0-9]+(\.[0-9]+)?", value):
        whole, _, part = value.partition(".")
        value = float(value) if kind == "number" or part.strip("0") else int(whole)
        if not math.isfinite(value):
            raise ValueError
    if kind == "time":
        return _time(value)
    if kind == "text":
        if isinstance(value, str):
            return value
        if isinstance(value, (dict, list)) or asked:
            return json.dumps(value, ensure_ascii=False)
    elif kind == "yes or no":
        if isinstance(value, bool):
            return value
    elif isinstance(value, (int, float)) and not isinstance(value, bool):
        if kind == "number":
            return float(value)
        if float(value).is_integer() and -2**63 <= int(value) < 2**63:
            return int(value)
    raise ValueError


def _name(field) -> str:
    """The column a field goes to. Parquet does not allow some signs, they become _."""
    return re.sub(r"[ ,;{}()\n\t=\"`.\\\\]+", "_", str(field).strip())


class TableFilesStep(StepType):
    name = "storage.table"
    side_effect = "write"
    usual_empty = ("columns", "endpoint_url")
    connector = "storage"
    params = {
        "url": {"type": "string", "required": True},
        "table": {"type": "string", "required": True},
        "key": {"type": "string", "required": True},
        "rows": {"type": "list", "required": True},
        "newest_by": {"type": "string"},
        "columns": {"type": "object"},
        "numbers": {"type": "list"},
        "access_key_secret": {"type": "string"},
        "secret_key_secret": {"type": "string"},
        "region": {"type": "string"},
        "endpoint_url": {"type": "string"},
    }
    description = ("Save rows into a table kept as files (Delta) in an S3 bucket (url s3://bucket/folder, with the names of the two "
                   "stored AWS keys) or in the client's own folder. A row whose key is already there replaces it, so sending rows "
                   "again never doubles them. Rows must be complete: a field left out is emptied. Set newest_by to a field like "
                   "updated_at (an ISO time or a number) so that older values never replace newer ones. Set columns, like "
                   "{total: number}, for a column whose first values do not show its kind (prices that happen to be whole). "
                   "Such a column also takes numbers sent as text (\"10.50\"). numbers is a list of fields to keep as numbers, "
                   "for a field whose name comes from config; columns goes before it.")

    def check(self, step, flow):
        columns = step.params.get("columns")
        if columns is None or isinstance(columns, str):  # nothing, or worked out when it runs
            return []
        if not isinstance(columns, dict):
            return ["columns must look like {total: number}"]
        return [f"columns.{c}: the kind must be one of {', '.join(KINDS)}" for c, kind in columns.items() if kind not in KINDS]

    def simulate(self, ctx, p):
        return {"simulated": True, "would_do": self.name, "table": p["table"], "rows": len(p["rows"])}

    def run(self, ctx, p):
        # Sending again is safe: rows are matched on their key, and what was half written is not in Delta's log.
        return ctx.effect("save_rows", lambda _key: self._save(ctx, p), resend_safe=True)

    def _save(self, ctx, p) -> dict:
        if not re.fullmatch(r"[a-z][a-z0-9_]{0,62}", p["table"]):
            raise PermanentError("the table's name may have small letters, digits and _ only", not_applied=True)
        for c, kind in (p.get("columns") or {}).items():
            if kind not in KINDS:
                raise PermanentError(f"columns.{c}: no such kind as {kind}; use one of {', '.join(KINDS)}", not_applied=True)
        if not all(isinstance(f, str) and f for f in p.get("numbers") or []):
            raise PermanentError("numbers must be a list of field names", not_applied=True)
        rows, asked, repeats = self._rows(p)
        done = {"table": p["table"], "received": len(p["rows"]), "repeated": repeats}
        if not rows:
            return {**done, "saved": 0, "older_left_out": 0}
        deltalake, pa = _delta()
        url, options = self._place(ctx, p)
        # one at a time per place in this process, to spare tries; between servers Delta's log decides
        with ctx.memory.setdefault(("storage.table", p["url"]), threading.Lock()):
            for left in reversed(range(TRIES)):
                try:
                    saved = self._merge(deltalake, pa, f"{url.rstrip('/')}/{p['table']}", options, rows, asked, p)
                    return {**done, "saved": saved, "older_left_out": len(rows) - saved}
                except (DataError, PermanentError):
                    raise
                except deltalake.exceptions.CommitFailedError as e:  # another server saved in between
                    if not left:
                        raise _sorted_out(e) from None
                    time.sleep(random.uniform(0.05, 0.4))
                except Exception as e:  # noqa: BLE001 - the library has many kinds, and plain OSError
                    raise _sorted_out(e) from None

    @staticmethod
    def _rows(p) -> tuple[list[dict], dict, int]:
        """The rows with column names, one for each key; the kinds the flow asked for; and how many were repeats."""
        key, newest = _name(p["key"]), _name(p["newest_by"]) if p.get("newest_by") else None
        asked = {_name(c): "number" for c in p.get("numbers") or []} | {_name(c): kind for c, kind in (p.get("columns") or {}).items()}
        fields: dict[str, str] = {}  # column in small letters -> the field it came from
        rows = []
        for n, r in enumerate(p["rows"], 1):
            if not isinstance(r, dict) or r.get(p["key"]) in (None, ""):
                raise _refuse(f"row {n} has no {p['key']}")
            for f in r:
                if not _name(f):
                    raise _refuse(f"row {n} has a field without a name")
                other = fields.setdefault(_name(f).lower(), f)
                if other != f:
                    raise _refuse(f"the fields '{other}' and '{f}' would become one column")
            if isinstance(r[p["key"]], (bool, float, dict, list)):
                raise _refuse(f"row {n}: {p['key']} must be text or a whole number")
            rows.append({_name(f): v for f, v in r.items()})
        if newest and rows:
            there = [r[newest] for r in rows if r.get(newest) is not None]
            if not any(newest in r for r in rows):
                raise _refuse(f"no row has {p['newest_by']}, so older values could replace newer ones")
            try:
                if there and all(isinstance(v, str) for v in there):
                    asked[newest] = "time"
                    for r in rows:
                        r[newest] = _time(r[newest]).isoformat() if r.get(newest) is not None else None
                elif there and _kind(there) not in ("number", "whole number") or not all(math.isfinite(v) for v in there):
                    raise ValueError
            except (ValueError, OverflowError):
                raise _refuse(f"{p['newest_by']} must be a time like 2026-12-24T10:00+05:30, or a number, in every row") from None
        kept: dict = {}
        for r in rows:
            old = kept.get(r[key])
            if old is not None and newest and old.get(newest) is not None and (r.get(newest) is None or r[newest] < old[newest]):
                continue
            kept[r[key]] = r
        return list(kept.values()), asked, len(rows) - len(kept)

    @staticmethod
    def _place(ctx, p) -> tuple[str, dict | None]:
        url = p["url"]
        if not url.startswith("s3://"):
            if "://" in url:
                raise PermanentError("the storage must be s3://bucket/folder or a folder of this client", not_applied=True)
            return client_file(ctx.tenant, url, required=True), None
        if not (p.get("access_key_secret") and p.get("secret_key_secret") and p.get("region")):  # never the server's own login
            raise PermanentError("an S3 bucket needs access_key_secret, secret_key_secret and region", not_applied=True)
        place = p.get("endpoint_url") or f"https://s3.{p['region']}.amazonaws.com"
        try:
            outgoing.look_up(place)  # deltalake makes its own connections
        except outgoing.NotAllowed as e:
            raise PermanentError(f"the storage's address can't be used: {e}", not_applied=True) from None
        options = {"AWS_ACCESS_KEY_ID": ctx.secret(p["access_key_secret"], place), "AWS_SECRET_ACCESS_KEY": ctx.secret(p["secret_key_secret"], place),
                   "AWS_REGION": p["region"], "max_retries": "2", "retry_timeout": "20s", "connect_timeout": "5s", "timeout": "60s"}
        if p.get("endpoint_url"):
            options.update(AWS_ENDPOINT_URL=p["endpoint_url"], AWS_ALLOW_HTTP=str(p["endpoint_url"].startswith("http://")).lower())
        return url, options

    @staticmethod
    def _merge(deltalake, pa, url: str, options, rows: list[dict], asked: dict, p) -> int:
        """Match the rows with the table as it is now and save. How many were new or replaced a stored one."""
        types = {"text": pa.string(), "number": pa.float64(), "whole number": pa.int64(), "yes or no": pa.bool_(),
                 "time": pa.timestamp("us", tz="UTC")}
        try:
            table = deltalake.DeltaTable(url, storage_options=options)
        except deltalake.exceptions.TableNotFoundError:
            table = None
        stored = {f.name: f.type for f in pa.schema(table.schema().to_arrow())} if table else {}
        spelled = {c.lower(): c for c in stored}
        names = list(stored) + [c for c in dict.fromkeys(c for r in rows for c in r) if c not in stored]
        columns, fields = [], []
        for c in names:
            if spelled.get(c.lower(), c) != c:
                raise _refuse(f"the field '{c}' and the stored column '{spelled[c.lower()]}' would become one column")
            values = [r.get(c) for r in rows]
            try:
                there = [v for v in values if v is not None]
                kind = next((k for k, t in types.items() if t == stored.get(c)), None) or asked.get(c) or _kind(there)
                if kind is None:  # empty everywhere: it becomes a column when it has a value
                    continue
                columns.append(pa.array([_as(kind, v, c in asked) for v in values], types[kind]))
            except (ValueError, OverflowError, TypeError):
                raise _refuse(f"column '{c}' got a value of another kind than its others, or a number that is too big (a column that "
                              "can hold parts, like a price, should be set as a number in columns before the first save)") from None
            fields.append(pa.field(c, types[kind]))
        source = pa.Table.from_arrays(columns, schema=pa.schema(fields))
        if table is None:
            # made empty first: only one server can do that, and then every row is matched, also the first ones
            try:
                table = deltalake.DeltaTable.create(url, source.schema, mode="error", storage_options=options)
            except deltalake.exceptions.DeltaError as e:
                if "already exists" in str(e):
                    raise deltalake.exceptions.CommitFailedError("another server made the table first") from None
                raise
            stored = {f.name: f.type for f in source.schema}
        key, newest = _name(p["key"]), _name(p["newest_by"]) if p.get("newest_by") else None
        newer = None
        if newest in stored:
            newer = f'target."{newest}" IS NULL OR source."{newest}" >= target."{newest}"'
        did = (table.merge(source, predicate=f'target."{key}" = source."{key}"', source_alias="source", target_alias="target", merge_schema=True)
               .when_matched_update_all(predicate=newer).when_not_matched_insert_all().execute())
        return did["num_target_rows_inserted"] + did["num_target_rows_updated"]
