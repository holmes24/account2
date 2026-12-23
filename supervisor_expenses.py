"""Field supervisor expense sheets, entered by hand from the paper form.

Field supervisors are not in Scanify or FE yet and will be mapped to another app later, so each
supervisor gets a stable code (``FS-0001``) that never changes, even if the name, phone, ULB or
project coordinator (PC) changes. Each supervisor belongs to one PC.

An expense sheet is one supervisor's claim for one expense period. It mirrors the paper form:
name and contact, ULB, PC, submitted date, period, and dated line items with a description and
amounts in fixed categories, plus a payment mode (for example "Paid by QR code") and notes.

Adding a bill for a supervisor and period that already has a sheet adds the lines to that sheet
instead of creating a second one. Every change is kept in the sheet's history with what changed.
"""
import json
from decimal import Decimal

from database import amount, audit, clean, day, fmt, insert, now, one, require, rows

import expense_format

LEGACY_CATEGORIES = ["Petrol", "Xerox", "Travelling", "Water bottle", "Water can", "Training", "Courier",
              "Auto", "Mattress", "Stationery", "Room accessories", "Hotel / Lodge", "Fooding", "Room rent & bills",
              "Parking & toll", "Porter & labour", "Medical", "Repair & hardware", "Mobile recharge", "Other"]
FORM_CATEGORIES = [item[0] for item in expense_format.HEADS.values()]
CATEGORIES = FORM_CATEGORIES + [c for c in LEGACY_CATEGORIES if c not in FORM_CATEGORIES]
# Whole rupee (kept for reference; payable rounding is off, see supervisor_settlement.ROUND_PAYABLE).
ONE_RUPEE = Decimal(1)
# Who paid matters: a company QR payment was already paid by the company and is never reimbursed to the supervisor.
COMPANY_QR = "Company QR (paid by company)"
PAYMENT_MODES = ["Cash", "Own QR / UPI (paid by supervisor)", COMPANY_QR, "Bank transfer", "Other"]
TRAVEL = {"Travelling", "Auto", "Petrol", "Transport expenses", *FORM_CATEGORIES[2:8]}
# One amount above this on a single line is flagged as a possible typing slip (for example 1,00,000 for 10,000).
LARGE_AMOUNT = Decimal(10000)



# The columns every sheet shows, used or not, in the app, the Excel sheet and the print (the paper form's main heads).
STANDARD_CATEGORIES = ["Xerox", "Travelling", "Water bottle", "Auto", "Hotel / Lodge", "Fooding", "Other"]

def _inr(n):
    """Indian digit grouping: 100000 -> 1,00,000."""
    n = Decimal(n); whole = str(int(abs(n))); paise = abs(n) - int(abs(n))
    head, tail = whole[:-3], whole[-3:]
    groups = []
    while len(head) > 2:
        groups.insert(0, head[-2:]); head = head[:-2]
    if head:
        groups.insert(0, head)
    text = ",".join(groups + [tail]) if groups else tail
    return ("-" if n < 0 else "") + text + (f"{paise:.2f}"[1:] if paise else "")
# Types a supervisor may write under one head while a bill was recorded under another.
ALIKE = [TRAVEL - {"Petrol"}, {"Hotel / Lodge", "Room rent", "Room rent & bills", "Room accessories", "Room water bill", "Room electricity bill"},
         {"Fooding", "Breakfast", "Lunch", "Dinner"}, {"Water bottle", "Water can", "Water can deposit", "Water can purchase", "Water can rent"},
         {"Porter & labour", "Porter charges", "Loading charges", "Unloading charges"}, {"Parking & toll", "Parking charges", "Toll tax"},
         {"Other", "Miscellaneous"}]
STOP_WORDS = {"to", "from", "and", "the", "with", "me", "by", "for", "of", "via", "at", "in", "on", "back", "return", "station", "rly", "railway"}


def company_paid(mode):
    return "company" in str(mode or "").casefold()


def _route(text):
    import re
    return {w for w in re.findall(r"[a-z]+", str(text or "").casefold()) if len(w) > 2 and w not in STOP_WORDS}


def shared_trips(db, s, line):
    """The same trip on another supervisor's sheet: same date, a travel category on both, and the same places named."""
    mine = _route(line["description"])
    cats = TRAVEL & set(line["amounts"])
    if not mine or not cats:
        return []
    found = []
    for o in rows(db, "SELECT l.description,l.amounts,e.id sheet,e.name,s.code FROM fs_expense_line l JOIN fs_expense_sheet e ON e.id=l.sheet "
                      "JOIN fs_supervisor s ON s.id=e.supervisor WHERE l.date=? AND e.supervisor!=?", (line["date"], s["supervisor"])):
        amounts = json.loads(o["amounts"])
        theirs = _route(o["description"])
        if not (TRAVEL & set(amounts)) or not theirs:
            continue
        common = mine & theirs
        if len(common) >= min(2, len(mine), len(theirs)) and len(common) * 2 >= min(len(mine), len(theirs)):
            total = fmt(sum((Decimal(v) for k, v in amounts.items() if k in TRAVEL), Decimal(0)))
            found.append(f"Same trip is on {o['name']}'s sheet too ('{o['description']}', ₹{total}). Make sure it is paid only once.")
    return found
READERS = {"Accounts", "Signatory", "Auditor"}
WRITERS = {"Accounts", "Signatory"}

SCHEMA = """
CREATE TABLE IF NOT EXISTS fs_pc(id INTEGER PRIMARY KEY, name TEXT NOT NULL UNIQUE COLLATE NOCASE, phone TEXT NOT NULL DEFAULT '',
  created TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS fs_supervisor(id INTEGER PRIMARY KEY, code TEXT NOT NULL UNIQUE, name TEXT NOT NULL, phone TEXT NOT NULL DEFAULT '',
  ulb TEXT NOT NULL DEFAULT '', pc INTEGER REFERENCES fs_pc, external_id TEXT NOT NULL DEFAULT '', note TEXT NOT NULL DEFAULT '',
  created TEXT NOT NULL, modified TEXT NOT NULL, archived TEXT);
CREATE TABLE IF NOT EXISTS fs_cycle(scope TEXT PRIMARY KEY, start TEXT NOT NULL, end TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS fs_sheet_archive(
 sheet INTEGER PRIMARY KEY REFERENCES fs_expense_sheet(id) ON DELETE CASCADE,
 version INTEGER NOT NULL, archived_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS fs_expense_sheet(id INTEGER PRIMARY KEY, supervisor INTEGER NOT NULL REFERENCES fs_supervisor,
  period_start TEXT NOT NULL, period_end TEXT NOT NULL, submitted_on TEXT NOT NULL DEFAULT '', name TEXT NOT NULL, phone TEXT NOT NULL DEFAULT '',
  ulb TEXT NOT NULL DEFAULT '', pc_name TEXT NOT NULL DEFAULT '', note TEXT NOT NULL DEFAULT '', version INTEGER NOT NULL DEFAULT 1,
  creator INTEGER REFERENCES person, created TEXT NOT NULL, modified TEXT NOT NULL, UNIQUE(supervisor,period_start,period_end));
CREATE TABLE IF NOT EXISTS fs_expense_line(id INTEGER PRIMARY KEY, sheet INTEGER NOT NULL REFERENCES fs_expense_sheet, date TEXT NOT NULL,
  description TEXT NOT NULL DEFAULT '', amounts TEXT NOT NULL, payment_mode TEXT NOT NULL DEFAULT '', note TEXT NOT NULL DEFAULT '',
  bill TEXT NOT NULL DEFAULT '', created TEXT NOT NULL, details TEXT NOT NULL DEFAULT '{}');
CREATE TABLE IF NOT EXISTS fs_expense_history(id INTEGER PRIMARY KEY, sheet INTEGER NOT NULL REFERENCES fs_expense_sheet, version INTEGER NOT NULL,
  actor INTEGER REFERENCES person, event TEXT NOT NULL, detail TEXT NOT NULL DEFAULT '', time TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS ix_fs_period ON fs_expense_sheet(period_start DESC,id DESC);
CREATE INDEX IF NOT EXISTS ix_fs_line_sheet ON fs_expense_line(sheet);
CREATE INDEX IF NOT EXISTS ix_fs_history_sheet ON fs_expense_history(sheet);
"""


def migrate(db):
    db.executescript(SCHEMA)
    if "details" not in {r["name"] for r in db.execute("PRAGMA table_info(fs_expense_line)")}:
        db.execute("ALTER TABLE fs_expense_line ADD COLUMN details TEXT NOT NULL DEFAULT '{}'")
    pc_cols = {r["name"] for r in db.execute("PRAGMA table_info(fs_pc)")}
    for name, ddl in (("code", "TEXT NOT NULL DEFAULT ''"), ("ulb", "TEXT NOT NULL DEFAULT ''"), ("person", "INTEGER REFERENCES person"),
                      ("modified", "TEXT NOT NULL DEFAULT ''"), ("archived", "TEXT")):
        if name not in pc_cols:
            db.execute(f"ALTER TABLE fs_pc ADD COLUMN {name} {ddl}")
    if "person" not in {r["name"] for r in db.execute("PRAGMA table_info(fs_supervisor)")}:
        db.execute("ALTER TABLE fs_supervisor ADD COLUMN person INTEGER REFERENCES person")
    sync_all(db)


# ---------------- One list of PCs and field supervisors ----------------
# PCs and field supervisors are typed in by hand until an API is connected. They live in fs_pc / fs_supervisor
# with stable codes (PC-0001, FS-0001). Each one is mirrored to a person row (role PCS / FS) so the expense
# claim register and its filters use the same list.

def _same_person(db, role, name, table, pcs=None):
    """The one team member with this name who is not linked to a saved PC / supervisor yet, if there is exactly one."""
    found = [p for p in rows(db, f"SELECT id,ulb,pcs FROM person WHERE role=? AND name=? COLLATE NOCASE AND id NOT IN (SELECT person FROM {table} WHERE person IS NOT NULL)", (role, name))
             if role == "PCS" or p["pcs"] in (None, pcs)]
    return found[0] if len(found) == 1 else None


def follow_person(db, person):
    """After a team member's ULB or coordinator is changed elsewhere (fooding staff), keep the saved supervisor the same."""
    s = db.execute("SELECT id FROM fs_supervisor WHERE person=?", (person,)).fetchone()
    if not s:
        return
    p = one(db, "SELECT p.ulb,c.id boss,c.name,c.ulb boss_ulb FROM person p LEFT JOIN person c ON c.id=p.pcs WHERE p.id=?", (person,))
    pc = db.execute("SELECT id FROM fs_pc WHERE person=?", (p["boss"],)).fetchone() if p["boss"] else None
    if p["boss"] and not pc and not db.execute("SELECT 1 FROM fs_pc WHERE name=?", (p["name"],)).fetchone():
        pc = dict(id=insert(db, "fs_pc", name=p["name"], ulb=p["boss_ulb"] or "", person=p["boss"], created=now(), modified=now()))
        _sync_pc(db, pc["id"])
    db.execute("UPDATE fs_supervisor SET ulb=?,pc=?,modified=? WHERE id=?", (p["ulb"] or "", pc["id"] if pc else None, now(), s["id"]))


def _sync_pc(db, pid):
    pc = one(db, "SELECT * FROM fs_pc WHERE id=?", (pid,))
    if not pc["code"]:
        db.execute("UPDATE fs_pc SET code=? WHERE id=?", (f"PC-{pid:04d}", pid))
    if pc["person"] and db.execute("SELECT 1 FROM person WHERE id=?", (pc["person"],)).fetchone():
        db.execute("UPDATE person SET name=?,ulb=? WHERE id=?", (pc["name"], pc["ulb"] or "", pc["person"]))
        return pc["person"]
    same = _same_person(db, "PCS", pc["name"], "fs_pc")
    if same:  # already added on the Team page or a fooding list: use that person, never a second one
        db.execute("UPDATE fs_pc SET person=?,ulb=CASE WHEN ulb='' THEN ? ELSE ulb END WHERE id=?", (same["id"], same["ulb"] or "", pid))
        return same["id"]
    person = insert(db, "person", name=pc["name"], role="PCS", pcs=None, ulb=pc["ulb"] or "")
    db.execute("UPDATE fs_pc SET person=? WHERE id=?", (person, pid))
    return person


def _sync_sup(db, sid):
    s = one(db, "SELECT * FROM fs_supervisor WHERE id=?", (sid,))
    pc_person = _sync_pc(db, s["pc"]) if s["pc"] else None
    if s["person"] and db.execute("SELECT 1 FROM person WHERE id=?", (s["person"],)).fetchone():
        # A supervisor saved without a PC here keeps the coordinator chosen elsewhere.
        db.execute("UPDATE person SET name=?,ulb=?,pcs=coalesce(?,pcs) WHERE id=?", (s["name"], s["ulb"] or "", pc_person, s["person"]))
        return s["person"]
    same = _same_person(db, "FS", s["name"], "fs_supervisor", pc_person)
    if same:
        db.execute("UPDATE fs_supervisor SET person=?,ulb=CASE WHEN ulb='' THEN ? ELSE ulb END WHERE id=?", (same["id"], same["ulb"] or "", sid))
        return _sync_sup(db, sid)
    person = insert(db, "person", name=s["name"], role="FS", pcs=pc_person, ulb=s["ulb"] or "")
    db.execute("UPDATE fs_supervisor SET person=? WHERE id=?", (person, sid))
    return person


def sync_all(db):
    """Link PCs and field supervisors typed in either place, so both screens show the same people."""
    for p in rows(db, "SELECT id,name,ulb FROM person WHERE role='PCS' AND id NOT IN (SELECT person FROM fs_pc WHERE person IS NOT NULL)"):
        r = db.execute("SELECT id FROM fs_pc WHERE name=? AND person IS NULL", (p["name"],)).fetchone()
        if r:
            db.execute("UPDATE fs_pc SET person=?,ulb=CASE WHEN ulb='' THEN ? ELSE ulb END WHERE id=?", (p["id"], p["ulb"] or "", r["id"]))
        elif not db.execute("SELECT 1 FROM fs_pc WHERE name=?", (p["name"],)).fetchone():
            insert(db, "fs_pc", name=p["name"], ulb=p["ulb"] or "", person=p["id"], created=now(), modified=now())
    for p in rows(db, "SELECT id,name,ulb,pcs FROM person WHERE role='FS' AND id NOT IN (SELECT person FROM fs_supervisor WHERE person IS NOT NULL)"):
        pc = db.execute("SELECT id FROM fs_pc WHERE person=?", (p["pcs"],)).fetchone() if p["pcs"] else None
        r = db.execute("SELECT id FROM fs_supervisor WHERE name=? COLLATE NOCASE AND person IS NULL", (p["name"],)).fetchone()
        if r:
            db.execute("UPDATE fs_supervisor SET person=? WHERE id=?", (p["id"], r["id"]))
        else:
            sid = insert(db, "fs_supervisor", code="", name=p["name"], ulb=p["ulb"] or "", pc=pc["id"] if pc else None, person=p["id"], created=now(), modified=now())
            db.execute("UPDATE fs_supervisor SET code=? WHERE id=?", (f"FS-{sid:04d}", sid))
    for r in rows(db, "SELECT id FROM fs_pc"):
        _sync_pc(db, r["id"])
    for r in rows(db, "SELECT id FROM fs_supervisor"):
        _sync_sup(db, r["id"])


