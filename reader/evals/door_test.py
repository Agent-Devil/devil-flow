"""
Checks who may use the Reader and how much they may send. No bill is read.
    python3 evals/door_test.py
"""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from fastapi.testclient import TestClient  # noqa: E402

from app.main import MAX_MB, app  # noqa: E402

web = TestClient(app)
key = {"Authorization": "Bearer t0ken"}
bill = {"file": ("bill.txt", b"not a bill")}


def send(headers=None, **kw):
    return web.post("/read", headers=headers or {}, **kw)


def never():
    raise AssertionError("the file was taken in before the check")
    yield b""


for name in ("READER_TOKEN", "READER_OPEN"):
    os.environ.pop(name, None)
assert send(files=bill).status_code == 401, "closed when no token is set"
assert send({"Authorization": "Bearer "}, files=bill).status_code == 401
os.environ["READER_OPEN"] = "1"
assert send(files=bill).status_code == 415, "open only when asked for"
os.environ["READER_TOKEN"] = "t0ken"
assert send(files=bill).status_code == 401, "a token wins over READER_OPEN"
assert send({"Authorization": "Bearer wrong"}, files=bill).status_code == 401
assert send({"Authorization": "Bearer t\u00f6ken".encode()}, files=bill).status_code == 401
assert send(key, files=bill).status_code == 415
assert send({**key, "Content-Length": str(int(MAX_MB * 1024 * 1024) + 100_000)}, content=never()).status_code == 413
assert send({**key, "Transfer-Encoding": "chunked"}, content=never()).status_code == 411
for path in ("/docs", "/redoc", "/openapi.json"):
    assert web.get(path).status_code == 404
for r in (web.get("/health"), web.get("/"), send(files=bill)):
    assert r.headers["x-content-type-options"] == "nosniff" and r.headers["cache-control"] == "no-store"
assert web.get("/health").status_code == 200
print("the door holds")
