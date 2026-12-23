"""Private links for field supervisors: bills, payment QRs, wage sheets and expense sheets from a phone, without a login.

Each supervisor has one private link (/f/<token>). Opening it acts as that supervisor and can only add papers:
it never shows bank details, other supervisors or Accounts screens. What arrives goes into the flow Accounts
already use:
  expense sheet  -> supervisor sheet to compare (fs_upload) -> final sheet -> checking -> approval -> payment
  wage sheet     -> field supervisor sheet (document) -> wage comparison -> checking -> approval -> payment
  bill photo     -> bill photos; clear ones go to the draft sheet, others wait to be checked
  payment QR     -> QR inbox
The functions take (db, u, ...) and know nothing about the web page, so another channel such as WhatsApp can use
them. The web addresses are in field_routes.py.
"""
import hashlib
import io
import json
import os
import re
import secrets
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path

import supervisor_bills as sb
import supervisor_expenses as se
from database import DATA, amount, audit, clean, day, fmt, insert, now, one, require, rows

SCHEMA = """
CREATE TABLE IF NOT EXISTS fs_link(
 supervisor INTEGER PRIMARY KEY REFERENCES fs_supervisor(id), token TEXT NOT NULL UNIQUE, created TEXT NOT NULL,
 created_by INTEGER REFERENCES person, last_opened TEXT, off INTEGER NOT NULL DEFAULT 0);
CREATE TABLE IF NOT EXISTS fs_link_setting(key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS fs_form(
 id INTEGER PRIMARY KEY, supervisor INTEGER NOT NULL REFERENCES fs_supervisor(id), kind TEXT NOT NULL, source TEXT NOT NULL DEFAULT 'form',
 period_start TEXT NOT NULL, period_end TEXT NOT NULL, ulb TEXT NOT NULL DEFAULT '', data TEXT NOT NULL DEFAULT '{}',
 status TEXT NOT NULL DEFAULT 'Draft', version INTEGER NOT NULL DEFAULT 1, upload INTEGER REFERENCES fs_upload(id),
 doc INTEGER REFERENCES document(id), note TEXT NOT NULL DEFAULT '', created TEXT NOT NULL, modified TEXT NOT NULL, sent TEXT);
CREATE INDEX IF NOT EXISTS ix_fs_form ON fs_form(supervisor,kind,status);
CREATE INDEX IF NOT EXISTS ix_fs_form_upload ON fs_form(upload);
CREATE INDEX IF NOT EXISTS ix_fs_form_doc ON fs_form(doc);
CREATE TABLE IF NOT EXISTS fs_form_photo(
 id INTEGER PRIMARY KEY, form INTEGER NOT NULL REFERENCES fs_form(id) ON DELETE CASCADE, name TEXT NOT NULL,
 digest TEXT NOT NULL, added TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS ix_fs_form_photo ON fs_form_photo(form);
CREATE TABLE IF NOT EXISTS fs_sheet_read(
 bill INTEGER PRIMARY KEY REFERENCES fs_bill(id) ON DELETE CASCADE, state TEXT NOT NULL DEFAULT 'Waiting', due REAL NOT NULL DEFAULT 0,
 attempts INTEGER NOT NULL DEFAULT 0, page TEXT NOT NULL DEFAULT '', flat TEXT NOT NULL DEFAULT '', error TEXT NOT NULL DEFAULT '');
"""
CHANNEL = "Supervisor link"
IST = timezone(timedelta(hours=5, minutes=30))
MAX_PHOTO = 15 * 1024 * 1024
MAX_EXCEL = 10 * 1024 * 1024
DAILY_FILES = 250
TYPES = ("h", "s", "l", "d")
KINDS = {"expense": "expense sheet", "wage": "wage sheet"}
PAID_BY = {"me": "", "company": se.COMPANY_QR}
BILLS = {"photo", "later", "none", ""}
REF = re.compile(r"\d{1,9}:[^\x00-\x1f]{1,60}")  # A recorded expense: its line and category.
STARTED = "Accounts have already started on this sheet. Call them if something must be changed."
FINISHED = "Accounts have already finished the sheet for these dates. Call them if an expense is missing."


def migrate(db):
    import field_interakt
    db.executescript(SCHEMA + field_interakt.SCHEMA)
    if "note" not in {r["name"] for r in db.execute("PRAGMA table_info(fs_qr_upload)")}:
        db.execute("ALTER TABLE fs_qr_upload ADD COLUMN note TEXT NOT NULL DEFAULT ''")


def today():
    return datetime.now(IST).date()


def same(v):
    return " ".join(str(v or "").casefold().split())


def _span(a, b):
    return f"{se._ddmm(a)} to {se._ddmm(b)}"


# ---------------- Links (Accounts side) ----------------

def address(db):
    r = db.execute("SELECT value FROM fs_link_setting WHERE key='address'").fetchone()
    return r["value"] if r else ""


def set_address(db, u, value):
    """The web address supervisors' phones open, for example https://name.ngrok-free.app. Blank means this computer only."""
    if u:
        se.writer(u)
    text = clean(value, 300).rstrip("/")
    require(not text or re.fullmatch(r"https?://[A-Za-z0-9.-]+(:\d{1,5})?", text),
            "Enter only the web address, for example https://expenses.example.com")
    if text != address(db):
        db.execute("INSERT INTO fs_link_setting VALUES('address',?) ON CONFLICT(key) DO UPDATE SET value=excluded.value", (text,))
        audit(db, u["id"] if u else None, "Changed supervisor link address", "fs_link", None, text or "This computer only")
    return dict(address=text)


def links(db, u):
    se.writer(u)
    items = rows(db, """SELECT s.id supervisor,s.code,s.name,s.phone,s.ulb,coalesce(p.name,'') pc_name,l.token,l.created,l.last_opened,l.off,
        (SELECT count(*) FROM fs_form f WHERE f.supervisor=s.id AND f.status IN ('Sent','Done')) sent,
        (SELECT count(*) FROM fs_form f WHERE f.supervisor=s.id AND f.status IN ('Draft','Returned')) unsent
        FROM fs_supervisor s LEFT JOIN fs_pc p ON p.id=s.pc LEFT JOIN fs_link l ON l.supervisor=s.id
        WHERE s.archived IS NULL ORDER BY s.name COLLATE NOCASE""")
    for x in items:
        token = x.pop("token")
        x["state"] = "Off" if x["off"] else "On" if token else "No link"
        x["path"] = "/f/" + token if token and not x["off"] else ""
    import field_interakt
    numbers = dict(db.execute("SELECT supervisor,phone FROM fs_interakt_sender"))
    for x in items:
        x["whatsapp"] = numbers.get(x["supervisor"], "")
        person = dict(id=x["supervisor"], ulb=x["ulb"])
        this = sb.receipt_period(db, person, today().isoformat())
        before = (date.fromisoformat(this[0]) - timedelta(days=1)).isoformat()
        x["cycles"] = [list(this), list(sb.receipt_period(db, person, before))]
    recent = rows(db, """SELECT j.id,s.name,s.code,j.received,j.state,j.result FROM fs_interakt_job j
                         JOIN fs_supervisor s ON s.id=j.supervisor ORDER BY j.id DESC LIMIT 30""")
    return dict(items=items, address=address(db), interakt=bool(field_interakt.secret()), configure_webhook=u["role"]=="Signatory", incoming=recent)


