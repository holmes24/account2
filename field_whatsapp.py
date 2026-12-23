"""Optional WhatsApp Cloud API inbound messages. No outgoing payments or login tokens."""
import hashlib
import hmac
import json
import os
import re
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import urlsplit

import httpx
from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import PlainTextResponse
from starlette.concurrency import run_in_threadpool

import field_links as fl
import qr_inbox
import supervisor_bills as bills
from database import transaction

router = APIRouter()


def config(key):
    value = os.getenv("FIELD_WA_" + key, "").strip()
    if not value:
        raise HTTPException(503, "WhatsApp not configured")
    return value


@router.get("/whatsapp")
def verify(request: Request):
    q = request.query_params
    if q.get("hub.mode") != "subscribe" or not hmac.compare_digest(
            config("VERIFY").encode(), q.get("hub.verify_token", "").encode()):
        raise HTTPException(403)
    return PlainTextResponse(q.get("hub.challenge", ""))


def download(media):
    version = config("VERSION")
    if not re.fullmatch(r"v\d+\.\d+", version) or not re.fullmatch(r"\d+", media):
        raise ValueError("Invalid media configuration")
    headers = {"Authorization": "Bearer " + config("TOKEN")}
    with httpx.Client(headers=headers, timeout=15, follow_redirects=False) as client:
        info = client.get(f"https://graph.facebook.com/{version}/{media}",
                          params={"phone_number_id": config("PHONE_ID")}).raise_for_status().json()
        url = urlsplit(info["url"])
        if url.scheme != "https" or url.hostname != "lookaside.fbsbx.com" or url.port not in (None, 443):
            raise ValueError("Unexpected media host")
        buf = bytearray()
        with client.stream("GET", info["url"]) as response:
            response.raise_for_status()
            for chunk in response.iter_bytes():
                if len(buf) + len(chunk) > fl.MAX_PHOTO:
                    raise ValueError("Oversize")
                buf.extend(chunk)
        return bytes(buf)


def identity(db, sid):
    link = db.execute("SELECT token FROM fs_link WHERE supervisor=? AND off=0", (sid,)).fetchone()
    if not link:
        raise PermissionError()
    return fl.visitor(db, link[0])


def duplicate(db, key):
    db.execute("CREATE TABLE IF NOT EXISTS fs_wa_received(message TEXT PRIMARY KEY, supervisor INTEGER, received TEXT DEFAULT CURRENT_TIMESTAMP)")
    return db.execute("SELECT 1 FROM fs_wa_received WHERE message=?", (key,)).fetchone()


def receive(msg):
    kind = msg.get("type")
    if kind not in ("image", "document"):
        return
    sender = msg.get("from")
    sid = json.loads(config("SENDERS")).get(sender)
    if not sid or not msg.get("id"):
        return
    key = hashlib.sha256(msg["id"].encode()).hexdigest()
    with transaction() as db:
        if duplicate(db, key):
            return
        _, sup = identity(db, sid)
        fl.room(db, sup)
    item = msg[kind]
    if kind == "document" and item.get("mime_type") != "application/pdf":
        return
    caption = item.get("caption", "").strip()
    qr = bool(re.match(r"^#?qr\b", caption, re.I))
    when = datetime.fromtimestamp(int(msg["timestamp"]), timezone(timedelta(hours=5, minutes=30))).date()
    raw = download(item["id"])
    name, data = fl.photo("WhatsApp-" + key[:8], raw)
    image = None
    if qr:
        image = qr_inbox.read_image(raw)
    elif kind == "image" and not caption:
        try:
            candidate = qr_inbox.read_image(raw)
        except ValueError:
            candidate = None
        if candidate and candidate[2]:
            image = candidate
            caption = "UPI QR detected. Check with supervisor before paying."
            qr = True
    if not qr:
        text = bills.read_text(data, Path(name).suffix)
    with transaction() as db:
        if duplicate(db, key):
            return
        user, sup = identity(db, sid)
        fl.room(db, sup)
        if qr:
            x = qr_inbox.upload(db, user, sid, "", when.isoformat(), key, image)
            db.execute("UPDATE fs_qr_upload SET note=? WHERE id=?", (caption[:200], x["id"]))
        elif not fl.have_bill(db, sup, data):
            bills.upload(db, user, sid, name, data, auto=True, text=text)
        db.execute("INSERT INTO fs_wa_received(message,supervisor) VALUES(?,?)", (key, sid))


@router.post("/whatsapp")
async def incoming(request: Request):
    body = bytearray()
    async for chunk in request.stream():
        if len(body) + len(chunk) > 1048576:
            raise HTTPException(413)
        body.extend(chunk)
    signature = "sha256=" + hmac.new(config("SECRET").encode(), body, "sha256").hexdigest()
    if not hmac.compare_digest(signature.encode(), request.headers.get("x-hub-signature-256", "").encode()):
        raise HTTPException(403)
    failed = False
    for entry in json.loads(body).get("entry", []):
        for change in entry.get("changes", []):
            value = change.get("value", {})
            if value.get("metadata", {}).get("phone_number_id") != config("PHONE_ID"):
                continue
            for msg in value.get("messages", []):
                try:
                    await run_in_threadpool(receive, msg)
                except PermissionError:
                    continue
                except (httpx.HTTPError, ValueError, KeyError):
                    failed = True
    if failed:
        raise HTTPException(503, "Media not processed")
    return {"ok": True}
