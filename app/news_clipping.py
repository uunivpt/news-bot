"""Public Paper 4:5 clipping. Cache by displayed copy, never by request identity."""
from functools import lru_cache
from io import BytesIO

from PIL import Image, ImageDraw, ImageFont
from reportlab.graphics.barcode.qrencoder import QRCode, QRErrorCorrectLevel

from app.social_preview import _font

INK = "#20231f"
RED = "#ae3021"


def _face(size, bold, text):
    if bold and text.isascii():
        try:
            return ImageFont.truetype("DejaVuSerif-Bold.ttf", size)
        except OSError:
            pass
    return _font(size, bold, text)


def _lines(draw, text, font, width, limit):
    lines = []
    for word in text.split():
        if lines and draw.textlength(lines[-1] + " " + word, font) <= width:
            lines[-1] += " " + word
        elif len(lines) == limit or draw.textlength(word, font) > width:
            if not lines:
                lines.append(word[:60])
            while lines[-1] and draw.textlength(lines[-1] + "…", font) > width:
                lines[-1] = lines[-1][:-1]
            lines[-1] += "…"
            break
        else:
            lines.append(word)
    return lines


@lru_cache(maxsize=64)
def paper_png(title, excerpt, source, date, url):
    image = Image.new("RGB", (1080, 1350), "#f7efd9")
    draw = ImageDraw.Draw(image)

    def label(x, y, text, size, bold=False, color=INK):
        draw.text((x, y), text, font=_face(size, bold, text), fill=color, anchor="lt")

    draw.rectangle((72, 64, 1008, 72), fill=INK)
    label(72, 101, "PoliticsHub", 65, True)
    label(730, 125, "NEWS  /  CLIPPINGS", 26, color=RED)
    draw.line((72, 188, 1008, 188), fill=INK, width=3)
    label(72, 215, date, 29)
    for size in range(82, 37, -4):
        face = _face(size, True, title)
        heading = _lines(draw, title, face, 927, 10)
        if len(heading) * size * 1.25 <= 510 and not heading[-1].endswith("…"):
            break
    body_face = _face(37, False, excerpt)
    height = len(heading) * int(size * 1.25)
    lines = _lines(draw, excerpt, body_face, 927, (700 - height) // 52) if excerpt != title else []
    y = 290 + (700 - height - len(lines) * 52) // 2
    for line in heading:
        draw.text((72, y), line, font=face, fill=INK, anchor="lt")
        y += int(size * 1.25)
    if lines:
        draw.rectangle((72, y + 6, 172, y + 13), fill=RED)
        for line in lines:
            draw.text((72, y + 41), line, font=body_face, fill=INK, anchor="lt")
            y += 52
    draw.line((72, 1088, 1008, 1088), fill=INK, width=3)
    label(72, 1125, "SOURCE", 25, color=RED)
    source_face = _face(36, True, source)
    for i, line in enumerate(_lines(draw, source, source_face, 670, 2)):
        draw.text((72, 1167 + 45*i), line, font=source_face, fill=INK, anchor="lt")
    label(72, 1278, "politicshub.in  /  Scan to read", 28)

    qr = QRCode(None, QRErrorCorrectLevel.M)
    qr.addData(url)
    qr.make()
    count = len(qr.modules) + 8
    code = Image.new("1", (count, count), 1)
    for y, row in enumerate(qr.modules):
        for x, dark in enumerate(row):
            if dark:
                code.putpixel((4+x, 4+y), 0)
    edge = count * (230 // count)
    image.paste(code.resize((edge, edge), Image.Resampling.NEAREST), (1008-edge, 1109))
    output = BytesIO()
    image.save(output, "PNG", compress_level=3)
    return output.getvalue()
