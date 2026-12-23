"""A photo of a handwritten expense sheet, turned into expense lines for Accounts to check.

sheet_reader.py finds the ruled table and reads the words on this computer. This module works out what each amount is:
its date, type and trip. Two printed layouts are in use:
  dates down the page, one column per type (the older "EXPENSES" sheet)
  types down the page, one column per date (the "Expenses Format" sheet)
Nothing read here is saved as an expense. Accounts check every line beside the photo first; `check` says why a line
needs a closer look, and each type is added up and held against the sheet's own total.
"""
import json
import re
import sqlite3
import subprocess
import tempfile
import time
from collections import defaultdict
from datetime import date, timedelta
from decimal import Decimal
from difflib import SequenceMatcher
from pathlib import Path

import expense_format
from database import fmt

ROOT = Path(__file__).resolve().parent
TIMEOUT = 420
# The older printed sheet, left to right: name and right edge as a share of the table width.
OLD = [("Date", .0655), ("Description", .2305), ("Petrol", .2935), ("Xerox", .347), ("Travelling", .4185), ("Water bottle", .488),
       ("Water can", .537), ("Training", .5945), ("Courier", .6455), ("Auto", .7055), ("Mattress", .7655), ("Stationery", .838),
       ("Room accessories", .9145), ("Other", 1)]
HEAD_WORDS = [("petrol", "Petrol"), ("xerox", "Xerox"), ("travel", "Travelling"), ("bottle", "Water bottle"), ("can", "Water can"),
              ("train", "Training"), ("tran", "Training"), ("courier", "Courier"), ("auto", "Auto"), ("mattress", "Mattress"),
              ("statio", "Stationery"), ("accessor", "Room accessories"), ("hotel", "Hotel / Lodge"), ("lodge", "Hotel / Lodge"),
              ("food", "Fooding"), ("other", "Other")]
LOOKS = {ord(a): b for a, b in zip("sSoOQDlI|!iGbBzZgq", "550000111116682299")}


def interpreter():
    import os
    return ROOT / ".venv-ocr" / ("Scripts/python.exe" if os.name == "nt" else "bin/python")


def photograph(raw, ext):
    """An upright PNG of the first page or photo."""
    import io
    from PIL import Image, ImageOps
    if ext == ".pdf":
        import pypdfium2 as pdfium
        with pdfium.PdfDocument(raw) as pdf:
            image = pdf[0].render(scale=2.5).to_pil()
    else:
        with Image.open(io.BytesIO(raw)) as source:
            image = ImageOps.exif_transpose(source).copy()
    image = image.convert("RGB")
    image.thumbnail((3600, 3600))
    return image


def scan(raw, ext):
    """(straightened photo as JPEG, words on it). Slow: about a minute."""
    if not interpreter().is_file():
        raise ValueError("The photo reader is not installed on this computer.")
    with tempfile.TemporaryDirectory() as folder:
        source, output, flat = (Path(folder) / n for n in ("sheet.png", "words.json", "flat.jpg"))
        photograph(raw, ext).save(source)
        try:
            subprocess.run([str(interpreter()), str(ROOT / "sheet_reader.py"), str(source), str(output), str(flat)],
                           timeout=TIMEOUT, check=True, capture_output=True)
            return flat.read_bytes(), json.loads(output.read_text(encoding="utf-8"))
        except (OSError, ValueError, subprocess.SubprocessError) as error:
            raise ValueError("The photo could not be read.") from error


# ---------------- Words to numbers and dates ----------------

