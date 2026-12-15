"""Read-only House / Street / Liquid Scanify integration.

Scanify API -> server-side client -> validated import -> immutable SQLite snapshot ->
Accounts verification -> wage comparison.

Rules kept here:
* The bearer token lives only on the server (environment variable or the private
  secret file under the data folder). It is never returned to the browser, written to
  the database, logged or included in an error message.
* Only the endpoints and headers shown in the supplied Postman examples are used. The
  token-generation request, the production House Scanify URL and the BeatWise API are
  not confirmed, so nothing here guesses them.
* Fetching data never creates wages, approves a claim or records a payment.
* A failed or partial synchronization never replaces the last successful snapshot.
* Missing counts stay NULL. Missing data is not the same as a zero count.
"""
import hashlib
import json
import os
import re
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from io import BytesIO
from pathlib import Path
from urllib.parse import urlparse

import httpx

from database import DATA, audit, clean, connect, day, fmt, insert, now, one, require, rows, transaction

SCHEMA = """
CREATE TABLE IF NOT EXISTS integration_setting(
 provider TEXT NOT NULL, key TEXT NOT NULL, value TEXT NOT NULL,
 updated_by INTEGER REFERENCES person, updated TEXT NOT NULL, PRIMARY KEY(provider,key));
CREATE TABLE IF NOT EXISTS integration_test(
 id INTEGER PRIMARY KEY, provider TEXT NOT NULL, ok INTEGER NOT NULL, http_status INTEGER,
 message TEXT NOT NULL, fingerprint TEXT NOT NULL, tested_by INTEGER REFERENCES person, tested TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS scanify_ulb(
 app_id TEXT PRIMARY KEY, name TEXT NOT NULL, local_ulb TEXT NOT NULL DEFAULT '',
 relevant INTEGER NOT NULL DEFAULT 0, first_seen TEXT NOT NULL, last_seen TEXT NOT NULL,
 missing_since TEXT, created TEXT NOT NULL, modified TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS ix_scanify_ulb_name ON scanify_ulb(name COLLATE NOCASE);
CREATE TABLE IF NOT EXISTS scanify_employee(
 id INTEGER PRIMARY KEY, app_id TEXT NOT NULL REFERENCES scanify_ulb(app_id), qr_emp_id INTEGER NOT NULL,
 name TEXT NOT NULL, first_seen TEXT NOT NULL, last_seen TEXT NOT NULL, missing_since TEXT,
 created TEXT NOT NULL, modified TEXT NOT NULL, UNIQUE(app_id,qr_emp_id));
CREATE INDEX IF NOT EXISTS ix_scanify_employee_name ON scanify_employee(app_id,name COLLATE NOCASE);
CREATE TABLE IF NOT EXISTS scanify_non_contractor(
 app_id TEXT NOT NULL, employee_key TEXT NOT NULL, PRIMARY KEY(app_id,employee_key));
CREATE TABLE IF NOT EXISTS scanify_job(
 id INTEGER PRIMARY KEY, kind TEXT NOT NULL, app_id TEXT, params TEXT NOT NULL,
 status TEXT NOT NULL, progress INTEGER NOT NULL DEFAULT 0, message TEXT NOT NULL DEFAULT '',
 error TEXT NOT NULL DEFAULT '', snapshot INTEGER REFERENCES scanify_snapshot, retry_of INTEGER REFERENCES scanify_job,
 requested_by INTEGER REFERENCES person, created TEXT NOT NULL, started TEXT, finished TEXT);
CREATE INDEX IF NOT EXISTS ix_scanify_job_status ON scanify_job(status,id);
CREATE TABLE IF NOT EXISTS scanify_snapshot(
 id INTEGER PRIMARY KEY, kind TEXT NOT NULL, app_id TEXT, from_date TEXT, to_date TEXT,
 user_id TEXT NOT NULL DEFAULT '', search TEXT NOT NULL DEFAULT '', source TEXT NOT NULL,
 source_doc INTEGER REFERENCES document, job INTEGER REFERENCES scanify_job,
 content_hash TEXT NOT NULL, payload TEXT NOT NULL, record_count INTEGER NOT NULL,
 issue_count INTEGER NOT NULL DEFAULT 0, status TEXT NOT NULL, locked INTEGER NOT NULL DEFAULT 0,
 fetched_by INTEGER REFERENCES person, fetched TEXT NOT NULL,
 UNIQUE(kind,app_id,from_date,to_date,user_id,search,content_hash));
CREATE INDEX IF NOT EXISTS ix_scanify_snapshot_lookup ON scanify_snapshot(kind,app_id,from_date,to_date,status);
CREATE TABLE IF NOT EXISTS scanify_property_count(
 id INTEGER PRIMARY KEY, snapshot INTEGER NOT NULL REFERENCES scanify_snapshot, qr_emp_id INTEGER,
 emp_name TEXT NOT NULL, emp_code TEXT, is_active INTEGER, is_partner INTEGER,
 house INTEGER, point INTEGER, dump INTEGER, liquid INTEGER, street INTEGER,
 master_plate INTEGER, street_master_plate INTEGER, liquid_master_plate INTEGER,
 issues TEXT NOT NULL DEFAULT '[]');
CREATE INDEX IF NOT EXISTS ix_scanify_count_snapshot ON scanify_property_count(snapshot,qr_emp_id);
CREATE TABLE IF NOT EXISTS scanify_fe_work(
 id INTEGER PRIMARY KEY, snapshot INTEGER NOT NULL REFERENCES scanify_snapshot, work_date TEXT,
 source_date TEXT NOT NULL, emp_code TEXT NOT NULL, emp_name TEXT NOT NULL, emp_type TEXT NOT NULL,
 ulb_name TEXT NOT NULL, total TEXT, issues TEXT NOT NULL DEFAULT '[]');
CREATE INDEX IF NOT EXISTS ix_scanify_fe_snapshot ON scanify_fe_work(snapshot,emp_code,work_date);
CREATE TABLE IF NOT EXISTS scanify_category_mapping(
 id INTEGER PRIMARY KEY, category TEXT NOT NULL, fields TEXT NOT NULL, status TEXT NOT NULL,
 note TEXT NOT NULL, proposed_by INTEGER REFERENCES person, proposed TEXT NOT NULL,
 approved_by INTEGER REFERENCES person, approved TEXT, retired TEXT);
CREATE INDEX IF NOT EXISTS ix_scanify_mapping ON scanify_category_mapping(category,status);
CREATE TABLE IF NOT EXISTS scanify_identity(
 id INTEGER PRIMARY KEY, app_id TEXT NOT NULL, qr_emp_id INTEGER NOT NULL, scanify_name TEXT NOT NULL,
 relation TEXT NOT NULL, actual_name TEXT NOT NULL, person INTEGER REFERENCES person,
 beneficiary INTEGER REFERENCES beneficiary, effective_from TEXT NOT NULL, effective_to TEXT,
 status TEXT NOT NULL, note TEXT NOT NULL, evidence INTEGER REFERENCES document,
 created_by INTEGER REFERENCES person, created TEXT NOT NULL,
 confirmed_by INTEGER REFERENCES person, confirmed TEXT, confirm_note TEXT NOT NULL DEFAULT '');
CREATE INDEX IF NOT EXISTS ix_scanify_identity ON scanify_identity(app_id,qr_emp_id,status,effective_from);
"""