def resolve(db, u, p):
    """Turn typed names into records: match an existing field supervisor or PC by name, or add them.

    With a field supervisor name, returns that supervisor (added under the typed PC if new). With only a PC
    name, the claim is the PC's own. Blank contact or ULB on an existing record is filled in; nothing else changes.
    """
    writer(u)
    fs_name, pc_name = clean(p.get("fs_name"), 200), clean(p.get("pc_name"), 200)
    ulb, phone = clean(p.get("ulb"), 200), _phone(p.get("phone"))
    if fs_name:
        found = rows(db, "SELECT s.id,s.pc,s.ulb,s.phone,coalesce(c.name,'') pc_name FROM fs_supervisor s LEFT JOIN fs_pc c ON c.id=s.pc "
                         "WHERE s.name=? COLLATE NOCASE ORDER BY s.archived IS NOT NULL, s.id", (fs_name,))
        if p.get("supervisor") is not None:
            found = [x for x in found if x["id"] == p["supervisor"]]
            require(found and (not pc_name or not found[0]["pc_name"] or found[0]["pc_name"].casefold() == pc_name.casefold()),
                    "The selected supervisor no longer matches this name and coordinator. Select the supervisor again.")
        elif pc_name:
            # Same name under another PC is a different person; a supervisor saved without a PC is the same one.
            found = [x for x in found if x["pc_name"].casefold() == pc_name.casefold()] or [x for x in found if not x["pc_name"]]
        require(len(found) <= 1, "Several supervisors share this name. Select the supervisor by ID and coordinator.")
        if found:
            s = found[0]
            db.execute("UPDATE fs_supervisor SET archived=NULL,ulb=CASE WHEN ulb='' THEN ? ELSE ulb END,phone=CASE WHEN phone='' THEN ? ELSE phone END,"
                       "pc=coalesce(pc,?) WHERE id=?", (ulb, phone, pc_id(db, pc_name) if pc_name else None, s["id"]))
            person = _sync_sup(db, s["id"])
            sid = s["id"]
        else:
            require(pc_name, f"{fs_name} is new. Type the PC they work under.")
            sid = create_supervisor(db, u, dict(name=fs_name, phone=phone, ulb=ulb, pc_name=pc_name))
            person = one(db, "SELECT person FROM fs_supervisor WHERE id=?", (sid,))["person"]
        r = one(db, "SELECT s.code,s.ulb,s.phone,coalesce(c.name,'') pc_name FROM fs_supervisor s LEFT JOIN fs_pc c ON c.id=s.pc WHERE s.id=?", (sid,))
        return dict(supervisor=sid, person=person, code=r["code"], name=fs_name, pc_name=r["pc_name"], ulb=r["ulb"], phone=r["phone"])
    require(pc_name, "Type the field supervisor's name, or the PC's name for a PC's own claim.")
    pid = pc_id(db, pc_name)
    db.execute("UPDATE fs_pc SET archived=NULL,ulb=CASE WHEN ulb='' THEN ? ELSE ulb END,phone=CASE WHEN phone='' THEN ? ELSE phone END WHERE id=?",
               (ulb, phone, pid))
    person = _sync_pc(db, pid)
    r = one(db, "SELECT code,name,ulb,phone FROM fs_pc WHERE id=?", (pid,))
    return dict(supervisor=None, person=person, code=r["code"], name=r["name"], pc_name=r["name"], ulb=r["ulb"], phone=r["phone"])


def pcs(db, u, include_archived=False):
    reader(u)
    sql = ("SELECT p.id,p.code,p.name,p.phone,p.ulb,p.archived,p.person,"
           "(SELECT count(*) FROM fs_supervisor s WHERE s.pc=p.id AND s.archived IS NULL) supervisors FROM fs_pc p")
    if not include_archived:
        sql += " WHERE p.archived IS NULL"
    return rows(db, sql + " ORDER BY p.name COLLATE NOCASE")


def create_pc(db, u, p):
    writer(u)
    name = clean(p.get("name"), 200)
    require(name, "Enter the PC's name.")
    dup = db.execute("SELECT code FROM fs_pc WHERE name=?", (name,)).fetchone()
    require(not dup, f"{name} is already saved as a PC ({dup['code'] if dup else ''}). Pick them from the list.")
    pid = insert(db, "fs_pc", name=name, phone=_phone(p.get("phone")), ulb=clean(p.get("ulb"), 200), created=now(), modified=now())
    person = _sync_pc(db, pid)
    pc = one(db, "SELECT code FROM fs_pc WHERE id=?", (pid,))
    audit(db, u["id"], "Added project coordinator", "fs_pc", pid, f"{pc['code']} {name}")
    return dict(id=pid, person=person, code=pc["code"])


def update_pc(db, u, pid, p):
    writer(u)
    old = one(db, "SELECT * FROM fs_pc WHERE id=?", (pid,))
    if p.get("archived") is not None:
        db.execute("UPDATE fs_pc SET archived=?,modified=? WHERE id=?", (now() if p["archived"] else None, now(), pid))
        audit(db, u["id"], "Archived project coordinator" if p["archived"] else "Restored project coordinator", "fs_pc", pid, old["code"])
        return dict(id=pid, person=old["person"])
    name = clean(p.get("name", old["name"]), 200)
    require(name, "Enter the PC's name.")
    dup = db.execute("SELECT code FROM fs_pc WHERE name=? AND id!=?", (name, pid)).fetchone()
    require(not dup, f"Another PC is already called {name} ({dup['code'] if dup else ''}).")
    fields = dict(name=name, phone=_phone(p.get("phone", old["phone"])), ulb=clean(p.get("ulb", old["ulb"]), 200))
    changes = [f"{k}: {old[k] or '-'} -> {v or '-'}" for k, v in fields.items() if str(old[k] or "") != str(v or "")]
    require(changes, "Nothing changed.")
    db.execute("UPDATE fs_pc SET name=?,phone=?,ulb=?,modified=? WHERE id=?", (fields["name"], fields["phone"], fields["ulb"], now(), pid))
    person = _sync_pc(db, pid)
    audit(db, u["id"], "Edited project coordinator", "fs_pc", pid, f"{old['code']} · " + "; ".join(changes))
    return dict(id=pid, person=person)


def reader(u):
    require(u["role"] in READERS, "An Accounts, Signatory or Auditor login is required.")


def writer(u):
    require(u["role"] in WRITERS, "An Accounts or Signatory login is required.")


def _phone(value):
    text = clean(value, 30)
    require(not text or sum(c.isdigit() for c in text) >= 6, "Enter a valid contact number, or leave it blank.")
    return text


# ---------------- Project coordinators and supervisors ----------------

def pc_id(db, name):
    """Find a PC by name, adding it to the pick list the first time it is used."""
    name = clean(name, 200)
    if not name:
        return None
    r = db.execute("SELECT id FROM fs_pc WHERE name=?", (name,)).fetchone()
    if r:
        return r["id"]
    pid = insert(db, "fs_pc", name=name, created=now(), modified=now())
    _sync_pc(db, pid)
    return pid


def pick_lists(db, u):
    reader(u)
    pcs = [r["name"] for r in db.execute(
        "SELECT DISTINCT name FROM (SELECT name FROM fs_pc UNION SELECT name FROM person WHERE role='PCS' "
        "UNION SELECT pc_name FROM beneficiary WHERE pc_name!='' UNION SELECT pc_name FROM wage_comparison WHERE pc_name!='') "
        "WHERE name IS NOT NULL AND trim(name)!='' ORDER BY name COLLATE NOCASE")]
    import bank_details
    try:
        ulbs = bank_details.ulbs(db, dict(u, role="Accounts"))
    except Exception:
        ulbs = []
    ulbs = sorted(set(ulbs) | {r["ulb"] for r in db.execute("SELECT DISTINCT ulb FROM fs_supervisor WHERE ulb!=''")}, key=str.lower)
    import supervisor_payments as sp
    return dict(form_heads=expense_format.HEADS, cycles={r["scope"]: [r["start"],r["end"]] for r in rows(db,"SELECT * FROM fs_cycle")}, pcs=pcs, ulbs=ulbs, categories=CATEGORIES, payment_modes=PAYMENT_MODES, pay_modes=sp.MODES, ref_labels=sp.REF_LABEL,
                supervisors=supervisors(db, u))


def supervisors(db, u, include_archived=False):
    reader(u)
    sql = ("SELECT s.id,s.code,s.name,s.phone,s.ulb,s.external_id,s.note,s.archived,s.person,s.pc,coalesce(p.name,'') pc_name,"
           "(SELECT count(*) FROM fs_expense_sheet e WHERE e.supervisor=s.id) sheets "
           "FROM fs_supervisor s LEFT JOIN fs_pc p ON p.id=s.pc")
    if not include_archived:
        sql += " WHERE s.archived IS NULL"
    return rows(db, sql + " ORDER BY s.name COLLATE NOCASE")


def _supervisor_fields(db, p, current=None):
    current = current or {}
    name = clean(p.get("name", current.get("name")), 200)
    require(name, "Enter the supervisor's name.")
    fields = dict(name=name, phone=_phone(p.get("phone", current.get("phone"))), ulb=clean(p.get("ulb", current.get("ulb")), 200),
                  external_id=clean(p.get("external_id", current.get("external_id")), 100), note=clean(p.get("note", current.get("note")), 1000))
    pc_name = clean(p.get("pc_name", current.get("pc_name")), 200)
    require(pc_name, "Choose or type the Project Coordinator (PC).")
    fields["pc"] = pc_id(db, pc_name)
    return fields, pc_name


def create_supervisor(db, u, p):
    writer(u)
    fields, pc_name = _supervisor_fields(db, p)
    dup = db.execute("SELECT code FROM fs_supervisor WHERE name=? COLLATE NOCASE AND pc=? AND archived IS NULL", (fields["name"], fields["pc"])).fetchone()
    require(not dup, f"{fields['name']} is already saved under {pc_name} as {dup['code'] if dup else ''}. Pick them from the list.")
    sid = insert(db, "fs_supervisor", code="", created=now(), modified=now(), **fields)
    code = f"FS-{sid:04d}"
    db.execute("UPDATE fs_supervisor SET code=? WHERE id=?", (code, sid))
    _sync_sup(db, sid)
    audit(db, u["id"], "Added field supervisor", "fs_supervisor", sid, f"{code} {fields['name']} · PC {pc_name}")
    return sid


def _supervisor(db, sid):
    return one(db, "SELECT s.*,coalesce(p.name,'') pc_name FROM fs_supervisor s LEFT JOIN fs_pc p ON p.id=s.pc WHERE s.id=?", (sid,))


def update_supervisor(db, u, sid, p):
    writer(u)
    old = _supervisor(db, sid)
    if p.get("archived") is not None:
        db.execute("UPDATE fs_supervisor SET archived=?,modified=? WHERE id=?", (now() if p["archived"] else None, now(), sid))
        audit(db, u["id"], "Archived field supervisor" if p["archived"] else "Restored field supervisor", "fs_supervisor", sid, old["code"])
        return sid
    fields, pc_name = _supervisor_fields(db, p, old)
    changes = [f"{k}: {old[k] or '-'} -> {v or '-'}" for k, v in dict(fields, pc_name=pc_name).items() if k != "pc" and str(old.get(k) or "") != str(v or "")]
    require(changes, "Nothing changed.")
    db.execute("UPDATE fs_supervisor SET name=?,phone=?,ulb=?,external_id=?,note=?,pc=?,modified=? WHERE id=?",
               (fields["name"], fields["phone"], fields["ulb"], fields["external_id"], fields["note"], fields["pc"], now(), sid))
    _sync_sup(db, sid)
    audit(db, u["id"], "Edited field supervisor", "fs_supervisor", sid, f"{old['code']} · " + "; ".join(changes))
    return sid


# ---------------- Expense sheets ----------------

def _amounts(value):
    require(isinstance(value, dict), "Each line needs its amounts by category.")
    out = {}
    for category, raw in value.items():
        require(category in CATEGORIES, f"Unknown expense category: {category}.")
        if raw in (None, ""):
            continue
        n = amount(raw)
        if n > 0:
            out[category] = fmt(n)
    return out


def _details(d):
    """Extra facts the expense rules need: distance for Petrol/Auto, units for room accessories, separate auto."""
    require(isinstance(d, dict), "Line details are not valid.")
    out = {}
    # km: what the supervisor claimed. tracko_km: the Tracko record. pay_km: km to pay when told to pay on another
    # distance (km_note says who told). Petrol is checked on pay_km, else Tracko km, else the claimed km.
    for key in ("km", "qty", "tracko_km", "pay_km"):
        if d.get(key) not in (None, ""):
            out[key] = fmt(amount(d[key]))
    if out.get("pay_km"):
        out["km_note"] = clean(d.get("km_note"), 200)
        require(len(out["km_note"]) >= 3, "Say who told you to pay on a different distance (for example: PC Nilesh sir, call on 12/09).")
    for key in ("narration",):
        if clean(d.get(key), 500):
            out[key] = clean(d.get(key), 500)
    if isinstance(d.get("bill_faulty"), dict) and d["bill_faulty"].get("reason"):
        out["bill_faulty"] = {k: clean(v, 300) for k, v in d["bill_faulty"].items()}
    if d.get("separate_auto") in (True, 1, "1", "true", "yes"):
        out["separate_auto"] = True
    # Paid now, bill to come later: the line is paid as usual and listed under "Bills still awaited" until the bill arrives.
    if d.get("bill_pending") in (True, 1, "1", "true", "yes"):
        out["bill_pending"] = True
        note = clean(d.get("bill_note"), 200)
        if note:
            out["bill_note"] = note
    # The accountant's cut on an amount, as marked in red on the paper sheet: {"Auto": "24"}.
    modes = d.get("category_modes") or {}
    require(isinstance(modes, dict), "Check the payment modes.")
    if modes:
        require(all(c in CATEGORIES and isinstance(m,str) and not company_paid(m) for c,m in modes.items()),
                "Record company QR as an amount under the expense.")
        out["category_modes"] = {c:clean(m,100) for c,m in modes.items() if m}
    qr = d.get("category_qr") or {}
    require(isinstance(qr, dict), "Company QR amounts are not valid.")
    paid = {c: fmt(amount(v)) for c, v in qr.items() if v not in ("", None)}
    if paid:
        out["category_qr"] = paid
    cuts = d.get("cuts") or {}
    require(isinstance(cuts, dict), "Deductions are not valid.")
    kept = {}
    for category, raw in cuts.items():
        require(category in CATEGORIES, f"Unknown expense category: {category}.")
        if raw in (None, ""):
            continue
        n = amount(raw)
        if n > 0:
            kept[category] = fmt(n)
    if kept:
        out["cuts"] = kept
        reason = clean(d.get("cut_reason"), 300)
        if reason:
            out["cut_reason"] = reason
    return out