def number(token):
    """(amount, ends with a 1 that may be the stroke of "/-", sure). None when the word is not an amount."""
    t = token.strip("()[]{}.,:;=₹→ ")
    t = re.sub(r"^(rs|inr)\.?", "", t, flags=re.I)
    dash = bool(re.search(r"\d\s*(/[-–—~]?|[1lI|][-–—~])$", t))
    t = re.sub(r"(/[-–—~]?|[1lI|][-–—~]|[-–—~]+)$", "", t) if dash else re.sub(r"[-–—~]+$", "", t)
    t = re.sub(r"(?<=\d)[.,](?=\d{3}$)", "", t)
    clear = bool(re.fullmatch(r"\d{1,6}(\.\d{1,2})?", t))
    if not clear:
        if len(t) < 2 or not (re.search(r"\d", t) or re.fullmatch(r"[sSG][oO0]+", t)):
            return None
        t = t.translate(LOOKS)
        if not re.fullmatch(r"\d{1,6}(\.\d{1,2})?", t):
            return None
    value = Decimal(t)
    if not 1 <= value < 1_000_000 or (len(t) > 1 and t[0] == "0"):
        return None
    return value, dash, clear


def amounts(word, alone):
    """Amounts inside one read word, each with its place across the word."""
    if word.get("pieces"):
        out = []
        for piece in word["pieces"]:
            n = number(piece["text"]) if re.search(r"\d", piece["text"]) and " " not in piece["text"].strip() else None
            if n and n[0] >= 10 and piece["confidence"] >= .8:
                out.append(((n[0], n[1], n[2] and piece["confidence"] >= .9 and len(word["pieces"]) < 3), piece["box"]))
        return out
    text, (x1, y1, x2, y2) = word["text"], word["box"]
    parts = [(m[0], m.start(), m.end()) for m in re.finditer(r"\S+", text)]
    out = []
    for i, (part, a, b) in enumerate(parts):
        n = number(part)
        if n and re.search(r"\w\w|[2-9]", part) and (alone or i in (0, len(parts) - 1)):
            left, right = (x1 + (x2 - x1) * k / len(text) for k in (a, b))
            out.append((n, [int(left), y1, int(right), y2]))
    return out


def numeric(text):
    parts = text.split()
    return bool(parts) and all(number(p) or re.fullmatch(r"\W+", p) for p in parts)


def nearest_day(text, start, end):
    """(day, exact) for a handwritten date. The sheet's period limits what it can be, so a lost digit is still understood."""
    digits = re.sub(r"\D", "", text.translate(LOOKS))
    if len(digits) < 3:
        return None
    best = []
    day = date.fromisoformat(start)
    while day.isoformat() <= end:
        d, m, y, yy = f"{day.day:02d}", f"{day.month:02d}", str(day.year), f"{day.year % 100:02d}"
        forms = {a + s + b + s + c for a in {d, str(day.day)} for b in {m, str(day.month)} for c in ("", y, yy) for s in ("", "1")}
        forms |= {f[:-1] for f in forms if f.endswith("1") and len(f) > 5}
        score = max(SequenceMatcher(None, digits, f, autojunk=False).ratio() for f in forms)
        # The day is what tells two dates apart, so its digits count for more.
        score += .25 * max(SequenceMatcher(None, digits[:2], a, autojunk=False).ratio() for a in (d, str(day.day)))
        # A first digit lost at the edge of the cell is the usual slip: 2/12/26 is 12/12/26 before it is 20/12/26.
        score += .05 * any(f.endswith(digits) for f in forms)
        best.append((score, day.isoformat()))
        day += timedelta(days=1)
    best.sort(reverse=True)
    (score, found), second = best[0], best[1][0] if len(best) > 1 else 0
    if score < .8:
        return None
    return found, score > 1.2 and score - second > .02


def _head(text):
    t = text.lower()
    return next((c for w, c in HEAD_WORDS if w in t), None)


def _label(text):
    """The printed name of a type on the "Expenses Format" sheet."""
    clean = lambda s: re.sub(r"[^a-z]", "", s.lower())
    t = clean(text)
    if len(t) < 4:
        return None
    # The Hindi beside it is often read into the same piece, so the start of the text is compared as well.
    alike = lambda label: max(SequenceMatcher(None, part, label, autojunk=False).ratio() for part in (t, t[:len(label)]))
    best = max((alike(clean(label)), len(label), name) for name, label, _ in expense_format.HEADS.values())
    return best[2] if best[0] >= .74 else None


