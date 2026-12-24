"""Bill photos sent by field supervisors (WhatsApp photos of tickets, receipts, app screenshots).

The accountant uploads the photos for a supervisor. FieldLedger reads each photo with the local OCR
(Tesseract) and suggests a date, category and amount where the print is clear. Clear receipts can populate a draft. Ambiguous receipts wait for Accounts.
Handwritten slips and Marathi/Hindi print are usually not readable; then the accountant types the figures.
"""
import hashlib
from functools import lru_cache
import io
import json
import re
from pathlib import Path

from database import DATA, audit, clean, day, insert, now, one, require, rows
import supervisor_expenses as se

SCHEMA = """
CREATE TABLE IF NOT EXISTS fs_bill(
 id INTEGER PRIMARY KEY, supervisor INTEGER NOT NULL REFERENCES fs_supervisor(id),
 name TEXT NOT NULL, digest TEXT NOT NULL, uploaded_by INTEGER, uploaded_at TEXT NOT NULL,
 text TEXT NOT NULL DEFAULT '', guess TEXT NOT NULL DEFAULT '{}', status TEXT NOT NULL DEFAULT 'To check',
 sheet INTEGER, line INTEGER, note TEXT NOT NULL DEFAULT '', done_by INTEGER, done_at TEXT);
CREATE INDEX IF NOT EXISTS fs_bill_sup ON fs_bill(supervisor, status);
CREATE TABLE IF NOT EXISTS fs_bill_archive(
 bill INTEGER PRIMARY KEY REFERENCES fs_bill(id) ON DELETE CASCADE,
 done_at TEXT, archived_at TEXT NOT NULL);
"""
IMAGES = {".jpg", ".jpeg", ".png", ".webp", ".pdf"}
MAX_BYTES = 15 * 1024 * 1024


def migrate(db):
    db.executescript(SCHEMA)


# Words on common bills -> expense category used on the paper form.
_CATS = [
    ("Hotel / Lodge", r"guest ?house|hotel|lodge|room booked|tariff|traiff|check ?out|cheque out"),
    ("Courier", r"parcel|courier|luggage|transport|lr no|delivery receipt"),
    ("Porter & labour", r"\bhama|loading|unloading|labour|porter|8ft|1ton|tempo|trip details"),
    ("Auto", r"auto ride|\bauto\b|rickshaw|rapido|bajaj re"),
    ("Travelling", r"ticket|journey|railway|metro|fare|cidco|uts|msrtc|bus|\bkm\b|cab|uber|ola"),
    ("Xerox", r"xerox|print ?out|photocopy|zerox"),
    ("Stationery", r"stationery|stationary|\bpens?\b|\bfiles?\b"),
    ("Water bottle", r"water|bisleri|पाणी|pani"),
    ("Fooding", r"meal|food|thali|restaurant|hotel bill|lunch|dinner|\btea\b"),
    ("Mobile recharge", r"recharge|prepaid"),
]
_MONTHS = {m: i for i, m in enumerate(["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"], 1)}


# Printed train and metro tickets. Every railway ticket carries the same service code, 996411.
_RAIL = r"996411|indian ?railway|ordinary journey|journey should comm"
_METRO = r"ticket number|ticket type|do not fold the qr"
_EACH_TICKET = (r"9964.?11", r"equipment ?id", r"valid ?upto", r"ticket ?number", r"ticket ?type")
_TICKETS = r"\[(\d) tickets in this photo(?:: ([\d.+ ]+))?\]"


def _is_ticket(low):
    return bool(re.search(_RAIL, low) or re.search(_METRO, low))


def _fares(low):
    """The fares printed on train or metro tickets."""
    # Train fares are always in steps of five rupees, so 18 is a 10 whose crossed zero was read as 8.
    rail = [x for x in re.findall(r"\b[rb]s[. (]{0,4}(\d{1,4}) ?/", low) if int(x) and int(x) % 5 == 0] if re.search(_RAIL, low) else []
    return rail or re.findall(r"a[a-z]e[\W_]{0,6}inr ?(\d{1,4})\b", low)


def _ticket_guess(low):
    """Date and fare of a train or metro ticket. The same ticket is read several times, so the date seen most is used."""
    from collections import Counter
    year = int(now()[:4])
    dates = Counter()
    for d, m, y in re.findall(r"(?<!\d)(?=(\d{2})[-/.] ?(\d{2})[-/. ]{1,2}(20\d{2}))", low):
        if 1 <= int(d) <= 31 and 1 <= int(m) <= 12 and year - 2 <= int(y) <= year + 1:
            dates[f"{y}-{m}-{d}"] += 1
    date = dates.most_common(1)[0][0] if dates else ""
    many = re.search(_TICKETS, low)
    if many:
        each = re.findall(r"\d+", many[2] or "")
        return dict(date=date, category="Travelling", amount=str(sum(map(int, each))) if each else "",
                    review_amount=True, tickets=int(many[1]))
    fares = set(_fares(low))
    return dict(date=date, category="Travelling", amount=fares.pop() if len(fares) == 1 else "")


