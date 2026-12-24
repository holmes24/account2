"""Interakt inbound attachments. Only the field server exposes the signed endpoint."""
import hashlib
import hmac
import ipaddress
import json
import os
import re
import socket
import sqlite3
import time
import unicodedata
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import urlsplit
from zipfile import BadZipFile

import httpx
from fastapi import APIRouter, HTTPException, Request
from starlette.concurrency import run_in_threadpool

import field_links as fl
import supervisor_bills as bills
import supervisor_expenses as expenses
import qr_inbox
from database import DATA, audit, connect, insert, now, require, rows, transaction
from field_whatsapp import identity

router = APIRouter()
SECRET_FILE = DATA / "secrets" / "interakt_webhook"
KEY_FILE = DATA / "secrets" / "interakt_reply_key"
REPLY_URL = "https://api.interakt.ai/v1/public/message/"
SCHEMA = """
CREATE TABLE IF NOT EXISTS fs_interakt_sender(
 phone TEXT PRIMARY KEY, supervisor INTEGER UNIQUE NOT NULL REFERENCES fs_supervisor(id));
CREATE TABLE IF NOT EXISTS fs_interakt_job(
 id INTEGER PRIMARY KEY, event TEXT UNIQUE NOT NULL, supervisor INTEGER NOT NULL REFERENCES fs_supervisor(id),
 phone TEXT NOT NULL, received TEXT NOT NULL, work_day TEXT NOT NULL, caption TEXT NOT NULL, url TEXT NOT NULL,
 state TEXT NOT NULL DEFAULT 'Waiting', due INTEGER DEFAULT 0, attempts INTEGER DEFAULT 0, result TEXT DEFAULT '');
CREATE INDEX IF NOT EXISTS ix_interakt_due ON fs_interakt_job(state,due);
CREATE TABLE IF NOT EXISTS fs_interakt_unknown(
 phone TEXT PRIMARY KEY, name TEXT NOT NULL DEFAULT '', first TEXT NOT NULL, last TEXT NOT NULL, messages INTEGER NOT NULL DEFAULT 1);
CREATE TABLE IF NOT EXISTS fs_interakt_hint(phone TEXT PRIMARY KEY, words TEXT NOT NULL, at REAL NOT NULL);
CREATE TABLE IF NOT EXISTS fs_interakt_pass(
 id INTEGER PRIMARY KEY CHECK(id=1), url TEXT NOT NULL, passed INTEGER NOT NULL DEFAULT 0, last TEXT DEFAULT '', failed INTEGER NOT NULL DEFAULT 0, problem TEXT DEFAULT '');
"""
COLUMNS = dict(source="'WhatsApp'", kind="''", ref="0", digest="''", name="''", reply="''", replied="''")


def migrate(db):
    from field_attendance import SCHEMA as ATTENDANCE
    db.executescript(SCHEMA + ATTENDANCE)
    if "seen" not in {r["name"] for r in db.execute("PRAGMA table_info(fs_attendance_read)")}:
        db.execute("ALTER TABLE fs_attendance_read ADD COLUMN seen TEXT NOT NULL DEFAULT ''")
    have = {r["name"] for r in db.execute("PRAGMA table_info(fs_interakt_job)")}
    for name, default in COLUMNS.items():
        if name not in have:
            db.execute(f"ALTER TABLE fs_interakt_job ADD COLUMN {name} {'INTEGER' if name == 'ref' else 'TEXT'} NOT NULL DEFAULT {default}")


# The word a supervisor may write with a photo, in English, Hindi or Marathi.
TAGS = (("qr", r"qr\b|क्यू ?आर"), ("bill", r"bills?\b|बिल"), ("wage", r"wages?\b|मज़दूरी|मजदूरी|मजुरी"), ("expense", r"expenses?\b|खर्च|ख़र्च"))


def tag_of(text):
    text = unicodedata.normalize("NFC", str(text or "")).strip().lstrip("#")
    return next((kind for kind, words in TAGS if re.match(unicodedata.normalize("NFC", words), text, re.I)), "")


def secret():
    value = (os.getenv("INTERAKT_WEBHOOK_SECRET") or os.getenv("FIELD_INTERAKT_SECRET", "")).strip()
    if not value and SECRET_FILE.is_file():
        value = SECRET_FILE.read_text(encoding="utf8").strip()
    return value.encode()