def _cut_total(line):
    return sum((Decimal(v) for v in ((line.get("details") or {}).get("cuts") or {}).values()), Decimal(0))


def _line(p, period):
    when = day(p.get("date") or "")
    amounts = _amounts(p.get("amounts") or {})
    description = clean(p.get("description"), 500)
    require(amounts, f"Enter at least one amount for the line dated {when}" + (f" ({description})." if description else "."))
    start, end = period
    require(start <= when <= end, f"The line dated {_ddmm(when)} is outside the expense period {_ddmm(start)} to {_ddmm(end)}. "
                                  "Check the date on the paper sheet (a wrong month is a common slip).")
    details = _details(p.get("details") or {})
    require(all(c in amounts for c in details.get("category_modes", {})), "Check payment modes for removed expenses.")
    for category, paid in details.get("category_qr", {}).items():
        require(not company_paid(p.get("payment_mode")), "Choose either a whole-line QR payment or individual category QR amounts.")
        available = Decimal(amounts.get(category, "0")) - Decimal(details.get("cuts", {}).get(category, "0"))
        require(category in amounts and 0 <= Decimal(paid) <= available, f"Check the company QR amount under {category}: it must fit within the amount after deductions.")
    for category, cut in (details.get("cuts") or {}).items():
        label = f"{_ddmm(when)} {description or ''}".strip()
        require(category in amounts, f"{label}: there is a deduction under {category} but no {category} amount.")
        require(Decimal(cut) <= Decimal(amounts[category]), f"{label}: the deduction of ₹{cut} under {category} is more than the ₹{amounts[category]} claimed.")
    return dict(date=when, description=description, amounts=amounts, payment_mode=clean(p.get("payment_mode"), 100),
                note=clean(p.get("note"), 1000), details=details)


def _total(amounts):
    return sum((Decimal(v) for v in amounts.values()), Decimal(0))


def _period(p):
    start, end = day(p.get("period_start") or ""), day(p.get("period_end") or "")
    require(start <= end, "The expense period must start on or before it ends.")
    return start, end


def _history(db, u, sid, version, event, detail):
    insert(db, "fs_expense_history", sheet=sid, version=version, actor=u["id"], event=event,
           detail=json.dumps(detail, ensure_ascii=False) if not isinstance(detail, str) else detail, time=now())
    audit(db, u["id"], event, "fs_expense_sheet", sid, detail if isinstance(detail, str) else json.dumps(detail, ensure_ascii=False)[:1000])


def payment_summary(line):
    details = line.get("details") or {}
    parts = [line.get("payment_mode") or ""]
    for category in line["amounts"]:
        paid = details.get("category_qr", {}).get(category)
        mode = details.get("category_modes", {}).get(category)
        if paid and Decimal(paid)>0:
            parts.append(f"{category}: Company QR ₹{paid}")
        elif mode:
            parts.append(f"{category}: {mode}")
    return ", ".join(filter(None,parts))


def _describe(line):
    cuts = (line.get("details") or {}).get("cuts") or {}
    parts = ", ".join(f"{k} {v}" + (f" less {cuts[k]}" if k in cuts else "") for k, v in line["amounts"].items())
    return f"{_ddmm(line['date'])} {line['description'] or '-'} ({parts}){' · ' + line['payment_mode'] if line['payment_mode'] else ''}"


def submission_owner(db, u, supervisor):
    if u["role"] != "FS":
        writer(u)
        return int(supervisor)
    assigned = rows(db, "SELECT id FROM fs_supervisor WHERE person=? AND archived IS NULL", (u["id"],))
    require(len(assigned) == 1 and int(supervisor) in (0, assigned[0]["id"]),
            "Accounts must link your login to one active supervisor before you can submit bills.")
    return assigned[0]["id"]


def find_sheet(db, u, supervisor, start, end):
    reader(u)
    return _find_sheet(db, supervisor, start, end)


def _find_sheet(db, supervisor, start, end):
    r = db.execute("SELECT id,version FROM fs_expense_sheet WHERE supervisor=? AND period_start=? AND period_end=?", (supervisor, start, end)).fetchone()
    return dict(r) if r else None


ACTIVE_SHEET = ("NOT EXISTS (SELECT 1 FROM fs_sheet_archive ar WHERE ar.sheet=fs_expense_sheet.id "
                "AND ar.version=fs_expense_sheet.version)")


def _protect_approved(db, supervisor, start, end):
    conflict = db.execute(f"""SELECT id FROM fs_expense_sheet WHERE supervisor=?
        AND period_start<=? AND period_end>=? AND status='Approved' AND {ACTIVE_SHEET} LIMIT 1""",
        (supervisor, end, start)).fetchone()
    if conflict:
        require(False, f"These dates overlap approved expense sheet #{conflict[0]}. Review the original sheet before adding a bill.")


def overlapping(db, supervisor, start, end, exclude=None):
    """The supervisor's other sheets whose expense period shares at least one day with start..end."""
    return rows(db, "SELECT id,version,period_start,period_end FROM fs_expense_sheet WHERE supervisor=? AND period_start<=? AND period_end>=? "
                    f"AND {ACTIVE_SHEET} AND NOT (period_start=? AND period_end=?) AND id!=? ORDER BY period_start", (supervisor, end, start, start, end, exclude or 0))


def _ddmm(d):
    return f"{d[8:10]}/{d[5:7]}/{d[:4]}" if d else ""


def add_bill(db, u, p):
    """Save a bill. Adds to the supervisor's sheet for the same period if one exists; otherwise creates it."""
    writer(u)
    return _save_bill(db, u, p)


def _save_bill(db, u, p):
    if p.get("supervisor"):
        sid_sup = int(p["supervisor"])
        sup = _supervisor(db, sid_sup)
        require(not sup["archived"], f"{sup['name']} is archived. Restore them before adding expenses.")
    else:
        sid_sup = create_supervisor(db, u, p.get("new_supervisor") or {})
        sup = _supervisor(db, sid_sup)
    period = _period(p)
    lines = [_line(x, period) for x in (p.get("lines") or [])]
    require(lines, "Add at least one dated line item.")
    submitted = day(p["submitted_on"]) if p.get("submitted_on") else ""
    bill = clean(p.get("bill"), 200)
    existing = _find_sheet(db, sid_sup, *period)
    if not existing:
        _protect_approved(db, sid_sup, *period)
    if p.get("into_sheet"):
        target = one(db, "SELECT * FROM fs_expense_sheet WHERE id=?", (int(p["into_sheet"]),))
        require(target["supervisor"] == sid_sup, "That sheet belongs to another supervisor.")
        unlocked(target)
        period = _widen(db, target, period)
        existing = dict(id=target["id"], version=target["version"])
    elif not existing and p.get("overlap") != "separate":
        clash = overlapping(db, sid_sup, *period)
        require(not clash, f"{sup['name']} already has a sheet for " + ", ".join(f"{_ddmm(c['period_start'])} to {_ddmm(c['period_end'])}" for c in clash)
                + ", which overlaps these dates. Choose whether to add these lines to that sheet or keep a separate sheet.")
    if existing:
        unlocked(_sheet_row(db, existing["id"]))
        sheet_id, version = existing["id"], existing["version"] + 1
        require(p.get("version") is None or int(p["version"]) == existing["version"],
                "This sheet changed since you opened it. Reload and try again.")
        sets = ["version=?", "modified=?"]
        args = [version, now()]
        if submitted:
            sets.append("submitted_on=?"); args.append(submitted)
        db.execute(f"UPDATE fs_expense_sheet SET {','.join(sets)} WHERE id=?", (*args, sheet_id))
        event = "Added bill to supervisor expense sheet"
    else:
        sheet_id = insert(db, "fs_expense_sheet", supervisor=sid_sup, period_start=period[0], period_end=period[1], submitted_on=submitted,
                          name=sup["name"], phone=sup["phone"], ulb=sup["ulb"], pc_name=sup["pc_name"], note=clean(p.get("note"), 1000),
                          version=1, creator=u["id"], created=now(), modified=now())
        version = 1
        event = "Created supervisor expense sheet"
    picks = {}
    for raw, line in zip(p["lines"], lines):
        lid = insert(db, "fs_expense_line", sheet=sheet_id, date=line["date"], description=line["description"], amounts=json.dumps(line["amounts"]),
               payment_mode=line["payment_mode"], note=line["note"], bill=bill, created=now(), details=json.dumps(line["details"]))
        if raw.get("qr_picks"):
            writer(u)
            picks[lid] = raw["qr_picks"]
    import qr_inbox
    qr_inbox.apply_picks(db,u,sheet_id,picks)
    total = sum((_total(x["amounts"]) for x in lines), Decimal(0))
    _history(db, u, sheet_id, version, event, dict(bill=bill, submitted_on=submitted, lines=len(lines), amount=fmt(total),
                                                     added=[_describe(x) for x in lines]))
    import supervisor_settlement
    supervisor_settlement.auto_adjust_period_advances(db, u, sheet_id)
    return dict(id=sheet_id, updated=bool(existing), version=version)


LOCKED = {"Submitted": "is sent for approval", "Approved": "is approved", "Rejected": "is rejected"}


def unlocked(s):
    """Only a draft sheet can change. Approval and payment follow the wage-sheet flow (supervisor_payments)."""
    st = s.get("status") or "Draft"
    require(st == "Draft", f"{s.get('name') or 'This'}'s sheet for {_ddmm(s['period_start'])} to {_ddmm(s['period_end'])} {LOCKED.get(st, 'is locked')}. "
            "Return it to draft first (Approval and payment, on the sheet).")


def _sheet_row(db, sheet_id):
    return one(db, "SELECT e.*,s.code supervisor_code FROM fs_expense_sheet e JOIN fs_supervisor s ON s.id=e.supervisor WHERE e.id=?", (sheet_id,))


def _lines(db, sheet_id):
    out = rows(db, "SELECT * FROM fs_expense_line WHERE sheet=? ORDER BY date,id", (sheet_id,))
    for x in out:
        x["amounts"] = json.loads(x["amounts"])
        x["details"] = json.loads(x.get("details") or "{}")
        x["total"] = fmt(_total(x["amounts"]))
    return out


def _totals(lines):
    totals = {c: Decimal(0) for c in CATEGORIES}
    for x in lines:
        for k, v in x["amounts"].items():
            totals[k] += Decimal(v)
    return {k: fmt(v) for k, v in totals.items()}, fmt(sum(totals.values(), Decimal(0)))


def _renamed_pairs(db, s):
    """Offer only an exact-period draft correction to the supervisor matching the edited name."""
    if (s["status"] or "Draft") != "Draft" or not s["name"].strip():
        return []
    master = _supervisor(db, s["supervisor"])
    def norm(v):
        return (v or "").strip().casefold()
    pairs = []
    for other in rows(db, """SELECT e.*,m.code supervisor_code,m.name master_name,m.pc master_pc
            FROM fs_expense_sheet e JOIN fs_supervisor m ON m.id=e.supervisor
            WHERE e.period_start=? AND e.period_end=? AND e.supervisor!=?
            AND coalesce(e.status,'Draft')='Draft' AND lower(trim(e.name))=lower(trim(?))""",
            (s["period_start"],s["period_end"],s["supervisor"],s["name"])):
        if master["pc"] != other["master_pc"] or any(norm(s[k]) != norm(other[k]) for k in ("ulb","pc_name","phone")):
            continue
        edited = norm(master["name"]) != norm(s["name"])
        if edited == (norm(other["master_name"]) != norm(other["name"])):
            continue
        src,dst = (s,other) if edited else (other,s)
        pairs.append(dict(source=src["id"],target=dst["id"],source_code=src["supervisor_code"],
                          target_code=dst["supervisor_code"],original=master["name"] if edited else other["master_name"],
                          version=src["version"],into_version=dst["version"]))
    return pairs


def detail(db, u, sheet_id):
    reader(u)
    s = _sheet_row(db, sheet_id)
    s["lines"] = _lines(db, sheet_id)
    import qr_inbox
    s["qr_inbox"] = qr_inbox.overview(db,s)
    by_line = {line["id"]:line for line in s["lines"]}
    for link in _company_entries(db, s["supervisor"], (s["period_start"],s["period_end"])):
        line = by_line.get(link["line"])
        if line is None:
            continue
        recorded = line.setdefault("qr_recorded", {})
        head = link["category"]
        recorded[head] = fmt(Decimal(recorded.get(head, "0")) + Decimal(link["amount"]))
        if link["upload"]:
            line.setdefault("qr_links",{}).setdefault(head,[]).append(dict(id=link["upload"],amount=link["amount"]))
    bills_by_line = {}
    for bill in rows(db, "SELECT id,name,line FROM fs_bill WHERE sheet=? ORDER BY id", (sheet_id,)):
        bills_by_line.setdefault(bill["line"], []).append(bill)
    for line in s["lines"]:
        line["bills"] = bills_by_line.get(line["id"], [])
    s["category_totals"], s["total"] = _totals(s["lines"])
    s["history"] = rows(db, "SELECT h.version,h.event,h.detail,h.time,coalesce(p.name,'') actor FROM fs_expense_history h "
                            "LEFT JOIN person p ON p.id=h.actor WHERE h.sheet=? ORDER BY h.id DESC", (sheet_id,))
    for h in s["history"]:
        try:
            h["detail"] = json.loads(h["detail"])
        except ValueError:
            pass
    s["categories"] = CATEGORIES
    s["checks"] = checks(db, s)
    import supervisor_settlement
    s["settlement"] = supervisor_settlement.figures(db, s, s["checks"])
    # Payable is what the accountant passed: claimed less their deductions, advances and company QR, in whole rupees.
    s["checks"]["payable_total"] = s["settlement"]["payable"]
    s["overlaps"] = overlapping(db, s["supervisor"], s["period_start"], s["period_end"], exclude=sheet_id)
    s["renamed_pairs"] = _renamed_pairs(db,s) if u["role"] in WRITERS else []
    s["others"] = rows(db, "SELECT id,version,period_start,period_end,status FROM fs_expense_sheet WHERE supervisor=? AND id!=? ORDER BY period_start", (s["supervisor"], sheet_id))
    import supervisor_payments
    s["pay"] = supervisor_payments.summary(db, s)
    s["bills_awaited"] = sum(1 for x in s["lines"] if (x.get("details") or {}).get("bill_pending"))
    return s


# ---------------- Bills that come after the expense is entered or paid ----------------