def guess(text, uploaded_on=""):
    """Best-effort suggestion from OCR text. Every field may be blank; the accountant always checks it."""
    t = text or ""
    low = t.lower()
    if re.search(r"expenses? period|name & contact|name of the project co", low):
        # A whole filled-in expense form, not a single bill: it is typed in with "Enter bill".
        return dict(date="", category="", amount="", whole_sheet=True)
    if _is_ticket(low):
        return _ticket_guess(low)
    category = next((c for c, pat in _CATS if re.search(pat, low)), "")
    date = ""
    year_now = int((uploaded_on or now())[:4])
    for d, m, y in re.findall(r"\b(\d{1,2})[-/.](\d{1,2})[-/.](\d{4}|\d{2})\b", t):
        y = int(y) + (2000 if len(y) == 2 else 0)
        if 1 <= int(d) <= 31 and 1 <= int(m) <= 12 and year_now - 2 <= y <= year_now + 1:
            date = f"{y:04d}-{int(m):02d}-{int(d):02d}"
            break
    if not date:
        hit = re.search(r"\b(\d{1,2})\s+(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\b", low)
        if hit:
            date = f"{year_now:04d}-{_MONTHS[hit[2]]:02d}-{int(hit[1]):02d}"
    amount = _amount(low)
    currency = r"(?:₹|\brs\.?|\binr)[ \t:=\-]{0,12}([0-9oil]{1,6}(?:[.,][0-9oil]{2})?)(?=\s|$|/-)"
    tokens = re.findall(currency, low)
    if date and category and any(re.search("[oil]", t) for t in tokens):
        # OCR often confuses O with zero and I with one on handwritten slips.
        # Only suggest a single currency-marked value, never auto-post a repair.
        prices = set()
        for token in tokens:
            if re.search(r"\d", token):
                price = _money(token.translate(str.maketrans("oil,", "011.")))
                if price:
                    prices.add(price)
        repaired = prices.pop() if len(prices) == 1 else ""
        return dict(date=date, category=category, amount=repaired, review_amount=True)
    if not amount and date and category:
        # Two OCR passes can agree on the price but miss a table's total label.
        # A repeated unit price is also possible, so only suggest it for review.
        prices = re.findall(r"(?<![\w.,/])(\d{1,6}\.\d{2})(?![\w.,/])", low)
        if prices and re.search(_RIDE + re.escape(prices[0]), low):
            prices = []
        if len(prices) >= 2 and len(set(prices)) == 1 and _money(prices[0]):
            return dict(date=date, category=category, amount=prices[0], review_amount=True)
    return dict(date=date, category=category, amount=amount)


_NUM = r"(\d{1,3}(?:,\d{2,3})+(?:\.\d{1,2})?|\d{1,6}(?:\.\d{1,2})?)"
# Labels in the order they are trusted: a printed total beats a fare, which beats any "amount" or "rs".
_TOTALS = [r"grand\s*total",
           r"net\s*(?:amount|payable|total)|total\s*(?:amount|payable|paid|fare|rs|inr)|amount\s*paid|bill\s*amount",
           r"\btotal\b|trip\s*fare|\bfare\b"]
_WORDS = {w: i for i, w in enumerate("zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen "
                                     "fifteen sixteen seventeen eighteen nineteen".split())}
_WORDS.update({w: 10 * i for i, w in enumerate("_ _ twenty thirty forty fifty sixty seventy eighty ninety".split()) if i >= 2})


# "₹141.47 - Bajaj" in a ride app: the rupee sign is read as a digit, 2141.47.
_RIDE = r"(?m)^\W*(?=[237]\d+\.\d{2}\s*-\s*[a-z])"


def _money(x):
    try:
        v = float(x.replace(",", ""))
    except ValueError:
        return ""
    return x.replace(",", "") if 0 < v <= 200000 else ""


def _in_words(low):
    """'Amount in words: Two hundred fifty rupees only' -> '250'."""
    hit = re.search(r"(?:in words)\s*[:\-]?\s*(?:rs\.?|rupees|inr)?\s*([a-z \-]+?)\s*(?:rupees|only|\.|$)", low, re.M)
    if not hit:
        return ""
    total = part = 0
    seen = False
    for w in re.split(r"[\s\-]+", hit[1].strip()):
        if w in _WORDS:
            part += _WORDS[w]; seen = True
        elif w == "hundred":
            part = max(part, 1) * 100; seen = True
        elif w == "thousand":
            total += max(part, 1) * 1000; part = 0; seen = True
        elif w == "lakh":
            total += max(part, 1) * 100000; part = 0; seen = True
        elif w not in ("and", ""):
            return ""
    return _money(str(total + part)) if seen else ""