def configure(db, user, value):
    require(user["role"] == "Signatory", "A Signatory must configure the webhook.")
    require(not (os.getenv("INTERAKT_WEBHOOK_SECRET") or os.getenv("FIELD_INTERAKT_SECRET")),
            "The webhook secret is managed by the server environment.")
    require(isinstance(value, str) and 8 <= len(value.strip()) <= 512 and "\n" not in value,
            "Enter the webhook secret (8–512 characters).")
    SECRET_FILE.parent.mkdir(exist_ok=True, parents=True)
    tmp = SECRET_FILE.with_suffix(".tmp")
    tmp.write_text(value.strip(), encoding="utf8")
    tmp.chmod(0o600)
    tmp.replace(SECRET_FILE)
    audit(db, user["id"], "Configured Interakt webhook", "fs_link", None)
    return {"ok": True}


def pass_address(db):
    row = db.execute("SELECT url FROM fs_interakt_pass").fetchone()
    return row["url"] if row else ""


def set_pass(db, user, value):
    """One number shared with another app, such as attendance: messages from numbers not linked here go on to that app."""
    require(user["role"] == "Signatory", "A Signatory must set this up.")
    url = str(value or "").strip()
    if not url:
        db.execute("DELETE FROM fs_interakt_pass")
    else:
        parts = urlsplit(url)
        require(len(url) <= 300 and parts.scheme == "https" and parts.hostname and "." in parts.hostname and not parts.username and not parts.password,
                "Copy the whole address from Interakt. It starts with https://")
        require(parts.hostname != urlsplit(fl.address(db)).hostname, "This is FieldLedger's own address. Enter the other app's address.")
        db.execute("INSERT INTO fs_interakt_pass(id,url) VALUES(1,?) ON CONFLICT(id) DO UPDATE SET url=excluded.url,passed=0,last='',failed=0,problem=''", (url,))
    audit(db, user["id"], "Set the app that gets other WhatsApp messages" if url else "Stopped passing on other WhatsApp messages", "fs_link", None, url)
    return {"ok": True}


def pass_on(url, raw, signature):
    """Hand the untouched message to the other app, which checks the same signature itself."""
    try:
        with httpx.Client(timeout=10, trust_env=False, follow_redirects=False) as client:
            answer = client.post(url, content=raw, headers={"Content-Type": "application/json", "Interakt-Signature": signature})
        problem = "" if answer.is_success else f"The other app answered with error {answer.status_code}."
    except httpx.HTTPError:
        problem = "The other app could not be reached."
    with transaction() as db:
        if problem:
            db.execute("UPDATE fs_interakt_pass SET failed=failed+1,problem=?", (now() + " · " + problem,))
        else:
            db.execute("UPDATE fs_interakt_pass SET passed=passed+1,last=?", (now(),))
    return not problem


def reply_key():
    value = os.getenv("INTERAKT_API_KEY", "").strip()
    return value or (KEY_FILE.read_text(encoding="utf8").strip() if KEY_FILE.is_file() else "")


def set_reply_key(db, user, value):
    require(user["role"] == "Signatory", "A Signatory must set up replies.")
    require(not os.getenv("INTERAKT_API_KEY"), "The reply key is managed by the server environment.")
    value = str(value or "").strip()
    if not value:
        KEY_FILE.unlink(missing_ok=True)
    else:
        require(re.fullmatch(r"[A-Za-z0-9+/=_-]{16,512}", value), "Copy the whole API key from Interakt, without spaces.")
        KEY_FILE.parent.mkdir(exist_ok=True, parents=True)
        tmp = KEY_FILE.with_suffix(".tmp")
        tmp.write_text(value, encoding="utf8")
        tmp.chmod(0o600)
        tmp.replace(KEY_FILE)
    audit(db, user["id"], "Turned on WhatsApp replies" if value else "Turned off WhatsApp replies", "fs_link", None)
    return {"ok": True}


SAID = dict(bill=("बिल मिल गया।", "Bill received."), qr=("QR मिल गया। अकाउंट्स देखेंगे।", "QR received. Accounts will check it."),
            wage=("मज़दूरी शीट मिल गई।", "Wage sheet received."), expense=("खर्च शीट मिल गई।", "Expense sheet received."),
            again=("यह पहले ही मिल चुका है।", "We already have this one."), check=("फ़ोटो मिली। अकाउंट्स इसे देखेंगे।", "Received. Accounts will check it."))