PROVIDER = "scanify"
DEFAULTS = {
    "base_url": "https://weight.ictsbm.com",
    "ulbs_path": "/api/Get/ListAllApp",
    "employees_path": "/api/Get/UserListByAppId",
    "fe_path": "/api/Get/GetFEWorkDetailsData",
    "house_url": "",
    "connect_timeout": "10",
    "read_timeout": "300",
    "retries": "2",
    "concurrency": "2",
}
ENV = {k: "SCANIFY_" + k.upper() for k in DEFAULTS}
LIMITS = {"connect_timeout": (1, 120), "read_timeout": (5, 1800), "retries": (0, 5), "concurrency": (1, 6)}
COUNT_FIELDS = {
    "HouseCount": "house", "PointCount": "point", "DumpCount": "dump", "LiquidCount": "liquid",
    "StreetCount": "street", "MasterPlateCount": "master_plate",
    "StreetMasterPlateCount": "street_master_plate", "LiquidMasterPlateCount": "liquid_master_plate",
}
CATEGORIES = ("H", "S", "L", "D", "M")
SPEC_MAPPING = {
    "H": ["HouseCount", "MasterPlateCount"],
    "S": ["StreetCount", "StreetMasterPlateCount"],
    "L": ["LiquidCount", "LiquidMasterPlateCount"],
    "D": ["DumpCount"],
    "M": [],  # All master plates are already included in their respective categories.
}
KINDS = {"ulbs", "employees", "fe_work", "property_counts"}
RELATIONS = {"Self", "Works under this ID", "Shared team"}
BACKOFF_SECONDS = float(os.environ.get("SCANIFY_BACKOFF", "2"))
# Tests and offline demonstrations may inject an httpx transport. Production uses the network.
TRANSPORT = None


class ScanifyError(ValueError):
    """A provider problem that is safe to show to Accounts users."""


class AuthError(ScanifyError):
    pass


# ---------------------------------------------------------------------------
# Configuration and secrets
# ---------------------------------------------------------------------------

def secret_path():
    return DATA / "secrets" / "scanify_token"


def token():
    """Return the bearer token from the environment or the private secret file."""
    value = os.environ.get("SCANIFY_TOKEN", "").strip()
    if value:
        return value, "Environment variable SCANIFY_TOKEN"
    path = secret_path()
    if path.is_file():
        value = path.read_text(encoding="utf-8").strip()
        if value:
            return value, "Server secret file"
    return "", ""


def store_token(db, u, value):
    from accounts import sign
    sign(u)
    value = str(value or "").strip()
    require(not os.environ.get("SCANIFY_TOKEN"), "The token is set by the SCANIFY_TOKEN environment variable. Change it there.")
    require(len(value) <= 8192 and all(32 < ord(c) < 127 for c in value), "Paste the bearer token value only, without the word Bearer or spaces.")
    path = secret_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    if value:
        tmp = path.with_suffix(".tmp")
        tmp.write_text(value, encoding="utf-8")
        try:
            os.chmod(tmp, 0o600)
        except OSError:
            pass
        tmp.replace(path)
        audit(db, u["id"], "Updated Scanify token", "integration", None, "Token replaced in the server secret file (value not recorded).")
    else:
        if path.exists():
            path.unlink()
        audit(db, u["id"], "Removed Scanify token", "integration", None, "Token removed from the server secret file.")
    return True


def settings(db):
    stored = {r["key"]: r["value"] for r in rows(db, "SELECT key,value FROM integration_setting WHERE provider=?", (PROVIDER,))}
    result = {}
    for key, default in DEFAULTS.items():
        env = os.environ.get(ENV[key])
        if key == "house_url" and result["base_url"].rstrip("/") == DEFAULTS["base_url"]:
            default = DEFAULTS["base_url"] + "/api/Get/GetHouseScanifyDetailsData"
        result[key] = env if env not in (None, "") else stored.get(key, default)
    return result


def _check_url(value, label, allow_empty=False):
    value = str(value or "").strip()
    if allow_empty and not value:
        return ""
    parsed = urlparse(value)
    require(parsed.scheme in {"http", "https"} and parsed.hostname, f"Enter a full http(s) address for {label}.")
    require(not parsed.username and not parsed.password and not parsed.query and not parsed.fragment,
            f"Do not put credentials or query parameters in the {label}.")
    if parsed.scheme == "http":
        require(parsed.hostname in {"localhost", "127.0.0.1", "::1"},
                f"{label} must use https. Plain http is accepted only for a local development server.")
    return value.rstrip("/")


def save_settings(db, u, p):
    from accounts import sign
    sign(u)
    current = settings(db)
    changes = {}
    for key in DEFAULTS:
        if key not in p:
            continue
        require(not os.environ.get(ENV[key]), f"{key} is set by the {ENV[key]} environment variable.")
        value = str(p[key] if p[key] is not None else "").strip()
        if key == "base_url":
            value = _check_url(value, "base URL")
        elif key == "house_url":
            value = _check_url(value, "House Scanify details URL", allow_empty=True)
        elif key.endswith("_path"):
            require(value.startswith("/") and re.fullmatch(r"/[A-Za-z0-9/_\-.]*", value), "Endpoint paths start with / and contain no query string.")
        else:
            low, high = LIMITS[key]
            require(value.isdigit() and low <= int(value) <= high, f"{key.replace('_', ' ')} must be between {low} and {high}.")
        if value != current[key]:
            changes[key] = value
    for key, value in changes.items():
        db.execute("INSERT INTO integration_setting VALUES(?,?,?,?,?) ON CONFLICT(provider,key) DO UPDATE SET value=excluded.value,updated_by=excluded.updated_by,updated=excluded.updated",
                   (PROVIDER, key, value, u["id"], now()))
    if changes:
        audit(db, u["id"], "Changed Scanify settings", "integration", None, ", ".join(f"{k}={v}" for k, v in changes.items()))
    return settings(db)


def fingerprint(db):
    """Identify the settings and token a connection test applied to, without storing the token."""
    cfg = settings(db)
    secret, _ = token()
    material = json.dumps([cfg["base_url"], cfg["ulbs_path"], hashlib.sha256(secret.encode()).hexdigest()])
    return hashlib.sha256(material.encode()).hexdigest()


def status(db):
    cfg = settings(db)
    secret, origin = token()
    last_test = db.execute("SELECT * FROM integration_test WHERE provider=? ORDER BY id DESC LIMIT 1", (PROVIDER,)).fetchone()
    running = db.execute("SELECT count(*) FROM scanify_job WHERE status IN ('Queued','Running')").fetchone()[0]
    last_job = db.execute("SELECT * FROM scanify_job WHERE status NOT IN ('Queued','Running') ORDER BY id DESC LIMIT 1").fetchone()
    cached = db.execute("SELECT count(*) FROM scanify_snapshot").fetchone()[0]
    ulb_sync = db.execute("SELECT max(fetched) FROM scanify_snapshot WHERE kind='ulbs'").fetchone()[0]
    tested_ok = bool(last_test and last_test["ok"] and last_test["fingerprint"] == fingerprint(db))
    if not secret:
        state = "Not configured"
    elif running:
        state = "Synchronizing"
    elif last_job and last_job["status"] in {"Failed", "Partially failed"}:
        state = "Last synchronization failed"
    elif tested_ok:
        state = "Connected"
    elif cached:
        state = "Cached data available"
    else:
        state = "Not tested"
    return dict(
        state=state, token_configured=bool(secret), token_source=origin,
        token_refresh="Not available: the token-generation endpoint and its request contract are not confirmed.",
        settings=cfg, locked_settings=[k for k in DEFAULTS if os.environ.get(ENV[k])],
        house_configured=bool(cfg["house_url"]), running_jobs=running, cached_snapshots=cached,
        last_ulb_sync=ulb_sync, last_test=dict(last_test) if last_test else None,
        connection_verified=tested_ok,
        pending=["Token generation endpoint and credential contract", "Token expiry and refresh behaviour",
                 "Meaning of FE Total and EmpType", "BeatWiseHouseScanify endpoint, headers and response schema"])


