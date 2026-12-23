"""Read a photo of the filled-in Expenses Format on this computer (Tesseract). Nothing is sent anywhere.

The printed form does most of the work: the printed names on the left give the rows, the ruled lines give the
date columns, and only boxes with ink in them are read. Handwriting is often misread, so every figure is only a
suggestion. A figure counts as "agrees with the total" when it adds up with others to the sheet's own TOTAL row or
Total column. Everything else is marked to check against the photo.
"""
import csv
import io
import os
import re
import shutil
import subprocess
import tempfile
from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta
from itertools import product
from difflib import SequenceMatcher
from pathlib import Path

from PIL import Image, ImageChops, ImageFilter, ImageOps

from database import require
from expense_format import HEADS

DATE_ROW, TOTAL_ROW, COLUMNS = 8, 62, 10
WIDTH = 2400


def _tesseract(im, *args):
    binary = os.environ.get("TESSERACT_CMD") or shutil.which("tesseract") or r"C:\Program Files\Tesseract-OCR\tesseract.exe"
    require(Path(binary).is_file(), "The reader (Tesseract) is not installed on this computer. Type the lines from the photo.")
    with tempfile.TemporaryDirectory() as d:
        path = Path(d) / "scan.png"
        im.save(path)
        p = subprocess.run([binary, str(path), "stdout", "-l", "eng", *args], capture_output=True, timeout=90,
                           env={**os.environ, "OMP_THREAD_LIMIT": "1"}, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    return p.stdout.decode("utf8", "replace") if p.returncode == 0 else ""


def _profile(im, axis):
    """Average ink along each row (axis 0) or column (axis 1)."""
    return list(im.resize((1, im.height) if axis == 0 else (im.width, 1), Image.BOX).getdata())


def _ink(gray):
    """Dark strokes as white on black, with shadows and paper colour removed."""
    paper = gray.filter(ImageFilter.MedianFilter(3)).resize((max(1, gray.width // 16), max(1, gray.height // 16)), Image.BOX)
    paper = paper.filter(ImageFilter.MaxFilter(5)).filter(ImageFilter.GaussianBlur(2)).resize(gray.size, Image.BILINEAR)
    return ImageChops.subtract(paper, gray)


def _straighten(gray):
    small = _ink(gray.resize((800, max(1, gray.height * 800 // gray.width))))

    def sharp(angle):
        p = _profile(small.rotate(angle, Image.BILINEAR), 0)
        return sum((a - b) ** 2 for a, b in zip(p, p[1:]))
    best = max((n / 2 for n in range(-12, 13)), key=sharp)
    best = max((best + n / 10 for n in range(-4, 5)), key=sharp)
    return gray.rotate(best, Image.BICUBIC, fillcolor=255) if abs(best) > .05 else gray


def _rows(gray):
    """Where each printed row is, from the printed names on the left. {form row: y}"""
    left = gray.crop((0, 0, gray.width * 45 // 100, gray.height))
    lines = {}
    for psm in ("6", "11"):
        for r in csv.DictReader(io.StringIO(_tesseract(left, "--psm", psm, "tsv")), delimiter="\t", quoting=csv.QUOTE_NONE):
            if (r.get("text") or "").strip() and float(r["conf"]) > 20:
                lines.setdefault((psm, r["block_num"], r["par_num"], r["line_num"]), []).append(r)
    found = []
    for words in lines.values():
        text = re.sub(r"[^a-z ]", " ", " ".join(w["text"] for w in words).lower())
        y = sum(int(w["top"]) + int(w["height"]) / 2 for w in words) / len(words)
        found.append((y, " ".join(text.split())))
    names = {r: re.sub(r"[^a-z ]", " ", label.lower()) for r, (_, label, _) in HEADS.items()}
    names.update({DATE_ROW: "date", TOTAL_ROW: "total"})
    hits = []
    for y, text in found:
        for r, name in names.items():
            name = " ".join(name.split())
            score = max(SequenceMatcher(None, name, text[:len(name) + k]).ratio() for k in (0, 3)) if text else 0
            if score >= .74:
                hits.append((y, r, score))
    # The rows run down the page in order: keep the best chain of matches that does too.
    hits.sort()
    best = []
    for i, (y, r, score) in enumerate(hits):
        before = max((best[j] for j in range(i) if hits[j][1] < r and hits[j][0] < y - 4), key=lambda b: b[0], default=(0, []))
        best.append((before[0] + score, [*before[1], (r, y)]))
    chain = max(best, key=lambda b: b[0], default=(0, []))[1]
    require(len(chain) >= 8, "The printed names on this sheet could not be read. Take the photo again from straight above, in good light, or type the lines.")
    out = dict(chain)
    known = sorted(out)
    for r in [DATE_ROW, *HEADS, TOTAL_ROW]:
        if r in out:
            continue
        a = max((k for k in known if k < r), default=None)
        b = min((k for k in known if k > r), default=None)
        if a is None:
            a, b = known[0], known[1]
        elif b is None:
            a, b = known[-2], known[-1]
        out[r] = out[a] + (out[b] - out[a]) * (r - a) / (b - a)
    return out


def _columns(ink, top, bottom):
    """The twelve ruled lines around the ten date columns and the Total column, evenly spaced. Returns (first line, step)."""
    band = ink.crop((0, int(top), ink.width, int(bottom)))
    w = 1200
    p = _profile(band.resize((w, band.height), Image.BOX), 1)
    line = [max(p[max(0, i - 1):i + 2]) - (p[max(0, i - 5)] + p[min(w - 1, i + 5)]) / 2 for i in range(w)]
    best = (0, 0, 0)
    for step in range(28, 90):
        for tenth in range(0, 10):
            s = step + tenth / 10
            for x in range(w * 25 // 100, int(w - 11 * s)):
                strength = [min(line[round(x + k * s)], 40) for k in range(12)]
                score = sum(strength) + 3 * sorted(strength)[2]
                if score > best[0]:
                    best = (score, x, s)
    require(best[0] > 60, "The columns of this sheet could not be found. Take the photo again with the whole sheet inside it, or type the lines.")
    k = ink.width / w
    return best[1] * k, best[2] * k


def _figure(text):
    text = text.strip().replace(" ", "").replace(",", "")
    text = re.sub(r"[/\-=.]+$", "", text)
    return text if re.fullmatch(r"\d{1,5}(\.\d{1,2})?", text) and float(text) > 0 else ""


def read(raw, start, end):
    """dict(rows=[{date, category, amount, agrees}], unread=[{date, category}], notes=[…]) for a photo of the form."""
    try:
        with Image.open(io.BytesIO(raw)) as src:
            gray = ImageOps.exif_transpose(src).convert("L")
    except OSError as e:
        raise ValueError("Only a photo can be read. For a PDF, type the lines from it.") from e
    gray = ImageOps.autocontrast(gray.resize((WIDTH, max(1, gray.height * WIDTH // gray.width)), Image.LANCZOS), cutoff=1)
    gray = _straighten(gray)
    at = _rows(gray)
    ink = _ink(gray)
    order = [DATE_ROW, *HEADS, TOTAL_ROW]
    height = sorted((at[b] - at[a]) / (b - a) for a, b in zip(order, order[1:]))[len(order) // 2]
    left, step = _columns(ink, at[DATE_ROW], at[TOTAL_ROW])

    def cell(r, c):
        """The inside of one box, or None when nothing is written there."""
        x, y, half = left + c * step, at[r], height * .56
        box = (int(x + step * .07), int(y - half), int(x + step * .95), int(y + half))
        strokes = ink.crop(box).point(lambda v: 255 if v > 55 else 0)
        # Ruled lines run right across the box. Handwriting does not.
        across, down = _profile(strokes, 0), _profile(strokes, 1)
        a = max((i + 1 for i, v in enumerate(across[:len(across) // 3]) if v > 140), default=0)
        b = min((i for i, v in enumerate(across) if i > len(across) * 2 // 3 and v > 140), default=len(across))
        l = max((i + 1 for i, v in enumerate(down[:len(down) // 6]) if v > 170), default=0)
        inner = strokes.crop((l, a, strokes.width, b))
        if not inner.width or not inner.height or sum(_profile(inner, 0)) / inner.height < 255 * .012:
            return None
        found = inner.getbbox()
        if not found or found[3] - found[1] < height * .2:
            return None  # A dash or a speck, not a figure.
        clean = ImageOps.invert(ink.crop((box[0] + l, box[1] + a, box[2], box[1] + b)).point(lambda v: min(255, v * 2)))
        return ImageOps.expand(clean.resize((clean.width * 80 // max(1, clean.height), 80), Image.LANCZOS), 20, 255)

    wanted = {(r, c): im for r in order for c in range(COLUMNS + 1) if (im := cell(r, c)) is not None}

    def look(item):
        (r, c), im = item
        letters = "0123456789/-." if r == DATE_ROW else "0123456789.,"
        return (r, c), _tesseract(im, "--psm", "7", "-c", "tessedit_char_whitelist=" + letters).strip()
    with ThreadPoolExecutor(max(2, min(4, os.cpu_count() or 2))) as pool:
        seen = dict(pool.map(look, wanted.items()))

    first, last = date.fromisoformat(start), date.fromisoformat(end)
    offsets = {}
    for c in range(COLUMNS):
        m = re.match(r"\d{1,2}", seen.get((DATE_ROW, c), ""))
        for d in (first + timedelta(days=n) for n in range((last - first).days + 1)):
            if m and d.day == int(m[0]):
                offsets.setdefault((d - first).days - c, []).append(c)
    # The columns are normally one day each. Where that cannot be read, the first column is the first date.
    shift = max(offsets, key=lambda k: len(offsets[k]), default=0)
    certain = len(offsets.get(shift, [])) >= 2
    shift = shift if certain else 0
    day_of = {c: (first + timedelta(days=c + shift)).isoformat() for c in range(COLUMNS) if 0 <= c + shift <= (last - first).days}

    value = {k: _figure(v) for k, v in seen.items() if k[0] != DATE_ROW}
    adds = lambda keys, total: bool(total) and all(value[k] for k in keys) and abs(sum(float(value[k]) for k in keys) - float(total)) < .005
    by_col = {c: [(r, c) for r in HEADS if (r, c) in value] for c in range(COLUMNS)}
    by_row = {r: [(r, c) for c in range(COLUMNS) if (r, c) in value] for r in HEADS}
    # Where a column does not add up, look at its boxes again in two other ways and keep the reading that does.
    doubtful = [k for c, keys in by_col.items() if len(keys) <= 6 and not adds(keys, value.get((TOTAL_ROW, c), "")) for k in [*keys, (TOTAL_ROW, c)] if k in wanted]
    with ThreadPoolExecutor(max(2, min(4, os.cpu_count() or 2))) as pool:
        again = list(pool.map(lambda job: (job[0], _figure(_tesseract(wanted[job[0]], "--psm", job[1], "-c", "tessedit_char_whitelist=0123456789.,"))),
                              [(k, psm) for k in doubtful for psm in ("8", "13")]))
    ways = {k: [v for v in dict.fromkeys([value[k], *[f for j, f in again if j == k]]) if v] for k in doubtful}
    for c, keys in by_col.items():
        if (TOTAL_ROW, c) not in ways or not all(ways.get(k) for k in keys):
            continue
        fits = [pick for pick in product(*[ways[k] for k in keys]) if any(abs(sum(map(float, pick)) - float(t)) < .005 for t in ways[TOTAL_ROW, c])]
        if len(fits) == 1 and len(keys) > 1:
            value.update(zip(keys, fits[0]))
            value[TOTAL_ROW, c] = str(sum(map(float, fits[0])))
    for k in doubtful:
        value[k] = value[k] or next(iter(ways[k]), "")
    down = {k for c, keys in by_col.items() if adds(keys, value.get((TOTAL_ROW, c), "")) for k in keys}
    along = {k for r, keys in by_row.items() if adds(keys, value.get((r, COLUMNS), "")) for k in keys}
    # One figure alone beside its total can be misread the same way twice, so it needs both totals.
    good = {k for k in down if len(by_col[k[1]]) > 1} | {k for k in along if len(by_row[k[0]]) > 1} | (down & along)
    out, unread = [], []
    for (r, c) in sorted((k for k in value if k[0] in HEADS and k[1] in day_of), key=lambda k: (k[1], k[0])):
        line = dict(date=day_of[c], category=HEADS[r][0], amount=value[r, c], agrees=(r, c) in good)
        out.append(line)
        if not line["amount"]:
            unread.append(dict(date=line["date"], category=line["category"]))
    notes = []
    if not certain:
        notes.append("The dates on the sheet were not clear. The first column is taken as the first date of the cycle, so check the dates too.")
    require(out, "No figures were found in the boxes of this sheet. Type the lines from the photo.")
    return dict(rows=out, unread=unread, notes=notes)