def reply_words(kind, state, result):
    said = "check" if state == "Check" else "again" if result.startswith("Duplicate") else kind if kind in SAID else "check"
    return ("⚠️ " if said == "check" else "✅ ") + "\n".join(SAID[said])


def send_reply(phone, words):
    """One short answer to a person who has just written to us. A failed answer never stops the bill."""
    key = reply_key()
    if not key:
        return ""
    try:
        with httpx.Client(timeout=15, trust_env=False) as client:
            answer = client.post(REPLY_URL, headers={"Authorization": "Basic " + key},
                                 json=dict(countryCode="+" + phone[:-10], phoneNumber=phone[-10:], type="Text", data=dict(message=words)))
        answer.raise_for_status()
        return "Sent" if answer.json().get("result") else "Not sent"
    except (httpx.HTTPError, ValueError):
        return "Not sent"


def phone_number(value):
    digits = re.sub(r"[\s()+-]", "", str(value or ""))
    if len(digits) == 10:
        digits = "91" + digits
    require(re.fullmatch("[0-9]{11,15}", digits), "Enter a verified WhatsApp number with country code.")
    return digits


def bind(db, user, sid, phone):
    expenses.writer(user)
    if phone:
        if not db.execute("SELECT 1 FROM fs_link WHERE supervisor=?", (sid,)).fetchone():
            fl.change_link(db, user, sid, "create")  # WhatsApp works on its own; the link is only made, never sent.
        try:
            identity(db, sid)
        except PermissionError:
            raise ValueError("This supervisor is turned off. Turn them on under Supervisor links first.")
        number = phone_number(phone)
        require(not db.execute("SELECT 1 FROM fs_interakt_sender WHERE phone=? AND supervisor!=?", (number, sid)).fetchone(),
                "This WhatsApp number already belongs to another supervisor.")
        db.execute("INSERT INTO fs_interakt_sender VALUES(?,?) ON CONFLICT(supervisor) DO UPDATE SET phone=excluded.phone", (number, sid))
        db.execute("DELETE FROM fs_interakt_unknown WHERE phone=?", (number,))
    else:
        db.execute("DELETE FROM fs_interakt_sender WHERE supervisor=?", (sid,))
    audit(db, user["id"], "Linked WhatsApp number" if phone else "Removed WhatsApp number", "fs_supervisor", sid, "")
    return {"ok": True}


def sender(db, number):
    row = db.execute("""SELECT m.supervisor FROM fs_interakt_sender m JOIN fs_link l ON l.supervisor=m.supervisor
        JOIN fs_supervisor s ON s.id=m.supervisor WHERE m.phone=? AND l.off=0 AND s.archived IS NULL""", (number,)).fetchone()
    return row[0] if row else None


def queue(payload, shared=False):
    """Keep a linked supervisor's message. False means it is not for FieldLedger."""
    if payload.get("type") != "message_received":
        return False
    data = payload["data"]
    msg = data["message"]
    media = bool(msg.get("media_url")) and str(msg.get("message_content_type")).lower() in ("image", "document")
    number = phone_number(data["customer"]["channel_phone_number"])
    key = hashlib.sha256(msg["id"].encode()).hexdigest()
    stamp = datetime.fromisoformat((msg.get("received_at_utc") or payload["timestamp"]).replace("Z", "+00:00"))
    when = (stamp if stamp.tzinfo else stamp.replace(tzinfo=timezone.utc)).astimezone(fl.IST).date()
    caption = fl._text(msg.get("caption") or (msg.get("meta_data") or {}).get("caption") or msg.get("message"), 300)
    with connect() as db:
        db.execute("PRAGMA busy_timeout=900")
        db.execute("BEGIN IMMEDIATE")
        sid = sender(db, number)
        if not sid and shared:
            return False
        if not sid:
            # Kept so Accounts can see who wrote and link the number. The photo itself is not opened.
            who = fl._text((data["customer"].get("traits") or {}).get("name"), 80)
            if db.execute("SELECT 1 FROM fs_interakt_unknown WHERE phone=?", (number,)).fetchone():
                db.execute("UPDATE fs_interakt_unknown SET last=?,messages=messages+1,name=coalesce(nullif(?,''),name) WHERE phone=?", (now(), who, number))
            elif db.execute("SELECT count(*) FROM fs_interakt_unknown").fetchone()[0] < 200:
                db.execute("INSERT INTO fs_interakt_unknown(phone,name,first,last) VALUES(?,?,?,?)", (number, who, now(), now()))
        elif not media:
            if tag_of(msg.get("message")):  # "Wages" written first, the photos sent after it.
                db.execute("INSERT INTO fs_interakt_hint VALUES(?,?,?) ON CONFLICT(phone) DO UPDATE SET words=excluded.words,at=excluded.at",
                           (number, fl._text(msg.get("message"), 300), time.time()))
        else:
            if not tag_of(caption):
                hint = db.execute("SELECT words FROM fs_interakt_hint WHERE phone=? AND at>?", (number, time.time() - 600)).fetchone()
                caption = hint["words"] if hint else caption
            db.execute("""INSERT OR IGNORE INTO fs_interakt_job(event,supervisor,phone,received,work_day,caption,url)
                VALUES(?,?,?,?,?,?,?)""", (key, sid, number, now(), when.isoformat(), caption, msg["media_url"]))
    return True