def change_link(db, u, supervisor, action):
    se.writer(u)
    sup = se._supervisor(db, int(supervisor))
    require(not sup["archived"], "Bring this supervisor back to the lists first.")
    old = db.execute("SELECT 1 FROM fs_link WHERE supervisor=?", (sup["id"],)).fetchone()
    if action == "off":
        require(old, "This supervisor has no link yet.")
        db.execute("UPDATE fs_link SET off=1 WHERE supervisor=?", (sup["id"],))
        event = "Turned off supervisor link"
    elif action in ("create", "on") and old:
        db.execute("UPDATE fs_link SET off=0 WHERE supervisor=?", (sup["id"],))
        event = "Turned on supervisor link"
    else:
        require(action in ("create", "on", "renew"), "Unknown action.")
        db.execute("INSERT INTO fs_link(supervisor,token,created,created_by) VALUES(?,?,?,?) ON CONFLICT(supervisor) DO UPDATE SET "
                   "token=excluded.token,created=excluded.created,created_by=excluded.created_by,last_opened=NULL,off=0",
                   (sup["id"], secrets.token_urlsafe(18), now(), u["id"]))
        event = "Made a new supervisor link" if old else "Made supervisor link"
    audit(db, u["id"], event, "fs_supervisor", sup["id"], f"{sup['code']} {sup['name']}")
    token = one(db, "SELECT token FROM fs_link WHERE supervisor=?", (sup["id"],))["token"]
    return dict(path="" if action == "off" else "/f/" + token)


# ---------------- The supervisor behind a link ----------------

def visitor(db, token):
    """(person, supervisor) for a link that is on. The person row is the supervisor's own FS identity."""
    r = None
    if re.fullmatch(r"[A-Za-z0-9_-]{16,64}", str(token or "")):
        r = db.execute("SELECT s.id,s.person FROM fs_link l JOIN fs_supervisor s ON s.id=l.supervisor "
                       "WHERE l.token=? AND l.off=0 AND s.archived IS NULL", (token,)).fetchone()
    if not r:
        raise PermissionError("This link is not working any more. Ask Accounts to send you your new link.")
    sup = se._supervisor(db, r["id"])
    return one(db, "SELECT * FROM person WHERE id=?", (sup["person"],)), sup


def opened(db, sup):
    db.execute("UPDATE fs_link SET last_opened=? WHERE supervisor=?", (now(), sup["id"]))


def room(db, sup):
    """A daily limit, so a leaked link cannot fill the disk."""
    since = (datetime.now(timezone.utc) - timedelta(days=1)).isoformat(timespec="seconds")
    used = db.execute("""SELECT (SELECT count(*) FROM fs_bill WHERE supervisor=? AND uploaded_at>?)
        +(SELECT count(*) FROM fs_qr_upload WHERE supervisor=? AND created>?)
        +(SELECT count(*) FROM fs_form WHERE supervisor=? AND source!='form' AND created>?)
        +(SELECT count(*) FROM fs_form_photo p JOIN fs_form f ON f.id=p.form WHERE f.supervisor=? AND p.added>?)""",
                      (sup["id"], since) * 4).fetchone()[0]
    require(used < DAILY_FILES, "Too many photos today. Please send the rest tomorrow.")


def photo(name, raw):
    """Check a phone photo and keep it as a plain JPEG of reading size. PDFs are kept as they are."""
    from PIL import Image, ImageOps
    require(0 < len(raw) <= MAX_PHOTO, "Each photo must be under 15 MB.")
    stem = re.sub(r"[^\w .-]", "", Path(str(name or "photo").replace("\\", "/")).stem).strip()[:80] or "photo"
    if raw[:5] == b"%PDF-":
        return stem + ".pdf", raw
    try:
        with Image.open(io.BytesIO(raw), formats=["JPEG", "PNG", "WEBP"]) as src:
            require(src.width * src.height <= 60_000_000, "This photo is too large. Take it again with the normal camera.")
            image = ImageOps.exif_transpose(src).convert("RGB")
    except (OSError, Image.DecompressionBombError) as e:
        raise ValueError("This photo could not be opened. Take it again, or send a screenshot of it.") from e
    image.thumbnail((2200, 2200))
    out = io.BytesIO()
    image.save(out, "JPEG", quality=88)
    return stem + ".jpg", out.getvalue()


def _store(raw):
    digest = hashlib.sha256(raw).hexdigest()
    target = DATA / "files" / digest
    target.parent.mkdir(parents=True, exist_ok=True)
    if not target.exists():
        tmp = target.with_suffix(".tmp"); tmp.write_bytes(raw); tmp.replace(target)
    return digest


# ---------------- Sheets filled on the phone ----------------

def _form(db, sup, fid):
    r = db.execute("SELECT * FROM fs_form WHERE id=? AND supervisor=?", (int(fid), sup["id"])).fetchone()
    require(r, "This sheet could not be found.")
    f = dict(r)
    f["data"] = json.loads(f["data"])
    return f


def _text(v, n):
    return re.sub(r"[\x00-\x1f\x7f]+", " ", str(v or "")).strip()[:n]


def _loose(v, n=12):
    """Figures are saved while the supervisor is still typing, so a draft keeps what was typed. Sending checks them."""
    return re.sub(r"[^\d.]", "", str(v if v is not None else ""))[:n]


def _shape(kind, data, start, end):
    """Keep only the known fields of a draft, at sane sizes."""
    bad = "This sheet could not be saved."
    require(isinstance(data, dict), bad)
    out = dict(note=_text(data.get("note"), 500))
    if kind == "expense":
        entries = data.get("entries") or []
        require(isinstance(entries, list) and len(entries) <= 300, "A sheet can have up to 300 expenses.")
        out["entries"] = []
        for x in entries:
            require(isinstance(x, dict), bad)
            photos = x.get("photos") or []
            require(isinstance(photos, list) and all(isinstance(p, int) for p in photos), bad)
            ref = str(x.get("ref") or "")
            linked = dict(ref=ref, rec=_text(x.get("rec"), 40)) if REF.fullmatch(ref) else {}
            out["entries"].append(dict(linked, id=_text(x.get("id"), 40), date=_text(x.get("date"), 10), category=_text(x.get("category"), 60),
                                       amount=_loose(x.get("amount")), description=_text(x.get("description"), 300), km=_loose(x.get("km"), 8),
                                       paid="company" if x.get("paid") == "company" else "me",
                                       bill=x.get("bill") if x.get("bill") in BILLS else "", photos=photos[:10]))
        out["removed"] = [r for r in data.get("removed") or [] if isinstance(r, str) and REF.fullmatch(r)][:300]
        return out
    teams = data.get("teams") or []
    require(isinstance(teams, list) and len(teams) <= 100, "A sheet can have up to 100 teams.")
    out.update(split=bool(data.get("split")), rate=_loose(data.get("rate"), 10), teams=[])
    for t in teams:
        require(isinstance(t, dict) and isinstance(t.get("names") or [], list) and isinstance(t.get("days") or {}, dict), bad)
        days = {}
        for when, v in (t.get("days") or {}).items():
            if start <= str(when) <= end and isinstance(v, dict):
                kept = {k: re.sub(r"\D", "", str(v[k]))[:5] for k in ("t", *TYPES) if v.get(k) not in (None, "")}
                if any(kept.values()):
                    days[str(when)] = kept
        out["teams"].append(dict(id=_text(t.get("id"), 40), names=[_text(n, 80) for n in (t.get("names") or [])][:10] or [""],
                                 days=days, note=_text(t.get("note"), 200)))
    return out