def _spread(values, gap):
    out = []
    for v in sorted(values):
        if not out or v - out[-1] >= gap:
            out.append(v)
    return out


def _mid(w, axis=1):
    return (w["box"][axis] + w["box"][axis + 2]) / 2


def _bands(edges, position):
    return next((i for i in range(len(edges) - 1) if edges[i] <= position < edges[i + 1]), None)


# ---------------- The two layouts ----------------

def _types_across(page, start, end):
    """The older sheet: a row for each trip, a column for each type."""
    width, words = page["width"], page["words"]
    rows, cols = _spread(page["rows"], 30), _spread(page["cols"], 30)
    first = rows[1] if len(rows) > 2 else page["height"] * .08
    heads = [(w, _head(w["text"])) for w in words if _mid(w) < first + 12]
    if sum(bool(c) for _, c in heads) < 4:
        return None
    left, right = (cols[0], cols[-1]) if len(cols) > 3 else (0, width)
    names = [None] * (len(cols) - 1)
    for w, c in heads:
        i = _bands(cols, _mid(w, 0))
        if c and i is not None:
            names[i] = c
    old = sum(1 for _, c in heads if c in {n for n, _ in OLD}) >= 7
    if old:
        # Use the known print; a drawn line close to where a line should be is more exact than the print.
        edges = [left]
        for _, share in OLD:
            at = left + share * (right - left)
            line = min(cols, key=lambda x: abs(x - at), default=at)
            edges.append(line if abs(line - at) < 20 else int(at))
        cols, names = edges, [n for n, _ in OLD]
    money = {i: n for i, n in enumerate(names) if n not in (None, "Date", "Description")}
    if not money:
        return None
    text_end = cols[min(money)]
    date_end = cols[1]
    total_words = [w for w in words if re.search(r"^\W*t[o0]ta[l1i]", w["text"], re.I) and w["box"][0] < text_end and _mid(w) > page["height"] * .5]
    total_top = rows[-2] if len(rows) > 3 else page["height"]
    if total_words:
        at = _mid(max(total_words, key=_mid))
        total_top = max([y for y in rows if y < at] or [at - 40])
    body = [w for w in words if first - 6 < _mid(w) < total_top]
    dates = []
    for w in body:
        if w["box"][0] < date_end - 20 and w["box"][0] < cols[0] + (date_end - cols[0]) * .6:
            lead = re.match(r"\W*[\dlIsSoO|][\dlIsSoOg|/\-.·•:,\s]{3,}", w["text"])
            found = lead and nearest_day(lead[0], start, end)
            if found and not re.fullmatch(r"\D*" + start[:4] + r"\D*", w["text"]):
                dates.append((_mid(w), *found, w["box"]))
    dates.sort()
    ruled = [y for y in rows if first - 10 <= y <= total_top + 10]

    def day_of(y):
        if not dates:
            return None
        band = _bands(ruled, y)
        same = [d for d in dates if band is not None and _bands(ruled, d[0]) == band]
        if same or band is None:
            return min(same or dates, key=lambda d: abs(d[0] - y)), bool(same)
        # A row without its own date carries on from the date above it.
        above = [d for d in dates if d[0] < y]
        return (above[-1], False) if above else None

    entries, totals = [], defaultdict(list)
    for w in words:
        alone = numeric(w["text"])
        for (value, dash, clear), box in amounts(w, alone):
            x, y = (box[0] + box[2]) / 2, (box[1] + box[3]) / 2
            i = _bands(cols, x)
            if i not in money or y <= first:
                continue
            item = dict(category=money[i], value=value, dash=dash, clear=clear and (alone or "pieces" in w) and w["confidence"] >= (.6 if "pieces" in w else .85), box=box, y=y)
            if y > total_top:
                totals[money[i]].append(item)
                continue
            found = day_of(y)
            item.update(date=found[0][1] if found else "", date_sure=bool(found and found[0][2] and found[1]), anchor=found[0][0] if found else None)
            entries.append(item)
    for item in entries:
        near = lambda w: item["anchor"] is not None and (lambda d: d and d[0][0] == item["anchor"])(day_of(_mid(w)))
        item["description"] = " ".join(w["text"] for w in sorted((w for w in body if w["box"][0] < text_end - 20 and _mid(w, 0) > date_end - 10
                                       and not numeric(w["text"]) and near(w)), key=lambda w: (round(_mid(w) / 30), w["box"][0])))
        notes = " ".join(w["text"] for w in body if w["box"][0] >= text_end - 20 and not numeric(w["text"]) and abs(_mid(w) - item["y"]) < 60)
        item["company"] = bool(re.search(r"paid\s*b|[qg9]r\s*c[o0]d", notes, re.I))
    return entries, totals