# ---------------------------------------------------------------------------
# HTTP client
# ---------------------------------------------------------------------------

def _url(cfg, kind):
    if kind == "property_counts":
        require(cfg["house_url"], "The House Scanify details URL is not configured. Ask the provider for the production address, or import an Excel export.")
        return cfg["house_url"]
    path = {"ulbs": cfg["ulbs_path"], "employees": cfg["employees_path"], "fe_work": cfg["fe_path"]}[kind]
    return cfg["base_url"].rstrip("/") + path


def request(cfg, kind, headers=None, sleep=time.sleep):
    """GET one Scanify endpoint. Headers other than Authorization are request parameters."""
    secret, _ = token()
    if not secret:
        raise ScanifyError("Scanify is not configured. Set SCANIFY_TOKEN on the server or save a token in Integrations.")
    url = _url(cfg, kind)
    timeout = httpx.Timeout(float(cfg["read_timeout"]), connect=float(cfg["connect_timeout"]))
    retries = int(cfg["retries"])
    send = {"Accept": "application/json", **{k: str(v) for k, v in (headers or {}).items()}}
    send["Authorization"] = "Bearer " + secret
    last = ""
    for attempt in range(retries + 1):
        if attempt:
            sleep(BACKOFF_SECONDS * attempt)
        try:
            with httpx.Client(timeout=timeout, transport=TRANSPORT, follow_redirects=False) as client:
                response = client.get(url, headers=send)
        except httpx.TimeoutException as e:
            last = "The Scanify server did not respond within the configured timeout (" + type(e).__name__ + ")."
            continue
        except httpx.TransportError as e:
            last = "Could not connect to the Scanify server (" + type(e).__name__ + ")."
            continue
        code = response.status_code
        if code in (401, 403):
            raise AuthError(f"Scanify refused the bearer token (HTTP {code}). Replace the token in server configuration. "
                            "Automatic token refresh is not available until the token endpoint contract is confirmed.")
        if code in (408, 429, 500, 502, 503, 504):
            last = f"Scanify returned HTTP {code}."
            continue
        if code >= 300:
            raise ScanifyError(f"Scanify returned HTTP {code}. The request was not retried.")
        try:
            return response.json()
        except ValueError:
            raise ScanifyError("Scanify returned a response that is not JSON.")
    raise ScanifyError(last + f" Tried {retries + 1} time(s). The last successful snapshot is unchanged.")


def test_connection(db, u):
    from accounts import finance
    finance(u)
    cfg = dict(settings(db))
    cfg["read_timeout"] = str(min(int(cfg["read_timeout"]), 30))
    cfg["retries"] = "0"
    ok, code, message = False, None, ""
    try:
        data = request(cfg, "ulbs")
        valid, issues = validate_ulbs(data)
        require(valid, "The ULB list was empty or did not match the expected Value/Text format.")
        ok, code, message = True, 200, f"Connected. {len(valid)} ULB records returned" + (f"; {len(issues)} invalid rows ignored." if issues else ".")
    except AuthError as e:
        code, message = 401, str(e)
    except ValueError as e:
        message = str(e)
    insert(db, "integration_test", provider=PROVIDER, ok=int(ok), http_status=code, message=message,
           fingerprint=fingerprint(db), tested_by=u["id"], tested=now())
    audit(db, u["id"], "Tested Scanify connection", "integration", None, message)
    return dict(ok=ok, message=message)


# ---------------------------------------------------------------------------
# Validation and normalization
# ---------------------------------------------------------------------------

def _text(value, limit=200):
    return str(value).strip()[:limit] if value is not None else ""


def _int(value):
    """Return a non-negative integer, or None if the value is missing or invalid."""
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value if value >= 0 else None
    if isinstance(value, float):
        return int(value) if value.is_integer() and value >= 0 else None
    text = str(value).strip()
    return int(text) if text.isdigit() and len(text) <= 12 else None


def iso_from_provider(value):
    """FE work dates arrive as DD/MM/YYYY."""
    text = _text(value, 20)
    match = re.fullmatch(r"(\d{2})/(\d{2})/(\d{4})", text)
    if not match:
        return None
    try:
        return date(int(match[3]), int(match[2]), int(match[1])).isoformat()
    except ValueError:
        return None


def validate_ulbs(data):
    require(isinstance(data, list), "The ULB list response must be a JSON array.")
    valid, issues, seen = [], [], set()
    for i, item in enumerate(data):
        app = _text(item.get("Value"), 20) if isinstance(item, dict) else ""
        name = _text(item.get("Text"), 200) if isinstance(item, dict) else ""
        if not app.isdigit() or not name:
            issues.append(f"Row {i + 1}: Value must be a numeric AppId and Text a ULB name.")
            continue
        if app in seen:
            issues.append(f"Row {i + 1}: AppId {app} is repeated; the first entry is used.")
            continue
        seen.add(app)
        valid.append({"Value": app, "Text": name})
    return valid, issues


def validate_employees(data):
    require(isinstance(data, list), "The employee list response must be a JSON array.")
    valid, issues, seen = [], [], set()
    for i, item in enumerate(data):
        ident = _int(item.get("qrEmpId")) if isinstance(item, dict) else None
        name = _text(item.get("qrEmpName"), 200) if isinstance(item, dict) else ""
        if ident is None:
            issues.append(f"Row {i + 1}: qrEmpId is missing or not a whole number.")
            continue
        if ident in seen:
            issues.append(f"Row {i + 1}: qrEmpId {ident} is repeated; the first entry is used.")
            continue
        seen.add(ident)
        valid.append({"qrEmpId": ident, "qrEmpName": name})
    return valid, issues


def validate_property_counts(data):
    """Keep only the fields Accounts needs. Invalid counts become NULL with an issue."""
    require(isinstance(data, list), "The House Scanify response must be a JSON array.")
    records, issues, seen = [], [], {}
    for i, item in enumerate(data):
        if not isinstance(item, dict):
            issues.append(f"Row {i + 1}: not an object; skipped.")
            continue
        problems = []
        ident = _int(item.get("qrEmpId"))
        if ident is None:
            problems.append("qrEmpId is missing or invalid")
        record = {"qrEmpId": ident, "qrEmpName": _text(item.get("qrEmpName")),
                  "EMPCode": _text(item.get("EMPCode"), 60) or None,
                  "isActive": item.get("isActive") if isinstance(item.get("isActive"), bool) else None,
                  "isPartner": item.get("isPartner") if isinstance(item.get("isPartner"), bool) else None}
        for field in COUNT_FIELDS:
            raw = item.get(field)
            value = _int(raw)
            if raw is None or field not in item:
                problems.append(f"{field} is missing")
            elif value is None:
                problems.append(f"{field} is not a non-negative whole number")
            record[field] = value
        if ident is not None:
            if ident in seen:
                problems.append(f"qrEmpId {ident} appears more than once in this response")
                records[seen[ident]]["issues"].append(f"qrEmpId {ident} appears more than once in this response")
            else:
                seen[ident] = len(records)
        record["issues"] = problems
        records.append(record)
        issues.extend(f"Row {i + 1}: {p}" for p in problems)
    return records, issues


