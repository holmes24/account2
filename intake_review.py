"""Human review of intake metadata and extracted values.

Extraction output is a suggestion. This module records who received the document, from
whom and through which channel, keeps every correction, and records a separate human
verification. Nothing here creates a financial record.
"""
import json

from accounts import allow_doc, finance
from database import audit, clean, day, insert, now, one, require, rows

SCHEMA = """
CREATE TABLE IF NOT EXISTS document_meta(
 document INTEGER PRIMARY KEY REFERENCES document, sender TEXT NOT NULL DEFAULT '', received_at TEXT NOT NULL DEFAULT '',
 source_channel TEXT NOT NULL DEFAULT '', ulb TEXT NOT NULL DEFAULT '', doc_type TEXT NOT NULL DEFAULT '',
 person INTEGER REFERENCES person, period_from TEXT, period_to TEXT, values_json TEXT NOT NULL DEFAULT '{}',
 status TEXT NOT NULL DEFAULT 'Unverified', verified_by INTEGER REFERENCES person, verified TEXT, modified TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS document_correction(
 id INTEGER PRIMARY KEY, document INTEGER NOT NULL REFERENCES document, field TEXT NOT NULL,
 old TEXT, new TEXT, actor INTEGER REFERENCES person, time TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS ix_document_correction ON document_correction(document,id);
"""

DOC_TYPES = {"Wage sheet", "Expense sheet", "Advance request", "Fooding request", "Travel ticket", "Hotel bill", "Petrol bill",
             "QR payment screenshot", "Scanify export", "Tracko-field report", "Policy or rate chart", "Supporting document"}
CHANNELS = {"WhatsApp (downloaded manually)", "WhatsApp export", "Email", "Hand delivered", "Web upload", "House Scanify", "Tracko-field", "WhatsApp Business"}
META = ("sender", "received_at", "source_channel", "ulb", "doc_type", "person", "period_from", "period_to")


def confidence(result):
    method = (result or {}).get("method", "")
    if "Spreadsheet" in method:
        return "High", "Values read from spreadsheet cells. Check that the right rows were used."
    if method in {"PDF text", "Word text", "Message text"}:
        return "Medium", "Text was read digitally. Amounts and names still need checking against the original."
    if "OCR" in method or "model" in method:
        return "Low", "Read by OCR or a model. Handwritten values must be checked line by line."
    return "None", "No values were extracted. Enter the details manually from the original."


def review(db, u, did):
    doc = allow_doc(db, u, did)
    meta = db.execute("SELECT * FROM document_meta WHERE document=?", (did,)).fetchone()
    meta = dict(meta) if meta else {"document": did, "status": "Unverified", "values_json": "{}", "source_channel": doc["channel"]}
    meta["values"] = json.loads(meta.pop("values_json") or "{}")
    result = json.loads(doc["result"] or "{}")
    level, hint = confidence(result)
    warnings = []
    for c in result.get("candidates", []):
        if not c.get("amount"):
            warnings.append(f"{c.get('locator', 'A row')}: amount missing")
    if level == "Low":
        warnings.append("Low-confidence extraction: verify every value against the original.")
    duplicates = rows(db, "SELECT d.id,d.name,d.received,p.name owner FROM document d LEFT JOIN person p ON p.id=d.owner WHERE d.digest=? AND d.id!=?", (doc["digest"], did))
    if u["role"] not in {"Accounts", "Signatory"}:
        duplicates = [{"id": x["id"]} for x in duplicates]
    history = rows(db, "SELECT c.field,c.old,c.new,c.time,p.name FROM document_correction c LEFT JOIN person p ON p.id=c.actor WHERE c.document=? ORDER BY c.id DESC", (did,))
    missing = [k for k in ("sender", "doc_type", "ulb") if not meta.get(k)]
    return dict(meta=meta, confidence=level, confidence_note=hint, warnings=warnings, missing=missing,
                duplicates=duplicates, history=history, doc_types=sorted(DOC_TYPES), channels=sorted(CHANNELS))


