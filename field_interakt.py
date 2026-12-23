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
from database import DATA, audit, connect, now, require, rows, transaction
from field_whatsapp import identity

router = APIRouter()
SECRET_FILE = DATA / "secrets" / "interakt_webhook"
SCHEMA = """
CREATE TABLE IF NOT EXISTS fs_interakt_sender(
 phone TEXT PRIMARY KEY, supervisor INTEGER UNIQUE NOT NULL REFERENCES fs_supervisor(id));
CREATE TABLE IF NOT EXISTS fs_interakt_job(
 id INTEGER PRIMARY KEY, event TEXT UNIQUE NOT NULL, supervisor INTEGER NOT NULL REFERENCES fs_supervisor(id),
 phone TEXT NOT NULL, received TEXT NOT NULL, work_day TEXT NOT NULL, caption TEXT NOT NULL, url TEXT NOT NULL,
 state TEXT NOT NULL DEFAULT 'Waiting', due INTEGER DEFAULT 0, attempts INTEGER DEFAULT 0, result TEXT DEFAULT '');
CREATE INDEX IF NOT EXISTS ix_interakt_due ON fs_interakt_job(state,due);
"""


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


def phone_number(value):
    digits = re.sub(r"[\s()+-]", "", str(value or ""))
    if len(digits) == 10:
        digits = "91" + digits
    require(re.fullmatch("[0-9]{11,15}", digits), "Enter a verified WhatsApp number with country code.")
    return digits


def bind(db, user, sid, phone):
    expenses.writer(user)
    if phone:
        try:
            identity(db, sid)
        except PermissionError:
            raise ValueError("Activate the supervisor link first.")
        number = phone_number(phone)
        require(not db.execute("SELECT 1 FROM fs_interakt_sender WHERE phone=? AND supervisor!=?", (number, sid)).fetchone(),
                "This WhatsApp number already belongs to another supervisor.")
        db.execute("INSERT INTO fs_interakt_sender VALUES(?,?) ON CONFLICT(supervisor) DO UPDATE SET phone=excluded.phone", (number, sid))
    else:
        db.execute("DELETE FROM fs_interakt_sender WHERE supervisor=?", (sid,))
    audit(db, user["id"], "Linked WhatsApp number" if phone else "Removed WhatsApp number", "fs_supervisor", sid, "")
    return {"ok": True}


def sender(db, number):
    row = db.execute("""SELECT m.supervisor FROM fs_interakt_sender m JOIN fs_link l ON l.supervisor=m.supervisor
        JOIN fs_supervisor s ON s.id=m.supervisor WHERE m.phone=? AND l.off=0 AND s.archived IS NULL""", (number,)).fetchone()
    return row[0] if row else None


def queue(payload):
    if payload.get("type") != "message_received":
        return
    data = payload["data"]
    msg = data["message"]
    if not msg.get("media_url") or str(msg.get("message_content_type")).lower() not in ("image", "document"):
        return
    number = phone_number(data["customer"]["channel_phone_number"])
    key = hashlib.sha256(msg["id"].encode()).hexdigest()
    stamp = datetime.fromisoformat((msg.get("received_at_utc") or payload["timestamp"]).replace("Z", "+00:00"))
    when = (stamp if stamp.tzinfo else stamp.replace(tzinfo=timezone.utc)).astimezone(fl.IST).date()
    caption = fl._text(msg.get("caption") or (msg.get("meta_data") or {}).get("caption") or msg.get("message"), 300)
    with connect() as db:
        db.execute("PRAGMA busy_timeout=900")
        db.execute("BEGIN IMMEDIATE")
        sid = sender(db, number)
        if sid:
            db.execute("""INSERT OR IGNORE INTO fs_interakt_job(event,supervisor,phone,received,work_day,caption,url)
                VALUES(?,?,?,?,?,?,?)""", (key, sid, number, now(), when.isoformat(), caption, msg["media_url"]))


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
        await run_in_threadpool(queue, json.loads(raw))
    except (KeyError, AttributeError, ValueError, TypeError):
        raise HTTPException(400, "Invalid Interakt event")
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