def validate_fe(data):
    require(isinstance(data, list), "The FE work response must be a JSON array.")
    records, issues, seen = [], [], {}
    for i, item in enumerate(data):
        if not isinstance(item, dict):
            issues.append(f"Row {i + 1}: not an object; skipped.")
            continue
        problems = []
        source_date = _text(item.get("date"), 20)
        iso = iso_from_provider(source_date)
        if not iso:
            problems.append(f"date '{source_date}' is not a valid DD/MM/YYYY date")
        total = item.get("Total")
        try:
            total_value = fmt(Decimal(str(total))) if total is not None and not isinstance(total, bool) else None
            if total_value is not None and Decimal(total_value) < 0:
                total_value = None
        except InvalidOperation:
            total_value = None
        if total_value is None:
            problems.append("Total is missing or invalid")
        code = _text(item.get("EmpCode"), 60)
        if not code:
            problems.append("EmpCode is missing")
        record = {"date": source_date, "work_date": iso, "EmpCode": code, "EmpName": _text(item.get("EmpName")),
                  "EmpType": _text(item.get("EmpType"), 60), "ULB_Name": _text(item.get("ULB_Name")),
                  "Total": total_value, "issues": problems}
        key = (code.casefold(), iso, record["EmpType"].casefold())
        if code and iso:
            if key in seen:
                note = "Duplicate record for the same EmpCode, date and EmpType; review before use"
                records[seen[key]]["issues"].append(note)
                problems.append(note)
            else:
                seen[key] = len(records)
        records.append(record)
        issues.extend(f"Row {i + 1}: {p}" for p in problems)
    return records, issues


# ---------------------------------------------------------------------------
# Snapshots
# ---------------------------------------------------------------------------

def _hash(records):
    return hashlib.sha256(json.dumps(records, sort_keys=True, ensure_ascii=False, default=str).encode()).hexdigest()


def save_snapshot(db, kind, params, records, issues, source, actor, job=None, source_doc=None):
    """Store an immutable snapshot. Identical content for the same request is not duplicated."""
    app_id = params.get("app_id")
    key = (kind, app_id, params.get("from_date"), params.get("to_date"), str(params.get("user_id", "")), params.get("search", ""))
    digest = _hash(records)
    existing = db.execute("SELECT id FROM scanify_snapshot WHERE kind=? AND app_id IS ? AND from_date IS ? AND to_date IS ? AND user_id=? AND search=? AND content_hash=?",
                          (*key, digest)).fetchone()
    if existing:
        db.execute("UPDATE scanify_snapshot SET status='Current' WHERE id=? AND status='Superseded' AND NOT EXISTS (SELECT 1 FROM scanify_snapshot WHERE kind=? AND app_id IS ? AND from_date IS ? AND to_date IS ? AND user_id=? AND search=? AND status='Current')",
                   (existing[0], *key))
        return existing[0], False
    db.execute("UPDATE scanify_snapshot SET status='Superseded' WHERE kind=? AND app_id IS ? AND from_date IS ? AND to_date IS ? AND user_id=? AND search=? AND status='Current'", key)
    sid = insert(db, "scanify_snapshot", kind=kind, app_id=app_id, from_date=key[2], to_date=key[3], user_id=key[4], search=key[5],
                 source=source, source_doc=source_doc, job=job, content_hash=digest,
                 payload=json.dumps(records, ensure_ascii=False, default=str), record_count=len(records),
                 issue_count=len(issues), status="Current", fetched_by=actor, fetched=now())
    if kind == "property_counts":
        for r in records:
            insert(db, "scanify_property_count", snapshot=sid, qr_emp_id=r["qrEmpId"], emp_name=r["qrEmpName"], emp_code=r["EMPCode"],
                   is_active=None if r["isActive"] is None else int(r["isActive"]), is_partner=None if r["isPartner"] is None else int(r["isPartner"]),
                   issues=json.dumps(r["issues"]), **{col: r[field] for field, col in COUNT_FIELDS.items()})
    elif kind == "fe_work":
        for r in records:
            insert(db, "scanify_fe_work", snapshot=sid, work_date=r["work_date"], source_date=r["date"], emp_code=r["EmpCode"],
                   emp_name=r["EmpName"], emp_type=r["EmpType"], ulb_name=r["ULB_Name"], total=r["Total"], issues=json.dumps(r["issues"]))
    return sid, True


def apply_ulbs(db, records, actor):
    stamp = now()
    seen = set()
    renamed = []
    for r in records:
        app, name = r["Value"], r["Text"]
        seen.add(app)
        old = db.execute("SELECT name FROM scanify_ulb WHERE app_id=?", (app,)).fetchone()
        if old:
            if old[0] != name:
                renamed.append(f"{app}: {old[0]} → {name}")
            db.execute("UPDATE scanify_ulb SET name=?,last_seen=?,missing_since=NULL,modified=? WHERE app_id=?", (name, stamp, stamp, app))
        else:
            insert(db, "scanify_ulb", app_id=app, name=name, first_seen=stamp, last_seen=stamp, created=stamp, modified=stamp)
    # ULBs that disappear from the API keep their records and financial history.
    missing = [r[0] for r in db.execute("SELECT app_id FROM scanify_ulb WHERE missing_since IS NULL")
               if r[0] not in seen]
    for app in missing:
        db.execute("UPDATE scanify_ulb SET missing_since=?,modified=? WHERE app_id=?", (stamp, stamp, app))
    if renamed:
        audit(db, actor, "Scanify ULB names changed", "integration", None, "; ".join(renamed)[:4000])
    return dict(total=len(records), renamed=len(renamed), missing=len(missing))


def apply_employees(db, app_id, records, actor):
    stamp = now()
    require(db.execute("SELECT 1 FROM scanify_ulb WHERE app_id=?", (app_id,)).fetchone(), "Synchronize the ULB list before employees.")
    seen = set()
    renamed = []
    for r in records:
        ident, name = r["qrEmpId"], r["qrEmpName"]
        seen.add(ident)
        old = db.execute("SELECT name FROM scanify_employee WHERE app_id=? AND qr_emp_id=?", (app_id, ident)).fetchone()
        if old:
            if old[0] != name:
                renamed.append(f"{ident}: {old[0]} → {name}")
            db.execute("UPDATE scanify_employee SET name=?,last_seen=?,missing_since=NULL,modified=? WHERE app_id=? AND qr_emp_id=?", (name, stamp, stamp, app_id, ident))
        else:
            insert(db, "scanify_employee", app_id=app_id, qr_emp_id=ident, name=name, first_seen=stamp, last_seen=stamp, created=stamp, modified=stamp)
    for (ident,) in db.execute("SELECT qr_emp_id FROM scanify_employee WHERE app_id=? AND missing_since IS NULL", (app_id,)).fetchall():
        if ident not in seen:
            db.execute("UPDATE scanify_employee SET missing_since=?,modified=? WHERE app_id=? AND qr_emp_id=?", (stamp, stamp, app_id, ident))
    if renamed:
        audit(db, actor, "Scanify employee names changed", "integration", None, f"AppId {app_id}: " + "; ".join(renamed)[:4000])
    return len(records)


# ---------------------------------------------------------------------------
# Background jobs
# ---------------------------------------------------------------------------

def _params(p, allow_bulk=False):
    kind = clean(p.get("kind"), 40)
    require(kind in KINDS, "Choose ULBs, employees, FE work or property counts.")
    params = {}
    app = clean(p.get("app_id"), 20)
    if kind != "ulbs":
        if allow_bulk and p.get("all_ulbs") is True and kind in {"fe_work","property_counts"}:
            require(not app and str(p.get("user_id", "-1")) == "-1", "All ULBs requires all employees.")
            params["all_ulbs"] = True
        elif kind == "employees" and not app:
            params["app_id"] = None  # all ULBs marked relevant by Accounts
        else:
            require(app.isdigit(), "Select a ULB.")
            params["app_id"] = app
    if kind in {"fe_work", "property_counts"}:
        params["from_date"] = day(p.get("from_date"))
        params["to_date"] = day(p.get("to_date"))
        require(params["from_date"] <= params["to_date"], "From Date must be on or before To Date.")
        params["search"] = clean(p.get("search"), 100)
    if kind == "property_counts":
        user = str(p.get("user_id") if p.get("user_id") not in (None, "") else "-1").strip()
        require(re.fullmatch(r"-1|\d{1,9}", user), "UserId must be -1 (all employees) or a Scanify employee ID.")
        params["user_id"] = user
    return kind, params


