"""Devil.ai Reader as a web service.

POST /read     upload one bill (PDF/JPG/PNG) -> Reader JSON (+ Tally XML if it passed every check)
GET  /health   is it up, which engines are available
GET  /         tiny upload page for trying it by hand

Settings (environment variables):
  READER_TOKEN       every /read call must send header  Authorization: Bearer <token>. Without it /read is closed
  READER_OPEN        set to 1 to open /read without a token, on your own computer only
  ANTHROPIC_API_KEY  enables engine=claude
  READER_MODEL       Claude model for engine=claude (default claude-opus-5-5)
  MAX_UPLOAD_MB      upload size limit (default 20)
"""
import hmac
import os
import sys
import tempfile
import time

from fastapi.concurrency import run_in_threadpool
from fastapi import FastAPI, File, HTTPException, Query, UploadFile
from fastapi.responses import HTMLResponse, JSONResponse

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from devil_reader.reader import Reader, load_config  # noqa: E402
from devil_reader.tally import voucher_xml  # noqa: E402

CFG = load_config(os.environ.get("READER_CONFIG", os.path.join(os.path.dirname(__file__), "..", "config", "client.json")))
READERS = {"rules": Reader(CFG, engine="rules"), "claude": Reader(CFG, engine="claude")}
MAX_MB = float(os.environ.get("MAX_UPLOAD_MB", "20"))
OK_TYPES = {".pdf", ".jpg", ".jpeg", ".png", ".webp"}
STARTED = time.time()
# at most this many bills are read at once; the rest wait their turn instead of slowing everyone down
import asyncio  # noqa: E402
SLOTS = asyncio.Semaphore(int(os.environ.get("READER_SLOTS", str(max(1, os.cpu_count() or 1)))))

FORM_ROOM = 64 * 1024  # what the form around the file may add
SAFE = {b"x-content-type-options": b"nosniff", b"referrer-policy": b"no-referrer", b"cache-control": b"no-store",
        b"x-frame-options": b"DENY", b"strict-transport-security": b"max-age=31536000"}


def _may_read(authorization: str) -> bool:
    tok = os.environ.get("READER_TOKEN")
    if not tok:
        return os.environ.get("READER_OPEN") == "1"
    return hmac.compare_digest(authorization.encode(), f"Bearer {tok}".encode())


class Door:
    """Looks at the token and the size before any of the file is taken in, and adds the safe headers to every answer."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)

        async def safe_send(message):
            if message["type"] == "http.response.start":
                there = {k.lower() for k, _ in message["headers"]}
                message = {**message, "headers": [*message["headers"], *((k, v) for k, v in SAFE.items() if k not in there)]}
            await send(message)

        if scope["method"] == "POST":
            heads = {k.decode("latin-1").lower(): v.decode("latin-1") for k, v in scope["headers"]}
            length = heads.get("content-length", "")
            no = None
            if not _may_read(heads.get("authorization", "")):
                no = (401, "missing or wrong token")
            elif not (length.isascii() and length.isdigit()):
                no = (411, "send the length of the body (Content-Length)")
            elif int(length) > MAX_MB * 1024 * 1024 + FORM_ROOM:
                no = (413, f"the limit is {MAX_MB:g} MB")
            if no:
                return await JSONResponse({"detail": no[1]}, status_code=no[0])(scope, receive, safe_send)
        await self.app(scope, receive, safe_send)


app = FastAPI(title="Devil.ai Reader", version="0.1", docs_url=None, redoc_url=None, openapi_url=None)
app.add_middleware(Door)


@app.get("/health")
def health():
    return {"ok": True, "engines": {"rules": True, "claude": bool(os.environ.get("ANTHROPIC_API_KEY"))},
            "uptime_s": round(time.time() - STARTED), "max_upload_mb": MAX_MB}


@app.post("/read")
async def read(file: UploadFile = File(...), engine: str = Query("rules", pattern="^(rules|claude)$")):
    if engine == "claude" and not os.environ.get("ANTHROPIC_API_KEY"):
        raise HTTPException(503, "claude engine needs ANTHROPIC_API_KEY on the server")
    ext = os.path.splitext(file.filename or "")[1].lower()
    if ext not in OK_TYPES:
        raise HTTPException(415, f"unsupported file type {ext or '(none)'}; send PDF, JPG, PNG or WEBP")
    data = await file.read()
    if not data:
        raise HTTPException(400, "empty file")
    if len(data) > MAX_MB * 1024 * 1024:
        raise HTTPException(413, f"file is {len(data)/1048576:.1f} MB; limit is {MAX_MB:g} MB")
    t0 = time.time()
    with tempfile.TemporaryDirectory() as d:
        path = os.path.join(d, os.path.basename(file.filename))
        with open(path, "wb") as fh:
            fh.write(data)
        try:
            async with SLOTS:
                r = await run_in_threadpool(READERS[engine].read, path, bill_id=os.path.splitext(os.path.basename(file.filename))[0])
        except HTTPException:
            raise
        except Exception as e:  # a bill we cannot read goes to a person, never a 500 with no reason
            raise HTTPException(422, f"could not read this file: {type(e).__name__}: {str(e)[:300]}")
    r["source"]["file"] = os.path.basename(file.filename)
    r["server_seconds"] = round(time.time() - t0, 3)
    r["tally_xml"] = None if r["needs_human"] else voucher_xml(r, CFG["tally"])
    return r


PAGE = """<!doctype html><meta charset=utf-8><title>Devil.ai Reader</title>
<style>body{font:15px system-ui;max-width:760px;margin:40px auto;padding:0 16px}pre{background:#f4f4f4;padding:12px;overflow:auto;font-size:12px}</style>
<h2>Devil.ai Reader</h2><p>Upload a vendor bill (PDF or photo). Test build: data is not stored.</p>
<form id=f><input type=file name=file required> <select name=engine><option>rules</option><option>claude</option></select>
<input name=token placeholder="access token" type=password> <button>Read</button></form><pre id=o></pre>
<script>f.onsubmit=async e=>{e.preventDefault();const d=new FormData(f);const t=d.get('token');d.delete('token');
const en=d.get('engine');d.delete('engine');o.textContent='reading...';
const r=await fetch('/read?engine='+en,{method:'POST',body:d,headers:t?{Authorization:'Bearer '+t}:{}});
o.textContent=JSON.stringify(await r.json(),null,2)}</script>"""


@app.get("/", response_class=HTMLResponse)
def home():
    return PAGE
