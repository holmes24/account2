"""Draw a made-up photo of a filled Expenses Format, for the demo and the tests. No real sheet is used.

    python tools/sample_sheet_photo.py out.jpg 2026-12-11
"""
import random
import sys
from datetime import date, timedelta
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter, ImageFont

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from expense_format import HEADS  # noqa: E402

BANDS = {13: "TRAVELLING EXPENSES", 31: "LABOUR CHARGES", 40: "FOODING EXPENSES"}


def _font(names, size):
    for name in names:
        try:
            return ImageFont.truetype(name, size)
        except OSError:
            pass
    return ImageFont.load_default(size)


def draw(entries, start, name="Demo Supervisor", place="Demo Nagar", tilt=1.2, seed=4):
    """entries: {(column 0-9, category): rupees}. Returns a PIL image."""
    rnd = random.Random(seed)
    w, row_h, left, label_w, hindi_w, col_w = 2300, 40, 60, 470, 380, 118
    top = 60
    im = Image.new("RGB", (w, top + 66 * row_h + 80), "#f4f1ea")
    d = ImageDraw.Draw(im)
    printed, bold = _font(["arial.ttf", "DejaVuSans.ttf"], 24), _font(["arialbd.ttf", "DejaVuSans-Bold.ttf"], 28)
    hand = _font(["Inkfree.ttf", "segoepr.ttf", "DejaVuSans.ttf"], 34)
    y = lambda r: top + r * row_h
    x0 = left + label_w + hindi_w
    ink = (32, 42, 120)

    def write(x, r, text):
        d.text((x + rnd.randint(-4, 6), y(r) + rnd.randint(-3, 3)), text, font=hand, fill=ink, stroke_width=1, stroke_fill=ink)
    d.text((left, y(1)), "EXPENSES SHEET", font=bold, fill="black")
    d.text((left, y(3)), "Name :", font=printed, fill="black"); write(left + 90, 3, name)
    d.text((left, y(5)), "ULB / Place :", font=printed, fill="black"); write(left + 160, 5, place)
    labels = {8: "Date", 9: "Details of Expenses", **{r: h[1] for r, h in HEADS.items()}, 60: "Remark for Other Expenses", 62: "Total :"}
    for r in range(8, 63):
        d.line((left, y(r) - 4, x0 + 11 * col_w, y(r) - 4), fill="#333333", width=2)
        if r in BANDS:
            d.text((left + 8, y(r) + 4), BANDS[r], font=bold, fill="black")
        elif r in labels:
            d.text((left + 8, y(r) + 4), labels[r][:40], font=printed, fill="black")
    d.line((left, y(63) - 4, x0 + 11 * col_w, y(63) - 4), fill="#333333", width=2)
    for x in [left, left + label_w, *[x0 + k * col_w for k in range(12)]]:
        d.line((x, y(8) - 4, x, y(63) - 4), fill="#333333", width=2)
    d.text((x0 + 10 * col_w + 20, y(8) + 4), "Total", font=printed, fill="black")
    row_of = {h[0]: r for r, h in HEADS.items()}
    first = date.fromisoformat(start)
    for c in range(10):
        write(x0 + c * col_w + 12, 8, f"{first + timedelta(days=c):%d/%m}")
        total = sum(v for (k, _), v in entries.items() if k == c)
        if total:
            write(x0 + c * col_w + 18, 62, str(total))
    for (c, category), v in entries.items():
        write(x0 + c * col_w + 18, row_of[category], str(v))
    for category in {k[1] for k in entries}:
        write(x0 + 10 * col_w + 14, row_of[category], str(sum(v for k, v in entries.items() if k[1] == category)))
    write(x0 + 10 * col_w + 14, 62, str(sum(entries.values())))
    im = im.rotate(tilt, Image.BICUBIC, fillcolor="#b9b2a4")
    shade = Image.linear_gradient("L").resize(im.size).point(lambda v: 205 + v // 6)
    return Image.composite(im, Image.new("RGB", im.size, "#8c8577"), shade).filter(ImageFilter.GaussianBlur(.6))


SAMPLE = {(0, "Auto"): 40, (0, "Lunch"): 100, (1, "Petrol"): 200, (1, "Xerox"): 35, (2, "Lunch"): 100, (2, "Dinner"): 100, (3, "Govt / private bus"): 65,
          (3, "Water bottle"): 20, (4, "Auto"): 60, (4, "Courier"): 80, (6, "Petrol"): 300, (6, "Lunch"): 100, (8, "Stationery"): 145}

if __name__ == "__main__":
    draw(SAMPLE, sys.argv[2]).save(sys.argv[1], quality=88)