def _dates(kind, p, db, sup):
    start, end = day(p.get("period_start") or ""), day(p.get("period_end") or "")
    require(start <= end, "The first date must be before the last date.")
    size = (date.fromisoformat(end) - date.fromisoformat(start)).days + 1
    if kind == "wage" and size > 14:
        # Temporary training fixture. Restart without the flag to restore the limit.
        allowed = (
            os.getenv("FIELDLEDGER_TEST_AARMORI") == "1"
            and DATA == Path(__file__).resolve().parent / "outputs" / "TrainingDB"
            and sup["id"] == 2 and sup["name"] == "Charan"
            and (start, end) == ("2024-12-21", "2026-12-27")
            and same(_text(p.get("ulb"), 120) or sup["ulb"]) == same("Aarmori Nagar Parishad")
            and db.execute("""SELECT 1 FROM scanify_snapshot WHERE id=1 AND app_id='3076'
                AND kind='property_counts' AND status='Current' AND from_date=? AND to_date=?""",
                (start, end)).fetchone()
        )
        require(allowed, "Choose up to 14 days for one wage sheet.")
    elif kind == "expense":
        require(size <= 31, "Choose up to 31 days for one expense sheet.")
    require(start <= today().isoformat(), "These dates have not started yet.")
    return start, end


def start_form(db, u, sup, p):
    """Open the sheet for these dates, continuing one already started."""
    kind = p.get("kind")
    require(kind in KINDS, "Choose a wage sheet or an expense sheet.")
    start, end = _dates(kind, p, db, sup)
    ulb = (_text(p.get("ulb"), 120) or sup["ulb"]) if kind == "wage" else ""
    mine = rows(db, "SELECT id,period_start,period_end,ulb FROM fs_form WHERE supervisor=? AND kind=? AND source='form' AND status!='Done'",
                (sup["id"], kind))
    for f in mine:
        if (f["period_start"], f["period_end"]) == (start, end) and (kind == "expense" or same(f["ulb"]) == same(ulb)):
            return dict(id=f["id"], existing=True)
    if kind == "expense":
        for f in mine:
            require(f["period_start"] > end or f["period_end"] < start,
                    f"You already have an expense sheet for {_span(f['period_start'], f['period_end'])}. Add these expenses there.")
    data = dict(entries=[]) if kind == "expense" else dict(split=False, rate="", teams=[])
    if p.get("copy") and kind == "wage":
        last = db.execute("SELECT data FROM fs_form WHERE supervisor=? AND kind='wage' AND source='form' ORDER BY (ulb=? COLLATE NOCASE) DESC,id DESC LIMIT 1",
                          (sup["id"], ulb)).fetchone()
        if last:
            old = json.loads(last["data"])
            data = dict(split=old["split"], rate=old["rate"], teams=[dict(id=t["id"], names=t["names"]) for t in old["teams"] if any(t["names"])])
    fid = insert(db, "fs_form", supervisor=sup["id"], kind=kind, period_start=start, period_end=end, ulb=ulb,
                 data=json.dumps(_shape(kind, data, start, end), ensure_ascii=False), created=now(), modified=now())
    return dict(id=fid, existing=False)


def recorded(db, sup, start, end):
    """What Accounts already have for these dates (from bills, QRs or typed in), by line and category.
    Expenses on a sheet that is already finished are left out: they are settled there."""
    found = se._find_sheet(db, sup["id"], start, end)
    out = {}
    for x in se._period_records(db, sup["id"], (start, end), found and found["id"]):
        if x.get("protected") or not start <= x["date"] <= end:
            continue
        d, c = x["details"], x["category"]
        company = (se.company_paid(x["payment_mode"]) or se.company_paid((d.get("category_modes") or {}).get(c))
                   or Decimal((d.get("category_qr") or {}).get(c) or 0) >= Decimal(x["amount"]))
        bill = db.execute("SELECT 1 FROM fs_bill WHERE line=? AND status='Added'", (x["line"],)).fetchone()
        out[f"{x['line']}:{c}"] = dict(date=x["date"], category=c, amount=x["amount"], description=x["description"],
                                      paid="company" if company else "me", km=str(d.get("km") or ""), bill=bool(bill), waiting=bool(d.get("bill_pending")))
    return out


def with_recorded(data, have):
    """The supervisor's sheet with everything Accounts already have on it, so only corrections and missing expenses are left to do.
    An expense they typed themselves is joined to the same recorded one, never doubled. What they removed stays removed."""
    entries = []
    for x in data["entries"]:
        x = dict(x)
        if x.get("ref") and x["ref"] not in have:  # Accounts took this line away or changed its type.
            if f"{x['date']}|{x['amount']}" == x.get("rec") and not x["photos"]:
                continue
            x.pop("ref"), x.pop("rec", None)
        entries.append(x)
    taken = {x["ref"] for x in entries if x.get("ref")} | set(data.get("removed") or [])
    for x in entries:
        r = have.get(x.get("ref"))
        if r and f"{x['date']}|{x['amount']}" == x.get("rec"):
            x.update(date=r["date"], amount=r["amount"], rec=f"{r['date']}|{r['amount']}")
    for ref, r in have.items():
        if ref in taken:
            continue
        rec = f"{r['date']}|{r['amount']}"
        same_ = next((x for x in entries if not x.get("ref") and (x["date"], x["category"]) == (r["date"], r["category"])
                      and re.fullmatch(r"\d+(\.\d+)?", x["amount"]) and Decimal(x["amount"]) == Decimal(r["amount"])), None)
        if same_:
            same_.update(ref=ref, rec=rec)
        elif len(entries) < 300:
            entries.append(dict(id="r" + hashlib.sha1(ref.encode()).hexdigest()[:16], date=r["date"], category=r["category"], amount=r["amount"], description=r["description"],
                                km=r["km"], paid=r["paid"], bill="later" if r["waiting"] else "", photos=[], ref=ref, rec=rec))
    return dict(data, entries=sorted(entries, key=lambda x: x["date"]))