@router.post("/interakt")
async def incoming(request: Request):
    key = secret()
    if not key:
        raise HTTPException(503, "Interakt not configured")
    raw = bytearray()
    async for chunk in request.stream():
        raw.extend(chunk)
        if len(raw) > 1024 * 1024:
            raise HTTPException(413)
    wanted = "sha256=" + hmac.new(key, raw, "sha256").hexdigest()
    if not hmac.compare_digest(wanted.encode(), request.headers.get("Interakt-Signature", "").encode()):
        raise HTTPException(403)
    try:
        with connect() as db:
            # Already handed over by the other app: never send it back, or it would go round in circles.
            other = "" if request.headers.get("X-Passed-On") else pass_address(db)
        try:
            ours = await run_in_threadpool(queue, json.loads(raw), bool(other))
        except (KeyError, AttributeError, ValueError, TypeError):
            if not other:
                raise HTTPException(400, "Invalid Interakt event")
            ours = False
        if other and not ours and not await run_in_threadpool(pass_on, other, bytes(raw), request.headers["Interakt-Signature"]):
            raise HTTPException(502, "Not passed on")
    except sqlite3.OperationalError:
        raise HTTPException(503, "Please retry")
    return {"ok": True}


def fetch(url):
    """Only signed event URLs, public HTTPS, pin the resolved address and verify TLS for the original host."""
    parts = urlsplit(url)
    host = parts.hostname
    require(parts.scheme == "https" and host and not parts.username and not parts.password and parts.port in (None, 443),
            "Unsupported media address.")
    address = socket.getaddrinfo(host, 443, socket.AF_INET, socket.SOCK_STREAM)[0][4][0]
    require(ipaddress.ip_address(address).is_global, "Invalid media host.")
    target = httpx.URL(url).copy_with(host=address)
    buf = bytearray()
    with httpx.Client(trust_env=False) as client, client.stream("GET", target, headers={"Host": host}, extensions={"sni_hostname": host},
                      timeout=15, follow_redirects=False) as response:
        response.raise_for_status()
        for chunk in response.iter_bytes(65536):
            buf.extend(chunk)
            require(len(buf) <= fl.MAX_PHOTO, "Attachment too large.")
    return bytes(buf)


def dates_in(text):
    return [datetime.strptime(s.replace("-", "/"), "%d/%m/%Y").date().isoformat()
            for s in re.findall(r"\b\d{1,2}[/-]\d{1,2}[/-]\d{4}\b", text)]


def workbook_info(raw, kind):
    from field_wages import read_field_sheet
    from intake import safe_archive
    require(len(raw) <= fl.MAX_EXCEL, "Workbook too large.")
    try:
        with safe_archive(raw) as z:
            require("xl/workbook.xml" in z.namelist(), "Send an Excel .xlsx workbook.")
    except BadZipFile:
        raise ValueError("Invalid workbook.")
    if kind != "expense":
        try:
            wage = read_field_sheet(raw, ".xlsx")
        except ValueError:
            if kind == "wage":
                raise
        else:
            require(not wage["warnings"], "Check wage rows and ULB in the original workbook.")
            records = wage["records"]
            periods = {r["period"] for r in records}
            towns = {fl.same(r["ulb"]) for r in records}
            require(len(periods) == len(towns) == 1, "Send one ULB and wage period per workbook.")
            return "wage", [d["date"] for r in records for d in r["daily"]], dates_in(periods.pop()), towns.pop()
    return "expense", [r["date"] for r in expenses.parse_sheet(raw)], [], ""