def create_job(db, u, p, retry_of=None):
    from accounts import finance
    finance(u)
    kind, params = _params(p, allow_bulk=True)
    if params.get("all_ulbs") and ("app_ids" in p or p.get("remaining")):
        active_ids = {str(row[0]) for row in db.execute("SELECT app_id FROM scanify_ulb WHERE missing_since IS NULL")}
        if p.get("remaining"):
            fetched = db.execute("SELECT app_id FROM scanify_snapshot WHERE kind=? AND from_date=? AND to_date=? AND user_id='-1' AND search='' AND status='Current'",
                                 (kind, params["from_date"], params["to_date"]))
            targets = active_ids - {str(row[0]) for row in fetched}
            require(targets, "All active ULBs already have counts for this period.")
        else:
            require(isinstance(p["app_ids"], list), "Select ULBs.")
            targets = {str(value) for value in p["app_ids"]}
            require(targets and targets <= active_ids, "Choose active ULBs from the list.")
        params["app_ids"] = sorted(targets)
    secret, _ = token()
    require(secret, "Scanify is not configured. Set the bearer token in Integrations or import an Excel export instead.")
    if kind == "property_counts":
        require(settings(db)["house_url"], "The House Scanify details URL is not configured. Import an Excel export, or set the URL after the provider confirms it.")
    text = json.dumps(params, sort_keys=True)
    active = db.execute("SELECT id FROM scanify_job WHERE kind=? AND params=? AND status IN ('Queued','Running')", (kind, text)).fetchone()
    if active:
        return active[0]
    jid = insert(db, "scanify_job", kind=kind, app_id=params.get("app_id"), params=text, status="Queued",
                 message="Waiting to start", retry_of=retry_of, requested_by=u["id"], created=now())
    audit(db, u["id"], "Requested Scanify synchronization", "scanify_job", jid, f"{kind} {text}")
    return jid


def retry_job(db, u, jid):
    job = one(db, "SELECT * FROM scanify_job WHERE id=?", (jid,))
    require(job["status"] in {"Failed", "Partially failed"}, "Only a failed synchronization can be retried.")
    params = json.loads(job["params"])
    return create_job(db, u, {"kind": job["kind"], **params}, retry_of=jid)


def _progress(jid, progress, message):
    with transaction() as db:
        db.execute("UPDATE scanify_job SET progress=?,message=? WHERE id=?", (progress, message[:500], jid))


def _finish(jid, status_, message, error="", snapshot=None):
    with transaction() as db:
        db.execute("UPDATE scanify_job SET status=?,progress=100,message=?,error=?,snapshot=?,finished=? WHERE id=?",
                   (status_, message[:1000], error[:2000], snapshot, now(), jid))


def _fetch_work(cfg, kind, params, actor, jid):
    headers = {"AppId": params["app_id"], "FromDate": params["from_date"], "ToDate": params["to_date"], "SearchString": params.get("search", "")}
    if kind == "property_counts":
        headers["UserId"] = params["user_id"]
    data = request(cfg, kind, headers)
    records, issues = (validate_property_counts if kind == "property_counts" else validate_fe)(data)
    with transaction() as db:
        sid, new = save_snapshot(db, kind, params, records, issues, "API", actor, jid)
    return sid, new, records, issues


def run_job(job):
    jid = job["id"]
    params = json.loads(job["params"])
    actor = job["requested_by"]
    with connect() as db:
        cfg = settings(db)
    try:
        if job["kind"] == "ulbs":
            _progress(jid, 10, "Requesting the ULB list")
            data = request(cfg, "ulbs")
            records, issues = validate_ulbs(data)
            require(records, "Scanify returned no valid ULB records. The existing ULB master is unchanged.")
            with transaction() as db:
                sid, new = save_snapshot(db, "ulbs", {}, records, issues, "API", actor, jid)
                summary = apply_ulbs(db, records, actor)
            _finish(jid, "Succeeded", f"{summary['total']} ULBs synchronized, {summary['renamed']} renamed, {summary['missing']} no longer listed (kept)."
                    + ("" if new else " Content unchanged since the last snapshot.") + (f" {len(issues)} invalid rows ignored." if issues else ""), "\n".join(issues[:50]), sid)
        elif job["kind"] == "employees" or params.get("all_ulbs"):
            targets = [params["app_id"]] if params.get("app_id") else params.get("app_ids")
            if targets is None:
                with connect() as db:
                    query = "SELECT app_id FROM scanify_ulb WHERE missing_since IS NULL ORDER BY name" if params.get("all_ulbs") else "SELECT app_id FROM scanify_ulb WHERE relevant=1 ORDER BY name"
                    targets = [r[0] for r in db.execute(query)]
                if params.get("all_ulbs"):
                    require(targets, "Synchronize the ULB list first.")
                require(targets, "Mark at least one ULB as relevant before synchronizing all employees.")
            failures, done, lock = [], [0], threading.Lock()
            last_snapshot = [None]

            def one_ulb(app):
                try:
                    if params.get("all_ulbs"):
                        scoped = {k:v for k,v in params.items() if k not in ("all_ulbs", "app_ids")}
                        sid, _, _, _ = _fetch_work(cfg, job["kind"], dict(scoped, app_id=app), actor, jid)
                    else:
                        data = request(cfg, "employees", {"AppId": app})
                        records, issues = validate_employees(data)
                        with transaction() as db:
                            sid, _ = save_snapshot(db, "employees", {"app_id": app}, records, issues, "API", actor, jid)
                            apply_employees(db, app, records, actor)
                    last_snapshot[0] = sid
                except ValueError as e:
                    with lock:
                        failures.append(f"AppId {app}: {e}")
                with lock:
                    done[0] += 1
                    _progress(jid, int(done[0] * 100 / len(targets)), f"{done[0]} of {len(targets)} ULBs processed")

            with ThreadPoolExecutor(max_workers=max(1, min(int(cfg["concurrency"]), len(targets)))) as pool:
                list(pool.map(one_ulb, targets))
            if params.get("all_ulbs"):
                count = len(targets) - len(failures)
                state = "Succeeded" if not failures else ("Partially failed" if count else "Failed")
                _finish(jid, state, f"{count} of {len(targets)} ULBs fetched. See Snapshots for each ULB.", "\n".join(failures))
            elif failures and len(failures) == len(targets):
                _finish(jid, "Failed", "No employee lists were synchronized. Existing employee records are unchanged.", "\n".join(failures))
            elif failures:
                _finish(jid, "Partially failed", f"{len(targets) - len(failures)} of {len(targets)} ULBs synchronized. Failed ULBs keep their previous employee lists.", "\n".join(failures), last_snapshot[0])
            else:
                _finish(jid, "Succeeded", f"Employees synchronized for {len(targets)} ULB(s).", "", last_snapshot[0])
        else:
            kind = job["kind"]
            sid, new, records, issues = _fetch_work(cfg, kind, params, actor, jid)
            _finish(jid, "Succeeded", f"{len(records)} records saved as snapshot #{sid}" + ("" if new else " (identical to an existing snapshot; no duplicate created)")
                    + (f"; {len(issues)} issues need review." if issues else "."), "\n".join(issues[:100]), sid)
    except ValueError as e:
        _finish(jid, "Failed", "Synchronization failed. The last successful snapshot is unchanged.", str(e))
    except Exception as e:  # unexpected faults must not leave a job running forever
        _finish(jid, "Failed", "Synchronization failed unexpectedly. The last successful snapshot is unchanged.", type(e).__name__)


