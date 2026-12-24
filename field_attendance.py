"""Reads supervisors' WhatsApp photos from the attendance website, when Interakt sends messages only there.

It signs in like a person and only looks at the list of photos. Nothing on the attendance side is changed. The
password is used once and not kept: only the sign-in pass that website gives is stored, in the secrets folder.
"""
import json
import re
import sqlite3
from datetime import datetime, timezone
from urllib.parse import urlsplit

import httpx

import field_interakt as wa
import field_links as fl
from database import DATA, audit, connect, now, require, transaction

PASS_FILE = DATA / "secrets" / "attendance_sign_in"
EVERY = 60
PAGE = 200
SCHEMA = """CREATE TABLE IF NOT EXISTS fs_attendance_read(
 id INTEGER PRIMARY KEY CHECK(id=1), url TEXT NOT NULL, login TEXT NOT NULL, looked TEXT DEFAULT '', found INTEGER NOT NULL DEFAULT 0, problem TEXT DEFAULT '');"""


def client():
    return httpx.Client(timeout=40, trust_env=False, follow_redirects=False)


def save_pass(value):
    PASS_FILE.parent.mkdir(exist_ok=True, parents=True)
    tmp = PASS_FILE.with_suffix(".tmp")
    tmp.write_text(value, encoding="utf8")
    tmp.chmod(0o600)
    tmp.replace(PASS_FILE)


def sign_in(user, p):
    require(user["role"] == "Signatory", "A Signatory must set this up.")
    parts = urlsplit(str(p.get("address") or "").strip())
    require(parts.scheme == "https" and parts.hostname and "." in parts.hostname and not parts.username, "Enter the attendance website address. It starts with https://")
    base = f"https://{parts.netloc}"
    login, password = str(p.get("login") or "").strip(), str(p.get("password") or "")
    require(login and password, "Enter the login name and password you use for the attendance website.")
    try:
        with client() as c:
            answer = c.post(base + "/api/auth/login", json=dict(username=login, password=password))
        require(answer.status_code not in (400, 401, 403, 422), "The attendance website did not accept this login name or password.")
        answer.raise_for_status()
        token = answer.json()["access_token"]
        require(isinstance(token, str) and re.fullmatch(r"[\w.\-]{20,4000}", token), "This does not look like the attendance website.")
    except (httpx.HTTPError, KeyError, TypeError, json.JSONDecodeError):
        raise ValueError("The attendance website could not be reached. Check the address.")
    with transaction() as db:
        save_pass(token)
        db.execute("INSERT INTO fs_attendance_read(id,url,login) VALUES(1,?,?) ON CONFLICT(id) DO UPDATE SET url=excluded.url,login=excluded.login,problem='',looked=''", (base, login[:80]))
        audit(db, user["id"], "Started reading supervisor photos from attendance", "fs_link", None, base)
    return look()


def stop_reading(db, user):
    require(user["role"] == "Signatory", "A Signatory must set this up.")
    PASS_FILE.unlink(missing_ok=True)
    db.execute("DELETE FROM fs_attendance_read")
    audit(db, user["id"], "Stopped reading supervisor photos from attendance", "fs_link", None)
    return {"ok": True}


def state(db):
    row = db.execute("SELECT url,login,looked,found,problem,seen FROM fs_attendance_read").fetchone()
    if not row:
        return None
    seen = json.loads(row["seen"] or "{}")
    return dict(row, seen=seen if seen.get("day") == fl.today().isoformat() else None)


def photos(c, base, token, day):
    """Today's photo list, newest first. The full list needs a manual-team login; other logins see a shorter one."""
    wide, page = True, 1
    while page <= 10:
        ask = dict(date_from=day, date_to=day, include_total="false", page_size=PAGE, page=page)
        if wide:
            ask["include_coordinator_attendance"] = "true"
        answer = c.get(base + "/api/attendance", params=ask, headers={"Authorization": "Bearer " + token})
        if answer.status_code == 403 and wide:
            wide = False
            continue
        if answer.status_code in (401, 403):
            raise PermissionError
        answer.raise_for_status()
        fresh = answer.headers.get("x-access-token-refresh", "")
        if re.fullmatch(r"[\w.\-]{20,4000}", fresh):
            save_pass(fresh)
            token = fresh
        rows = answer.json()["records"]
        yield from rows
        if len(rows) < PAGE:
            return
        page += 1


def look():
    """One look at the website. Each photo keeps the number Interakt gave it, so it is taken only once."""
    with connect() as db:
        setup = state(db)
        linked = {r["phone"][-10:]: r["phone"] for r in db.execute("SELECT phone FROM fs_interakt_sender")}
    if not setup or not PASS_FILE.is_file():
        return dict(found=0)
    found, problem, seen = 0, "", dict(day=fl.today().isoformat(), listed=0, last="", registered=[], anyone="")
    try:
        if linked:
            with client() as c:
                for r in photos(c, setup["url"], PASS_FILE.read_text(encoding="utf8").strip(), fl.today().isoformat()):
                    came = str(r.get("received_at_utc") or "") if r.get("media_url") else ""
                    seen["anyone"] = max(seen["anyone"], came)  # Only the time, never who.
                    phone = linked.get(re.sub(r"\D", "", str(r.get("sender_phone") or ""))[-10:])
                    if not phone or not r.get("event_id") or not str(r.get("media_url") or "").startswith("https://"):
                        continue
                    received = str(r.get("received_at_utc") or datetime.now(timezone.utc).isoformat())
                    # What the website lists today, so a missing photo can be traced to the right side.
                    seen["listed"] += 1
                    seen["last"] = max(seen["last"], received)
                    if r.get("employee_id") and phone[-4:] not in seen["registered"]:
                        seen["registered"].append(phone[-4:])
                    found += take(phone, str(r["event_id"]), received, r["media_url"], str(r.get("caption") or ""))
    except PermissionError:
        problem = "The attendance website asks you to sign in again."
    except (httpx.HTTPError, ValueError, KeyError, AttributeError, TypeError):
        problem = "The attendance website could not be read. It will be tried again."
    with transaction() as db:
        if not problem:
            db.execute("UPDATE fs_attendance_read SET seen=?", (json.dumps(seen),))
        db.execute("UPDATE fs_attendance_read SET looked=CASE WHEN ?='' THEN ? ELSE looked END,found=found+?,problem=?", (problem, now(), found, problem))
    return dict(found=found, problem=problem)


def take(phone, event, received, url, caption):
    count = "SELECT count(*) FROM fs_interakt_job"
    with connect() as db:
        before = db.execute(count).fetchone()[0]
    wa.queue(dict(type="message_received", timestamp=received, data=dict(customer=dict(channel_phone_number=phone),
             message=dict(id=event, message_content_type="Image", message=caption, media_url=url, received_at_utc=received))))
    with connect() as db:
        return db.execute(count).fetchone()[0] - before


def work(stop):
    while not stop.wait(EVERY):
        try:
            look()
        except (sqlite3.Error, OSError):
            pass