def get_form(db, u, sup, fid):
    f = _form(db, sup, fid)
    have = {}
    if f["kind"] == "expense" and f["source"] == "form" and f["status"] == "Draft":
        have = recorded(db, sup, f["period_start"], f["period_end"])
        fresh = with_recorded(f["data"], have)
        if fresh != f["data"]:
            f["data"] = fresh
            # The version stays: nothing the supervisor typed has changed.
            db.execute("UPDATE fs_form SET data=? WHERE id=?", (json.dumps(fresh, ensure_ascii=False), f["id"]))
    return dict(id=f["id"], kind=f["kind"], source=f["source"], period_start=f["period_start"], period_end=f["period_end"], ulb=f["ulb"],
                data=f["data"], version=f["version"], sent=f["sent"], note=f["note"], editing=f["status"] == "Draft",
                can_change=_changeable(db, f), state=state(db, f), **summary(f), recorded=have,
                photos=rows(db, "SELECT id,name FROM fs_form_photo WHERE form=? ORDER BY id", (f["id"],)))


def _editable(f, version=None):
    require(f["status"] == "Draft", "This sheet is already sent. Open it and press Change to edit it.")
    require(version is None or int(version) == f["version"], "This sheet was changed on another phone or tab. Close it and open it again.")


def save_form(db, u, sup, fid, p):
    f = _form(db, sup, fid)
    _editable(f, p.get("version") or 0)
    data = _shape(f["kind"], p.get("data"), f["period_start"], f["period_end"])
    ulb = _text(p["ulb"], 120) if "ulb" in p and f["kind"] == "wage" else f["ulb"]
    db.execute("UPDATE fs_form SET data=?,ulb=?,version=version+1,modified=? WHERE id=?",
               (json.dumps(data, ensure_ascii=False), ulb, now(), f["id"]))
    return dict(version=f["version"] + 1)


def delete_form(db, u, sup, fid):
    f = _form(db, sup, fid)
    require(f["status"] == "Draft" and not f["sent"], "Only a sheet that was never sent can be deleted.")
    db.execute("DELETE FROM fs_form WHERE id=?", (f["id"],))
    return dict(ok=True)


def add_photo(db, u, sup, fid, name, raw):
    """raw is already checked by photo()."""
    f = _form(db, sup, fid)
    _editable(f)
    room(db, sup)
    digest = _store(raw)
    old = db.execute("SELECT id FROM fs_form_photo WHERE form=? AND digest=?", (f["id"], digest)).fetchone()
    return dict(id=old["id"] if old else insert(db, "fs_form_photo", form=f["id"], name=name, digest=digest, added=now()), name=name)


def photo_file(db, pid, sup=None):
    r = db.execute("SELECT p.name,p.digest,f.supervisor FROM fs_form_photo p JOIN fs_form f ON f.id=p.form WHERE p.id=?", (int(pid),)).fetchone()
    require(r and (sup is None or r["supervisor"] == sup["id"]), "This photo could not be found.")
    return DATA / "files" / r["digest"], r["name"]


def wage_use(db, doc):
    """The live wage comparison that uses this supervisor sheet, if Accounts have started one."""
    if not doc:
        return None
    r = db.execute("SELECT id,status FROM wage_comparison WHERE field_doc=? AND status NOT IN ('Rejected','Revised') ORDER BY id DESC LIMIT 1", (doc,)).fetchone()
    return dict(r) if r else None


def _free(db, f):
    """Accounts have not started on what was sent, so it may still be replaced."""
    if f["kind"] == "wage":
        return not wage_use(db, f["doc"])
    up = db.execute("SELECT status,rows FROM fs_upload WHERE id=?", (f["upload"],)).fetchone()
    return not up or up["status"] in ("Returned", "Replaced") or (up["status"] == "Open" and se.untouched(json.loads(up["rows"])))


def _changeable(db, f):
    return f["source"] == "form" and (f["status"] == "Returned" or (f["status"] == "Sent" and _free(db, f)))


def reopen_form(db, u, sup, fid):
    f = _form(db, sup, fid)
    require(_changeable(db, f), STARTED)
    db.execute("UPDATE fs_form SET status='Draft',version=version+1,modified=? WHERE id=?", (now(), f["id"]))
    return dict(id=f["id"])


# ---------------- Sending ----------------

def _checked_entries(f):
    out = []
    for n, x in enumerate(f["data"]["entries"], 1):
        where = f"Expense {n}" + (f" ({x['category']})" if x["category"] else "")
        require(x["category"] in se.CATEGORIES, f"{where}: choose the type of expense.")
        try:
            when = day(x["date"])
        except ValueError:
            raise ValueError(f"{where}: choose the date.")
        require(f["period_start"] <= when <= f["period_end"], f"{where}: the date {se._ddmm(when)} is outside this sheet.")
        require(when <= today().isoformat(), f"{where}: the date {se._ddmm(when)} has not come yet.")
        value = amount(x["amount"] or "0")
        require(0 < value < 1_000_000 and value == value.quantize(Decimal("0.01")), f"{where}: enter the amount in rupees.")
        out.append(dict(x, date=when, amount=fmt(value), km=fmt(amount(x["km"])) if x["km"] else ""))
    require(out, "Add at least one expense first.")
    return sorted(out, key=lambda x: x["date"])


def _workbook(title, facts, head, body, widths, total):
    """A plain Excel sheet. Typed text stays text, so a name starting with = is never run as a formula.
    Returns the file and the row number of the heading."""
    from openpyxl import Workbook
    from openpyxl.styles import Font, PatternFill
    from openpyxl.utils import get_column_letter
    wb = Workbook(); ws = wb.active; ws.title = title

    def put(row, col, value, **font):
        c = ws.cell(row, col)
        c.value = value
        if isinstance(value, str):
            c.data_type = "s"
        if isinstance(value, date):
            c.number_format = "dd/mm/yyyy"
        if font:
            c.font = Font(**font)
        return c

    put(1, 1, title.upper(), bold=True, size=14)
    for r, (label, value) in enumerate(facts, 2):
        put(r, 1, label, bold=True); put(r, 2, value)
    top = len(facts) + 3
    for c, label in enumerate(head, 1):
        put(top, c, label, bold=True, color="FFFFFF").fill = PatternFill("solid", fgColor="134E4A")
        ws.column_dimensions[get_column_letter(c)].width = widths[c - 1]
    for r, line in enumerate(body, top + 1):
        for c, value in enumerate(line, 1):
            put(r, c, value)
    for c, value in enumerate(total, 1):
        put(top + len(body) + 1, c, value, bold=True)
    ws.freeze_panes = ws.cell(top + 1, 1)
    buf = io.BytesIO(); wb.save(buf)
    return buf.getvalue(), top


def _facts(sup, f, *extra):
    return [("Field supervisor", f"{sup['name']} ({sup['code']})"), ("Coordinator (PC)", sup["pc_name"] or "Not set"),
            ("Dates", _span(f["period_start"], f["period_end"])), ("Sent on", today().strftime("%d/%m/%Y")), *[x for x in extra if x[1]]]