def _types_down(page, start, end):
    """The "Expenses Format" sheet: a row for each type, a column for each date."""
    words = page["words"]
    rows, cols = _spread(page["rows"], 8), _spread(page["cols"], 25)
    labels = []
    for w in words:
        if w["box"][0] < page["width"] * .3:
            name = _label(w["text"])
            if name:
                labels.append((_mid(w), name))
    if len({n for _, n in labels}) < 6 or len(cols) < 4:
        return None
    labels.sort()
    top = labels[0][0]
    dates = []
    # Dates written close together are read as one piece; their columns were read again one by one.
    for w in (piece for word in words for piece in word.get("pieces") or [word]):
        if _mid(w) < top - 4 and w["box"][0] > page["width"] * .25:
            found = nearest_day(w["text"], start, end)
            i = _bands(cols, _mid(w, 0))
            if found and i is not None:
                dates.append((i, *found))
    totals_at = next((_bands(cols, _mid(w, 0)) for w in words if _mid(w) < top - 4 and re.fullmatch(r"\W*t[o0]ta[l1]\W*", w["text"], re.I)), None)
    days = {i: (d, ok) for i, d, ok in reversed(dates)}
    if not days:
        return None

    def name_of(y):
        band = _bands(rows, y)
        same = [l for l in labels if band is not None and _bands(rows, l[0]) == band]
        near = min(same or labels, key=lambda l: abs(l[0] - y))
        return (near[1], bool(same)) if same or abs(near[0] - y) < page["height"] / 90 else (None, False)

    entries, totals = [], defaultdict(list)
    for w in words:
        alone = numeric(w["text"])
        for (value, dash, clear), box in amounts(w, alone):
            i, y = _bands(cols, (box[0] + box[2]) / 2), (box[1] + box[3]) / 2
            if y < top - page["height"] / 90 or i is None or (i not in days and i != totals_at):
                continue
            name, sure = name_of(y)
            if not name:
                continue
            item = dict(category=name, value=value, dash=dash, clear=clear and alone and sure and w["confidence"] >= .85, box=box, y=y,
                        description="", company=False)
            if i == totals_at:
                totals[name].append(item)
            else:
                item.update(date=days[i][0], date_sure=days[i][1])
                entries.append(item)
    for item in entries:
        i = _bands(cols, (item["box"][0] + item["box"][2]) / 2)
        item["description"] = " ".join(w["text"] for w in words if _bands(cols, _mid(w, 0)) == i and _mid(w) < top - 4
                                       and not nearest_day(w["text"], start, end))[:300]
    return entries, totals