def bill_status(db, u, line_id, p):
    """Mark a line's bill as still to come, or as received (with an optional bill photo), at any step, even on an
    approved or paid sheet: the amounts never change here, so nothing already approved or paid moves."""
    writer(u)
    x = one(db, "SELECT * FROM fs_expense_line WHERE id=?", (int(line_id),))
    s = _sheet_row(db, x["sheet"])
    require((s.get("status") or "Draft") != "Rejected", "This sheet is rejected.")
    d = json.loads(x.get("details") or "{}")
    act = clean(p.get("action"), 20)
    note = clean(p.get("note"), 200)
    label = f"{_ddmm(x['date'])} {x['description'] or ''}".strip()
    if act == "pending":
        require(not d.get("bill_pending"), "This line is already waiting for its bill.")
        d["bill_pending"] = True
        d.pop("bill_received", None)
        if note:
            d["bill_note"] = note
        event, detail = "Bill to come", f"{label}: bill to come" + (f" ({note})" if note else "")
    elif act == "received":
        require(d.get("bill_pending"), "This line is not waiting for a bill.")
        d.pop("bill_pending", None)
        d.pop("bill_note", None)
        d["bill_received"] = dict(date=now()[:10], note=note, photo=p.get("photo") or None, by=u.get("name") or "")
        event, detail = "Bill received later", f"{label}: bill received" + (f" ({note})" if note else "") + (" · photo added" if p.get("photo") else "")
    elif act == "clear":
        require(d.get("bill_pending"), "This line is not waiting for a bill.")
        require(len(note) >= 3, "Say why no bill will come (for example: auto, no bill given; PC confirmed).")
        d.pop("bill_pending", None)
        d.pop("bill_note", None)
        d["bill_received"] = dict(date=now()[:10], note="No bill: " + note, photo=None, by=u.get("name") or "")
        event, detail = "Bill no longer awaited", f"{label}: {note}"
    else:
        raise ValueError("Unknown action.")
    db.execute("UPDATE fs_expense_line SET details=? WHERE id=?", (json.dumps(d), x["id"]))
    version = s["version"] + 1
    db.execute("UPDATE fs_expense_sheet SET version=?,modified=? WHERE id=?", (version, now(), s["id"]))
    _history(db, u, s["id"], version, event, detail)
    return dict(id=s["id"], version=version)


def awaited_bills(db, u, supervisor=0):
    """Lines marked "bill to come", oldest first, with how long each has waited and where its sheet stands."""
    reader(u)
    from datetime import date
    sql = ("SELECT l.id,l.sheet,l.date,l.description,l.amounts,l.details,e.supervisor,e.name,e.period_start,e.period_end,coalesce(e.status,'Draft') status,"
           "s.code supervisor_code FROM fs_expense_line l JOIN fs_expense_sheet e ON e.id=l.sheet JOIN fs_supervisor s ON s.id=e.supervisor "
           "WHERE l.details LIKE '%bill_pending%'")
    args = []
    if supervisor:
        sql += " AND e.supervisor=?"; args.append(int(supervisor))
    out = []
    import supervisor_payments as sp
    for r in rows(db, sql + " ORDER BY l.date,l.id", args):
        d = json.loads(r["details"] or "{}")
        if not d.get("bill_pending"):
            continue
        amounts = json.loads(r["amounts"])
        st = sp.pay_states(db, [r["sheet"]])[r["sheet"]]
        out.append(dict(id=r["id"], sheet=r["sheet"], supervisor=r["supervisor"], name=r["name"], supervisor_code=r["supervisor_code"], date=r["date"],
                        description=r["description"], total=fmt(_total(amounts)), categories=", ".join(amounts), note=d.get("bill_note") or "",
                        period_start=r["period_start"], period_end=r["period_end"], state=st["state"],
                        days=(date.today() - date.fromisoformat(r["date"])).days))
    return out


PLAIN = {
    "Coordinator approval of the water can arrangement is required.": "Water can needs the PC's approval.",
    "Separate auto arrangement: needs senior authority permission.": "Separate auto: needs the senior's permission.",
    "QR payment is preferred for auto charges.": "Auto was not paid by QR (QR is preferred).",
}


def _plain(text):
    """Accountant wording: rupee sign, dd/mm/yyyy dates, short sentences."""
    import re
    text = PLAIN.get(text, text)
    text = re.sub(r"(\d{4})-(\d{2})-(\d{2})", r"\3/\2/\1", text.replace("Rs.", "₹"))
    return text


def checks(db, s):
    """Check each amount against the dated expense rules (Rate master). Flags only: amounts are never changed here.
    Rules still awaiting Signatory confirmation are used provisionally, and the result says so."""
    from collections import defaultdict
    import expense_policies as ep
    by_line, eligible, over, provisional = {}, Decimal(0), Decimal(0), False
    units = defaultdict(lambda: [Decimal(0), None, []])
    company, shared = Decimal(0), 0
    food_days = {x["date"] for x in s["lines"] if {"Fooding","Breakfast","Lunch","Dinner"} & set(x["amounts"])}
    for x in s["lines"]:
        d = x.get("details") or {}
        results = []
        trips = shared_trips(db, s, x)
        if trips:
            shared += 1
            results.append(dict(category="Shared trip", rule="Shared trip check", claimed=x["total"], eligible=None, over="0", explanation=[], issues=trips))
        if company_paid(x["payment_mode"]):
            company += Decimal(x["total"])
            results.append(dict(category="Payment", rule="Company QR", claimed=x["total"], eligible="0", over="0", explanation=[],
                                issues=["Paid by company QR, so not payable to the supervisor."]))
            by_line[x["id"]] = results
            continue
        for category, value in x["amounts"].items():
            paid = Decimal(d.get("category_qr", {}).get(category, "0"))
            company += paid
            code = ep.rule_for(category)
            claimed = Decimal(value)
            if claimed > LARGE_AMOUNT:
                results.append(dict(category=category, rule="Large amount", claimed=value, eligible=None, over="0", explanation=[],
                                    issues=[f"₹{_inr(claimed)} under {category} is a large amount for one line. Check it against the bill; it may be a typing slip."]))
            if not code:
                eligible += claimed - paid
                continue
            mode = (COMPANY_QR if paid else d.get("category_modes", {}).get(category) or x["payment_mode"] or "").casefold()
            days = Decimal(d.get("qty") or 1) or Decimal(1)
            pay_km = d.get("pay_km") or d.get("tracko_km") or d.get("km")
            r = ep.evaluate(db, dict(date=x["date"], category=category, claimed=value, verified_km=pay_km if code == "petrol_per_km" else None,
                                     claimed_km=d.get("km"), item=x["description"], description=x["description"], qty=d.get("qty"), days=d.get("qty"),
                                     unit_rate=fmt((claimed / days).normalize()) if code == "fooding_daily_rate" else None,
                                     separate_auto=d.get("separate_auto"), has_evidence=True), provisional=True)
            if code == "water_bottle" and x["date"] in food_days:
                r["issues"].append("Fooding is also claimed on this day. The SOP allows no separate water bottle with fooding, unless the PC allowed it.")
            provisional = provisional or bool(r.get("provisional"))
            issues = [_plain(i) for i in r["issues"] if not i.startswith("Supporting bill") and not i.startswith("No confirmed")]
            if r["rule"] and not r.get("policy"):
                issues.append(f"No {category.lower()} rule set up yet in Expense limits, so this was not checked.")
            if code == "petrol_per_km" and d.get("km") and d.get("tracko_km") and Decimal(d["km"]) != Decimal(d["tracko_km"]):
                gap = Decimal(d["km"]) - Decimal(d["tracko_km"])
                issues.append(f"Supervisor wrote {d['km']} km, Tracko shows {d['tracko_km']} km (difference {fmt(gap)} km)."
                              + (f" Paid on {d['pay_km']} km as instructed: {d.get('km_note', '')}." if d.get("pay_km") else " Petrol is checked on the Tracko km."))
            elif code == "petrol_per_km" and d.get("pay_km"):
                issues.append(f"Paid on {d['pay_km']} km as instructed: {d.get('km_note', '')}.")
            if code == "petrol_per_km" and not pay_km:
                issues = ["Km not entered, so petrol can't be checked against the per-km rate. Type the km in the Km box under the Petrol amount."]
            if code == "auto_band_chart" and "qr" not in mode:
                issues.append(_plain("QR payment is preferred for auto charges."))
            if code == "room_accessory" and r.get("policy"):
                pol = ep.active(db, code, x["date"], True)
                item = next((i for i in pol["params"]["items"] if ep.re.sub(r"[^a-z]", "", i["item"].casefold()) == ep.re.sub(r"[^a-z]", "", (x["description"] or "").casefold())), None)
                if item:
                    u_ = units[item["item"]]
                    u_[0] += Decimal(d.get("qty") or 1); u_[1] = item["max_units"]; u_[2].append(x["id"])
            ok = r["eligible"] if r["eligible"] is not None else value
            diff = claimed - Decimal(ok)
            eligible += max(Decimal(0), Decimal(ok) - paid)
            over += max(diff, Decimal(0))
            results.append(dict(category=category, rule=r["rule_label"], claimed=value, eligible=r["eligible"], over=fmt(diff) if diff > 0 else "0",
                                explanation=r["explanation"], issues=issues))
        if d.get("bill_faulty"):
            results.append(dict(category="Bill", rule="Faulty bill", claimed=x["total"], eligible=None, over="0", explanation=[],
                                issues=[f"Bill marked faulty by {d['bill_faulty'].get('by') or 'Accounts'}: {d['bill_faulty'].get('reason')}. Cut the amount if it should not be paid."]))
        by_line[x["id"]] = results
    for name, (qty, cap, ids) in units.items():
        if cap is not None and qty > Decimal(cap):
            for lid in ids:
                for r_ in by_line[lid]:
                    if r_["category"] == "Room accessories":
                        r_["issues"].append(f"{fmt(qty)} × {name} on this sheet; the list allows {cap}.")
    # Include sheet-wide quantity checks, which are known only after all lines have been read.
    advice = _plain("QR payment is preferred for auto charges.")
    flagged = 0
    for line in s["lines"]:
        cuts = (line.get("details") or {}).get("cuts") or {}
        if any((Decimal(check["over"]) > 0 and check["category"] not in cuts)
               or any(issue != advice for issue in check["issues"])
               for check in by_line[line["id"]]):
            flagged += 1
    return dict(lines=by_line, eligible_total=fmt(eligible), over_limit=fmt(over), flagged=flagged, provisional=provisional,
                company_paid=fmt(company), payable_total=fmt(eligible), shared_trips=shared)


def signed(f):
    """Figures for the lists, so that claimed less "less" is always the net shown: a minus sheet stays minus."""
    owes = Decimal(f["excess"] or "0")
    return dict(less=fmt(Decimal(f["claimed"]) - Decimal(f["net"])), held=fmt(Decimal(f["hold"]) + Decimal(f["faulty_hold"])),
                released=f["release"], old_balance=f["old_balance"], net_payable=fmt(-owes) if owes > 0 else f["payable"])