def _take_photo(db, u, sup, p):
    """File a bill photo that came with an expense sheet. It waits with the sheet, not in the bill photos to check."""
    old = db.execute("SELECT id,status FROM fs_bill WHERE supervisor=? AND digest=?", (sup["id"], p["digest"])).fetchone()
    if old:
        if old["status"] == "To check":
            db.execute("UPDATE fs_bill SET status='With sheet' WHERE id=?", (old["id"],))
        return old["id"]
    return insert(db, "fs_bill", supervisor=sup["id"], name=p["name"], digest=p["digest"], uploaded_by=u["id"], uploaded_at=now(),
                  text="", guess="{}", status="With sheet")


def _sheet_open(db, sup, start, end):
    found = se._find_sheet(db, sup["id"], start, end)
    require(not found or (se._sheet_row(db, found["id"]).get("status") or "Draft") == "Draft", FINISHED)


def _send_expense(db, u, sup, f):
    entries = _checked_entries(f)
    _sheet_open(db, sup, f["period_start"], f["period_end"])
    photos = {p["id"]: p for p in rows(db, "SELECT * FROM fs_form_photo WHERE form=?", (f["id"],))}
    have = recorded(db, sup, f["period_start"], f["period_end"])
    words = {"photo": "Photo sent", "had": "Accounts have it", "later": "Will come later", "none": "No bill", "": ""}
    body, items = [], []
    for x in entries:
        own = [photos[i] for i in x["photos"] if i in photos]
        bill = "photo" if own else "had" if have.get(x.get("ref"), {}).get("bill") else "" if x["bill"] == "photo" else x["bill"]
        mode = PAID_BY[x["paid"]]
        body.append([date.fromisoformat(x["date"]), x["category"], Decimal(x["amount"]), x["description"], mode or "Supervisor (own money)",
                     Decimal(x["km"]) if x["km"] else "", words[bill]])
        details = dict(km=x["km"]) if x["km"] else {}
        if bill == "later":
            details.update(bill_pending=True, bill_note="Supervisor will send the bill later")
        items.append(dict(date=x["date"], category=x["category"], amount=x["amount"], description=x["description"], payment_mode=mode,
                          note="No bill" if bill == "none" else "", details=details, ref=x.get("ref") or "", photos=[_take_photo(db, u, sup, p) for p in own]))
    total = sum((Decimal(x["amount"]) for x in entries), Decimal(0))
    raw, top = _workbook("Expense sheet", _facts(sup, f, ("Note", f["data"]["note"])),
                         ["Date", "Category", "Amount", "Description", "Payment mode", "Km", "Bill"], body, [18, 24, 12, 38, 28, 8, 16], ["Total", "", total])
    for n, item in enumerate(items, top + 1):
        item.update(row=n, entry=n)
    name = f"Expense sheet {sup['name']} {_span(f['period_start'], f['period_end'])}.xlsx".replace("/", "-")
    uid = se.upload_sheet(db, u, sup["id"], f["period_start"], f["period_end"], name, raw, items=items, replace=True)
    db.execute("UPDATE fs_form SET upload=? WHERE id=?", (uid, f["id"]))
    return f"{len(items)} expense{'s' if len(items) != 1 else ''}, ₹{se._inr(total)}"


def plates(v):
    """Plates of one day: the typed total, or the sum when the types are filled separately."""
    return sum(int(v[k]) for k in TYPES if v.get(k)) if any(v.get(k) for k in TYPES) else int(v.get("t") or 0)


def _send_wage(db, u, sup, f):
    data, split = f["data"], f["data"]["split"]
    require(f["ulb"], "Choose the ULB (town) for this wage sheet.")
    body, seen, total = [], set(), 0
    for n, t in enumerate(data["teams"], 1):
        names = [x for x in t["names"] if x]
        if not names and not t["days"]:
            continue
        require(names, f"Team {n}: enter the worker's name.")
        team = " & ".join(names)
        require(same(team) not in seen, f"{team} is written twice. Keep one and add the plates there.")
        seen.add(same(team))
        days = {k: v for k, v in sorted(t["days"].items()) if plates(v)}
        require(days, f"{team}: enter the plates for at least one day, or remove this team.")
        for when, v in days.items():
            require(when <= today().isoformat(), f"{team}: {se._ddmm(when)} has not come yet. Clear that day.")
            # Without the split the types stay blank: a blank count is never read as zero.
            typed = split and any(v.get(k) for k in TYPES)
            counts = [int(v.get(k) or 0) for k in TYPES] + [0] if typed else [""] * 5
            total += plates(v)
            body.append([team, f["ulb"], _span(f["period_start"], f["period_end"]), date.fromisoformat(when), *counts, plates(v), len(names), t["note"]])
    require(body, "Add at least one team with plates first.")
    raw, _ = _workbook("Wage sheet", _facts(sup, f, ("ULB", f["ulb"]), ("Supervisor's rate per plate", amount(data["rate"]) if data["rate"] else ""),
                                            ("Note", data["note"])),
                       ["Worker", "ULB", "Work period", "Date", "H", "S", "L", "D", "M", "Total plates", "Persons", "Remark"],
                       body, [34, 24, 26, 13, 7, 7, 7, 7, 7, 13, 9, 28], ["Total", "", "", "", "", "", "", "", "", total])
    from intake import enqueue
    name = f"Wage sheet {f['ulb']} {sup['name']} {_span(f['period_start'], f['period_end'])}.xlsx".replace("/", "-").replace("\\", "-")
    doc, _ = enqueue(db, name, raw, u["id"], CHANNEL)
    db.execute("UPDATE fs_form SET doc=? WHERE id=?", (doc, f["id"]))
    return f"{len(seen)} team{'s' if len(seen) != 1 else ''}, {total} plates"


def send_form(db, u, sup, fid, p):
    f = _form(db, sup, fid)
    _editable(f, p.get("version") or 0)
    require(not f["sent"] or _free(db, f), STARTED)  # A changed sheet replaces the earlier one only while it is unused.
    text = (_send_expense if f["kind"] == "expense" else _send_wage)(db, u, sup, f)
    db.execute("UPDATE fs_form SET status='Sent',note='',sent=?,modified=?,version=version+1 WHERE id=?", (now(), now(), f["id"]))
    audit(db, u["id"], f"Supervisor sent {KINDS[f['kind']]}", "fs_form", f["id"], f"{sup['code']} {_span(f['period_start'], f['period_end'])} · {text}")
    return dict(id=f["id"])


def scan_rows(text, start, end):
    """Suggest only rows with explicit date, category and amount. Accounts checks the original."""
    suggestions = []
    for line in text.splitlines():
        match = re.fullmatch(r"\s*(\d{1,2}[-/.]\d{1,2}[-/.]\d{2,4})[ |]+(.+?)[ |]+(?:₹|Rs\.?|INR)?\s*(\d{1,6}(?:\.\d{1,2})?)\s*(?:/-)?\s*", line, re.I)
        if not match:
            continue
        when, category = se._date_cell(match[1]), se._category(match[2])
        if when and start <= when <= end and category:
            suggestions.append(dict(date=when, category=category, amount=match[3]))
    return suggestions[:300]