def heading_days(text):
    """First and last day from a table heading such as 14/12 15/12 16/12. A misread day counts by its place in the row,
    so 1412 15/12 16/12 17/12 43/12 19/12 is still 14 to 19. At least five days must be clear."""
    today, best = fl.today(), None
    for line in text.splitlines():
        found = re.findall(r"(?<![\d/])(\d{1,2})[/1]?(\d{2})(?![\d/])", line)
        starts = []
        for n, (d, m) in enumerate(found):
            try:
                day = datetime(today.year, int(m), int(d)).date()
            except ValueError:
                continue
            starts.append((day.replace(year=day.year - 1) if day > today + timedelta(days=31) else day) - timedelta(days=n))
        if not starts:
            continue
        first = max(set(starts), key=starts.count)
        if starts.count(first) < 5 or len(found) - starts.count(first) > 2:
            continue
        days = (first, first + timedelta(days=len(found) - 1))
        if best and (days[0] > best[1] or days[1] < best[0]):
            raise ValueError("Two different headings")
        best = (min(days[0], best[0]), max(days[1], best[1])) if best else days
    if not best:
        raise ValueError("No heading days")
    return best[0].isoformat(), best[1].isoformat()


def sheet_period(text):
    """The dates on a photographed sheet, such as 14/12/2026 to 20/12/2026. Blank when they are not clear.

    Written dates and heading days are compared: a heading that lost its first or last column is not enough alone."""
    full = r"(\d{1,2}[/-]\d{1,2}[/-]\d{4})"
    pairs = set()
    for a, b in re.findall(rf"\b{full}\s*(?:to|-|–|—)\s*{full}\b", text, re.I):
        try:
            pairs.add(tuple(dates_in(f"{a} {b}")))
        except ValueError:
            pass
    ends = set()
    for b in re.findall(rf"\bto\s*{full}\b", text, re.I):
        try:
            ends.update(dates_in(b))
        except ValueError:
            pass
    try:
        heading = heading_days(text)
    except ValueError:
        heading = None
    if len(pairs) == 1:
        start, end = pairs.pop()
        if heading and not (start <= heading[0] and heading[1] <= end):
            return []
    elif heading and not pairs:
        start, end = heading
        if len(ends) == 1:
            last = ends.pop()
            if not 0 <= (datetime.fromisoformat(last) - datetime.fromisoformat(end)).days <= 2:
                return []
            end = last
    else:
        return []
    days = (datetime.fromisoformat(end) - datetime.fromisoformat(start)).days
    age = (fl.today() - datetime.fromisoformat(start).date()).days
    return [start, end] if 0 <= days <= 31 and 0 <= age <= 120 else []


def sheet_kind(text):
    """Which sheet a photo without a word shows, from its heading or from the lines every such sheet has."""
    if re.search(r"\bwages?\s+sheet\b", text, re.I):
        return "wage"
    if re.search(r"\bexpenses?\s+sheet\b", text, re.I) or bills.guess(text).get("whole_sheet"):
        return "expense"
    if re.search(r"\b(?:week|work\s+period)\b", text, re.I) and re.search(r"\b(?:ulb|supervisor|workers?)\b", text, re.I) and not re.search(r"\btotal\s*:?\s*(?:rs|₹)", text, re.I):
        return "wage"
    return ""


def prepare(raw, caption):
    """Read outside the write transaction. Keep uncertain values for Accounts."""
    kind = tag_of(caption)
    if raw.startswith(b"PK"):
        require(kind not in ("qr", "bill"), "Check the Excel caption.")
        kind, days, period, town = workbook_info(raw, kind)
        return dict(kind=kind, data=raw, name="WhatsApp.xlsx", days=days, period=period, town=town)
    name, data = fl.photo("WhatsApp", raw)
    if kind == "qr":
        return dict(kind="qr", image=qr_inbox.read_image(raw))
    if not kind and not name.endswith(".pdf"):
        try:
            image = qr_inbox.read_image(raw)
        except ValueError:
            image = None
        if image and image[2]:
            text = bills.read_text(data, Path(name).suffix)
            seen = bills.guess(text)
            if not all(seen.get(k) for k in ("date", "category", "amount")):
                return dict(kind="qr", image=image)
            # A shop bill with a payment QR printed on it. Accounts check whether it was already paid.
            return dict(kind="bill", data=data, name=name, text=text + "\nPayment QR on this bill", days=[], period=[], town="")
    text = bills.read_text(data, Path(name).suffix)
    kind = kind or sheet_kind(text) or "bill"
    period = []
    if kind in ("wage", "expense") and not dates_in(caption):
        # Both readings together: a column lost in one is often clear in the other.
        period = sheet_period(text if name.endswith(".pdf") else text + "\n" + bills.plain_text(data))
    return dict(kind=kind, data=data, name=name, text=text, days=[], period=period, town="")


