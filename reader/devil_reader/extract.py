"""Turn a bill file (PDF or photo) into text lines in reading order.

- Digital PDF: read the text layer directly (exact, free).
- Scanned PDF or photo: clean up the image, straighten it, then OCR with Tesseract.
"""
import io
import os

import numpy as np
from PIL import Image, ImageOps, ImageFilter

try:
    import pymupdf as fitz
except ImportError:  # older installs
    import fitz
import pytesseract

# Tesseract starts several threads per page by default. With several bills at once that oversubscribes the
# CPU badly (found in the live test: 4 parallel bills took 8+ minutes each instead of ~2 s). One thread per job.
os.environ.setdefault("OMP_THREAD_LIMIT", "1")
OCR_TIMEOUT_S = int(os.environ.get("OCR_TIMEOUT_S", "90"))


def _group_lines(words, y_tol):
    """words: list of (x0, y0, x1, y1, text). Returns list of line strings, columns kept apart by wide gaps."""
    words = sorted(words, key=lambda w: ((w[1] + w[3]) / 2, w[0]))
    lines, cur, cur_y = [], [], None
    for w in words:
        yc = (w[1] + w[3]) / 2
        if cur and abs(yc - cur_y) > y_tol:
            lines.append(cur)
            cur = []
        if not cur:
            cur_y = yc
        cur.append(w)
        cur_y = (cur_y * (len(cur) - 1) + yc) / len(cur)
    if cur:
        lines.append(cur)
    out = []
    for ln in lines:
        ln.sort(key=lambda w: w[0])
        h = np.median([w[3] - w[1] for w in ln]) or 1
        s = ln[0][4]
        for a, b in zip(ln, ln[1:]):
            gap = b[0] - a[2]
            s += ("   " if gap > 1.6 * h else " ") + b[4]
        toks = s.split(" ")
        while toks and len(toks[0]) <= 2 and not any(ch.isdigit() for ch in toks[0]):
            toks.pop(0)
        while toks and len(toks[-1]) <= 2 and not any(ch.isdigit() for ch in toks[-1]):
            toks.pop()
        s = " ".join(toks).strip()
        if s:
            out.append(s)
    return out


def _deskew(gray: Image.Image) -> Image.Image:
    """Find the small rotation that makes text rows sharpest (projection profile)."""
    small = gray.copy()
    small.thumbnail((900, 900))
    a = np.asarray(small)
    ink = (a < np.percentile(a, 20)).astype(np.uint8)
    im = Image.fromarray(ink * 255)
    best, best_score = 0.0, -1
    for ang in np.arange(-5, 5.01, 0.25):
        r = np.asarray(im.rotate(ang, resample=Image.NEAREST)) > 0
        prof = r.sum(axis=1).astype(np.float64)
        score = np.sum(np.diff(prof) ** 2)
        if score > best_score:
            best, best_score = ang, score
    return gray.rotate(best, resample=Image.BICUBIC, expand=True, fillcolor=255) if abs(best) > 0.1 else gray


def _crop_paper(g: Image.Image) -> Image.Image:
    """Cut away the table/background around the paper (paper is the bright region)."""
    a = np.asarray(g)
    thr = (np.percentile(a, 5) + np.percentile(a, 95)) / 2
    bright = a > thr
    rows = np.where(bright.mean(axis=1) > 0.5)[0]
    cols = np.where(bright.mean(axis=0) > 0.5)[0]
    if len(rows) < a.shape[0] * 0.3 or len(cols) < a.shape[1] * 0.3:
        return g
    m = int(0.01 * max(a.shape))
    return g.crop((cols[0] + m, rows[0] + m, cols[-1] - m, rows[-1] - m))


def _prep(img: Image.Image) -> Image.Image:
    g = _crop_paper(ImageOps.grayscale(img))
    # even out shadows: divide by a heavily blurred copy (background estimate)
    bgd = g.resize((max(1, g.width // 16), max(1, g.height // 16))).filter(ImageFilter.GaussianBlur(4)).resize(g.size)
    a = np.asarray(g).astype(np.float32) / (np.asarray(bgd).astype(np.float32) + 1) * 235
    g = Image.fromarray(np.clip(a, 0, 255).astype(np.uint8))
    if max(g.size) < 2200:
        f = 2200 / max(g.size)
        g = g.resize((int(g.width * f), int(g.height * f)), Image.LANCZOS)
    g = _deskew(g)
    return ImageOps.autocontrast(g, cutoff=1)


def ocr_image(img: Image.Image, psm=6):
    g = _prep(img)
    data = pytesseract.image_to_data(g, config=f"--oem 1 --psm {psm}",
                                     output_type=pytesseract.Output.DICT, timeout=OCR_TIMEOUT_S)
    words, confs = [], []
    for i, t in enumerate(data["text"]):
        t = t.strip()
        c = float(data["conf"][i])
        if not t or c < 0:
            continue
        x, y, w, h = data["left"][i], data["top"][i], data["width"][i], data["height"][i]
        words.append((x, y, x + w, y + h, t))
        confs.append(c)
    hs = [w[3] - w[1] for w in words] or [20]
    lines = _group_lines(words, y_tol=0.55 * float(np.median(hs)))
    return lines, (float(np.mean(confs)) / 100 if confs else 0.0)


def read_file(path: str, psm=6):
    """Returns dict(lines=[...], method='pdf_text'|'ocr', ocr_confidence=float|None)."""
    ext = os.path.splitext(path)[1].lower()
    if ext == ".pdf":
        doc = fitz.open(path)
        pages = doc.page_count
        page = doc[0]
        words = [(w[0], w[1], w[2], w[3], w[4]) for w in page.get_text("words")]
        if sum(len(w[4]) for w in words) > 80:
            hs = [w[3] - w[1] for w in words]
            return {"lines": _group_lines(words, y_tol=0.4 * float(np.median(hs))), "method": "pdf_text",
                    "ocr_confidence": None, "pages": pages}
        pix = page.get_pixmap(dpi=300)
        img = Image.open(io.BytesIO(pix.tobytes("png")))
    else:
        pages = 1
        img = Image.open(path)
        img = ImageOps.exif_transpose(img).convert("RGB")
    lines, conf = ocr_image(img, psm)
    return {"lines": lines, "method": "ocr", "ocr_confidence": round(conf, 3), "pages": pages}