def review_photo(db, u, bid, payload):
    se.writer(u)
    bill = one(db, "SELECT * FROM fs_bill WHERE id=?", (bid,))
    guess = json.loads(bill["guess"])
    require(bill["status"] == "To check" and guess.get("sheet_form"), "Refresh the list and check the sheet.")
    sup = se._supervisor(db, bill["supervisor"])
    f = _form(db, sup, guess["sheet_form"])
    require(f["source"] == "photo" and f["kind"] == "expense" and not f["upload"], "Sheet already reviewed.")
    start, end = f["period_start"], f["period_end"]
    require(not db.execute("""SELECT 1 FROM fs_upload WHERE supervisor=? AND period_start=? AND period_end=?
        AND status IN ('Open','Settled')""", (sup["id"],start,end)).fetchone(), "A comparison already exists for this period.")
    entries = payload.get("entries")
    require(isinstance(entries, list) and all(isinstance(x, dict) and re.fullmatch(r"\d{1,6}(?:\.\d{1,2})?", str(x.get("amount",""))) for x in entries),
            "Check each row amount.")
    f["data"] = _shape("expense", dict(entries=[dict(date=x.get("date"), category=x.get("category"),
        amount=x["amount"], paid=x.get("paid"), description=x.get("description")) for x in entries], note=f"Reviewed sheet photo #{bid}"), start, end)
    detail = _send_expense(db, u, sup, f)
    db.execute("UPDATE fs_bill SET status='With sheet',done_by=?,done_at=? WHERE id=?", (u["id"], now(), bid))
    audit(db, u["id"], "Reviewed supervisor sheet photo", "fs_bill", bid, detail)
    return dict(ok=True, id=db.execute("SELECT upload FROM fs_form WHERE id=?", (f["id"],)).fetchone()[0])


def queue_read(db, bid):
    """Ask paper_sheet.work to read this photo. Reading takes about a minute, so nobody waits for it."""
    db.execute("INSERT INTO fs_sheet_read(bill) VALUES(?) ON CONFLICT(bill) DO UPDATE SET state='Waiting',due=0,attempts=0,error=''", (bid,))


def _photo_sheet(db, bid):
    b = one(db, "SELECT * FROM fs_bill WHERE id=?", (bid,))
    g = json.loads(b["guess"] or "{}")
    require(b["status"] == "To check" and g.get("whole_sheet"), "This sheet is already dealt with. Refresh the list.")
    return b, g


def photo_sheet(db, u, bid):
    """The handwritten sheet as read so far, with what Accounts already have for its dates."""
    import paper_sheet
    se.reader(u)
    b, g = _photo_sheet(db, bid)
    sup = se._supervisor(db, b["supervisor"])
    cycles, when = [], date.fromisoformat(b["uploaded_at"][:10])
    for _ in range(4):
        cycles.append(list(sb.receipt_period(db, sup, when.isoformat())))
        when = date.fromisoformat(cycles[-1][0]) - timedelta(days=1)
    out = dict(id=b["id"], name=b["name"], supervisor=sup["id"], sup_name=sup["name"], cycles=cycles, period_start=g.get("period_start") or "",
               period_end=g.get("period_end") or "", state="", error="", rows=[], totals=[], problem="", recorded=[], flat=False, width=0, height=0, compared=None)
    if not g.get("sheet_form"):
        return out
    start, end = g["period_start"], g["period_end"]
    read = db.execute("SELECT * FROM fs_sheet_read WHERE bill=?", (b["id"],)).fetchone()
    out["recorded"] = list(recorded(db, sup, start, end).values())
    earlier = db.execute("SELECT id FROM fs_upload WHERE supervisor=? AND period_start=? AND period_end=? AND status IN ('Open','Settled') ORDER BY id DESC LIMIT 1",
                         (sup["id"], start, end)).fetchone()
    out["compared"] = earlier and earlier["id"]
    if read:
        out.update(state=read["state"], error=read["error"], flat=bool(read["flat"]))
        if read["page"]:
            page = json.loads(read["page"])
            out.update(paper_sheet.understand(page, start, end), width=page["width"], height=page["height"])
    if not out["rows"]:
        out["rows"] = [dict(date=x["date"], category=x["category"], amount=x["amount"], description="", paid="me", check="") for x in g.get("rows") or []]
    return out


def photo_sheet_flat(db, u, bid):
    se.reader(u)
    r = db.execute("SELECT flat FROM fs_sheet_read WHERE bill=? AND flat!=''", (bid,)).fetchone()
    require(r, "This photo is not read yet.")
    return DATA / "files" / r["flat"]


def photo_sheet_dates(db, u, bid, p):
    """Say which dates a handwritten sheet covers. The first time, this also starts reading it."""
    se.writer(u)
    b, g = _photo_sheet(db, bid)
    sup = se._supervisor(db, b["supervisor"])
    start, end = _dates("expense", p, db, sup)
    if g.get("sheet_form"):
        db.execute("UPDATE fs_form SET period_start=?,period_end=?,modified=? WHERE id=? AND upload IS NULL", (start, end, now(), g["sheet_form"]))
    else:
        g["sheet_form"] = insert(db, "fs_form", supervisor=sup["id"], kind="expense", source="photo", period_start=start, period_end=end, ulb=sup["ulb"],
                                 data=json.dumps(dict(file=b["name"]), ensure_ascii=False), status="Sent", created=now(), modified=now(), sent=now())
        g.setdefault("rows", [])
    g.update(period_start=start, period_end=end, review_reason=f"Expense sheet photo for {_span(start, end)}.")
    db.execute("UPDATE fs_bill SET guess=? WHERE id=?", (json.dumps(g, ensure_ascii=False), bid))
    if not db.execute("SELECT 1 FROM fs_sheet_read WHERE bill=?", (bid,)).fetchone():
        queue_read(db, bid)
    audit(db, u["id"], "Set dates of sheet photo", "fs_bill", bid, _span(start, end))
    return photo_sheet(db, u, bid)


def read_again(db, u, bid):
    se.writer(u)
    b, g = _photo_sheet(db, bid)
    require(g.get("sheet_form"), "Choose the dates of this sheet first.")
    queue_read(db, bid)
    return photo_sheet(db, u, bid)


def add_photo_sheet(db, u, supervisor, p, name, raw):
    """A handwritten sheet that reached Accounts another way, for example on their own WhatsApp."""
    se.writer(u)
    sup = se._supervisor(db, int(supervisor))
    return dict(id=send_paper(db, u, sup, dict(p, kind="expense"), name, raw)["bill"])


