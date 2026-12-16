"""A tiny drawing layer: draw a bill once, render it to a real PDF (text layer) or to an image."""
from PIL import Image, ImageDraw, ImageFont
from reportlab.pdfgen import canvas as rl_canvas
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont

FONTS = {
    "sans": "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
    "sans-b": "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
    "lib": "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf",
    "lib-b": "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
    "serif": "/usr/share/fonts/truetype/dejavu/DejaVuSerif.ttf",
    "serif-b": "/usr/share/fonts/truetype/dejavu/DejaVuSerif-Bold.ttf",
    "mono": "/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf",
    "mono-b": "/usr/share/fonts/truetype/dejavu/DejaVuSansMono-Bold.ttf",
}
_registered = False


def _register():
    global _registered
    if not _registered:
        for k, p in FONTS.items():
            pdfmetrics.registerFont(TTFont(k, p))
        _registered = True


class Page:
    """Top-left origin, units are PDF points. y for text is the baseline."""

    def __init__(self, w=595, h=842):
        self.w, self.h = w, h
        self.ops = []

    def text(self, x, y, s, font="sans", size=9, align="l"):
        self.ops.append(("text", x, y, str(s), font, size, align))

    def line(self, x1, y1, x2, y2, width=0.6, dash=False):
        self.ops.append(("line", x1, y1, x2, y2, width, dash))

    def rect(self, x, y, w, h, width=0.6, fill=None):
        self.ops.append(("rect", x, y, w, h, width, fill))

    def text_width(self, s, font="sans", size=9):
        _register()
        return pdfmetrics.stringWidth(s, font, size)

    # ---- renderers ----
    def to_pdf(self, path):
        _register()
        c = rl_canvas.Canvas(path, pagesize=(self.w, self.h))
        H = self.h
        for op in self.ops:
            if op[0] == "text":
                _, x, y, s, font, size, align = op
                c.setFont(font, size)
                c.setFillColorRGB(0.08, 0.08, 0.1)
                {"l": c.drawString, "r": c.drawRightString, "c": c.drawCentredString}[align](x, H - y, s)
            elif op[0] == "line":
                _, x1, y1, x2, y2, width, dash = op
                c.setLineWidth(width)
                c.setDash(2, 2) if dash else c.setDash()
                c.line(x1, H - y1, x2, H - y2)
            elif op[0] == "rect":
                _, x, y, w, h, width, fill = op
                c.setLineWidth(width)
                c.setDash()
                if fill:
                    c.setFillColorRGB(*fill)
                c.rect(x, H - y - h, w, h, stroke=1, fill=1 if fill else 0)
        c.showPage()
        c.save()

    def to_image(self, scale=2.0, paper=(252, 251, 247)):
        W, H = int(self.w * scale), int(self.h * scale)
        img = Image.new("RGB", (W, H), paper)
        d = ImageDraw.Draw(img)
        cache = {}
        for op in self.ops:
            if op[0] == "text":
                _, x, y, s, font, size, align = op
                key = (font, size)
                if key not in cache:
                    cache[key] = ImageFont.truetype(FONTS[font], max(6, int(round(size * scale))))
                anchor = {"l": "ls", "r": "rs", "c": "ms"}[align]
                d.text((x * scale, y * scale), s, font=cache[key], fill=(20, 20, 26), anchor=anchor)
            elif op[0] == "line":
                _, x1, y1, x2, y2, width, dash = op
                wpx = max(1, int(round(width * scale)))
                if dash:
                    L = ((x2 - x1) ** 2 + (y2 - y1) ** 2) ** 0.5
                    n = int(L / 4)
                    for i in range(0, n, 2):
                        a, b = i / n, min(1, (i + 1) / n)
                        d.line([((x1 + (x2 - x1) * a) * scale, (y1 + (y2 - y1) * a) * scale),
                                ((x1 + (x2 - x1) * b) * scale, (y1 + (y2 - y1) * b) * scale)], fill=(40, 40, 40), width=wpx)
                else:
                    d.line([(x1 * scale, y1 * scale), (x2 * scale, y2 * scale)], fill=(40, 40, 40), width=wpx)
            elif op[0] == "rect":
                _, x, y, w, h, width, fill = op
                f = tuple(int(c * 255) for c in fill) if fill else None
                d.rectangle([x * scale, y * scale, (x + w) * scale, (y + h) * scale], outline=(40, 40, 40),
                            width=max(1, int(round(width * scale))), fill=f)
        return img