def listing(db, u, search="", pc="", supervisor="", ulb="", start="", end="", page=None, archived=False, summary=False):
    reader(u)
    sql = ("SELECT e.id,e.supervisor,s.code supervisor_code,e.name,e.phone,e.ulb,e.pc_name,e.period_start,e.period_end,e.submitted_on,"
           "e.version,e.modified,e.status,EXISTS(SELECT 1 FROM fs_sheet_archive a WHERE a.sheet=e.id AND a.version=e.version) archived_in_register,"
           "(SELECT count(*) FROM fs_expense_line l WHERE l.sheet=e.id) lines "
           "FROM fs_expense_sheet e JOIN fs_supervisor s ON s.id=e.supervisor WHERE 1=1")
    args = []
    if search:
        sql += " AND (e.name LIKE ? OR s.code LIKE ? OR e.ulb LIKE ? OR e.pc_name LIKE ?)"
        args += [f"%{search}%"] * 4
    if pc:
        sql += " AND e.pc_name LIKE ?"; args.append(f"%{pc.strip()}%")
    if supervisor:
        sql += " AND e.supervisor=?"; args.append(int(supervisor))
    if ulb:
        sql += " AND e.ulb=?"
        args.append(ulb)
    if start:
        sql += " AND e.period_end>=?"
        args.append(day(start))
    if end:
        sql += " AND e.period_start<=?"
        args.append(day(end))
    if page is not None:
        require(page >= 0, "Choose a valid page.")
        if not archived:
            sql += " AND NOT EXISTS (SELECT 1 FROM fs_sheet_archive ar WHERE ar.sheet=e.id AND ar.version=e.version)"
        count = db.execute("SELECT count(*) FROM (" + sql + ")", args).fetchone()[0]
        page = min(page, max(0, (count - 1) // 50))
        sql += " ORDER BY e.period_start DESC,e.id DESC LIMIT 50 OFFSET ?"
        args.append(page * 50)
    else:
        sql += " ORDER BY e.period_start DESC,e.name COLLATE NOCASE"
    out = rows(db, sql, args)
    import supervisor_payments
    states = supervisor_payments.pay_states(db, [x["id"] for x in out])
    for x in out:
        x.update(states[x["id"]])
        # Home, approvals and payments only need live figures for submitted
        # sheets and zero-payable approvals (which can have an excess).
        if summary and x["status"] != "Submitted" and not (
                x["status"] == "Approved" and not Decimal(x["approved_amount"] or 0)):
            continue
        x["overlaps"] = len(overlapping(db, x["supervisor"], x["period_start"], x["period_end"], exclude=x["id"]))
        lines = _lines(db, x["id"])
        x["bills_awaited"] = sum(1 for line in lines if (line.get("details") or {}).get("bill_pending"))
        _, x["total"] = _totals(lines)
        c = checks(db, dict(supervisor=x["supervisor"], lines=lines))
        import supervisor_settlement
        f = supervisor_settlement.figures(db, dict(x, lines=lines), c, light=True)
        x.update(company_paid=f["company_qr"], payable=f["payable"], deductions=f["deductions"], advance=f["advance"], owes=f["excess"],
                 over_limit=c["over_limit"], flagged=c["flagged"], **signed(f))
        x["open_uploads"] = db.execute("SELECT count(*) FROM fs_upload WHERE supervisor=? AND period_start=? AND period_end=? AND status='Open'",
                                       (x["supervisor"], x["period_start"], x["period_end"])).fetchone()[0]
    if page is not None:
        return dict(items=out, count=count, page=page)
    return out


def edit_sheet(db, u, sheet_id, p):
    """Edit the header and replace the line items as reviewed on screen, keeping a record of what changed."""
    writer(u)
    s = _sheet_row(db, sheet_id)
    require(int(p.get("version") or 0) == s["version"], "This sheet changed since you opened it. Reload and try again.")
    unlocked(s)
    period = _period({"period_start": p.get("period_start", s["period_start"]), "period_end": p.get("period_end", s["period_end"])})
    if period != (s["period_start"], s["period_end"]):
        _protect_approved(db, s["supervisor"], *period)
        clash = find_sheet(db, u, s["supervisor"], *period)
        require(not clash, "This supervisor already has a sheet for that period. Add the bill to that sheet instead.")
    header = dict(period_start=period[0], period_end=period[1],
                  submitted_on=(day(p["submitted_on"]) if p.get("submitted_on") else "") if "submitted_on" in p else s["submitted_on"],
                  name=clean(p.get("name", s["name"]), 200), phone=_phone(p.get("phone", s["phone"])),
                  ulb=clean(p.get("ulb", s["ulb"]), 200), pc_name=clean(p.get("pc_name", s["pc_name"]), 200), note=clean(p.get("note", s["note"]), 1000))
    require(header["name"], "Enter the supervisor's name.")
    require(header["pc_name"], "Choose or type the Project Coordinator (PC).")
    pc_id(db, header["pc_name"])
    label = dict(period_start="start of period", period_end="end of period", submitted_on="submitted date", name="name", phone="contact",
                 ulb="ULB", pc_name="PC", note="sheet note")
    shown = lambda k, v: (_ddmm(v) if k in ("period_start", "period_end", "submitted_on") else v) or "blank"
    changes = [f"{label[k]} from {shown(k, s[k])} to {shown(k, v)}" for k, v in header.items() if str(s[k] or "") != str(v or "")]
    old = {x["id"]: x for x in _lines(db, sheet_id)}
    keep, added, changed = set(), [], []
    picks = {}
    if "lines" in p:
        new_lines = []
        for raw in p["lines"] or []:
            line = _line(raw, period)
            lid = int(raw["id"]) if raw.get("id") else None
            if lid:
                require(lid in old, "A line on this sheet could not be found. Reload and try again.")
                keep.add(lid)
                if raw.get("qr_picks"):
                    picks[lid] = raw["qr_picks"]
                prev = old[lid]
                import supervisor_qr
                supervisor_qr.check_line(db, lid, line)
                if prev["date"] != line["date"]:
                    require(not db.execute("SELECT 1 FROM fs_qr_entry WHERE line=?", (lid,)).fetchone(), "Remove linked QR payments before changing the date.")
                if (prev.get("details") or {}).get("bill_received") and not line["details"].get("bill_pending"):
                    line["details"]["bill_received"] = prev["details"]["bill_received"]
                if (prev.get("details") or {}).get("bill_photos"):
                    line["details"]["bill_photos"] = prev["details"]["bill_photos"]
                if any(prev[k] != line[k] for k in ("date", "description", "amounts", "payment_mode", "note", "details")):
                    changed.append(dict(before=_describe(prev), after=_describe(line), note=line["note"]))
                    db.execute("UPDATE fs_expense_line SET date=?,description=?,amounts=?,payment_mode=?,note=?,details=? WHERE id=?",
                               (line["date"], line["description"], json.dumps(line["amounts"]), line["payment_mode"], line["note"], json.dumps(line["details"]), lid))
            else:
                new_lines.append((line,raw.get("qr_picks")))
        require(keep or new_lines, "A sheet needs at least one line item.")
        removed = [old[i] for i in old if i not in keep]
        for x in removed:
            require(not db.execute("SELECT 1 FROM fs_qr_entry WHERE line=?", (x["id"],)).fetchone(), "Unlink QR payments before removing this expense line.")
            db.execute("DELETE FROM fs_expense_line WHERE id=?", (x["id"],))
        for line, selection in new_lines:
            lid = insert(db, "fs_expense_line", sheet=sheet_id, date=line["date"], description=line["description"], amounts=json.dumps(line["amounts"]),
                   payment_mode=line["payment_mode"], note=line["note"], bill="", created=now(), details=json.dumps(line["details"]))
            if selection:
                picks[lid] = selection
            added.append(_describe(line))
    else:
        removed = []
        for x in old.values():
            require(period[0] <= x["date"] <= period[1], f"The line dated {x['date']} is outside the new period. Change or remove it first.")
    if header["ulb"] != s["ulb"] or period != (s["period_start"],s["period_end"]):
        conflict = db.execute("""SELECT 1 FROM fs_qr_upload q JOIN fs_qr_link a ON q.id=a.upload
            JOIN fs_qr_entry r ON r.id=a.entry JOIN fs_expense_line l ON l.id=r.line WHERE l.sheet=?
            AND (q.ulb<>? OR q.expense_date NOT BETWEEN ? AND ?)""",(sheet_id,header["ulb"],*period)).fetchone()
        require(not conflict, "Unlink QR payments outside this ULB or period before changing the sheet.")
    require(changes or added or changed or removed or picks, "Nothing changed.")
    version = s["version"] + 1
    db.execute("UPDATE fs_expense_sheet SET period_start=?,period_end=?,submitted_on=?,name=?,phone=?,ulb=?,pc_name=?,note=?,version=?,modified=? WHERE id=?",
               (*header.values(), version, now(), sheet_id))
    import qr_inbox
    qr_inbox.apply_picks(db,u,sheet_id,picks)
    before, after = _totals(list(old.values()))[1], _totals(_lines(db, sheet_id))[1]
    _history(db, u, sheet_id, version, "Edited supervisor expense sheet",
             dict(reason=clean(p.get("reason"), 500), header=changes, added=added, changed=changed,
                  removed=[_describe(x) for x in removed], total_before=before, total_after=after))
    auto_matches = rows(db, "SELECT id FROM fs_adjust WHERE sheet=? AND kind='advance' AND note='Automatically matched to expense period'", (sheet_id,))
    if auto_matches and not db.execute("SELECT 1 FROM fs_qr_entry q JOIN fs_expense_line l ON l.id=q.line WHERE l.sheet=? AND q.advance IS NOT NULL", (sheet_id,)).fetchone():
        db.execute("DELETE FROM fs_adjust WHERE sheet=? AND kind='advance' AND note='Automatically matched to expense period'", (sheet_id,))
        import supervisor_settlement
        supervisor_settlement._bump_history(db, u, sheet_id, "Automatic advance matches recalculated", "Rechecking recorded advances against the edited expense total.")
        supervisor_settlement.auto_adjust_period_advances(db, u, sheet_id)
    return dict(id=sheet_id, version=version)


def _widen(db, target, period):
    """Stretch a sheet's expense period to cover new lines; refuse if that would equal another sheet's period."""
    start, end = min(target["period_start"], period[0]), max(target["period_end"], period[1])
    if (start, end) != (target["period_start"], target["period_end"]):
        _protect_approved(db, target["supervisor"], start, end)
        other = db.execute("SELECT id FROM fs_expense_sheet WHERE supervisor=? AND period_start=? AND period_end=? AND id!=?",
                           (target["supervisor"], start, end, target["id"])).fetchone()
        require(not other, "Another sheet already has that combined period. Merge the sheets instead.")
        db.execute("UPDATE fs_expense_sheet SET period_start=?,period_end=? WHERE id=?", (start, end, target["id"]))
    return start, end


def merge_sheets(db, u, source_id, p):
    """Move every line of one sheet into another sheet of the same supervisor, then remove the emptied sheet."""
    writer(u)
    src, dst = _sheet_row(db, source_id), _sheet_row(db, int(p.get("into") or 0))
    require(src["id"] != dst["id"], "Choose a different sheet to merge into.")
    if src["supervisor"] != dst["supervisor"] or src["ulb"] != dst["ulb"]:
        linked = db.execute("""SELECT 1 FROM fs_qr_link a JOIN fs_qr_entry e ON e.id=a.entry
            JOIN fs_expense_line l ON l.id=e.line WHERE l.sheet=?""", (source_id,)).fetchone()
        require(not linked, "Unlink inbox payments before moving lines to another supervisor or ULB.")
    if src["supervisor"] != dst["supervisor"]:
        pair = next((x for x in _renamed_pairs(db,src) if x["source"]==source_id and x["target"]==dst["id"]), None)
        require(pair and p.get("confirm_move") == pair and p.get("version") is not None and p.get("into_version") is not None,
                "Only a confirmed renamed draft can move between supervisor IDs. Refresh both drafts.")
        require(not src["beneficiary"] and not src.get("final_remark") and not src.get("received_at"),
                "Check the source bank account, received sheet or final remarks before moving this draft.")
        require(not db.execute("SELECT 1 FROM fs_adjust WHERE sheet=? UNION ALL SELECT 1 FROM fs_qr_entry q JOIN fs_expense_line l ON l.id=q.line WHERE l.sheet=? AND q.advance IS NOT NULL",
                               (source_id,source_id)).fetchone(), "Resolve the source supervisor’s adjustments and QR advances first.")
        require(not db.execute("SELECT 1 FROM fs_upload WHERE sheet IN (?,?) OR (supervisor IN (?,?) AND period_start=? AND period_end=?)",
                               (source_id,dst["id"],src["supervisor"],dst["supervisor"],src["period_start"],src["period_end"])).fetchone(),
                "These drafts have supervisor comparisons. Review them before moving expenses.")
        require(not db.execute("SELECT 1 FROM fs_bill a JOIN fs_bill b ON a.digest=b.digest WHERE a.sheet=? AND b.supervisor=?",
                               (source_id,dst["supervisor"])).fetchone(), "The destination already has a copy of a bill.")
    require(not db.execute("SELECT 1 FROM fs_payment WHERE sheet=?", (source_id,)).fetchone(),"This sheet has payment history.")
    require(not db.execute("SELECT 1 FROM review_remark WHERE entity='fs_expense_sheet' AND entity_id=? UNION ALL SELECT 1 FROM review_step WHERE entity='fs_expense_sheet' AND entity_id=?", (source_id,source_id)).fetchone(),
            "This draft has a review history. It cannot be merged.")
    unlocked(src)
    unlocked(dst)
    for key, label in (("version", "This sheet"), ("into_version", "The other sheet")):
        if p.get(key) is not None:
            require(int(p[key]) == (src if key == "version" else dst)["version"], f"{label} changed since you opened it. Reload and try again.")
    lines = _lines(db, source_id)
    start, end = _widen(db, dst, (src["period_start"], src["period_end"]))
    db.execute("UPDATE fs_bill SET sheet=?, supervisor=? WHERE sheet=?", (dst["id"],dst["supervisor"],source_id))
    db.execute("UPDATE fs_expense_line SET sheet=? WHERE sheet=?", (dst["id"], source_id))
    sets, args = ["version=version+1", "modified=?"], [now()]
    if src["submitted_on"] and not dst["submitted_on"]:
        sets.append("submitted_on=?"); args.append(src["submitted_on"])
    db.execute(f"UPDATE fs_expense_sheet SET {','.join(sets)} WHERE id=?", (*args, dst["id"]))
    db.execute("UPDATE fs_upload SET sheet=? WHERE sheet=?", (dst["id"], source_id))
    db.execute("UPDATE fs_adjust SET sheet=? WHERE sheet=?", (dst["id"], source_id))
    version = one(db, "SELECT version FROM fs_expense_sheet WHERE id=?", (dst["id"],))["version"]
    _history(db, u, dst["id"], version, "Merged another supervisor expense sheet into this one",
             dict(source_sheet=source_id, source_code=src["supervisor_code"], destination_code=dst["supervisor_code"], merged_from=f"{_ddmm(src['period_start'])} to {_ddmm(src['period_end'])}", period=[start, end], lines=len(lines),
                  amount=_totals(lines)[1], added=[_describe(x) for x in lines]))
    db.execute("UPDATE fs_expense_history SET sheet=? WHERE sheet=?", (dst["id"],source_id))
    db.execute("DELETE FROM fs_expense_sheet WHERE id=?", (source_id,))
    return dict(id=dst["id"], version=version)


def delete_sheet(db, u, sheet_id, p):
    writer(u)
    s = _sheet_row(db, sheet_id)
    unlocked(s)
    require(not db.execute("SELECT 1 FROM fs_payment WHERE sheet=?", (sheet_id,)).fetchone(),
            "This sheet has payment records, so it cannot be deleted. Keep it, or reject it with the reason.")
    reason = clean(p.get("reason"), 500)
    require(reason, "Enter why this sheet is being deleted.")
    lines = _lines(db, sheet_id)
    audit(db, u["id"], "Deleted supervisor expense sheet", "fs_expense_sheet", sheet_id,
          json.dumps(dict(reason=reason, supervisor=s["supervisor_code"], name=s["name"], period=[s["period_start"], s["period_end"]],
                          total=_totals(lines)[1], lines=[_describe(x) for x in lines]), ensure_ascii=False)[:4000])
    require(not db.execute("SELECT 1 FROM fs_adjust WHERE sheet=?", (sheet_id,)).fetchone(),
            "Advances or company QR payments are adjusted on this sheet. Remove them first, so the advance goes back to outstanding.")
    db.execute("UPDATE fs_upload SET sheet=NULL WHERE sheet=?", (sheet_id,))
    require(not db.execute("SELECT 1 FROM fs_qr_entry q JOIN fs_expense_line l ON l.id=q.line WHERE l.sheet=?", (sheet_id,)).fetchone(), "Unlink QR payments before deleting the sheet.")
    db.execute("DELETE FROM fs_expense_line WHERE sheet=?", (sheet_id,))
    db.execute("DELETE FROM fs_expense_history WHERE sheet=?", (sheet_id,))
    db.execute("DELETE FROM fs_expense_sheet WHERE id=?", (sheet_id,))
    return dict(ok=True)


def _received(s):
    """When the supervisor's sheet reached the office, in Indian time."""
    raw = s.get("received_at") or ""
    if not raw:
        return _ddmm(s.get("submitted_on")) or "Not recorded"
    from review_flow import IST
    from datetime import datetime
    try:
        return datetime.fromisoformat(raw).astimezone(IST).strftime("%d/%m/%Y %I:%M %p")
    except ValueError:
        return raw


def bank_block(u, s):
    """The account the supervisor is paid to, as label/value rows for the Excel download and the printed sheet.
    Once money has gone by bank transfer, the account it actually went to is shown. Auditors see the last four digits only."""
    from accounts import FINANCE
    pay = s["pay"]
    sent = [p for p in pay["payments"] if not p["reversed"] and p["account_no"]]
    if sent:
        holder, number, ifsc, bank = (sent[-1][k] for k in ("holder", "account_no", "ifsc", "bank"))
    elif pay["bank"]:
        holder, number, ifsc, bank = (pay["bank"][k] for k in ("name", "account_no", "ifsc", "bank"))
    else:
        return [("Account holder", "Bank account not chosen yet")]
    number = str(number or "")
    if u["role"] not in FINANCE and number:
        number = "····" + number[-4:]
    return [("Account holder", holder or ""), ("Bank name", bank or "Not recorded"), ("Account number", number), ("IFSC", ifsc or "")]


def xlsx(db, u, sheet_id):
    """The sheet laid out like the paper form, with the accountant's deductions and the settlement at the foot."""
    from io import BytesIO
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font
    from openpyxl.utils import get_column_letter
    s = detail(db, u, sheet_id)
    st = s["settlement"]
    cats = [c for c in CATEGORIES if c in STANDARD_CATEGORIES or Decimal(s["category_totals"][c]) > 0]
    wb = Workbook(); ws = wb.active; ws.title = "Accounts"
    ws.append(["FIELD SUPERVISOR EXPENSE SHEET"]); ws["A1"].font = Font(bold=True, size=13)
    last = st.get("last_paid")
    for label, value in [("Supervisor", f"{s['name']} ({s['supervisor_code']})"), ("Contact", s["phone"]), ("ULB", s["ulb"]),
                         ("PC", s["pc_name"]), ("Submitted on", _ddmm(s["submitted_on"])), ("Received in office", _received(s)), ("Expense period", f"{_ddmm(s['period_start'])} to {_ddmm(s['period_end'])}"),
                         ("Last paid expense", (f"Dt. {_ddmm(last['date'])}, Amount Rs. {_inr(Decimal(last['amount']))}"
                                                + (f" ({_ddmm(last['period_start'])} to {_ddmm(last['period_end'])})" if last.get("period_start") else "")) if last else "Not known")]:
        ws.append([label, value])
    ws.append([])
    ws.append(["Date", "Description"] + cats + ["Total", "Deduction", "Deduction reason", "Who paid", "Notes", "Narration", "Bill check"])
    for c in ws[ws.max_row]:
        c.font = Font(bold=True); c.alignment = Alignment(wrap_text=True)
    for x in s["lines"]:
        cuts = (x.get("details") or {}).get("cuts") or {}
        cut = sum((Decimal(v) for v in cuts.values()), Decimal(0))
        ws.append([_ddmm(x["date"]), x["description"]] + [Decimal(x["amounts"][c]) if c in x["amounts"] else None for c in cats]
                  + [Decimal(x["total"]), -cut if cut else None,
                     ", ".join(f"{k} less {v}" for k, v in cuts.items()) + (f" ({x['details'].get('cut_reason')})" if cuts and x["details"].get("cut_reason") else ""),
                     payment_summary(x), x["note"], (x.get("details") or {}).get("narration") or "",
                     ("FAULTY: " + x["details"]["bill_faulty"].get("reason", "")) if (x.get("details") or {}).get("bill_faulty") else ""])
    ws.append(["", "TOTAL"] + [Decimal(s["category_totals"][c]) for c in cats] + [Decimal(s["total"]), -Decimal(st["deductions"]) or None])
    for c in ws[ws.max_row]:
        c.font = Font(bold=True)
    ws.append([])
    money = lambda v: Decimal(v)
    block = [("Total expenses", money(st["claimed"])), ("Less deductions", -money(st["deductions"])), ("Passed amount", money(st["passed"]))]
    words = {"advance": "Less advance", "qr": "Less company QR payment", "hold": "Less amount held", "release": "Add held amount released, held",
             "oldbal": "Less old balance (Signatory confirmed)"}
    for a in st["adjustments"]:
        label = f"{words[a['kind']]} Dt. {_ddmm(a['date'])}" + (f" ({a['reference']})" if a["reference"] else "") + (f" - {a['note']}" if a["kind"] in ("hold", "oldbal") and a["note"] else "")
        block.append((label, money(a["amount"]) if a["kind"] == "release" else -money(a["amount"])))
    if Decimal(st["qr_lines"]) > 0:
        block.append(("Less lines paid by company QR", -money(st["qr_lines"])))
    if Decimal(st.get("faulty_hold") or 0) > 0:
        block.append(("Less faulty bills held (not paid until fixed)", -money(st["faulty_hold"])))
    block += [("Net payable", money(st["net"]))] + ([("Rounded off", money(st["round_off"]))] if Decimal(st["round_off"]) != 0 else []) + ([("SUPERVISOR OWES (minus)", money("-" + st["excess"]))] if Decimal(st["excess"] or "0") > 0 else [("PAYABLE", money(st["payable"]))])
    first_footer = ws.max_row + 1
    for label, value in block:
        ws.append(["", label, value])
        if label in ("Passed amount", "PAYABLE", "Net payable"):
            for c in ws[ws.max_row]:
                c.font = Font(bold=True)
    ws.append([])
    ws.append(["", "BANK DETAILS (PAY TO)"])
    ws.cell(ws.max_row, 2).font = Font(bold=True)
    for label, value in bank_block(u, s):
        ws.append(["", label, value])  # the account number stays text, so Excel keeps every digit
        ws.cell(ws.max_row, 3).number_format = "@"
    if s.get("final_remark"):
        ws.append([])
        ws.append(["Narration / remark", s["final_remark"]])
        ws[ws.max_row][0].font = Font(bold=True)
    ws.column_dimensions["A"].width = 12; ws.column_dimensions["B"].width = 34
    for i in range(3, len(cats) + 8):
        ws.column_dimensions[get_column_letter(i)].width = 12
    footer = list(ws.iter_rows(min_row=first_footer,max_col=3,values_only=True))
    expense_format.add_form(wb, s, footer)
    buf = BytesIO(); wb.save(buf)
    return buf.getvalue(), f"Supervisor-expenses-{s['supervisor_code']}-{s['period_start']}-to-{s['period_end']}.xlsx"


# ---------------- Uploaded supervisor sheets: compare with recorded expenses and settle ----------------
#
# A supervisor's own expense sheet (Excel) is kept exactly as received. It is compared item by item
# (date + category + amount) with the expenses already recorded from bills or by hand:
#   Match            same date, category and amount
#   Amount differs   same date and category, different amount
#   Only in upload   on the supervisor's sheet but not in our records
#   Only in records  in our records but not on the supervisor's sheet
#   Outside period   dated outside the sheet's period; cannot be included
# The accountant settles every row, and the settled rows become the final expense sheet.

UPLOAD_SCHEMA = """
CREATE TABLE IF NOT EXISTS fs_upload(id INTEGER PRIMARY KEY, supervisor INTEGER NOT NULL REFERENCES fs_supervisor,
  period_start TEXT NOT NULL, period_end TEXT NOT NULL, sheet INTEGER REFERENCES fs_expense_sheet, sheet_version INTEGER NOT NULL DEFAULT 0,
  file_name TEXT NOT NULL, digest TEXT NOT NULL, received TEXT NOT NULL, uploader INTEGER REFERENCES person,
  items TEXT NOT NULL, rows TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'Open', final TEXT NOT NULL DEFAULT '',
  settled_by INTEGER REFERENCES person, settled_at TEXT);
CREATE INDEX IF NOT EXISTS ix_upload_period ON fs_upload(supervisor,period_start,period_end,status);
"""
_migrate_sheets = migrate


def migrate(db):  # noqa: F811 - extends the sheet schema with uploads
    _migrate_sheets(db)
    db.executescript(UPLOAD_SCHEMA)
    # An upload left undecided is replaced once a later upload of the same sheet is settled.
    db.execute("UPDATE fs_upload SET status='Replaced' WHERE status='Open' AND sheet IS NOT NULL AND EXISTS "
               "(SELECT 1 FROM fs_upload g WHERE g.sheet=fs_upload.sheet AND g.status='Settled' AND g.id>fs_upload.id)")
    import supervisor_payments
    supervisor_payments.migrate(db)
    import supervisor_settlement
    supervisor_settlement.migrate(db)


# Checked in this order, so "Room/Hotel exp." is Hotel and "Room rent" is not Room accessories.
ALIASES = {"Hotel / Lodge": ["hotel", "lodge"], "Room rent & bills": ["room rent", "rent", "electricity", "electric bill", "light bill", "water bill"],
           "Fooding": ["food", "meal", "breakfast", "lunch", "dinner", "tiffin"], "Parking & toll": ["parking", "toll"],
           "Porter & labour": ["porter", "labour", "labor", "loading", "hamali"], "Medical": ["medic", "doctor"],
           "Repair & hardware": ["repair", "hardware", "fitting"], "Mobile recharge": ["mobile", "recharge"],
           "Petrol": ["petrol", "fuel", "diesel"], "Xerox": ["xerox", "photocopy", "print"], "Travelling": ["travel", "bus", "train", "ticket"],
           "Water bottle": ["water bottle", "bottle"], "Water can": ["water can", "can"], "Training": ["training"], "Courier": ["courier", "post"],
           "Auto": ["auto", "rickshaw"], "Mattress": ["mattress", "matress", "bed"], "Stationery": ["stationery", "stationary"],
           "Room accessories": ["room", "accessor"], "Other": ["other", "misc"]}


def _category(text):
    t = " ".join(str(text or "").lower().replace("_", " ").split())
    if not t:
        return None
    for c in CATEGORIES:
        if t == c.lower():
            return c
    for c, words in ALIASES.items():
        if any(w in t for w in words if len(w) > 3 or t == w or t.startswith(w + " ")):
            return c
    return None


def _date_cell(v):
    from datetime import date, datetime
    if isinstance(v, datetime):
        return v.date().isoformat()
    if isinstance(v, date):
        return v.isoformat()
    text = str(v or "").strip().split(" ")[0]
    if not text:
        return None
    for fmt_ in ("%Y-%m-%d", "%d/%m/%Y", "%d-%m-%Y", "%d.%m.%Y", "%d/%m/%y", "%d-%m-%y"):
        try:
            return datetime.strptime(text, fmt_).date().isoformat()
        except ValueError:
            pass
    return None


def _money_cell(v):
    if v is None or str(v).strip() in ("", "-"):
        return None
    text = str(v).replace(",", "").replace("₹", "").replace("Rs.", "").replace("Rs", "").strip()
    try:
        n = Decimal(text)
    except Exception:
        return None
    return n if n > 0 else None


def parse_sheet(raw):
    """Read a supervisor's Excel sheet: either one column per category (like the paper form), or Category + Amount columns."""
    from io import BytesIO
    from openpyxl import load_workbook
    try:
        wb = load_workbook(BytesIO(raw), data_only=True, read_only=True)
    except Exception:
        raise ValueError("Upload the supervisor's sheet as an Excel file (.xlsx).")
    form = expense_format.read_form(wb, _date_cell, _money_cell, fmt, require)
    if form is not None:
        return form
    for ws in wb.worksheets:
        grid = [list(r) for r in ws.iter_rows(values_only=True)]
        for hi, head in enumerate(grid[:40]):
            labels = [" ".join(str(x or "").lower().split()) for x in head]
            if not any(l == "date" or l.startswith("date") for l in labels):
                continue
            col = {}
            cats = {}
            for i, l in enumerate(labels):
                if not l:
                    continue
                if "date" in l and "date" not in col:
                    col["date"] = i
                elif any(w in l for w in ("desc", "particular", "detail", "purpose")) and "description" not in col:
                    col["description"] = i
                elif ("mode" in l or "paid by" in l or "payment" in l) and "payment_mode" not in col:
                    col["payment_mode"] = i
                elif any(w in l for w in ("note", "remark")) and "note" not in col:
                    col["note"] = i
                elif l in ("category", "head", "expense type", "type") and "category" not in col:
                    col["category"] = i
                elif l in ("amount", "amount (rs)", "amount rs", "rs", "amt") and "amount" not in col:
                    col["amount"] = i
                elif "total" in l:
                    continue
                elif _category(l):
                    cats.setdefault(_category(l), i)
            long_form = "category" in col and "amount" in col
            if not cats and not long_form:
                continue
            items = []
            for ri, r in enumerate(grid[hi + 1:], start=hi + 2):
                get = lambda k: r[col[k]] if k in col and col[k] < len(r) else None
                when = _date_cell(get("date"))
                desc = clean(get("description"), 500)
                if not when:
                    continue
                base = dict(row=ri, date=when, description=desc, payment_mode=clean(get("payment_mode"), 100), note=clean(get("note"), 1000))
                if long_form:
                    c, n = _category(get("category")) or "Other", _money_cell(get("amount"))
                    if n:
                        items.append(dict(base, category=c, amount=fmt(n)))
                for c, i in cats.items():
                    n = _money_cell(r[i] if i < len(r) else None)
                    if n:
                        items.append(dict(base, category=c, amount=fmt(n)))
            require(items, "The sheet has a Date column and expense columns, but no dated amounts were found.")
            return items
    raise ValueError("Could not find the expense table. The sheet needs a Date column and either one column per category "
                     "(Petrol, Xerox, Travelling, ...) or Category and Amount columns. The Excel download of a sheet works as a template.")


def _company_entries(db, supervisor, period):
    # Payments recorded in either register are already accounted for. Only a
    # manually entered company amount without a register entry can be matched.
    return rows(db, """SELECT e.line,e.category,e.amount,a.upload FROM fs_expense_sheet s
        JOIN fs_expense_line l ON l.sheet=s.id JOIN fs_qr_entry e ON e.line=l.id
        LEFT JOIN fs_qr_link a ON a.entry=e.id
        WHERE s.supervisor=? AND l.date BETWEEN ? AND ? AND e.advance IS NULL""", (supervisor,*period))


def _recorded_items(db, sheet_id):
    out = []
    if not sheet_id:
        return out
    for line in _lines(db, sheet_id):
        for c, v in line["amounts"].items():
            out.append(dict(line=line["id"], date=line["date"], description=line["description"], category=c, amount=v,
                            payment_mode=line["payment_mode"], note=line["note"], details=line.get("details") or {}))
    return out


def _period_records(db, supervisor, period, target):
    result = _recorded_items(db, target)
    sources = rows(db, """SELECT DISTINCT s.id,s.version,s.status,
        EXISTS(SELECT 1 FROM fs_payment WHERE sheet=s.id) payments,
        EXISTS(SELECT 1 FROM fs_adjust WHERE sheet=s.id) adjustments,
        EXISTS(SELECT 1 FROM fs_upload WHERE sheet=s.id AND status='Settled') finalized
        FROM fs_expense_sheet s JOIN fs_expense_line l ON l.sheet=s.id
        WHERE s.supervisor=? AND l.date BETWEEN ? AND ? AND s.id<>? ORDER BY s.id""",
        (supervisor, *period, target or 0))
    for source in sources:
        for item in _recorded_items(db, source["id"]):
            if period[0] <= item["date"] <= period[1]:
                item.update(source=source["id"], version=source["version"], source_status=source["status"],
                            protected=bool(source["status"] != "Draft" or source["payments"] or source["adjustments"] or source["finalized"]))
                result.append(item)
    return result


def compare_items(recorded, uploaded, period):
    rows_, rec = [], list(recorded)
    up = list(uploaded)

    def score(u_, r):
        # Prefer the recorded line describing the same thing (same places / words), then the closest amount.
        a, b = _route(u_.get("description")), _route(r.get("description"))
        return (len(a & b), -abs(Decimal(u_["amount"]) - Decimal(r["amount"])))

    def take(pred_up, pred_rec, kind):
        nonlocal up, rec
        left = []
        for u_ in up:
            found = [r for r in rec if pred_rec(u_, r)] if pred_up(u_) else []
            if kind == "Amount differs" and u_["category"] in TRAVEL:
                # Two different trips on one day must not be paired just because the category matches. The same amount is enough.
                found = [r for r in found if Decimal(u_["amount"]) == Decimal(r["amount"]) or not (_route(u_.get("description")) and _route(r.get("description")))
                         or _route(u_.get("description")) & _route(r.get("description"))]
            hit = max(found, key=lambda r: score(u_, r)) if found else None
            if hit:
                rec.remove(hit)
                rows_.append(dict(kind=kind, date=u_["date"], category=u_["category"], recorded=hit, uploaded=u_))
            else:
                left.append(u_)
        up = left

    inside = lambda u_: period[0] <= u_["date"] <= period[1]
    # A line the supervisor corrected on their own sheet link is that recorded line, whatever they changed on it.
    linked = {f"{r['line']}:{r['category']}": r for r in rec if r.get("line")}
    left = []
    for u_ in up:
        r = linked.pop(u_.get("ref") or "", None) if inside(u_) else None
        if not r:
            left.append(u_)
            continue
        rec.remove(r)
        same = (u_["date"], u_["category"], Decimal(u_["amount"])) == (r["date"], r["category"], Decimal(r["amount"]))
        rows_.append(dict(kind="Match" if same else "Amount differs", date=u_["date"], category=u_["category"], recorded=r, uploaded=u_))
    up = left
    take(inside, lambda u_, r: (u_["date"], u_["category"]) == (r["date"], r["category"]) and Decimal(u_["amount"]) == Decimal(r["amount"]), "Match")
    # The paper sheet has fewer columns than our types: "Travelling" there can be "Train fare" here. Same day, same amount, same kind.
    take(inside, lambda u_, r: u_["date"] == r["date"] and u_["category"] != r["category"] and Decimal(u_["amount"]) == Decimal(r["amount"])
         and any(u_["category"] in kind and r["category"] in kind for kind in ALIKE), "Amount differs")
    take(inside, lambda u_, r: (u_["date"], u_["category"]) == (r["date"], r["category"]), "Amount differs")
    for u_ in up:
        rows_.append(dict(kind="Only in upload" if inside(u_) else "Outside period", date=u_["date"], category=u_["category"], recorded=None, uploaded=u_))
    for r in rec:
        rows_.append(dict(kind="Only in records", date=r["date"], category=r["category"], recorded=r, uploaded=None))
    rows_.sort(key=lambda x: (x["date"], CATEGORIES.index(x["category"]), x["kind"]))
    for i, x in enumerate(rows_, start=1):
        x["id"] = i
        x["decision"] = {"choice": "keep"} if x["kind"] == "Match" else {"choice": "exclude"} if x["kind"] == "Outside period" else None
        if (x["recorded"] or {}).get("protected"):
            x["decision"] = {"choice": "exclude"}
    return rows_


CHOICES = {"Match": {"keep", "exclude"}, "Amount differs": {"recorded", "uploaded", "custom", "exclude"},
           "Only in upload": {"include", "exclude"}, "Only in records": {"include", "exclude"}, "Outside period": {"exclude"}}


def _final_item(x):
    d = x["decision"] or {}
    c = d.get("choice")
    if not c or c == "exclude":
        return None
    src = x["recorded"] if c in ("keep", "recorded") or (c == "include" and x["recorded"]) or (c == "custom" and x["recorded"]) else x["uploaded"]
    value = d["amount"] if c == "custom" else (x["uploaded"]["amount"] if c == "uploaded" else src["amount"])
    origin = f"L{x['recorded']['line']}" if x["recorded"] else f"U{x['uploaded'].get('entry', x['uploaded']['row'])}"
    # The date and type come from the side whose amount was chosen. They differ only when the supervisor changed them.
    side = x["recorded"] if x["recorded"] and c in ("keep", "recorded", "include") else x["uploaded"]
    note = " · ".join(n for n in [src.get("note") or "", d.get("note") or ""] if n)
    return dict(origin=origin, date=side["date"], category=side["category"], amount=value,
                description=(x["recorded"] or {}).get("description") or (x["uploaded"] or {}).get("description") or "",
                payment_mode=(x["recorded"] or {}).get("payment_mode") or (x["uploaded"] or {}).get("payment_mode") or "", note=note,
                details=(x["recorded"] or x["uploaded"]).get("details") or {})


def group_of(item, groups):
    """The saved line this item went to. One recorded line whose expenses now have two dates becomes two lines."""
    own = groups.get(item["origin"])
    return item["origin"] if not own or own["date"] == item["date"] else f"D{item['date']}{item['origin']}"


def _sum_by_category(items):
    t = {c: Decimal(0) for c in CATEGORIES}
    for x in items:
        t[x["category"]] += Decimal(x["amount"])
    return {k: fmt(v) for k, v in t.items()}, fmt(sum(t.values(), Decimal(0)))


def untouched(rows_):
    """No accountant decision yet: only the choices the comparison filled in by itself."""
    return all(not r["decision"] or (r["decision"] == {"choice": "keep"} and r["kind"] == "Match")
               or (r["decision"] == {"choice": "exclude"} and (r["kind"] == "Outside period" or (r["recorded"] or {}).get("protected")))
               for r in rows_)


def upload_sheet(db, u, supervisor, period_start, period_end, file_name, raw, items=None, replace=False):
    """items: rows already read (a sheet filled on the supervisor's phone). replace: a supervisor may send the sheet
    again until Accounts decide something on it."""
    supervisor = submission_owner(db, u, supervisor)
    import hashlib
    from database import DATA
    sup = _supervisor(db, int(supervisor))
    period = _period(dict(period_start=period_start, period_end=period_end))
    require(raw, "The file is empty.")
    items = parse_sheet(raw) if items is None else items
    digest = hashlib.sha256(raw).hexdigest()
    (DATA / "files").mkdir(parents=True, exist_ok=True)
    path = DATA / "files" / digest
    if not path.exists():
        path.write_bytes(raw)
    found = _find_sheet(db, sup["id"], *period)
    if u["role"] == "FS":
        require(all(period[0] <= x["date"] <= period[1] for x in items), "Check the sheet dates against the selected period.")
        earlier = rows(db, "SELECT id,status,rows FROM fs_upload WHERE supervisor=? AND period_start=? AND period_end=? AND status IN ('Open','Settled')",
                       (supervisor, *period))
        require(not earlier or (replace and all(e["status"] == "Open" and untouched(json.loads(e["rows"])) for e in earlier)),
                "Already submitted. Contact Accounts for a correction.")
        for e in earlier:
            db.execute("UPDATE fs_upload SET status='Replaced' WHERE id=?", (e["id"],))
    sheet_id = found["id"] if found else None
    if sheet_id:
        unlocked(_sheet_row(db, sheet_id))
    rows_ = compare_items(_period_records(db, supervisor, period, sheet_id), items, period)
    if sheet_id:
        db.execute("UPDATE fs_expense_sheet SET received_at=coalesce(nullif(received_at,''),?) WHERE id=?", (now(), sheet_id))
    uid = insert(db, "fs_upload", supervisor=sup["id"], period_start=period[0], period_end=period[1], sheet=sheet_id,
                 sheet_version=found["version"] if found else 0, file_name=clean(file_name, 200) or "supervisor-sheet.xlsx", digest=digest,
                 received=now(), uploader=u["id"], items=json.dumps(items), rows=json.dumps(rows_), status="Open")
    audit(db, u["id"], "Uploaded supervisor expense sheet", "fs_upload", uid,
          f"{sup['code']} {period[0]}..{period[1]} · {len(items)} items · {file_name}")
    if sheet_id:
        db.execute("UPDATE fs_upload SET status='Replaced' WHERE sheet=? AND status='Open' AND id<?", (sheet_id, uid))
        s = _sheet_row(db, sheet_id)
        _history(db, u, sheet_id, s["version"], "Supervisor sheet uploaded for comparison", dict(upload=uid, file=file_name, lines=len(items)))
    return uid


def _upload(db, uid):
    x = one(db, "SELECT f.*,s.code supervisor_code,s.name supervisor_name,coalesce(p.name,'') uploader_name FROM fs_upload f "
                "JOIN fs_supervisor s ON s.id=f.supervisor LEFT JOIN person p ON p.id=f.uploader WHERE f.id=?", (uid,))
    x["items"], x["rows"] = json.loads(x["items"]), json.loads(x["rows"])
    x["final"] = json.loads(x["final"]) if x["final"] else None
    return x


def upload_detail(db, u, uid):
    reader(u)
    x = _upload(db, uid)
    rec = [r["recorded"] for r in x["rows"] if r["recorded"]]
    x["recorded_totals"], x["recorded_total"] = _sum_by_category(rec)
    x["uploaded_totals"], x["uploaded_total"] = _sum_by_category(x["items"])
    final = [f for f in (_final_item(r) for r in x["rows"]) if f]
    x["final_totals"], x["final_total"] = _sum_by_category(final)
    x["counts"] = {k: sum(1 for r in x["rows"] if r["kind"] == k) for k in CHOICES}
    x["undecided"] = sum(1 for r in x["rows"] if not r["decision"])
    current = find_sheet(db, u, x["supervisor"], x["period_start"], x["period_end"])
    x["stale"] = x["status"] == "Open" and ((current or {}).get("version", 0) != x["sheet_version"] or (current or {}).get("id") != x["sheet"])
    if x["status"] == "Open" and not x["stale"]:
        external = lambda items: {(r["line"], r["category"]): r for r in items if r.get("source")}
        current = _period_records(db, x["supervisor"], (x["period_start"], x["period_end"]), x["sheet"])
        x["stale"] = external(rec) != external(current)
    photos = sorted({p for r in x["items"] for p in r.get("photos") or []})
    x["photos"] = {r["id"]: r for r in rows(db, "SELECT id,name,status,sheet FROM fs_bill WHERE id IN (%s)" % ",".join("?" * len(photos)), photos)}
    sent = db.execute("SELECT id,note FROM fs_form WHERE upload=?", (uid,)).fetchone()
    x["from_link"], x["returned_note"] = bool(sent), sent["note"] if sent else ""
    paper = sent and db.execute("SELECT id FROM fs_bill WHERE supervisor=? AND json_extract(guess,'$.sheet_form')=?", (x["supervisor"], sent["id"])).fetchone()
    x["photo_bill"] = paper["id"] if paper else None
    x["categories"] = CATEGORIES
    x["ulb"] = (_sheet_row(db,x["sheet"]) if x["sheet"] else _supervisor(db,x["supervisor"]))["ulb"]
    registered = {}
    for entry in _company_entries(db,x["supervisor"],(x["period_start"],x["period_end"])):
        key = (entry["line"],entry["category"])
        registered[key] = registered.get(key,Decimal(0)) + Decimal(entry["amount"])
    for row in x["rows"]:
        f = _final_item(row)
        if f:
            c = f["category"]
            details = f["details"]
            paid = Decimal(details.get("category_qr",{}).get(c) or 0)
            cut = Decimal(details.get("cuts",{}).get(c) or 0)
            linked = registered.get(((row["recorded"] or {}).get("line"), c),Decimal(0))
            row["qr_manual"] = fmt(max(Decimal(0), paid - linked))
            row["qr_capacity"] = "0" if company_paid(f["payment_mode"]) else fmt(max(Decimal(0),Decimal(f["amount"])-cut-linked))
    return x


def uploads(db, u, sheet=None):
    reader(u)
    sql = ("SELECT f.id,f.supervisor,s.code supervisor_code,s.name supervisor_name,f.period_start,f.period_end,f.sheet,f.file_name,f.received,"
           "f.status,f.settled_at FROM fs_upload f JOIN fs_supervisor s ON s.id=f.supervisor")
    args = ()
    if sheet:
        sql += " WHERE f.sheet=? OR (f.supervisor=(SELECT supervisor FROM fs_expense_sheet WHERE id=?) AND f.period_start=(SELECT period_start FROM fs_expense_sheet WHERE id=?) AND f.period_end=(SELECT period_end FROM fs_expense_sheet WHERE id=?))"
        args = (int(sheet),) * 4
    return rows(db, sql + " ORDER BY f.id DESC", args)


def decide(db, u, uid, p):
    writer(u)
    x = _upload(db, uid)
    require(x["status"] == "Open", "A later upload of this sheet replaced this one." if x["status"] == "Replaced" else "This upload is already settled.")
    by_id = {r["id"]: r for r in x["rows"]}
    for key, d in (p.get("decisions") or {}).items():
        r = by_id.get(int(key))
        require(r, "A comparison row could not be found. Reload and try again.")
        require(not (r["recorded"] or {}).get("protected"), "This expense is accounted for on its original sheet.")
        if d is None or not d.get("choice"):
            r["decision"] = None if r["kind"] not in ("Match", "Outside period") else r["decision"]
            continue
        choice = d["choice"]
        require(choice in CHOICES[r["kind"]], f"'{choice}' is not a valid choice for a row marked {r['kind']}.")
        dec = dict(choice=choice, note=clean(d.get("note"), 500))
        if choice == "custom":
            dec["amount"] = fmt(amount(d.get("amount"), positive=True))
        r["decision"] = dec
    db.execute("UPDATE fs_upload SET rows=? WHERE id=?", (json.dumps(x["rows"]), uid))
    return upload_detail(db, u, uid)


def recompare(db, u, uid):
    writer(u)
    x = _upload(db, uid)
    require(x["status"] == "Open", "This upload is already settled.")
    found = find_sheet(db, u, x["supervisor"], x["period_start"], x["period_end"])
    rows_ = compare_items(_period_records(db, x["supervisor"], (x["period_start"], x["period_end"]), (found or {}).get("id")), x["items"], (x["period_start"], x["period_end"]))
    db.execute("UPDATE fs_upload SET rows=?,sheet=?,sheet_version=? WHERE id=?",
               (json.dumps(rows_), found["id"] if found else None, found["version"] if found else 0, uid))
    audit(db, u["id"], "Compared supervisor sheet again", "fs_upload", uid, "Recorded expenses changed since upload")
    return upload_detail(db, u, uid)


def settle(db, u, uid, p):
    """Write the settled rows into the expense sheet as its final lines, and record how each row was settled."""
    writer(u)
    x = upload_detail(db, u, uid)
    require(x["status"] == "Open", "A later upload of this sheet replaced this one." if x["status"] == "Replaced" else "This upload is already settled.")
    require(not x["stale"], "The recorded expenses changed after this sheet was uploaded. Compare again before settling.")
    require(not x["undecided"], f"Settle every row first: {x['undecided']} row{'s' if x['undecided'] > 1 else ''} still need a decision.")
    final = [f for f in (_final_item(r) for r in x["rows"]) if f]
    selections = p.get("qr_allocations", [])
    require(not selections or final, "Include expenses before assigning QR payments.")
    if not final and not x["sheet"] and all((r["recorded"] or {}).get("protected") for r in x["rows"]) and x["rows"]:
        db.execute("UPDATE fs_upload SET status='Settled',final=?,settled_by=?,settled_at=? WHERE id=?",
                   (json.dumps(dict(lines=[], totals=x["final_totals"], total="0")), u["id"], now(), uid))
        audit(db, u["id"], "Reconciled expenses already on other sheets", "fs_upload", uid, "No additional payable")
        return dict(sheet=None, total="0")
    require(final, "The final sheet would have no expenses. Include at least one row.")
    groups = {}
    for f in final:
        f["origin"] = group_of(f, groups)
        g = groups.setdefault(f["origin"], dict(date=f["date"], description=f["description"], payment_mode=f["payment_mode"], note=f["note"], amounts={}, details=f["details"],
                                                id=int(f["origin"][1:]) if f["origin"].startswith("L") else None))
        g["amounts"][f["category"]] = fmt(Decimal(g["amounts"].get(f["category"], "0")) + Decimal(f["amount"]))
    for g in groups.values():
        # A deduction already marked stays, but never more than the amount settled for that category.
        old = g["details"] or {}
        cuts = {k: fmt(min(Decimal(v), Decimal(g["amounts"][k]))) for k, v in (old.get("cuts") or {}).items() if k in g["amounts"]}
        g["details"] = {k: v for k, v in old.items() if k not in ("cuts", "cut_reason")}
        if cuts:
            g["details"]["cuts"] = cuts
            if old.get("cut_reason"):
                g["details"]["cut_reason"] = old["cut_reason"]
    if selections:
        import qr_inbox
        qr_inbox.comparison_picks(x["rows"],groups,selections)
    lines = sorted(groups.values(), key=lambda g: g["date"])
    reason = clean(p.get("reason"), 500) or f"Final sheet from the supervisor's uploaded file {x['file_name']}"
    transfers = {}
    for row in x["rows"]:
        item = row["recorded"] or {}
        if item.get("source") and not item["protected"]:
            transfers.setdefault(item["source"], set()).add(item["line"])
    if transfers:
        target = x["sheet"]
        if not target:
            sup = _supervisor(db, x["supervisor"])
            target = insert(db, "fs_expense_sheet", supervisor=sup["id"], period_start=x["period_start"],
                            period_end=x["period_end"], name=sup["name"], phone=sup["phone"], ulb=sup["ulb"],
                            pc_name=sup["pc_name"], creator=u["id"], created=now(), modified=now())
        for source, ids in transfers.items():
            for lid in ids:
                db.execute("UPDATE fs_expense_line SET sheet=? WHERE id=? AND sheet=?", (target, lid, source))
                db.execute("UPDATE fs_bill SET sheet=? WHERE line=? AND sheet=?", (target, lid, source))
            db.execute("UPDATE fs_expense_sheet SET version=version+1,modified=? WHERE id IN (?,?)", (now(), source, target))
            _history(db, u, source, _sheet_row(db, source)["version"], "Bills reconciled on another sheet", dict(sheet=target, lines=sorted(ids)))
        x["sheet"] = target
    if x["sheet"]:
        s = _sheet_row(db, x["sheet"])
        try:
            edit_sheet(db, u, x["sheet"], dict(version=s["version"], lines=lines, reason=reason))
        except ValueError as e:
            if str(e) != "Nothing changed.":
                raise
        sheet_id = x["sheet"]
    else:
        sheet_id = add_bill(db, u, dict(supervisor=x["supervisor"], period_start=x["period_start"], period_end=x["period_end"],
                                         bill=f"Upload #{uid}", overlap="separate", lines=lines))["id"]
    s = _sheet_row(db, sheet_id)
    _file_photos(db, u, x, groups, sheet_id)
    summary = dict(upload=uid, file=x["file_name"], counts=x["counts"],
                   settled=[dict(kind=r["kind"], date=r["date"], category=r["category"], recorded=(r["recorded"] or {}).get("amount"),
                                 uploaded=(r["uploaded"] or {}).get("amount"), decision=r["decision"]) for r in x["rows"] if r["kind"] != "Match"],
                   recorded_total=x["recorded_total"], uploaded_total=x["uploaded_total"], final_total=x["final_total"])
    _history(db, u, sheet_id, s["version"], "Settled with uploaded supervisor sheet", summary)
    db.execute("UPDATE fs_upload SET status='Settled',final=?,settled_by=?,settled_at=?,sheet=? WHERE id=?",
               (json.dumps(dict(lines=lines, totals=x["final_totals"], total=x["final_total"])), u["id"], now(), sheet_id, uid))
    db.execute("UPDATE fs_upload SET status='Replaced' WHERE sheet=? AND status='Open' AND id<?", (sheet_id, uid))
    return dict(sheet=sheet_id, total=x["final_total"])


def _file_photos(db, u, x, groups, sheet_id):
    """Bill photos sent with the supervisor's sheet go onto the saved lines; photos of left-out rows are marked so."""
    known = {g["id"] for g in groups.values() if g["id"]}
    new = [r[0] for r in db.execute("SELECT id FROM fs_expense_line WHERE sheet=? ORDER BY id", (sheet_id,)) if r[0] not in known]
    line_of = {origin: g["id"] for origin, g in groups.items() if g["id"]}
    # New lines were saved in date order, the same order as the groups without a line of their own.
    line_of.update(zip([o for o, g in sorted(groups.items(), key=lambda p: p[1]["date"]) if not g["id"]], new))
    for r in x["rows"]:
        final = _final_item(r)
        for bid in (r["uploaded"] or {}).get("photos") or []:
            if final:
                final["origin"] = group_of(final, groups)
                db.execute("UPDATE fs_bill SET status='Added',sheet=?,line=?,note=?,done_by=?,done_at=? WHERE id=? AND status='With sheet'",
                           (sheet_id, line_of[final["origin"]], "Sent with the supervisor's expense sheet", u["id"], now(), bid))
            else:
                db.execute("UPDATE fs_bill SET status='Not added',note=?,done_by=?,done_at=? WHERE id=? AND status='With sheet'",
                           ("Left out when the supervisor's sheet was compared", u["id"], now(), bid))


def upload_file(db, u, uid):
    reader(u)
    from database import DATA
    x = one(db, "SELECT file_name,digest FROM fs_upload WHERE id=?", (uid,))
    return DATA / "files" / x["digest"], x["file_name"]


def print_html(db, u, sheet_id):
    """The sheet as a printable page laid out like the paper form: header, one row per bill line with the red cuts,
    the settlement at the foot and signature boxes. Same figures as the Excel download."""
    from html import escape
    s = detail(db, u, sheet_id)
    st = s["settlement"]
    e = lambda v: escape(str(v if v is not None else ""))
    rs = lambda v: "₹" + _inr(Decimal(v))
    cats = [c for c in CATEGORIES if c in STANDARD_CATEGORIES or Decimal(s["category_totals"][c]) > 0]
    last = st.get("last_paid")
    last_txt = (f"Dt. {_ddmm(last['date'])}, {rs(last['amount'])}"
                + (f" ({_ddmm(last['period_start'])} to {_ddmm(last['period_end'])})" if last.get("period_start") else "")) if last else "Not known"
    head = "".join(f"<tr><th>{e(k)}</th><td>{e(v)}</td></tr>" for k, v in [
        ("Supervisor", f"{s['name']} ({s['supervisor_code']})"), ("Contact", s["phone"] or "—"), ("ULB", s["ulb"] or "—"),
        ("PC", s["pc_name"] or "—"), ("Expense period", f"{_ddmm(s['period_start'])} to {_ddmm(s['period_end'])}"),
        ("Submitted on", _ddmm(s["submitted_on"]) or "—"), ("Received in office", _received(s)), ("Last paid expense", last_txt)])
    tables = []
    labels = {name: (english, hindi) for name, english, hindi in expense_format.HEADS.values()}
    for offset in range(0, len(s["lines"]), 10):
        entries = s["lines"][offset:offset + 10]
        dates = "".join(f"<th>{_ddmm(x['date'])}</th>" for x in entries)
        descriptions = "".join(f"<td>{e(x['description'])}</td>" for x in entries)
        body = []
        for category in cats:
            if not any(category in line["amounts"] for line in entries):
                continue
            english, hindi = labels.get(category, (category, ""))
            cells = []
            subtotal = Decimal(0)
            for line in entries:
                value = line["amounts"].get(category)
                subtotal += Decimal(value or 0)
                cut = line["details"].get("cuts", {}).get(category)
                less = f"<br><span class=cut>less {rs(cut)}</span>" if cut else ""
                cells.append(f"<td class=n>{rs(value) if value else ''}{less}</td>")
            body.append(f"<tr><th>{e(english)}<br><small>{e(hindi)}</small></th>{''.join(cells)}<td class=n>{rs(subtotal)}</td></tr>")
        notes = []
        for line in entries:
            details = line["details"]
            faulty = details.get("bill_faulty", {}).get("reason")
            parts = [payment_summary(line), line["note"], details.get("cut_reason"), details.get("narration"),
                     "FAULTY BILL: " + faulty if faulty else ""]
            notes.append("<td>" + e("; ".join(filter(None, parts))) + "</td>")
        totals = "".join(f"<td class=n>{rs(x['total'])}</td>" for x in entries)
        total = sum(Decimal(x["total"]) for x in entries)
        tables.append(f"""<table class=lines><thead><tr><th>Date / तारीख</th>{dates}<th>Total</th></tr>
            <tr><th>Details of expenses</th>{descriptions}<td></td></tr></thead><tbody>{''.join(body)}
            <tr><th>Paid by / notes</th>{''.join(notes)}<td></td></tr></tbody>
            <tfoot><tr><th>TOTAL</th>{totals}<td class=n>{rs(total)}</td></tr></tfoot></table>""")
    block = [("Total expenses claimed", rs(st["claimed"])), ("Less deductions (cuts on the lines)", "− " + rs(st["deductions"])), ("Passed amount", rs(st["passed"]))]
    words = {"advance": "Less advance", "qr": "Less company QR payment", "hold": "Less amount held", "release": "Add held amount released",
             "oldbal": "Less old balance (Signatory confirmed)"}
    for a in st["adjustments"]:
        label = f"{words[a['kind']]} Dt. {_ddmm(a['date'])}" + (f" ({a['reference']})" if a["reference"] else "") + (f": {a['note']}" if a["kind"] == "oldbal" and a["note"] else "")
        block.append((label, ("+ " if a["kind"] == "release" else "− ") + rs(a["amount"])))
    if Decimal(st["qr_lines"]) > 0:
        block.append(("Less lines paid by company QR", "− " + rs(st["qr_lines"])))
    if Decimal(st.get("faulty_hold") or 0) > 0:
        block.append(("Less faulty bills held (not paid until fixed)", "− " + rs(st["faulty_hold"])))
    block.append(("Net payable", rs(st["net"])))
    if Decimal(st["round_off"]) != 0:
        block.append(("Rounded off", rs(st["round_off"])))
    settle = "".join(f"<tr><td>{e(k)}</td><td class=n>{e(v)}</td></tr>" for k, v in block)
    if Decimal(st["excess"] or "0") > 0:
        settle += f"<tr class=pay><td>SUPERVISOR OWES (MINUS, STAYS ON ADVANCES)</td><td class=n>− {rs(st['excess'])}</td></tr>"
    else:
        settle += f"<tr class=pay><td>PAYABLE TO SUPERVISOR</td><td class=n>{rs(st['payable'])}</td></tr>"
    bank = "".join(f"<tr><th>{e(k)}</th><td>{e(v)}</td></tr>" for k, v in bank_block(u, s))
    status = (s.get("pay") or {}).get("status") or "Draft"
    import review_flow as rf
    done = {x["stage"]: x for x in rf.steps(db, rf.EXPENSE, sheet_id)}
    def signer(stage, fallback):
        x = done.get(stage)
        return f"{fallback}<br><small>{e(x['person_name'] + (' for ' + x['on_behalf'] if x['on_behalf'] else ''))}, {_ddmm(rf.local_day(x['at']).isoformat())}</small>" if x else fallback
    approved = (s.get("pay") or {}).get("approved_by") or ""
    signs = "".join(f"<div>{t}</div>" for t in [signer("First check", "First check (Accounts)"), signer("Second check", "Second check (Accounts)"),
                                                 signer(rf.COORD, "Coordinator"), "Authorised signatory" + (f"<br><small>{e(approved)}</small>" if approved else "")])
    remark = f"<p class=remark><b>Narration / remark:</b> {e(s['final_remark'])}</p>" if s.get("final_remark") else ""
    return f"""<!DOCTYPE html><html lang=en><head><meta charset=utf-8><title>Expense sheet {e(s['supervisor_code'])} {_ddmm(s['period_start'])}</title>
<style>
body{{font-family:Inter,"Segoe UI",Arial,sans-serif;color:#111;margin:24px;font-size:12px}}
h1{{font-size:17px;margin:0 0 2px;letter-spacing:.02em}} .sub{{color:#555;margin:0 0 12px}}
table{{border-collapse:collapse;width:100%}} th,td{{border:1px solid #888;padding:4px 6px;vertical-align:top;text-align:left}}
.hdr{{width:auto;margin-bottom:12px}} .hdr th{{background:#f1f1f1;width:130px}} .hdr td{{min-width:280px}}
.lines{{margin-bottom:12px;overflow-wrap:anywhere}} .lines th{{background:#f1f1f1;font-size:11px}} .n{{text-align:right;white-space:nowrap}} .cut{{color:#b42318;font-size:11px}}
.lines tfoot td{{font-weight:700;background:#f7f7f7}}
.foot{{display:flex;gap:24px;margin-top:14px;align-items:flex-start}} .settle{{width:380px}} .settle .pay td{{font-weight:700;background:#eef5ea}}
.bank{{margin-top:10px}} .bank th{{background:#f1f1f1;width:130px}}
.remark{{margin-top:12px;border:1px solid #888;padding:6px 8px}} .sign{{display:grid;grid-template-columns:repeat(4,1fr);gap:18px;flex:1}} .sign div{{border-top:1px solid #333;padding-top:4px;margin-top:60px;text-align:center}}
.bar{{margin-bottom:14px}} .bar button{{padding:8px 14px;font:inherit;cursor:pointer}}
@media print{{.bar{{display:none}} body{{margin:8mm}} @page{{size:A4 landscape}}}}
</style></head><body>
<div class=bar><button onclick="window.print()">Print</button> <span class=sub>Status: {e(status)}. Same figures as the Excel download.</span></div>
<h1>FIELD SUPERVISOR EXPENSE SHEET</h1><p class=sub>Cuts are shown in red under the amount they were taken from.</p>
<table class=hdr>{head}</table>
{''.join(tables)}
<div class=foot><div class=settle><table>{settle}</table>
<table class=bank><tr><th colspan=2>BANK DETAILS (PAY TO)</th></tr>{bank}</table></div>
<div class=sign>{signs}</div></div>{remark}
</body></html>"""