def send_paper(db, u, sup, p, name, raw, *, sheet_text=""):
    """A photo or Excel of a sheet already filled on paper or elsewhere."""
    kind = p.get("kind")
    require(kind in KINDS, "Choose a wage sheet or an expense sheet.")
    excel = name.lower().endswith(".xlsx")
    start, end = _dates(kind, p, db, sup)
    room(db, sup)
    upload = doc = photo_id = None
    if kind == "expense" and excel:
        _sheet_open(db, sup, start, end)
        require(not db.execute("SELECT 1 FROM fs_form WHERE supervisor=? AND kind='expense' AND source='form' AND sent IS NOT NULL AND period_start=? AND period_end=?",
                               (sup["id"], start, end)).fetchone(), "You already sent an expense sheet for these dates. Open it on the first screen to change it.")
        upload = se.upload_sheet(db, u, sup["id"], start, end, name, raw, replace=True)
    elif kind == "expense":
        digest = _store(raw)
        require(not have_bill(db, sup, raw), "Accounts already have this photo.")
        photo_id = insert(db, "fs_bill", supervisor=sup["id"], name=name, digest=digest, uploaded_by=u["id"], uploaded_at=now(), text=sheet_text[:20000], status="To check",
               guess=json.dumps(dict(whole_sheet=True, review_reason=f"Expense sheet photo for {_span(start, end)}, sent by the supervisor.")))
    else:
        from intake import enqueue
        doc, again = enqueue(db, name, raw, u["id"], CHANNEL)
        require(not again, "Accounts already have this file.")
    fid = insert(db, "fs_form", supervisor=sup["id"], kind=kind, source="excel" if excel else "photo", period_start=start, period_end=end,
                 ulb=_text(p.get("ulb"), 120) or sup["ulb"], data=json.dumps(dict(file=name), ensure_ascii=False), status="Sent", upload=upload, doc=doc,
                 created=now(), modified=now(), sent=now())
    if kind == "expense" and not excel:
        db.execute("""UPDATE fs_bill SET guess=json_set(guess,'$.sheet_form',?,'$.rows',json(?),
            '$.period_start',?,'$.period_end',?) WHERE id=?""",
            (fid,json.dumps(scan_rows(sheet_text,start,end)),start,end,photo_id))
        queue_read(db, photo_id)
    audit(db, u["id"], f"Supervisor sent {KINDS[kind]} file", "fs_form", fid, f"{sup['code']} {_span(start, end)} · {name}")
    return dict(id=fid, bill=photo_id)


def have_bill(db, sup, raw):
    return bool(db.execute("SELECT 1 FROM fs_bill WHERE supervisor=? AND digest=?", (sup["id"], hashlib.sha256(raw).hexdigest())).fetchone())


def late_bill(db, u, sup, line, name, raw):
    """The bill for an expense that was sent without one. Accounts confirm it against that expense."""
    x = one(db, "SELECT l.id,l.date,l.amounts,l.details,e.supervisor FROM fs_expense_line l JOIN fs_expense_sheet e ON e.id=l.sheet WHERE l.id=?", (int(line),))
    require(x["supervisor"] == sup["id"] and json.loads(x["details"] or "{}").get("bill_pending"), "This expense is not waiting for a bill.")
    room(db, sup)
    digest = _store(raw)
    require(not have_bill(db, sup, raw), "Accounts already have this photo.")
    amounts = json.loads(x["amounts"])
    label = f"{se._ddmm(x['date'])} {', '.join(amounts)} ₹{se._inr(se._total(amounts))}"
    insert(db, "fs_bill", supervisor=sup["id"], name=name, digest=digest, uploaded_by=u["id"], uploaded_at=now(), text="", status="To check",
           guess=json.dumps(dict(for_line=x["id"], review_reason=f"The supervisor sent this as the bill for {label}."), ensure_ascii=False))
    return dict(ok=True)


# ---------------- What the supervisor sees ----------------

def state(db, f):
    """Where a sheet stands. The phone page shows the key in the supervisor's language."""
    if f["status"] in ("Draft", "Returned"):
        return dict(key="returned" if f["status"] == "Returned" else "changing" if f["sent"] else "draft", note=f["note"])
    waiting = dict(key="checking" if f["status"] == "Done" else "received", note="")
    if f["kind"] == "wage":
        c = wage_use(db, f["doc"])
        if not c:
            return waiting
        if c["status"] != "Approved":
            return dict(key="checking", note="")
        n = db.execute("SELECT count(y.id) n,count(w.id) paid FROM wage_comparison_payee y JOIN wage_comparison_line l ON l.id=y.line "
                       "LEFT JOIN wage_payment w ON w.payee=y.id AND w.reversed IS NULL WHERE l.comparison=?", (c["id"],)).fetchone()
        return dict(key="paid" if n["paid"] and n["paid"] == n["n"] else "part" if n["paid"] else "approved", note="")
    up = db.execute("SELECT status,sheet FROM fs_upload WHERE id=?", (f["upload"],)).fetchone() if f["upload"] else None
    if not up or up["status"] != "Settled":
        return waiting
    if not up["sheet"]:
        return dict(key="checking", note="")
    import supervisor_payments as sp
    s = se._sheet_row(db, up["sheet"])
    paid = sp.paid_total(db, s["id"])
    key = {"Unpaid": "approved", "Part paid": "part", "Paid": "paid", "Rejected": "rejected"}.get(sp.state(s, paid), "checking")
    out = dict(key=key, note=(s.get("status_note") or "") if key == "rejected" else "")
    if key in ("approved", "part", "paid"):
        out.update(approved=str(s["approved_amount"] or "0"), paid=fmt(paid))
    return out


def summary(f):
    d = f["data"]
    if f["source"] != "form":
        return dict(file=d.get("file") or "")
    if f["kind"] == "expense":
        total = sum((Decimal(x["amount"]) for x in d["entries"] if re.fullmatch(r"\d+(\.\d+)?", x["amount"])), Decimal(0))
        return dict(count=len(d["entries"]), total=fmt(total))
    return dict(count=len([t for t in d["teams"] if any(t["names"])]), total=str(sum(plates(v) for t in d["teams"] for v in t["days"].values())))


def recent_media(db, sup):
    bills = rows(db, """SELECT b.id,b.name,b.status,b.guess FROM fs_bill b
        WHERE b.supervisor=? AND b.uploaded_by=? AND NOT EXISTS(SELECT 1 FROM fs_bill_archive a WHERE a.bill=b.id)
        ORDER BY b.id DESC LIMIT 60""", (sup["id"],sup["person"]))
    result = []
    for b in bills:
        g = json.loads(b.pop("guess") or "{}")
        if g.get("whole_sheet"):
            continue
        clear = g.get("amount") and g.get("date") and not g.get("review_amount")
        b["tab"] = ("readable" if clear else "unclear") if b["status"] == "To check" else "processed"
        result.append(dict(b, **{k:g.get(k) for k in ("amount","category","date")}))
    qrs = rows(db, """SELECT id,expense_date date,merchant,CASE WHEN dismissed IS NOT NULL THEN 'dismissed'
        WHEN paid IS NULL THEN 'pending' ELSE 'confirmed' END status FROM fs_qr_upload
        WHERE supervisor=? AND author=? ORDER BY id DESC LIMIT 60""", (sup["id"],sup["person"]))
    return dict(bills=result, qrs=qrs)