def save(db, u, did, p):
    finance(u)
    doc = allow_doc(db, u, did)
    current = db.execute("SELECT * FROM document_meta WHERE document=?", (did,)).fetchone()
    current = dict(current) if current else None
    require(not current or current["status"] != "Verified" or p.get("action") == "Reopen",
            "This document was verified. Reopen it with a reason before changing its details.")
    action = p.get("action") or "Save"
    if action == "Reopen":
        require(current and current["status"] == "Verified" and clean(p.get("note")), "Give the reason for reopening.")
        db.execute("UPDATE document_meta SET status='Unverified',modified=? WHERE document=?", (now(), did))
        insert(db, "document_correction", document=did, field="status", old="Verified", new="Unverified: " + clean(p.get("note")), actor=u["id"], time=now())
        audit(db, u["id"], "Reopened document review", "document", did, clean(p.get("note")))
        return did
    new = {}
    for key in META:
        if key not in p:
            new[key] = current.get(key) if current else ("" if key not in {"person", "period_from", "period_to"} else None)
            continue
        value = p.get(key)
        if key == "person":
            value = int(value) if value not in (None, "") else None
            if value:
                one(db, "SELECT id FROM person WHERE id=?", (value,))
        elif key in {"period_from", "period_to"}:
            value = day(value) if value else None
        elif key == "doc_type":
            value = clean(value, 60)
            require(not value or value in DOC_TYPES, "Choose a document type.")
        elif key == "source_channel":
            value = clean(value, 60)
            require(not value or value in CHANNELS, "Choose the channel the document came through.")
        else:
            value = clean(value, 200)
        new[key] = value
    require(not new["period_from"] or not new["period_to"] or new["period_from"] <= new["period_to"], "Check the period dates.")
    values = p.get("values") if isinstance(p.get("values"), dict) else (json.loads(current["values_json"]) if current else {})
    values = {clean(k, 80): clean(v, 500) for k, v in list(values.items())[:200]}
    old_values = json.loads(current["values_json"]) if current else {}
    stamp = now()
    for key in META:
        before = current.get(key) if current else None
        if str(before or "") != str(new[key] or ""):
            insert(db, "document_correction", document=did, field=key, old=None if before is None else str(before), new=None if new[key] is None else str(new[key]), actor=u["id"], time=stamp)
    for key in sorted(set(values) | set(old_values)):
        if values.get(key) != old_values.get(key):
            insert(db, "document_correction", document=did, field="value:" + key, old=old_values.get(key), new=values.get(key), actor=u["id"], time=stamp)
    status = "Unverified"
    verified_by = verified = None
    if action == "Verify":
        require(new["sender"] and new["doc_type"], "Enter the sender and document type before verifying.")
        status, verified_by, verified = "Verified", u["id"], stamp
    db.execute("INSERT INTO document_meta(document,sender,received_at,source_channel,ulb,doc_type,person,period_from,period_to,values_json,status,verified_by,verified,modified) "
               "VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?) ON CONFLICT(document) DO UPDATE SET sender=excluded.sender,received_at=excluded.received_at,"
               "source_channel=excluded.source_channel,ulb=excluded.ulb,doc_type=excluded.doc_type,person=excluded.person,period_from=excluded.period_from,"
               "period_to=excluded.period_to,values_json=excluded.values_json,status=excluded.status,verified_by=excluded.verified_by,verified=excluded.verified,modified=excluded.modified",
               (did, new["sender"], new["received_at"], new["source_channel"], new["ulb"], new["doc_type"], new["person"], new["period_from"], new["period_to"],
                json.dumps(values, ensure_ascii=False), status, verified_by, verified, stamp))
    audit(db, u["id"], "Verified document details" if action == "Verify" else "Saved document details", "document", did, doc["name"])
    return did