def prepare(raw, caption):
    """Read outside the write transaction. Keep uncertain values for Accounts."""
    tag = re.match(r"^#?(qr|bill|wages?|expenses?)\b", caption.strip(), re.I)
    kind = tag[1].lower().rstrip("s") if tag else ""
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
            return dict(kind="qr", image=image)
    text = bills.read_text(data, Path(name).suffix)
    if not kind:
        if re.search(r"\bwage[s]?\s+sheet\b", text, re.I):
            kind = "wage"
        elif re.search(r"\bexpense[s]?\s+sheet\b", text, re.I):
            kind = "expense"
    return dict(kind=kind or "bill", data=data, name=name, text=text, days=[], period=[], town="")


def route(db, sid, key, caption, when, file):
    user, sup = identity(db, sid)
    fl.room(db, sup)
    kind = file["kind"]
    if kind == "qr":
        x = qr_inbox.upload(db, user, sid, "", when, key, file["image"])
        db.execute("UPDATE fs_qr_upload SET note=? WHERE id=?", (caption[:200], x["id"]))
        return f"QR #{x['id']} pending payment confirmation"
    raw, name = file["data"], file["name"]
    if kind == "bill":
        if fl.have_bill(db, sup, raw):
            return "Duplicate bill • already received"
        x = bills.upload(db, user, sid, name, raw, auto=True, text=file["text"])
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
    if not dates and not period and not days:
        if kind == "expense":
            period = list(bills.receipt_period(db, sup, when))
        else:
            received = datetime.fromisoformat(when).date()
            monday = received - timedelta(days=received.weekday())
            period = [monday.isoformat(), (monday+timedelta(days=6)).isoformat()]
    require(len(dates or period) == 2, "Send the sheet with start and end dates or use the supervisor link.")
    start, end = dates or period
    require(all(start <= d <= end for d in days), "Check work dates against the sheet period.")
    if kind == "expense" and name.endswith(".xlsx"):
        require(not db.execute("""SELECT 1 FROM fs_upload WHERE supervisor=? AND period_start=? AND period_end=?
                  AND status IN ('Open','Settled')""", (sid, start, end)).fetchone(), "Already submitted. Check the existing comparison.")
    p = dict(kind=kind, period_start=start, period_end=end, ulb=sup["ulb"])
    result = fl.send_paper(db, user, sup, p, name, raw, sheet_text=file.get("text", ""))
    return f"{kind.title()} sheet #{result['id']} • " + ("ready for comparison" if name.endswith(".xlsx") else "photo for review")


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
    try:
        file = prepare(fetch(job["url"]), job["caption"])
        with transaction() as db:
            if sender(db, job["phone"]) != job["supervisor"]:
                raise PermissionError()
            if not db.execute("SELECT 1 FROM fs_interakt_job WHERE id=? AND state='Reading' AND attempts=?",
                              (job["id"], job["attempts"]+1)).fetchone():
                return True
            result = route(db, job["supervisor"], job["event"], job["caption"], job["work_day"], file)
            db.execute("UPDATE fs_interakt_job SET state='Received',result=?,url='',caption='' WHERE id=?", (result, job["id"]))
    except Exception as exc:
        retry = isinstance(exc, (httpx.HTTPError, OSError, sqlite3.OperationalError)) and job["attempts"] < 3
        detail = str(exc)[:200] if isinstance(exc, ValueError) else "Check the attachment and sender. Import from WhatsApp manually."
        with transaction() as db:
            db.execute("""UPDATE fs_interakt_job SET state=?,due=?,result=?,url=CASE WHEN ? THEN url ELSE '' END,
                       caption=CASE WHEN ? THEN caption ELSE '' END WHERE id=? AND attempts=? AND state='Reading'""",
                       ("Waiting" if retry else "Check", time.time()+10*(job["attempts"]+1), detail, retry, retry, job["id"], job["attempts"]+1))
    return True


def work(stop):
    while not stop.is_set():
        try:
            if process_one():
                continue
        except sqlite3.Error:
            pass
        stop.wait(1)