def understand(page, start, end):
    """Expense lines and totals from the words on a sheet."""
    found = _types_down(page, start, end) or _types_across(page, start, end)
    if not found:
        return dict(rows=[], totals=[], problem="The table on this photo was not recognised. Type the lines beside the photo, "
                                                "or ask for a flat, bright photo of the whole sheet.")
    entries, totals = found
    # Many write 20/- and its stroke reads as a 1 (201). If the sheet does that, a last 1 is that stroke when the total agrees.
    slashes = any(x["dash"] for x in [*entries, *(t for ts in totals.values() for t in ts)])
    cut = lambda x: Decimal(str(x["value"])[:-1]) if not x["dash"] and x["value"] > 99 and str(x["value"]).endswith("1") else x["value"]
    summary = []
    for name in dict.fromkeys(x["category"] for x in entries):
        mine = [x for x in entries if x["category"] == name]
        written = [t for t in totals.get(name, [])]
        choices = [[x["value"] for x in mine]] + ([[cut(x) for x in mine]] if slashes else [])
        choices.reverse()
        goals = {t["value"] for t in written} | ({cut(t) for t in written} if slashes else set())
        used = next((c for c in choices if sum(c) in goals), None)
        agreed = used is not None
        used = used or choices[0]
        for x, value in zip(mine, used):
            x["changed"], x["value"], x["agreed"] = value != x["value"], value, agreed
        added = sum(used, Decimal(0))
        shown = added if agreed else (cut(written[-1]) if slashes else written[-1]["value"]) if written else None
        summary.append(dict(category=name, added=fmt(added), written=fmt(shown) if shown is not None else "", agrees=agreed))
    for name, ts in totals.items():
        if ts and not any(s["category"] == name for s in summary):
            summary.append(dict(category=name, added="0", written=fmt(ts[-1]["value"]), agrees=False))
    out = []
    for x in entries:
        why = []
        if not x["date"]:
            why.append("Date not read.")
        elif not x["date_sure"]:
            why.append("Check the date.")
        if not x["agreed"]:
            if not x["clear"] or x["changed"]:
                why.append("Amount not clear.")
            elif totals.get(x["category"]):
                why.append(f"{x['category']} does not add up to the total written on the sheet.")
        if x["company"]:
            why.append("The sheet says paid by QR.")
        out.append(dict(date=x["date"], category=x["category"], amount=fmt(x["value"]), description=re.sub(r"\s+", " ", x["description"]).strip()[:300],
                        paid="company" if x["company"] else "me", box=x["box"], check=" ".join(why)))
    out.sort(key=lambda x: (x["date"] or "9", x["box"][1], x["box"][0]))
    return dict(rows=out[:300], totals=summary, problem="")


# ---------------- Reading in the background ----------------

def read_one():
    """Read the next waiting sheet photo. False when nothing is waiting."""
    import field_links as fl
    from database import DATA, connect, transaction
    ready = "SELECT * FROM fs_sheet_read WHERE state IN ('Waiting','Reading') AND due<=? ORDER BY due,bill LIMIT 1"
    with connect() as db:
        if not db.execute(ready, (time.time(),)).fetchone():
            return False
    with transaction() as db:
        job = db.execute(ready, (time.time(),)).fetchone()
        if not job:
            return False
        job = dict(job)
        turn = job["attempts"] + 1
        # If FieldLedger is closed while reading, the photo is taken up again after this time.
        db.execute("UPDATE fs_sheet_read SET state='Reading',due=?,attempts=? WHERE bill=?", (time.time() + TIMEOUT + 60, turn, job["bill"]))
        bill = db.execute("SELECT name,digest FROM fs_bill WHERE id=?", (job["bill"],)).fetchone()
    flat, page, error = "", "", ""
    try:
        if turn > 3:
            raise ValueError("The photo could not be read.")
        image, words = scan((DATA / "files" / bill["digest"]).read_bytes(), Path(bill["name"]).suffix.lower())
        flat, page = fl._store(image), json.dumps(words, ensure_ascii=False)
    except Exception as problem:  # A photo that cannot be read must not stop the ones after it.
        error = str(problem) if isinstance(problem, ValueError) else "The photo could not be read."
    with transaction() as db:
        db.execute("UPDATE fs_sheet_read SET state=?,page=?,flat=?,error=? WHERE bill=? AND state='Reading' AND attempts=?",
                   ("Failed" if error else "Read", page, flat, error, job["bill"], turn))
    return True


def work(stop):
    while not stop.is_set():
        try:
            if read_one():
                continue
        except sqlite3.Error:
            pass
        stop.wait(2)