def route(db, sid, key, caption, when, file, ref=None):
    """Put one attachment where it belongs. `ref` tells the caller what was made: its kind and number."""
    ref = {} if ref is None else ref
    user, sup = identity(db, sid)
    fl.room(db, sup)
    kind = ref["kind"] = file["kind"]
    if kind == "qr":
        x = qr_inbox.upload(db, user, sid, "", when, key, file["image"])
        db.execute("UPDATE fs_qr_upload SET note=? WHERE id=?", (caption[:200], x["id"]))
        ref["id"] = x["id"]
        return f"QR #{x['id']} pending payment confirmation"
    raw, name = file["data"], file["name"]
    if kind == "bill":
        if fl.have_bill(db, sup, raw):
            return "Duplicate bill • already received"
        x = bills.upload(db, user, sid, name, raw, auto=True, text=file["text"])
        ref["id"] = x["id"]
        if x.get("added"):
            return f"Bill #{x['id']} • ₹{x['added']['amount']} added to draft"
        return f"Bill #{x['id']} • check in Bill photos"
    dates = dates_in(caption)
    period = file["period"]
    require(not dates or len(dates) == 2, "Give both sheet dates as DD/MM/YYYY.")
    require(not dates or not period or dates == period, "Caption and workbook dates differ.")
    require(not file["town"] or file["town"] == fl.same(sup["ulb"]), "Workbook ULB differs from the linked supervisor.")
    days = file["days"]
    if not dates and not period and days and kind == "expense":
        period = list(bills.receipt_period(db, sup, days[0]))
    # Never guess: a sheet filed under the wrong dates is hard to notice later.
    require(dates or period or days or name.endswith(".xlsx"), "The dates on this sheet are not clear. Enter the first and last date.")
    require(len(dates or period) == 2, "Send the sheet with start and end dates or use the supervisor link.")
    start, end = dates or period
    require(all(start <= d <= end for d in days), "Check work dates against the sheet period.")
    if kind == "expense" and name.endswith(".xlsx"):
        require(not db.execute("""SELECT 1 FROM fs_upload WHERE supervisor=? AND period_start=? AND period_end=?
                  AND status IN ('Open','Settled')""", (sid, start, end)).fetchone(), "Already submitted. Check the existing comparison.")
    p = dict(kind=kind, period_start=start, period_end=end, ulb=sup["ulb"])
    result = fl.send_paper(db, user, sup, p, name, raw, sheet_text=file.get("text", ""))
    ref["id"] = result["id"]
    return f"{kind.title()} sheet #{result['id']} • {start[8:]}/{start[5:7]}/{start[:4]} to {end[8:]}/{end[5:7]}/{end[:4]} • " + ("ready for comparison" if name.endswith(".xlsx") else "photo for review")


def keep(raw):
    """The attachment as Accounts see it, stored once."""
    name, data = ("WhatsApp.xlsx", raw) if raw.startswith(b"PK") else fl.photo("WhatsApp", raw)
    return dict(digest=fl._store(data), name=name)


def finish(db, jid, state, result, ref, stored, source="WhatsApp"):
    kind = ref.get("kind", "")
    db.execute("UPDATE fs_interakt_job SET state=?,result=?,kind=?,ref=?,digest=?,name=?,source=?,reply=? WHERE id=?",
               (state, result, kind, ref.get("id") or 0, stored.get("digest", ""), stored.get("name", ""), source, reply_words(kind, state, result), jid))