def _amount(low):
    """The bill total from OCR text. A label's own line is read first (the last figure on it, where totals are
    printed); a label alone on its line takes a lone figure on the next line. Then the amount in words."""
    lines = [x for x in low.splitlines() if x.strip()]
    for label in _TOTALS:
        for i, line in enumerate(lines):
            hit = re.search(label, line)
            if not hit:
                continue
            after = re.sub(r"\(\s*\d\s*\)", " ", line[hit.end():])  # "Amount (₹)" is often read as "Amount (2)"
            # A lone digit beside a handwritten total is a piece of a longer figure.
            found = [m for m in (_money(x) for x in re.findall(_NUM, after)) if m and len(m) > 1]
            if not found and i + 1 < len(lines) and re.fullmatch(r"[\s|:₹=\-]*(?:rs\.?|inr)?[\s₹]*" + _NUM + r"[\s|/\-=]*", lines[i + 1]):
                found = [m for m in (_money(x) for x in re.findall(_NUM, lines[i + 1])) if m]
            if found:
                return found[-1]
    words = _in_words(low)
    if words:
        return words
    # Handwritten single-item slips often end the price with /-. OCR can turn
    # the rupee sign into "2." and the final dash into "7-".
    slip_prices = set()
    for line in lines:
        if not any(re.search(pattern, line) for _, pattern in _CATS):
            continue
        price = re.search(r"(?:^|[\s₹=])" + _NUM + r"\s*/\s*(?:7\s*)?[-–—]\s*$", line)
        if price and _money(price[1]):
            slip_prices.add(_money(price[1]))
    if len(slip_prices) == 1:
        return slip_prices.pop()
    for pat in (r"(?:amount|rs\.?|inr|₹)\s*[:=\-]?\s*(\d{1,6}(?:\.\d{1,2})?)", r"(\d{1,6}\.\d{2})\s*-\s*[a-z]"):
        # "Rs.10/- per day will be charged per parcel" is a rule of the shop, not the price.
        found = [m for m in (_money(x) for line in lines if not re.search(r"\bper (?:day|parcel)", line)
                             for x in re.findall(pat, line)) if m]
        if found:
            return "" if re.search(_RIDE + re.escape(found[0]), low) else found[0]
    return ""


CHECK_AMOUNT = "[Compare the amount with the photo]"
MISMATCH = "The total read does not match the prices on the bill. Enter the amount from the photo."


