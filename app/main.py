"""Devil.ai Reader as a web service.

POST /read     upload one bill (PDF/JPG/PNG) -> Reader JSON (+ Tally XML if it passed every check)
GET  /health   is it up, which engines are available
GET  /         tiny upload page for trying it by hand

Settings (environment variables):
  READER_TOKEN       if set, every /read call must send header  Authorization: Bearer <token>
  ANTHROPIC_API_KEY  enables engine=claude
  READER_MODEL       Claude model for engine=claude (default claude-opus-5-5)
  MAX_UPLOAD_MB      upload size limit (default 20)
"""
import os
import sys
import tempfile
import time

from fastapi.concurrency import run_in_threadpool
from fastapi import FastAPI, File, Header, HTTPException, Query, UploadFile
from fastapi.responses import HTMLResponse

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

app = FastAPI(title="Devil.ai Reader", version="0.1")


def _auth(authorization):
    tok = os.environ.get("READER_TOKEN")
    if tok and authorization != f"Bearer {tok}":
        raise HTTPException(401, "missing or wrong token")


@app.get("/health")
def health():
    return {"ok": True, "engines": {"rules": True, "claude": bool(os.environ.get("ANTHROPIC_API_KEY"))},
            "uptime_s": round(time.time() - STARTED), "max_upload_mb": MAX_MB}


@app.post("/read")
async def read(file: UploadFile = File(...), engine: str = Query("rules", pattern="^(rules|claude)$"),
               authorization: str | None = Header(None)):
    _auth(authorization)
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
