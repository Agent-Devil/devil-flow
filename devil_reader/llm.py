"""Claude engine for the Reader: send the bill image/PDF to Claude, get back the same fields as the rule engine.

NOT RUN YET. Sending bills to the Claude API means the bill leaves the project, and it costs money,
so it waits for the founder's OK (and an API key: `ant auth login`, or set ANTHROPIC_API_KEY).
Its output goes through exactly the same checks and human gate as the rule engine (reader.py).
"""
import base64
import json
import os

MODEL = os.environ.get("READER_MODEL", "claude-opus-5-5")

NUM = {"type": ["number", "null"]}
STR = {"type": ["string", "null"]}
SCHEMA = {
    "type": "object",
    "properties": {
        "vendor_name": STR, "vendor_gstin": STR, "buyer_name": STR, "buyer_gstin": STR,
        "invoice_number": STR,
        "invoice_date": {"type": ["string", "null"], "description": "YYYY-MM-DD"},
        "line_items": {"type": "array", "items": {
            "type": "object",
            "properties": {"description": STR, "hsn": STR, "qty": NUM, "unit": STR, "rate": NUM,
                           "gst_rate": NUM, "taxable_value": NUM},
            "required": ["description", "hsn", "qty", "unit", "rate", "gst_rate", "taxable_value"],
            "additionalProperties": False}},
        "taxable_value": NUM, "cgst": NUM, "sgst": NUM, "igst": NUM, "round_off": NUM, "total": NUM,
        "notes": {"type": "array", "items": {"type": "string"}},
    },
    "required": ["vendor_name", "vendor_gstin", "buyer_name", "buyer_gstin", "invoice_number", "invoice_date",
                 "line_items", "taxable_value", "cgst", "sgst", "igst", "round_off", "total", "notes"],
    "additionalProperties": False,
}

SYSTEM = """You are the Reader agent of Devil.ai. Your one job: copy the fields of an Indian GST vendor bill
exactly as printed, so an accountant can post it to Tally.

Rules:
- Copy, never fix. If the bill's own arithmetic is wrong, still return what is printed; checks run later.
- Amounts are plain numbers in rupees (1,23,456.50 -> 123456.5). Round off is negative if printed with a minus.
- Dates are day-first in India (05/11/2026 is 5 November 2026). Return YYYY-MM-DD.
- GSTINs are 15 characters. Copy them character by character; do not correct a GSTIN that looks wrong.
- The buyer is the party under Bill To / Billed To / Recipient / To. The vendor issued the bill.
- If you sum several CGST (or SGST, IGST) lines at different rates, return the total of each tax.
- If a field is missing or you cannot read it with confidence, return null and say why in notes.
  A wrong value is far worse than a null: a null goes to a person, a wrong value may go straight to the books."""


# Claude API image limits (platform.claude.com/docs/en/build-with-claude/vision, checked 2026-12-16):
# 10 MB per image after base64, 8000x8000 px max; Opus 5.5 reads at most a 2,576 px long edge and
# downscales anything bigger, so sending more pixels only costs upload time.
MAX_EDGE = 2576
MAX_IMAGE_BYTES = 6 * 1024 * 1024  # stays under 10 MB once base64 adds a third


def _image_bytes(path):
    raw = open(path, "rb").read()
    from PIL import Image, ImageOps
    import io
    img = Image.open(io.BytesIO(raw))
    if max(img.size) <= MAX_EDGE and len(raw) <= MAX_IMAGE_BYTES:
        return raw, None
    img = ImageOps.exif_transpose(img).convert("RGB")
    img.thumbnail((MAX_EDGE, MAX_EDGE))
    buf = io.BytesIO()
    img.save(buf, "JPEG", quality=88)
    return buf.getvalue(), "image/jpeg"


def _content_block(path):
    ext = os.path.splitext(path)[1].lower()
    if ext != ".pdf":
        raw, forced_mt = _image_bytes(path)
        mt = forced_mt or {".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".png": "image/png", ".webp": "image/webp"}[ext]
        return {"type": "image", "source": {"type": "base64", "media_type": mt,
                                            "data": base64.standard_b64encode(raw).decode()}}
    data = base64.standard_b64encode(open(path, "rb").read()).decode()
    if ext == ".pdf":
        return {"type": "document", "source": {"type": "base64", "media_type": "application/pdf", "data": data}}
    mt = {".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".png": "image/png", ".webp": "image/webp"}[ext]
    return {"type": "image", "source": {"type": "base64", "media_type": mt, "data": data}}


def build_request(path, client_profile):
    return dict(
        model=MODEL,
        max_tokens=8000,
        system=SYSTEM,
        output_config={"effort": "medium", "format": {"type": "json_schema", "schema": SCHEMA}},
        betas=["server-side-fallback-2026-07-01"],
        fallbacks="default",
        messages=[{"role": "user", "content": [
            _content_block(path),
            {"type": "text", "text": f"Our company (the expected buyer) is {client_profile['name']}, "
                                     f"GSTIN {client_profile['gstin']}. Read this bill."}]}],
    )


def extract_with_claude(path, client_profile):
    import anthropic
    client = anthropic.Anthropic()
    resp = client.beta.messages.create(**build_request(path, client_profile))
    if resp.stop_reason == "refusal":
        raise RuntimeError("Claude declined to read this bill; send it to a person")
    text = next(b.text for b in resp.content if b.type == "text")
    f = json.loads(text)
    f["notes"] = f.get("notes") or []
    f["round_off"] = f.get("round_off") or 0.0
    for k in ("cgst", "sgst", "igst"):
        f[k] = f.get(k) or 0.0
    f["usage"] = {"input_tokens": resp.usage.input_tokens, "output_tokens": resp.usage.output_tokens}
    f["model"] = resp.model
    return f