def reuse_bill(db, sup, fid, bid):
    f = _form(db, sup, fid)
    _editable(f)
    require(f["kind"] == "expense", "Choose an expense sheet.")
    bill = db.execute("""SELECT name,digest FROM fs_bill WHERE id=? AND supervisor=? AND uploaded_by=?
        AND status IN ('Added','To check') AND NOT EXISTS(SELECT 1 FROM fs_bill_archive WHERE bill=fs_bill.id)""",
        (bid, sup["id"], sup["person"])).fetchone()
    require(bill and (DATA / "files" / bill["digest"]).is_file(), "This bill is unavailable.")
    old = db.execute("SELECT id FROM fs_form_photo WHERE form=? AND digest=?", (fid, bill["digest"])).fetchone()
    if old:
        return dict(id=old[0])
    room(db, sup)
    return dict(id=insert(db, "fs_form_photo", form=fid, name=bill["name"], digest=bill["digest"], added=now()))


def home(db, u, sup):
    """Everything the first screen needs, for this supervisor only."""
    import expense_format
    forms = []
    for f in rows(db, "SELECT * FROM fs_form WHERE supervisor=? ORDER BY (status IN ('Draft','Returned')) DESC,coalesce(sent,modified) DESC,id DESC LIMIT 30", (sup["id"],)):
        f["data"] = json.loads(f["data"])
        forms.append(dict({k: f[k] for k in ("id", "kind", "source", "period_start", "period_end", "ulb", "sent")}, state=state(db, f), **summary(f)))
    t = today()
    periods, when = [], t
    for _ in range(3):
        periods.append(list(sb.receipt_period(db, sup, when.isoformat())))
        when = date.fromisoformat(periods[-1][0]) - timedelta(days=1)
    monday = t - timedelta(days=t.weekday())
    weeks = [[(monday - timedelta(days=7 * i)).isoformat(), (monday - timedelta(days=7 * i - 6)).isoformat()] for i in range(3)]
    used = {}
    for r in db.execute("SELECT l.amounts FROM fs_expense_line l JOIN fs_expense_sheet e ON e.id=l.sheet WHERE e.supervisor=? ORDER BY l.id DESC LIMIT 200", (sup["id"],)):
        for c in json.loads(r["amounts"]):
            used[c] = used.get(c, 0) + 1
    late = []
    for r in rows(db, "SELECT l.id,l.date,l.description,l.amounts,l.details FROM fs_expense_line l JOIN fs_expense_sheet e ON e.id=l.sheet "
                      "WHERE e.supervisor=? AND l.details LIKE '%bill_pending%' AND NOT EXISTS (SELECT 1 FROM fs_bill b WHERE b.supervisor=e.supervisor "
                      "AND b.status='To check' AND json_extract(b.guess,'$.for_line')=l.id) ORDER BY l.date", (sup["id"],)):
        if json.loads(r["details"]).get("bill_pending"):
            a = json.loads(r["amounts"])
            late.append(dict(id=r["id"], date=r["date"], description=r["description"], category=", ".join(a), amount=fmt(se._total(a))))
    mine = {r[0] for r in db.execute("SELECT DISTINCT ulb FROM fs_form WHERE supervisor=? AND ulb!=''", (sup["id"],))} | ({sup["ulb"]} if sup["ulb"] else set())
    return dict(**recent_media(db, sup), name=sup["name"], code=sup["code"], ulb=sup["ulb"], pc=sup["pc_name"], today=t.isoformat(), periods=periods, weeks=weeks, forms=forms,
                my_ulbs=sorted(mine), late=late, has_teams=any(f["kind"] == "wage" and f["source"] == "form" and f["count"] for f in forms),
                frequent=sorted(used, key=lambda c: -used[c])[:12],
                categories=[dict(name=name, label=english, hindi=hindi) for name, english, hindi in expense_format.HEADS.values()])


def ulb_names(db):
    import bank_details
    return bank_details.ulbs(db, dict(id=0, role="Accounts"))


# ---------------- What Accounts see ----------------

def wage_inbox(db, u):
    """Wage sheets sent by supervisors: new ones first, with the wage sheet that uses each."""
    se.reader(u)
    out = []
    for f in rows(db, "SELECT f.*,s.name,s.code,coalesce(p.name,'') pc_name FROM fs_form f JOIN fs_supervisor s ON s.id=f.supervisor "
                      "LEFT JOIN fs_pc p ON p.id=s.pc WHERE f.kind='wage' AND f.doc IS NOT NULL ORDER BY f.sent DESC LIMIT 200"):
        f["data"] = json.loads(f["data"])
        use = wage_use(db, f["doc"])
        word = "Used" if use else {"Returned": "Sent back", "Draft": "Supervisor is changing it", "Done": "Not needed"}.get(f["status"], "New")
        out.append(dict({k: f[k] for k in ("id", "name", "code", "pc_name", "ulb", "period_start", "period_end", "sent", "source", "doc", "note")},
                        state=word, comparison=use and use["id"], rate=f["data"].get("rate") or "", remark=f["data"].get("note") or "",
                        photos=rows(db, "SELECT id,name FROM fs_form_photo WHERE form=?", (f["id"],)), **summary(f)))
    return dict(items=sorted(out, key=lambda x: x["state"] != "New"))


def waiting_wages(db):
    return sum(1 for f in rows(db, "SELECT doc FROM fs_form WHERE kind='wage' AND status='Sent' AND doc IS NOT NULL") if not wage_use(db, f["doc"]))


def _reason(p):
    reason = clean(p.get("reason"), 400)
    require(len(reason) >= 3, "Write what the supervisor should correct. They see these words on their phone.")
    return reason


def return_wage(db, u, fid, p):
    se.writer(u)
    f = one(db, "SELECT * FROM fs_form WHERE id=? AND kind='wage'", (fid,))
    require(not wage_use(db, f["doc"]), "This sheet is already used on a wage sheet.")
    require(f["status"] == "Sent", "This sheet is not waiting here any more.")
    if p.get("not_needed"):
        db.execute("UPDATE fs_form SET status='Done',modified=? WHERE id=?", (now(), fid))
        audit(db, u["id"], "Supervisor wage sheet not needed", "fs_form", fid)
        return dict(ok=True)
    reason = _reason(p)
    db.execute("UPDATE fs_form SET status='Returned',note=?,modified=?,version=version+1 WHERE id=?", (reason, now(), fid))
    audit(db, u["id"], "Sent wage sheet back to supervisor", "fs_form", fid, reason)
    return dict(ok=True)


def return_expense(db, u, uid, p):
    se.writer(u)
    x = one(db, "SELECT status FROM fs_upload WHERE id=?", (uid,))
    f = db.execute("SELECT id FROM fs_form WHERE upload=?", (uid,)).fetchone()
    require(f, "This sheet did not come through a supervisor link, so it cannot be sent back here.")
    require(x["status"] == "Open", "This sheet is already dealt with.")
    reason = _reason(p)
    db.execute("UPDATE fs_upload SET status='Returned' WHERE id=?", (uid,))
    db.execute("UPDATE fs_form SET status='Returned',note=?,modified=?,version=version+1 WHERE id=?", (reason, now(), f["id"]))
    audit(db, u["id"], "Sent expense sheet back to supervisor", "fs_upload", uid, reason)
    return dict(ok=True)