def _without_lines(im):
    """Black ink on white, with the ruled lines of a hand-drawn table taken out: they hide the words inside the boxes."""
    from PIL import Image, ImageChops, ImageFilter, ImageOps
    gray = ImageOps.exif_transpose(im).convert("L")
    gray.thumbnail((2000, 2000))
    if max(gray.size) < 1400:
        gray = gray.resize((gray.width * 2, gray.height * 2))
    # Compared with the paper around it, so a shadow across the page does not turn black.
    paper = gray.filter(ImageFilter.MaxFilter(9)).filter(ImageFilter.GaussianBlur(25))
    ink = ImageChops.subtract(paper, gray).point(lambda v: 255 if v > 45 else 0)
    w, h = ink.size
    dots = ink.tobytes()
    kept = bytearray(dots)
    for y in range(h):
        for run in re.finditer(b"\xff{%d,}" % max(60, w // 12), dots[y * w:(y + 1) * w]):
            kept[y * w + run.start():y * w + run.end()] = bytes(run.end() - run.start())
    for x in range(w):
        for run in re.finditer(b"\xff{%d,}" % max(60, h // 12), dots[x::w]):
            kept[x + run.start() * w:x + run.end() * w:w] = bytes(run.end() - run.start())
    return ImageOps.invert(Image.frombytes("L", (w, h), bytes(kept)))


# Many printed bills put "Payment Mode : Cash" at the start of the total's own line.
_PAID_BY = r"(?:[\"'“”]?(?:payment\s+mode|mode\s+of\s+payment|paid\s+(?:by|in))\s*[:\-]*\s*(?:cash|card|online)\b[\s|,:]*)?"
_TOTAL_LINE = r"(?im)^[\s|]*" + _PAID_BY + r"(?:grand\s+)?total(?:\s+amount)?[\s:|=]*(?:inr|rs\.?|[₹¥%&£€$])?\s*" + _NUM + r"[ |/-]*$"


def plain_text(raw):
    """A photographed sheet read without its ruled lines."""
    import intake
    from PIL import Image
    with Image.open(io.BytesIO(raw)) as im:
        return intake.tesseract_text(_without_lines(im), psm=6)


def _adds_up(text, amount):
    """The total fits the prices printed above it. A bill that shows no other price has nothing to compare."""
    from decimal import Decimal
    total, fits, ends = Decimal(amount), set(), []
    for line in text.splitlines():
        if re.search(r"(?i)total", line):
            continue
        prices = [Decimal(x.replace(",", "")) for x in re.findall(r"(?<![\d.,/])(\d[\d,]*\.\d{2})(?![\d.,/])", line)]
        if prices:
            ends.append(prices[-1])
            fits.update(prices)
            fits.update(Decimal(n) * p for n in re.findall(r"(?<![\d.,/])(\d{1,4})(?![\d.,/])", line) for p in prices)
    return not ends or total in fits or total == sum(ends)


def _clear(text, g):
    return (all(g[k] for k in ("date", "category", "amount")) and not g.get("review_amount")
            and len(re.findall(_TOTAL_LINE, text.replace("\r\n", "\n"))) == 1 and _adds_up(text, g["amount"]))


def _table_text(im, text):
    """Read a ruled receipt again without its lines, when the first reading missed the date, the item or the total."""
    import intake
    first = guess(text)
    if first.get("whole_sheet") or _clear(text, first):
        return text
    again = intake.tesseract_text(_without_lines(im), psm=6)
    second = guess(again)
    if not all(second[k] for k in ("date", "category", "amount")) or second.get("review_amount"):
        # Not the whole receipt: use it only when it does not bring in a figure the first reading did not see.
        return text + "\n" + again if second["amount"] in ("", first["amount"]) else text
    if any(first[k] and first[k] != second[k] for k in ("date", "category", "amount")):
        better = _clear(again, second) and not (first["amount"] and _adds_up(text, first["amount"]))
        return "\n".join((again, text) if better else (text, again)) + "\n" + CHECK_AMOUNT
    # The total must be seen twice: in both readings, or beside the item as well. A rupee sign can be read as a digit.
    seen = first["amount"] == second["amount"] or len(re.findall(r"(?<![\d.,])" + re.escape(second["amount"]) + r"(?![\d.,])", again)) > 1
    return again if seen else again + "\n" + CHECK_AMOUNT


def _ticket_text(im, text):
    """Read a train or metro ticket again without its coloured background, and note when the photo shows several."""
    import intake
    from concurrent.futures import ThreadPoolExecutor
    from PIL import Image, ImageChops, ImageFilter, ImageOps
    rgb = ImageOps.exif_transpose(im).convert("RGB")
    rgb.thumbnail((1700, 1700))
    red, green, blue = rgb.split()

    def again(channel):
        paper = channel.filter(ImageFilter.MaxFilter(9)).filter(ImageFilter.GaussianBlur(20))
        ink = ImageChops.subtract(paper, channel).point(lambda v: min(255, int(v * 2.2)))
        clean = ImageOps.invert(ink)
        return intake.tesseract_text(clean.resize((clean.width * 3 // 2, clean.height * 3 // 2), Image.LANCZOS), psm=6)

    with ThreadPoolExecutor(2) as pool:
        more = list(pool.map(again, (red, ImageChops.lighter(ImageChops.lighter(red, green), blue))))
    best, fares = 1, []
    for one in more:  # One reading at a time: the first text already holds the photo more than once.
        low = one.lower()
        n = max(len(re.findall(label, low)) for label in _EACH_TICKET)
        found = _fares(low)
        if n > best:
            best, fares = n, []
        if n == best and len(found) == n:
            fares = found
    out = "\n".join([text, *more])
    if best > 1:
        out += f"\n[{best} tickets in this photo" + (": " + " + ".join(fares) if fares else "") + "]"
    return out


def _ocr(raw, ext):
    text = _read(raw, ext)
    if ext != ".pdf" and _is_ticket(text.lower()):
        try:
            from PIL import Image
            with Image.open(io.BytesIO(raw)) as im:
                im.load()
                return _ticket_text(im, text)
        except Exception:
            return text
    return text


def _read(raw, ext):
    try:
        from PIL import Image
        import intake
        if ext == ".pdf":
            import pypdfium2 as pdfium
            with pdfium.PdfDocument(raw) as pdf:
                return intake.ocr(pdf[0].render(scale=1.6).to_pil())
        with Image.open(io.BytesIO(raw)) as im:
            im.load()
            text = intake.ocr(im)
            if re.search(r"total", text, re.I) and _amount(text.lower()):
                try:
                    return _table_text(im, text)
                except Exception:
                    return text
            # Bills printed as tables with coloured bands: a second, black-and-white pass that keeps table rows
            # together usually reads the total line the first pass skipped. Both texts are kept for the suggestion.
            try:
                from PIL import ImageOps
                gray = ImageOps.exif_transpose(im).convert("L")
                if max(gray.size) < 1400:
                    gray = gray.resize((gray.width * 2, gray.height * 2))
                bw = gray.point(lambda v: 255 if v > 170 else 0)
                return _table_text(im, text + "\n" + intake.tesseract_text(bw, psm=4))
            except Exception:
                return text
    except Exception:
        return ""


@lru_cache(maxsize=128)
def _xerox_total(digest):
    """Read the label, total and item separately on the five-column Xerox Centre slip."""
    try:
        from PIL import Image, ImageOps
        import intake
        with Image.open(DATA / "files" / digest) as source:
            im = ImageOps.exif_transpose(source)
            w,h = im.size
            if not .84 < w/h < .99:
                return ""
            def cell(left,top,right,bottom):
                box = (round(left*w),round(top*h),round(right*w),round(bottom*h))
                return intake.tesseract_text(im.crop(box),psm=7).strip()
            if not re.fullmatch(r"total\s*:?",cell(.517,.667,.709,.724),re.I):
                return ""
            total = cell(.785,.667,.963,.724)
            if re.fullmatch(r"\d{1,6}\.\d{2}",total) and total == cell(.780,.492,.959,.606):
                return _money(total)
    except (OSError, ValueError, ImportError, RuntimeError):
        pass
    return ""


def _receipt_guess(text, digest, uploaded_on=""):
    g = guess(text, uploaded_on)
    if (digest and g.get("category") == "Xerox" and re.search(r"xerox\s+cent(?:re|er)",text,re.I)
            and not re.search(r"\btotal\b", text, re.I)):
        total = _xerox_total(digest)
        if total and (not g.get("amount") or float(g["amount"]) == float(total)):
            g.update(amount=total, verified_cells=True)
            g.pop("review_amount",None)
    return g


def receipt_period(db, sup, when, *, standard=False):
    from calendar import monthrange
    from datetime import date, timedelta
    dt = date.fromisoformat(when)
    scopes = () if standard else (f"sup:{sup['id']}", f"ulb:{sup['ulb']}", "accounts")
    for scope in scopes:
        cycle = db.execute("SELECT start,end FROM fs_cycle WHERE scope=?", (scope,)).fetchone()
        if cycle:
            anchor = date.fromisoformat(cycle["start"])
            size = (date.fromisoformat(cycle["end"]) - anchor).days + 1
            require(size > 0, "Invalid cycle.")
            start = dt - timedelta(days=(dt-anchor).days % size)
            return start.isoformat(), (start + timedelta(days=size-1)).isoformat()
    a,b = (1,10) if dt.day <= 10 else (11,20) if dt.day <= 20 else (21,monthrange(dt.year,dt.month)[1])
    return dt.replace(day=a).isoformat(), dt.replace(day=b).isoformat()


def _auto_receipt(db, u, sup, bid, text, g):
    require(not g.get("review_amount") and CHECK_AMOUNT not in text, "Check the suggested amount against the receipt total.")
    from datetime import date
    from decimal import Decimal
    when, category, amount = (g.get(k) for k in ("date", "category", "amount"))
    require(when and category in se.CATEGORIES and amount and Decimal(amount) <= se.LARGE_AMOUNT, "Check receipt details.")
    require(when <= now()[:10] and not sup["archived"], "Check date and supervisor.")
    dates = list(dict.fromkeys(re.findall(r"\b(\d{1,2})[-/.](\d{1,2})[-/.](\d{4})\b", text)))
    require(len(dates)==1 and date(*map(int,reversed(dates[0]))).isoformat()==when, "Check receipt date.")
    require(sum(bool(re.search(pattern,text.lower())) for _,pattern in _CATS)==1, "Check category.")
    totals = re.findall(_TOTAL_LINE, text)
    require(g.get("verified_cells") or (len(totals)==1 and Decimal(totals[0].replace(",",""))==Decimal(amount)), "Check total.")
    require(g.get("verified_cells") or _adds_up(text, amount), MISMATCH)
    require(not re.search(r"(?i)\b(qr|upi|advance|refund|balance|credit|due|paid by company)\b",text), "Check payment.")
    sid = sup["id"]
    matches = rows(db, f"SELECT period_start,period_end,status FROM fs_expense_sheet WHERE {se.ACTIVE_SHEET} AND supervisor=? AND period_start<=? AND period_end>=?", (sid,when,when))
    require(len(matches)<=1, "More than one period covers the receipt date.")
    if matches:
        require((matches[0]["status"] or "Draft") == "Draft", "The matching expense sheet is locked.")
        start,end = matches[0]["period_start"],matches[0]["period_end"]
    else:
        start,end = receipt_period(db, sup, when)
        # Continue an adjacent calendar period when the saved cycle would overlap it.
        if se.overlapping(db,sid,start,end):
            from datetime import timedelta
            a,b = receipt_period(db,sup,when,standard=True)
            previous = (date.fromisoformat(a)-timedelta(days=1)).isoformat()
            if db.execute(f"SELECT 1 FROM fs_expense_sheet WHERE {se.ACTIVE_SHEET} AND supervisor=? AND period_start=? AND period_end=?",
                          (sid,*receipt_period(db,sup,previous,standard=True))).fetchone():
                start,end = a,b
        require(not se._find_sheet(db,sid,start,end), "An archived sheet has this exact period. Review it before adding another bill.")
    require(not se.overlapping(db,sid,start,end), "Check overlapping periods.")
    require(not db.execute("SELECT 1 FROM fs_upload WHERE supervisor=? AND period_start<=? AND period_end>=? AND status IN ('Open','Settled')",
                           (sid,end,start)).fetchone(), "Comparison already started.")
    for row in db.execute("SELECT l.amounts FROM fs_expense_line l JOIN fs_expense_sheet e ON e.id=l.sheet WHERE e.supervisor=? AND l.date=?", (sid,when)):
        require(Decimal(json.loads(row[0]).get(category,"0")) != Decimal(amount), "Possible duplicate.")
    out = se._save_bill(db,u,dict(supervisor=sid,period_start=start,period_end=end,bill=f"Photo {bid}",
        lines=[dict(date=when,description=category,amounts={category:amount},note=f"Auto-read bill photo {bid}")]))
    line = db.execute("SELECT max(id) FROM fs_expense_line WHERE sheet=?", (out["id"],)).fetchone()[0]
    db.execute("UPDATE fs_bill SET status='Added',sheet=?,line=?,done_by=?,done_at=? WHERE id=?", (out["id"],line,u["id"],now(),bid))
    audit(db,u["id"],"Auto-added bill photo to draft","fs_bill",bid,f"Sheet {out['id']}")
    return dict(sheet=out["id"],date=when,category=category,amount=amount,start=start,end=end)


def read_text(raw, ext):
    """The print on a bill. Slow, so a caller can do it before opening a transaction and pass it to upload()."""
    return _ocr(raw, ext)


def upload(db, u, supervisor, name, raw, auto=False, draft=0, text=None):
    supervisor = se.submission_owner(db,u,supervisor)
    sup = se._supervisor(db, int(supervisor))
    name = Path(str(name or "bill.jpg").replace("\\", "/")).name[:200]
    ext = Path(name).suffix.lower()
    require(ext in IMAGES, "Upload a photo (JPG, PNG, WEBP) or a PDF of the bill.")
    require(0 < len(raw) <= MAX_BYTES, "Each photo must be under 15 MB.")
    digest = hashlib.sha256(raw).hexdigest()
    same = db.execute("SELECT b.id,b.status,b.line,e.period_start,e.period_end,l.date line_date,l.description line_desc FROM fs_bill b "
                      "LEFT JOIN fs_expense_sheet e ON e.id=b.sheet LEFT JOIN fs_expense_line l ON l.id=b.line "
                      "WHERE b.supervisor=? AND b.digest=?", (sup["id"], digest)).fetchone()
    retry = same and same["status"] == "To check" and auto and ext != ".pdf"
    if same and not retry:
        # Say where the earlier copy is, so the accountant is not left wondering why nothing new appeared.
        if same["status"] == "Added" and same["period_start"]:
            where = (f"already added to the sheet {se._ddmm(same['period_start'])} to {se._ddmm(same['period_end'])}"
                     + (f", line {se._ddmm(same['line_date'])} {same['line_desc'] or ''}".rstrip() if same["line_date"] else ""))
        elif same["status"] == "Not added":
            where = "already uploaded and marked not added (use Show all to put it back)"
        elif same["status"] == "With sheet":
            where = "already here with the supervisor's expense sheet"
        else:
            where = "already uploaded and waiting below to be checked"
        return dict(id=same["id"], duplicate=True, where=f"“{name}” is {where}.")
    if draft:
        se.writer(u)
        sheet = se._sheet_row(db, draft)
        se.unlocked(sheet)
        require(sheet["supervisor"] == sup["id"], "Check the supervisor.")
    target = DATA / "files" / digest
    if not target.exists():
        tmp = target.with_suffix(".tmp"); tmp.write_bytes(raw); tmp.replace(target)
    text = (_ocr(raw, ext) if text is None else text).replace("\r\n", "\n")
    g = _receipt_guess(text, digest if ext != ".pdf" else None)
    if retry:
        bid = same["id"]
        audit(db,u["id"],"Retried pending receipt","fs_bill",bid,name)
    else:
        bid = insert(db, "fs_bill", supervisor=sup["id"], name=name, digest=digest, uploaded_by=u["id"], uploaded_at=now(),
                     text=text[:20000], guess=json.dumps(g), status="To check")
        audit(db, u["id"], "Uploaded bill photo", "fs_bill", bid, f"{sup['name']} · {name}")
    reason = "Manual review selected." if not auto else "PDF needs review."
    if auto and ext != ".pdf":
        db.execute("SAVEPOINT auto_receipt")
        try:
            if draft and not sheet["period_start"] <= (g.get("date") or "") <= sheet["period_end"]:
                raise ValueError("Check the bill date against this draft period.")
            added = _auto_receipt(db,u,sup,bid,text,g)
            require(not draft or added["sheet"] == draft, "Check the destination sheet.")
        except (ValueError, OverflowError) as err:
            db.execute("ROLLBACK TO auto_receipt")
            reason = str(err)
        else:
            return dict(id=bid, duplicate=False, added=added)
        finally:
            db.execute("RELEASE auto_receipt")
    if g.get("tickets"):
        reason = f"This photo shows {g['tickets']} tickets. " + (
            "The amount is for all of them together. Check it with the photo." if g["amount"] else "Enter the total of all the tickets.")
    elif reason in ("Check receipt details.", "Check receipt date.", "Check total.") and not g.get("whole_sheet"):
        missing = [k for k in ("date", "category", "amount") if not g.get(k)]
        if missing:
            reason = f"Could not read the {' and '.join(missing) if len(missing) < 3 else 'date, category and amount'}. Enter from the photo."
        elif _is_ticket(text.lower()):
            reason = "Ticket read. Check it with the photo and press Add to sheet."
    if reason == MISMATCH:
        g["amount"] = ""  # A figure that is probably misread is not offered.
    g["review_reason"] = reason
    db.execute("UPDATE fs_bill SET guess=?,text=? WHERE id=?", (json.dumps(g),text[:20000],bid))
    return dict(id=bid, duplicate=False, review_reason=reason, guess=g)


def _row(r):
    x = dict(r)
    x["guess"] = json.loads(x.get("guess") or "{}")
    if x["status"] == "To check" and not x["guess"].get("whole_sheet") and (not x["guess"].get("amount") or x["guess"].get("review_amount")) and x.get("text"):
        reread = _receipt_guess(x["text"], x.get("digest"), x["uploaded_at"])
        x["guess"]["amount"] = reread["amount"]
        if reread.get("review_amount"):
            x["guess"]["review_amount"] = True
    x["readable"] = bool(x["guess"].get("amount") or x["guess"].get("date"))
    x.pop("text", None)
    return x


def listing(db, u, supervisor=0, status=""):
    se.reader(u)
    sql = ("SELECT b.*, s.name sup_name, s.code sup_code, e.period_start, e.period_end FROM fs_bill b JOIN fs_supervisor s ON s.id=b.supervisor "
           "LEFT JOIN fs_expense_sheet e ON e.id=b.sheet WHERE 1=1")
    if not status:
        sql += (" AND (b.status='To check' OR NOT EXISTS "
                "(SELECT 1 FROM fs_bill_archive a WHERE a.bill=b.id AND a.done_at IS b.done_at))")
    args = []
    if supervisor:
        sql += " AND b.supervisor=?"; args.append(int(supervisor))
    if status:
        sql += " AND b.status=?"; args.append(status)
    else:
        sql += " AND b.status!='With sheet'"  # Waiting with the supervisor's expense sheet, shown on its comparison.
    return [_row(r) for r in rows(db, sql + " ORDER BY b.status='To check' DESC, b.id DESC LIMIT 500", tuple(args))]


def file(db, u, bid):
    se.reader(u)
    b = one(db, "SELECT * FROM fs_bill WHERE id=?", (bid,))
    return DATA / "files" / b["digest"], b["name"]


def drafts(db, u, supervisor):
    se.reader(u)
    return rows(db, f"SELECT id,period_start,period_end FROM fs_expense_sheet WHERE {se.ACTIVE_SHEET} AND supervisor=? AND COALESCE(status,'Draft')='Draft' "
                    "ORDER BY period_end DESC", (int(supervisor),))


def add_to_sheet(db, u, bid, p):
    """One line on the supervisor's draft sheet, from the checked figures. into_sheet = an existing draft sheet
    (its period widens to the bill date if needed); without it a new sheet is made for the bill date."""
    se.writer(u)
    b = one(db, "SELECT * FROM fs_bill WHERE id=?", (bid,))
    require(b["status"] == "To check", "This photo is already dealt with.")
    when = day(p.get("date") or "")
    category = p.get("category") or ""
    require(category in se.CATEGORIES, "Choose the expense category.")
    line = dict(date=when, description=clean(p.get("description"), 500) or b["name"], amounts={category: p.get("amount")},
                payment_mode=clean(p.get("payment_mode"), 100), note=f"Bill photo: {b['name']}")
    body = dict(supervisor=b["supervisor"], period_start=when, period_end=when, lines=[line], bill=f"Photo {b['id']}")
    if p.get("standard_period") and not p.get("into_sheet"):
        start, end = receipt_period(db, se._supervisor(db, b["supervisor"]), when)
        body.update(period_start=start, period_end=end)
    if p.get("into_sheet"):
        body["into_sheet"] = int(p["into_sheet"])
    else:
        # The bill form's other destination is a separate draft for the receipt date.
        body["overlap"] = "separate"
    out = se.add_bill(db, u, body)
    line_id = db.execute("SELECT max(id) FROM fs_expense_line WHERE sheet=?", (out["id"],)).fetchone()[0]
    db.execute("UPDATE fs_bill SET status='Added', sheet=?, line=?, done_by=?, done_at=? WHERE id=?", (out["id"], line_id, u["id"], now(), bid))
    audit(db, u["id"], "Added bill photo to expense sheet", "fs_bill", bid, f"Sheet no. {out['id']}")
    return out


def attach(db, u, bid, p):
    """A bill that arrives after its expense was entered (often after it was paid): file the photo against that line.
    The line's amounts and the sheet's approval or payment do not change."""
    se.writer(u)
    b = one(db, "SELECT * FROM fs_bill WHERE id=?", (bid,))
    require(b["status"] == "To check", "This photo is already dealt with.")
    line = one(db, "SELECT l.id,l.sheet,e.supervisor FROM fs_expense_line l JOIN fs_expense_sheet e ON e.id=l.sheet WHERE l.id=?", (int(p.get("line") or 0),))
    require(line["supervisor"] == b["supervisor"], "That expense line is on another supervisor's sheet.")
    out = se.bill_status(db, u, line["id"], dict(action="received", note=clean(p.get("note"), 200) or f"Photo {b['name']}", photo=b["id"]))
    db.execute("UPDATE fs_bill SET status='Added', sheet=?, line=?, note=?, done_by=?, done_at=? WHERE id=?",
               (line["sheet"], line["id"], "Bill for an expense already entered", u["id"], now(), bid))
    audit(db, u["id"], "Filed late bill photo against expense line", "fs_bill", bid, f"Sheet no. {line['sheet']}, line {line['id']}")
    return out


def attach_to_line(db, u, line_id, name, raw):
    """Upload a bill photo straight onto an expense line, at any step (draft, approved or paid). Amounts never change.
    A line waiting for its bill is marked received; otherwise the photo is kept with the line."""
    se.writer(u)
    line = one(db, "SELECT l.*,e.supervisor,e.name sup_name,coalesce(e.status,'Draft') status FROM fs_expense_line l "
                   "JOIN fs_expense_sheet e ON e.id=l.sheet WHERE l.id=?", (int(line_id),))
    require(line["status"] != "Rejected", "This sheet is rejected.")
    name = Path(str(name or "bill.jpg").replace("\\", "/")).name[:200]
    ext = Path(name).suffix.lower()
    require(ext in IMAGES, "Upload a photo (JPG, PNG, WEBP) or a PDF of the bill.")
    require(0 < len(raw) <= MAX_BYTES, "Each photo must be under 15 MB.")
    digest = hashlib.sha256(raw).hexdigest()
    same = db.execute("SELECT b.id,b.status,b.line FROM fs_bill b WHERE b.supervisor=? AND b.digest=?", (line["supervisor"], digest)).fetchone()
    if same and same["status"] == "Added":
        raise ValueError("This photo is already attached" + (" to this line." if same["line"] == line["id"] else " to another expense line."))
    if same:
        bid = same["id"]
    else:
        target = DATA / "files" / digest
        if not target.exists():
            tmp = target.with_suffix(".tmp"); tmp.write_bytes(raw); tmp.replace(target)
        bid = insert(db, "fs_bill", supervisor=line["supervisor"], name=name, digest=digest, uploaded_by=u["id"], uploaded_at=now(),
                     text="", guess="{}", status="To check")
    d = json.loads(line["details"] or "{}")
    label = f"{se._ddmm(line['date'])} {line['description'] or ''}".strip()
    if d.get("bill_pending"):
        out = se.bill_status(db, u, line["id"], dict(action="received", note=f"Photo {name}", photo=bid))
        d = json.loads(one(db, "SELECT details FROM fs_expense_line WHERE id=?", (line["id"],))["details"] or "{}")
    else:
        s = se._sheet_row(db, line["sheet"])
        version = s["version"] + 1
        db.execute("UPDATE fs_expense_sheet SET version=?,modified=? WHERE id=?", (version, now(), s["id"]))
        se._history(db, u, s["id"], version, "Bill photo added", f"{label}: {name}. Amounts not changed.")
        out = dict(id=s["id"], version=version)
    d["bill_photos"] = list(dict.fromkeys([*(d.get("bill_photos") or []), bid]))
    db.execute("UPDATE fs_expense_line SET details=? WHERE id=?", (json.dumps(d), line["id"]))
    db.execute("UPDATE fs_bill SET status='Added', sheet=?, line=?, note=?, done_by=?, done_at=? WHERE id=?",
               (line["sheet"], line["id"], "Uploaded on the expense line", u["id"], now(), bid))
    audit(db, u["id"], "Uploaded bill photo on expense line", "fs_bill", bid, f"{line['sup_name']} · {name} · {label}")
    out["bill"] = bid
    return out


def skip(db, u, bid, p):
    se.writer(u)
    b = one(db, "SELECT * FROM fs_bill WHERE id=?", (bid,))
    require(b["status"] == "To check", "This photo is already dealt with.")
    note = clean(p.get("note"), 300)
    require(note, "Say why this photo is not added (for example: duplicate, already on the paper sheet, not a bill).")
    db.execute("UPDATE fs_bill SET status='Not added', note=?, done_by=?, done_at=? WHERE id=?", (note, u["id"], now(), bid))
    audit(db, u["id"], "Bill photo not added", "fs_bill", bid, note)
    return dict(ok=True)


def reopen(db, u, bid):
    se.writer(u)
    b = one(db, "SELECT * FROM fs_bill WHERE id=?", (bid,))
    require(b["status"] == "Not added", "Only a photo marked not added can be put back to check.")
    db.execute("UPDATE fs_bill SET status='To check', note='', done_by=NULL, done_at=NULL WHERE id=?", (bid,))
    return dict(ok=True)