def by_hand(db, u, sid, key, caption, when, raw, media):
    """A photo saved from WhatsApp and added by Accounts. It follows the same path and shows in the same list."""
    ref = {}
    result = route(db, sid, key, caption, when, media, ref)
    phone = db.execute("SELECT phone FROM fs_interakt_sender WHERE supervisor=?", (sid,)).fetchone()
    if not db.execute("SELECT 1 FROM fs_interakt_job WHERE event=?", (key,)).fetchone():
        jid = insert(db, "fs_interakt_job", event=key, supervisor=sid, phone=phone["phone"] if phone else "", received=now(), work_day=when, caption="", url="", state="Received")
        finish(db, jid, "Received", result, ref, keep(raw), "By hand")
    audit(db, u["id"], "Manually imported WhatsApp attachment", "fs_supervisor", sid, result)
    return result


def inbox(db, u):
    """What came on WhatsApp, for Accounts: messages, numbers not linked yet, and every supervisor's number."""
    expenses.writer(u)
    jobs = rows(db, """SELECT j.id,j.supervisor,s.name who,s.code,s.ulb,j.received,j.state,j.result,j.kind,j.source,j.name,j.digest!='' has_file,j.reply,j.replied,
        CASE WHEN j.kind='bill' THEN coalesce(b.status,'') WHEN j.kind='qr' THEN CASE WHEN q.id IS NULL THEN '' WHEN q.paid IS NOT NULL THEN 'Paid'
        WHEN q.dismissed IS NOT NULL THEN 'Dismissed' ELSE 'To check' END ELSE '' END now_state
        FROM fs_interakt_job j JOIN fs_supervisor s ON s.id=j.supervisor LEFT JOIN fs_bill b ON j.kind='bill' AND b.id=j.ref
        LEFT JOIN fs_qr_upload q ON j.kind='qr' AND q.id=j.ref ORDER BY j.id DESC LIMIT 200""")
    for j in jobs:
        j["can_move"] = bool(j["has_file"]) and (j["state"] == "Check" or j["now_state"] == "To check" and not j["result"].startswith("Duplicate"))
    people = rows(db, """SELECT s.id,s.name,s.code,s.ulb,s.phone,coalesce(m.phone,'') whatsapp,coalesce(l.off,0) off FROM fs_supervisor s
        LEFT JOIN fs_interakt_sender m ON m.supervisor=s.id LEFT JOIN fs_link l ON l.supervisor=s.id WHERE s.archived IS NULL ORDER BY s.name COLLATE NOCASE""")
    last = db.execute("SELECT max(received) FROM fs_interakt_job WHERE source='WhatsApp'").fetchone()[0]
    from field_attendance import state
    return dict(attendance=state(db), jobs=jobs, people=people, unknown=rows(db, "SELECT phone,name,last,messages FROM fs_interakt_unknown ORDER BY last DESC"),
                passing=next(iter(rows(db, "SELECT url,passed,last,failed,problem FROM fs_interakt_pass")), None) if u["role"] == "Signatory" else None,
                connected=bool(secret()), replies=bool(reply_key()), last=last, address=fl.address(db), can_set=u["role"] == "Signatory", today=fl.today().isoformat())


def job_file(db, u, jid):
    expenses.writer(u)
    job = db.execute("SELECT digest,name FROM fs_interakt_job WHERE id=?", (int(jid),)).fetchone()
    require(job and job["digest"], "This photo is not kept here.")
    return DATA / "files" / job["digest"], job["name"]