def claim_next():
    with transaction() as db:
        job = db.execute("SELECT * FROM scanify_job WHERE status='Queued' ORDER BY id LIMIT 1").fetchone()
        if job:
            db.execute("UPDATE scanify_job SET status='Running',started=?,message='Started' WHERE id=?", (now(), job["id"]))
            return dict(job)
    return None


def recover_interrupted():
    with transaction() as db:
        db.execute("UPDATE scanify_job SET status='Failed',error='The application stopped while this job was running.',message='Interrupted. Retry when ready.',finished=? WHERE status='Running'", (now(),))


def work(stop):
    recover_interrupted()
    while not stop.is_set():
        try:
            job = claim_next()
        except Exception:
            job = None
        if not job:
            stop.wait(0.5)
            continue
        run_job(job)


# ---------------------------------------------------------------------------
# Excel fallback import
# ---------------------------------------------------------------------------

ALIASES = {
    "qrempid": "qrEmpId", "employeeid": "qrEmpId", "empid": "qrEmpId",
    "qrempname": "qrEmpName", "employeename": "qrEmpName",
    "isactive": "isActive", "ispartner": "isPartner", "empcode": "EmpCode",
    "housecount": "HouseCount", "pointcount": "PointCount", "dumpcount": "DumpCount", "liquidcount": "LiquidCount",
    "streetcount": "StreetCount", "masterplatecount": "MasterPlateCount",
    "streetmasterplatecount": "StreetMasterPlateCount", "liquidmasterplatecount": "LiquidMasterPlateCount",
    "date": "date", "empname": "EmpName", "emptype": "EmpType", "ulbname": "ULB_Name", "total": "Total",
}


def import_file(db, u, p):
    from accounts import allow_doc, finance
    from intake import sheet_data
    finance(u)
    kind, params = _params({**p, "user_id": p.get("user_id") or "-1"})
    require(kind in {"property_counts", "fe_work"}, "Excel import supports property counts and FE work.")
    doc = allow_doc(db, u, p.get("doc"))
    ext = Path(doc["name"]).suffix.lower()
    require(ext in {".xlsx", ".xls", ".csv"}, "Choose an XLSX, XLS or CSV export from Document intake.")
    tables = sheet_data((DATA / "files" / doc["digest"]).read_bytes(), ext)
    items, header = [], None
    for _, table in tables:
        for row in table:
            keys = [re.sub(r"[^a-z]", "", str(v or "").casefold()) for v in row]
            mapped = {i: ALIASES[k] for i, k in enumerate(keys) if k in ALIASES}
            needed = {"qrEmpId", "HouseCount"} if kind == "property_counts" else {"date", "EmpCode", "Total"}
            if needed <= set(mapped.values()):
                header = mapped
                continue
            if header and any(v not in (None, "") for v in row):
                item = {}
                for i, field in header.items():
                    value = row[i] if i < len(row) else None
                    if field == "date" and isinstance(value, (datetime, date)):
                        value = value.strftime("%d/%m/%Y")
                    if field in {"isActive", "isPartner"}:
                        value = {"true": True, "false": False, "1": True, "0": False}.get(str(value).strip().casefold())
                    elif field in COUNT_FIELDS and value is not None and str(value).strip() == "":
                        value = None
                    item[field] = value
                if kind == "property_counts" and "EMPCode" not in item:
                    item["EMPCode"] = item.pop("EmpCode", None)
                items.append(item)
        if header:
            break
    require(header, "No matching header row was found. Use the Scanify column names, for example qrEmpId, qrEmpName, HouseCount … or date, EmpCode, EmpName, EmpType, ULB_Name, Total.")
    records, issues = (validate_property_counts if kind == "property_counts" else validate_fe)(items)
    require(records, "The file has no data rows.")
    sid, new = save_snapshot(db, kind, params, records, issues, "Excel import", u["id"], None, doc["id"])
    audit(db, u["id"], "Imported Scanify export", "scanify_snapshot", sid, f"{doc['name']} · {len(records)} rows")
    return dict(id=sid, new=new, issues=issues[:100])


# ---------------------------------------------------------------------------
# Category mapping (API fields -> H/S/L/D/M)
# ---------------------------------------------------------------------------

def mappings(db):
    return rows(db, "SELECT m.*,p.name proposed_name,a.name approved_name FROM scanify_category_mapping m LEFT JOIN person p ON p.id=m.proposed_by LEFT JOIN person a ON a.id=m.approved_by ORDER BY m.category,m.id DESC")


def active_mapping(db):
    return SPEC_MAPPING


def map_counts(record, mapping):
    """Return H/S/L/D/M values for one property-count row.

    value None + status 'Unmapped': no approved mapping. value None + status 'Missing':
    a mapped field has no valid value. Neither is treated as zero.
    """
    result = {}
    for category in CATEGORIES:
        fields = mapping.get(category)
        if fields is None:
            result[category] = {"value": None, "status": "Unmapped", "fields": []}
            continue
        values = [record.get(COUNT_FIELDS[f]) for f in fields]
        if any(v is None for v in values):
            result[category] = {"value": None, "status": "Missing", "fields": fields}
        else:
            result[category] = {"value": sum(values), "status": "Mapped", "fields": fields}
    return result


# ---------------------------------------------------------------------------
# Identity mapping
# ---------------------------------------------------------------------------

def identities(db, app_id=None, qr_emp_id=None):
    sql = "SELECT i.*,p.name person_name,c.name confirmed_name,b.name beneficiary_name FROM scanify_identity i LEFT JOIN person p ON p.id=i.person LEFT JOIN person c ON c.id=i.confirmed_by LEFT JOIN beneficiary b ON b.id=i.beneficiary"
    where, args = [], []
    if app_id:
        where.append("i.app_id=?"); args.append(app_id)
    if qr_emp_id not in (None, ""):
        where.append("i.qr_emp_id=?"); args.append(int(qr_emp_id))
    return rows(db, sql + (" WHERE " + " AND ".join(where) if where else "") + " ORDER BY i.app_id,i.qr_emp_id,i.effective_from DESC,i.id DESC", args)


def propose_identity(db, u, p):
    from accounts import allow_doc, finance
    finance(u)
    app = clean(p.get("app_id"), 20)
    ident = p.get("qr_emp_id")
    require(app.isdigit() and str(ident).isdigit(), "Choose the Scanify ULB and employee ID.")
    emp = db.execute("SELECT * FROM scanify_employee WHERE app_id=? AND qr_emp_id=?", (app, int(ident))).fetchone()
    scanify_name = emp["name"] if emp else clean(p.get("scanify_name"), 200)
    require(scanify_name, "This Scanify employee is not in the synchronized list. Enter the name exactly as Scanify shows it.")
    relation = clean(p.get("relation"), 60)
    require(relation in RELATIONS, "Choose how the working person relates to the Scanify ID.")
    actual = clean(p.get("actual_name"), 200)
    person = p.get("person") or None
    if person:
        actual = actual or one(db, "SELECT name FROM person WHERE id=?", (person,))["name"]
    require(actual, "Enter the actual working staff member or payee.")
    beneficiary = p.get("beneficiary") or None
    if beneficiary:
        one(db, "SELECT id FROM beneficiary WHERE id=?", (beneficiary,))
    start = day(p.get("effective_from"))
    end = day(p["effective_to"]) if p.get("effective_to") else None
    require(end is None or end >= start, "The end date must be on or after the start date.")
    evidence = p.get("evidence") or None
    if evidence:
        allow_doc(db, u, evidence)
    note = clean(p.get("note"), 1000)
    require(note, "Record who confirmed the arrangement (supervisor, coordinator or contractor).")
    iid = insert(db, "scanify_identity", app_id=app, qr_emp_id=int(ident), scanify_name=scanify_name, relation=relation,
                 actual_name=actual, person=person, beneficiary=beneficiary, effective_from=start, effective_to=end,
                 status="Proposed", note=note, evidence=evidence, created_by=u["id"], created=now())
    audit(db, u["id"], "Proposed Scanify identity mapping", "scanify_identity", iid, f"{app}/{ident} {scanify_name} → {actual} ({relation})")
    return iid


def decide_identity(db, u, iid, p):
    from accounts import finance
    finance(u)
    m = one(db, "SELECT * FROM scanify_identity WHERE id=?", (iid,))
    require(m["status"] == "Proposed", "Only a proposed identity mapping can be confirmed or rejected.")
    decision = p.get("decision")
    note = clean(p.get("note"), 1000)
    require(decision in {"Confirm", "Reject"} and note, "Confirm or reject the mapping and record the confirmation reference.")
    if decision == "Confirm":
        # Close the earlier confirmed mapping for the same ID; history is kept.
        from datetime import timedelta
        previous_end = (date.fromisoformat(m["effective_from"]) - timedelta(days=1)).isoformat()
        for prior in rows(db, "SELECT * FROM scanify_identity WHERE app_id=? AND qr_emp_id=? AND status='Confirmed' AND id!=?", (m["app_id"], m["qr_emp_id"], iid)):
            if prior["effective_from"] >= m["effective_from"]:
                require(prior["effective_to"] is not None and prior["effective_to"] < m["effective_from"],
                        "A confirmed mapping already starts on or after this date. End it first, or use a later effective date.")
            elif prior["effective_to"] is None or prior["effective_to"] >= m["effective_from"]:
                db.execute("UPDATE scanify_identity SET effective_to=? WHERE id=?", (previous_end, prior["id"]))
                audit(db, u["id"], "Ended earlier identity mapping", "scanify_identity", prior["id"], f"Ended {previous_end}; replaced by mapping {iid}")
    db.execute("UPDATE scanify_identity SET status=?,confirmed_by=?,confirmed=?,confirm_note=? WHERE id=?",
               ("Confirmed" if decision == "Confirm" else "Rejected", u["id"], now(), note, iid))
    audit(db, u["id"], decision + " Scanify identity mapping", "scanify_identity", iid, note)
    return iid


def identity_on(db, app_id, qr_emp_id, when):
    """Confirmed mappings effective on a date. Several rows mean a shared team."""
    if qr_emp_id is None:
        return []
    return rows(db, "SELECT * FROM scanify_identity WHERE app_id=? AND qr_emp_id=? AND status='Confirmed' AND effective_from<=? AND (effective_to IS NULL OR effective_to>=?) ORDER BY id",
                (app_id, int(qr_emp_id), when, when))


# ---------------------------------------------------------------------------
# Read models
# ---------------------------------------------------------------------------

def list_ulbs(db, search="", relevant=""):
    sql = "SELECT u.*,(SELECT count(*) FROM scanify_employee e WHERE e.app_id=u.app_id) employees FROM scanify_ulb u"
    where, args = [], []
    if search:
        where.append("(u.name LIKE ? OR u.app_id LIKE ? OR u.local_ulb LIKE ?)"); args += [f"%{search}%"] * 3
    if relevant in {"1", "true"}:
        where.append("u.relevant=1")
    return rows(db, sql + (" WHERE " + " AND ".join(where) if where else "") + " ORDER BY u.relevant DESC,u.name LIMIT 1000", args)


def update_ulb(db, u, app_id, p):
    from accounts import finance
    finance(u)
    one(db, "SELECT app_id FROM scanify_ulb WHERE app_id=?", (app_id,))
    changes = []
    if "relevant" in p:
        db.execute("UPDATE scanify_ulb SET relevant=?,modified=? WHERE app_id=?", (1 if p["relevant"] else 0, now(), app_id))
        changes.append("relevant=" + ("yes" if p["relevant"] else "no"))
    if "local_ulb" in p:
        db.execute("UPDATE scanify_ulb SET local_ulb=?,modified=? WHERE app_id=?", (clean(p["local_ulb"], 120), now(), app_id))
        changes.append("local ULB=" + clean(p["local_ulb"], 120))
    audit(db, u["id"], "Updated Scanify ULB", "scanify_ulb", int(app_id), ", ".join(changes))
    return app_id


def worker_type(name):
    return "FE" if re.search(r"\bfe\s*\)?\s*$", name or "", re.I) else "Regular"


def classify_workers(db, app_id, records, name_field, id_field):
    exceptions = {r[0] for r in db.execute("SELECT employee_key FROM scanify_non_contractor WHERE app_id=?", (app_id,))}
    for record in records:
        record["worker_type"] = worker_type(record[name_field])
        record["employee_key"] = ("fe:" if id_field == "emp_code" else "qr:") + str(record[id_field])
        if record["worker_type"] == "FE":
            record["engagement"] = None
            continue
        record["engagement"] = "Other than contractor" if record["employee_key"] in exceptions else "Contractor"


def set_engagement(db, u, app_id, employee_key, engagement):
    from accounts import finance
    finance(u)
    require(engagement in ("Contractor", "Other than contractor"), "Choose a hiring type.")
    require(db.execute("SELECT 1 FROM scanify_ulb WHERE app_id=?", (app_id,)).fetchone(), "Select a Scanify ULB.")
    prefix, _, worker_id = employee_key.partition(":")
    if prefix == "qr":
        worker = db.execute("SELECT name FROM scanify_employee WHERE app_id=? AND qr_emp_id=?", (app_id, worker_id)).fetchone()
        if not worker:
            worker = db.execute("""SELECT r.emp_name FROM scanify_property_count r JOIN scanify_snapshot s ON s.id=r.snapshot
                                   WHERE s.app_id=? AND r.qr_emp_id=? ORDER BY s.id DESC LIMIT 1""", (app_id, worker_id)).fetchone()
    elif prefix == "fe":
        worker = db.execute("""SELECT r.emp_name FROM scanify_fe_work r JOIN scanify_snapshot s ON s.id=r.snapshot
                               WHERE s.app_id=? AND r.emp_code=? ORDER BY s.id DESC LIMIT 1""", (app_id, worker_id)).fetchone()
    else:
        worker = None
    require(worker and worker_type(worker[0]) == "Regular", "Hiring type applies only to regular workers.")
    if engagement == "Contractor":
        db.execute("DELETE FROM scanify_non_contractor WHERE app_id=? AND employee_key=?", (app_id, employee_key))
    else:
        db.execute("INSERT OR IGNORE INTO scanify_non_contractor VALUES (?,?)", (app_id, employee_key))
    audit(db, u["id"], "Updated worker hiring type", "scanify_ulb", app_id, f"Worker {employee_key}: {engagement}")