def move(u, jid, p):
    """The photo was read as the wrong thing: file it again as what Accounts say it is."""
    expenses.writer(u)
    kind = str(p.get("kind") or "")
    require(kind in dict(TAGS), "Choose what this photo is.")
    with connect() as db:
        path, _ = job_file(db, u, jid)
        job = next(j for j in inbox(db, u)["jobs"] if j["id"] == int(jid)) if db.execute("SELECT 1 FROM fs_interakt_job WHERE id=?", (int(jid),)).fetchone() else None
        when = db.execute("SELECT work_day FROM fs_interakt_job WHERE id=?", (int(jid),)).fetchone()["work_day"]
    require(job and job["can_move"], "Accounts have already used this photo, so it cannot be moved here.")
    caption = kind
    if kind in ("wage", "expense") and (p.get("start") or p.get("end")):
        start, end = (datetime.strptime(str(p.get(k) or ""), "%Y-%m-%d").strftime("%d/%m/%Y") for k in ("start", "end"))
        caption = f"{kind} {start} to {end}"
    raw = path.read_bytes()
    file = prepare(raw, caption)  # Slow reading happens before the database is held.
    with transaction() as db:
        job = next((j for j in inbox(db, u)["jobs"] if j["id"] == int(jid)), None)
        require(job and job["can_move"], "Accounts have already used this photo, so it cannot be moved here.")
        old = db.execute("SELECT kind,ref,source,event FROM fs_interakt_job WHERE id=?", (job["id"],)).fetchone()
        if job["state"] == "Received":
            require(old["kind"] != kind, "It is already filed as this.")
            if old["kind"] == "bill":
                db.execute("DELETE FROM fs_bill WHERE id=? AND status='To check'", (old["ref"],))
            else:
                db.execute("DELETE FROM fs_qr_image WHERE upload=?", (old["ref"],))
                db.execute("DELETE FROM fs_qr_upload WHERE id=? AND paid IS NULL AND dismissed IS NULL", (old["ref"],))
        ref = {}
        key = hashlib.sha256(f"{old['event']}/{kind}/{time.time()}".encode()).hexdigest()
        result = route(db, job["supervisor"], key, caption if kind != "qr" else "", when, file, ref)
        db.execute("UPDATE fs_interakt_job SET state='Received',result=?,kind=?,ref=? WHERE id=?", (result, ref["kind"], ref.get("id") or 0, job["id"]))
        audit(db, u["id"], "Changed what a WhatsApp photo is", "fs_supervisor", job["supervisor"], f"{old['kind'] or 'Not read'} to {kind}: {result}")
        return dict(result=result)


def process_one():
    with connect() as db:
        if not db.execute("SELECT 1 FROM fs_interakt_job WHERE state IN ('Waiting','Reading') AND due<=? LIMIT 1", (time.time(),)).fetchone():
            return False
    with transaction() as db:
        row = db.execute("""SELECT * FROM fs_interakt_job WHERE state IN ('Waiting','Reading') AND due<=?
                         ORDER BY id LIMIT 1""", (time.time(),)).fetchone()
        if not row:
            return False
        job = dict(row)
        db.execute("UPDATE fs_interakt_job SET state='Reading',due=?,attempts=attempts+1 WHERE id=?", (time.time()+600, job["id"]))
    stored, ref = {}, {}
    try:
        raw = fetch(job["url"])
        stored = keep(raw)
        file = prepare(raw, job["caption"])
        ref["kind"] = file["kind"]
        with transaction() as db:
            if sender(db, job["phone"]) != job["supervisor"]:
                raise PermissionError()
            if not db.execute("SELECT 1 FROM fs_interakt_job WHERE id=? AND state='Reading' AND attempts=?",
                              (job["id"], job["attempts"]+1)).fetchone():
                return True
            result = route(db, job["supervisor"], job["event"], job["caption"], job["work_day"], file, ref)
            db.execute("UPDATE fs_interakt_job SET url='',caption='' WHERE id=?", (job["id"],))
            finish(db, job["id"], "Received", result, ref, stored)
    except Exception as exc:
        retry = isinstance(exc, (httpx.HTTPError, OSError, sqlite3.OperationalError)) and job["attempts"] < 3
        detail = str(exc)[:200] if isinstance(exc, ValueError) else "Check the attachment and sender. Import from WhatsApp manually."
        with transaction() as db:
            db.execute("""UPDATE fs_interakt_job SET state=?,due=?,result=?,url=CASE WHEN ? THEN url ELSE '' END,
                       caption=CASE WHEN ? THEN caption ELSE '' END WHERE id=? AND attempts=? AND state='Reading'""",
                       ("Waiting" if retry else "Check", time.time()+10*(job["attempts"]+1), detail, retry, retry, job["id"], job["attempts"]+1))
            if not retry:
                finish(db, job["id"], "Check", detail, dict(kind=ref.get("kind", "")), stored)
        if retry:
            return True
    with connect() as db:
        words = db.execute("SELECT reply,phone FROM fs_interakt_job WHERE id=? AND replied=''", (job["id"],)).fetchone()
    if words and words["reply"]:
        outcome = send_reply(words["phone"], words["reply"])  # Outside the database, so a slow network holds nothing up.
        if outcome:
            with transaction() as db:
                db.execute("UPDATE fs_interakt_job SET replied=? WHERE id=?", (outcome, job["id"]))
    return True


def work(stop):
    while not stop.is_set():
        try:
            if process_one():
                continue
        except sqlite3.Error:
            pass
        stop.wait(1)