def list_employees(db, app_id, search=""):
    require(str(app_id).isdigit(), "Select a ULB.")
    sql = "SELECT * FROM scanify_employee WHERE app_id=?"
    args = [app_id]
    if search:
        sql += " AND (name LIKE ? OR CAST(qr_emp_id AS TEXT)=?)"; args += [f"%{search}%", search]
    data = rows(db, sql + " ORDER BY name COLLATE NOCASE,qr_emp_id LIMIT 3000", args)
    names = {}
    classify_workers(db, app_id, data, "name", "qr_emp_id")
    for e in data:
        names[e["name"].casefold().strip()] = names.get(e["name"].casefold().strip(), 0) + 1
    for e in data:
        e["duplicate_name"] = names[e["name"].casefold().strip()] > 1
    return data


def list_jobs(db, limit=50):
    return rows(db, "SELECT j.*,p.name requested_name FROM scanify_job j LEFT JOIN person p ON p.id=j.requested_by ORDER BY j.id DESC LIMIT ?", (min(int(limit), 200),))


def list_snapshots(db, kind="", app_id=""):
    sql = "SELECT s.id,s.kind,s.app_id,s.from_date,s.to_date,s.user_id,s.search,s.source,s.source_doc,s.job,s.record_count,s.issue_count,s.status,s.locked,s.fetched,s.content_hash,u.name ulb_name,p.name fetched_name FROM scanify_snapshot s LEFT JOIN scanify_ulb u ON u.app_id=s.app_id LEFT JOIN person p ON p.id=s.fetched_by"
    where, args = [], []
    if kind:
        where.append("s.kind=?"); args.append(kind)
    if app_id:
        where.append("s.app_id=?"); args.append(app_id)
    return rows(db, sql + (" WHERE " + " AND ".join(where) if where else "") + " ORDER BY s.id DESC LIMIT 300", args)


def snapshot_detail(db, sid):
    snap = one(db, "SELECT s.*,u.name ulb_name FROM scanify_snapshot s LEFT JOIN scanify_ulb u ON u.app_id=s.app_id WHERE s.id=?", (sid,))
    snap.pop("payload", None)
    if snap["kind"] == "property_counts":
        mapping = active_mapping(db)
        records = rows(db, "SELECT * FROM scanify_property_count WHERE snapshot=? ORDER BY emp_name COLLATE NOCASE,qr_emp_id", (sid,))
        records = [r for r in records if any(r[field] != 0 for field in COUNT_FIELDS.values())]
        classify_workers(db, snap["app_id"], records, "emp_name", "qr_emp_id")
        for r in records:
            r["issues"] = json.loads(r["issues"])
            r["categories"] = map_counts(r, mapping)
            when = snap["to_date"] or now()[:10]
            r["identities"] = identity_on(db, snap["app_id"], r["qr_emp_id"], when)
            blocked = [c for c, v in r["categories"].items() if v["status"] != "Mapped"]
            r["mapping_status"] = "Needs review" if r["issues"] else ("Unmapped: " + ", ".join(blocked)) if blocked else "Mapped"
        snap["records"] = records
        snap["mapping"] = mapping
        snap["overlaps"] = rows(db, "SELECT id,from_date,to_date,status FROM scanify_snapshot WHERE kind='property_counts' AND app_id=? AND id!=? AND status='Current' AND from_date<=? AND to_date>=?",
                                (snap["app_id"], sid, snap["to_date"], snap["from_date"]))
    elif snap["kind"] == "fe_work":
        records = rows(db, "SELECT * FROM scanify_fe_work WHERE snapshot=? ORDER BY emp_name COLLATE NOCASE,work_date", (sid,))
        for r in records:
            r["issues"] = json.loads(r["issues"])
        snap["records"] = records
        snap["summary"] = fe_summary(records)
        classify_workers(db, snap["app_id"], snap["summary"], "emp_name", "emp_code")
    else:
        snap["records"] = json.loads(one(db, "SELECT payload FROM scanify_snapshot WHERE id=?", (sid,))["payload"])
    return snap


def fe_summary(records):
    """Per employee: days with records and period total. Total's meaning is unconfirmed."""
    out = {}
    for r in records:
        key = (r["emp_code"], r["emp_type"])
        item = out.setdefault(key, {"emp_code": r["emp_code"], "emp_name": r["emp_name"], "emp_type": r["emp_type"], "ulb_name": r["ulb_name"],
                                    "days": set(), "total": Decimal(0), "issues": 0, "first": None, "last": None})
        if r["work_date"]:
            item["days"].add(r["work_date"])
            item["first"] = min(filter(None, [item["first"], r["work_date"]]))
            item["last"] = max(filter(None, [item["last"], r["work_date"]]))
        if r["total"] is not None and not r["issues"]:
            item["total"] += Decimal(r["total"])
        if r["issues"]:
            item["issues"] += 1
    return [{**v, "days": len(v["days"]), "total": fmt(v["total"])} for v in out.values()]


def snapshot_xlsx(db, sid, staff=None):
    from openpyxl import Workbook
    from openpyxl.styles import Font, PatternFill
    snap = snapshot_detail(db, sid)
    book = Workbook()
    sheet = book.active
    sheet.title = "Snapshot"
    safe = lambda v: "'" + v if isinstance(v, str) and v.lstrip().startswith(("=", "+", "-", "@")) else v
    sheet.append(["FieldLedger Scanify snapshot", f"#{snap['id']}", snap["kind"], snap.get("ulb_name") or snap.get("app_id") or "",
                  f"{snap.get('from_date') or ''} to {snap.get('to_date') or ''}", snap["source"], snap["fetched"], snap["status"]])
    if snap["kind"] == "property_counts":
        sheet.append(["Employee ID", "Employee Name", "House Count", "Street Count", "Liquid Count", "Dump Count", "Point Count",
                      "Master Plate Count", "Street Master Plate Count", "Liquid Master Plate Count", "Mapping Status", "Issues", "Actual working staff", *CATEGORIES])
        for r in snap["records"]:
            sheet.append([safe(v) for v in (r["qr_emp_id"], r["emp_name"], r["house"], r["street"], r["liquid"], r["dump"], r["point"],
                                            r["master_plate"], r["street_master_plate"], r["liquid_master_plate"], r["mapping_status"], "; ".join(r["issues"]),
                                            (staff or {}).get(str(r["qr_emp_id"])) or r["emp_name"],
                                            *(r["categories"][c]["value"] for c in CATEGORIES))])
    elif snap["kind"] == "fe_work":
        sheet.append(["Date", "EmpCode", "EmpName", "EmpType", "ULB_Name", "Total (meaning unconfirmed)", "Issues"])
        for r in snap["records"]:
            sheet.append([safe(v) for v in (r["work_date"] or r["source_date"], r["emp_code"], r["emp_name"], r["emp_type"], r["ulb_name"], r["total"], "; ".join(r["issues"]))])
        summary = book.create_sheet("Period summary")
        summary.append(["EmpCode", "EmpName", "EmpType", "ULB_Name", "Days with records", "Period Total", "Rows with issues"])
        for r in snap["summary"]:
            summary.append([safe(v) for v in (r["emp_code"], r["emp_name"], r["emp_type"], r["ulb_name"], r["days"], r["total"], r["issues"])])
    else:
        for r in snap["records"]:
            sheet.append([safe(v) for v in r.values()])
    for cell in sheet[2]:
        cell.font = Font(bold=True, color="FFFFFF")
        cell.fill = PatternFill("solid", fgColor="1F3A5F")
    sheet.freeze_panes = "A3"
    out = BytesIO()
    book.save(out)
    return out.getvalue()


def lock_snapshot(db, sid, actor, reason):
    db.execute("UPDATE scanify_snapshot SET locked=1 WHERE id=?", (sid,))
    audit(db, actor, "Locked Scanify snapshot", "scanify_snapshot", sid, reason)
