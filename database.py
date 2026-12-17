import os
import sqlite3
import hashlib
import hmac
import secrets
import json
from contextlib import contextmanager
from datetime import date, datetime, timezone
from decimal import Decimal, InvalidOperation, getcontext
from pathlib import Path

getcontext().prec = 100
BASE = Path(__file__).resolve().parent
DATA = Path(os.environ.get("FIELDLEDGER_DATA", BASE / "data")).resolve()
FIELD_ROLES = {"FS","LS","LSS","Field staff","Contractor","Photographer","FE","Vendor"}
ROLES = {"Accounts", "Signatory", "PCS", "Auditor"} | FIELD_ROLES
FINANCE = {"Accounts", "Signatory"}
KINDS = {"Expenses", "Wages", "Fooding"}

def now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")

def require(condition, message):
    if not condition:
        raise ValueError(message)

def amount(value, positive=False):
    require(not isinstance(value,float),"Send decimal financial values as strings.")
    try:
        n = Decimal(str(value).strip())
    except (ValueError, InvalidOperation):
        raise ValueError("Enter a valid decimal amount.")
    require(n.is_finite() and n >= 0 and n < Decimal("1e15") and n.as_tuple().exponent >= -12, "Enter a non-negative amount with up to 12 decimal places.")
    require(not positive or n > 0, "Amount must be greater than zero.")
    return n

def fmt(n):
    return format(n, "f")

def day(value):
    return date.fromisoformat(str(value)).isoformat()

def clean(value, length=500):
    return str(value or "").strip()[:length]

def password_hash(password, salt=None):
    require(10 <= len(password) <= 256, "Use a password between 10 and 256 characters.")
    salt = salt or secrets.token_hex(16)
    result = hashlib.pbkdf2_hmac("sha256",password.encode(),bytes.fromhex(salt),350000)
    return salt + ":" + result.hex()

def check_password(password, saved):
    return 10 <= len(password) <= 256 and hmac.compare_digest(password_hash(password,saved.split(":")[0]),saved)

SCHEMA = """
PRAGMA foreign_keys=ON;
CREATE TABLE IF NOT EXISTS person(id INTEGER PRIMARY KEY, name TEXT NOT NULL, role TEXT NOT NULL, pcs INTEGER REFERENCES person, ulb TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS account(id INTEGER PRIMARY KEY, login TEXT UNIQUE COLLATE NOCASE, password TEXT NOT NULL, person INTEGER UNIQUE REFERENCES person);
CREATE TABLE IF NOT EXISTS session(token TEXT PRIMARY KEY, account INTEGER REFERENCES account, expires INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS beneficiary(id INTEGER PRIMARY KEY, name TEXT NOT NULL, bank TEXT, account_no TEXT, ifsc TEXT);
CREATE TABLE IF NOT EXISTS mapping(person INTEGER REFERENCES person, beneficiary INTEGER REFERENCES beneficiary, verified_by INTEGER REFERENCES person, verified_at TEXT, note TEXT NOT NULL, PRIMARY KEY(person,beneficiary));
CREATE TABLE IF NOT EXISTS document(id INTEGER PRIMARY KEY, name TEXT NOT NULL, digest TEXT NOT NULL, owner INTEGER REFERENCES person, channel TEXT NOT NULL, received TEXT NOT NULL, status TEXT NOT NULL, result TEXT NOT NULL DEFAULT '{}', error TEXT DEFAULT '', UNIQUE(owner,digest));
CREATE TABLE IF NOT EXISTS rate(id INTEGER PRIMARY KEY, category TEXT NOT NULL, ulb TEXT NOT NULL, start TEXT NOT NULL, method TEXT NOT NULL, value TEXT NOT NULL, min_qty TEXT NOT NULL, max_qty TEXT, source INTEGER REFERENCES document, author INTEGER REFERENCES person, created TEXT NOT NULL, UNIQUE(category,ulb,start,min_qty));
CREATE TABLE IF NOT EXISTS claim(id INTEGER PRIMARY KEY, kind TEXT NOT NULL, person INTEGER REFERENCES person, pcs INTEGER REFERENCES person, ulb TEXT NOT NULL, beneficiary INTEGER REFERENCES beneficiary, start TEXT NOT NULL, end TEXT NOT NULL, title TEXT NOT NULL, stage TEXT NOT NULL, creator INTEGER REFERENCES person, created TEXT NOT NULL, version INTEGER NOT NULL DEFAULT 1);
CREATE TABLE IF NOT EXISTS line(id INTEGER PRIMARY KEY, claim INTEGER REFERENCES claim, date TEXT NOT NULL, category TEXT NOT NULL, description TEXT NOT NULL, qty TEXT NOT NULL, unit_rate TEXT NOT NULL, basis TEXT NOT NULL, gross TEXT NOT NULL, rate_id INTEGER REFERENCES rate, allowed TEXT, source INTEGER REFERENCES document, locator TEXT);
CREATE TABLE IF NOT EXISTS evidence(claim INTEGER REFERENCES claim, doc INTEGER REFERENCES document, PRIMARY KEY(claim,doc));
CREATE TABLE IF NOT EXISTS deduction(id INTEGER PRIMARY KEY, line INTEGER REFERENCES line, amount TEXT NOT NULL, reason TEXT NOT NULL, source INTEGER REFERENCES document NOT NULL, reviewer INTEGER REFERENCES person, status TEXT NOT NULL, approver INTEGER REFERENCES person, decided TEXT);
CREATE TABLE IF NOT EXISTS payment(id INTEGER PRIMARY KEY, type TEXT NOT NULL, person INTEGER REFERENCES person, beneficiary INTEGER REFERENCES beneficiary, amount TEXT NOT NULL, date TEXT NOT NULL, ref TEXT UNIQUE NOT NULL, purpose TEXT NOT NULL, due TEXT, source INTEGER REFERENCES document, author INTEGER REFERENCES person);
CREATE TABLE IF NOT EXISTS allocation(payment INTEGER REFERENCES payment, claim INTEGER REFERENCES claim, amount TEXT NOT NULL, PRIMARY KEY(payment,claim));
CREATE TABLE IF NOT EXISTS audit(id INTEGER PRIMARY KEY, actor INTEGER REFERENCES person, event TEXT NOT NULL, entity TEXT NOT NULL, entity_id INTEGER, detail TEXT NOT NULL, time TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS inbound(message TEXT PRIMARY KEY, document INTEGER REFERENCES document);
CREATE INDEX IF NOT EXISTS ix_claim_team ON claim(pcs,start);
CREATE INDEX IF NOT EXISTS ix_rate_lookup ON rate(category,ulb,start);
PRAGMA user_version=1;
"""

class Connection(sqlite3.Connection):
    def __exit__(self,*args):
        try:
            return super().__exit__(*args)
        finally:
            self.close()

def connect():
    DATA.mkdir(parents=True,exist_ok=True)
    db = sqlite3.connect(DATA / "accounts.sqlite3", timeout=15,factory=Connection)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA foreign_keys=ON")
    return db

def init():
    with connect() as db:
        db.execute("PRAGMA journal_mode=WAL")
        db.executescript(SCHEMA)
        if not any(r["name"]=="source_locator" for r in db.execute("PRAGMA table_info(payment)")):
            db.execute("ALTER TABLE payment ADD COLUMN source_locator TEXT NOT NULL DEFAULT ''")
        line_columns={r["name"] for r in db.execute("PRAGMA table_info(line)")}
        for name in ("work_id","work_count","identity_note"):
            if name not in line_columns:
                db.execute(f"ALTER TABLE line ADD COLUMN {name} TEXT NOT NULL DEFAULT ''")
        from worksheets import SCHEMA as WORKSHEET_SCHEMA
        db.executescript(WORKSHEET_SCHEMA)
        from finance_ops import SCHEMA as OPERATIONS_SCHEMA
        db.executescript(OPERATIONS_SCHEMA)
        from fooding_rosters import SCHEMA as FOODING_SCHEMA
        db.executescript(FOODING_SCHEMA)
        person_columns={r["name"] for r in db.execute("PRAGMA table_info(person)")}
        for name in ("state","city"):
            if name not in person_columns: db.execute(f"ALTER TABLE person ADD COLUMN {name} TEXT NOT NULL DEFAULT ''")
        from scanify import SCHEMA as SCANIFY_SCHEMA
        db.executescript(SCANIFY_SCHEMA)
        from wage_comparisons import SCHEMA as COMPARISON_SCHEMA
        db.executescript(COMPARISON_SCHEMA)
        if "team_rate" not in {r["name"] for r in db.execute("PRAGMA table_info(wage_comparison_line)")}:
            db.execute("ALTER TABLE wage_comparison_line ADD COLUMN team_rate TEXT")
        from expense_policies import SCHEMA as POLICY_SCHEMA
        db.executescript(POLICY_SCHEMA)
        from expense_audit import SCHEMA as EXPENSE_AUDIT_SCHEMA
        db.executescript(EXPENSE_AUDIT_SCHEMA)
        from intake_review import SCHEMA as REVIEW_SCHEMA
        db.executescript(REVIEW_SCHEMA)
        from bank_details import migrate as bank_migrate
        bank_migrate(db)
        from supervisor_expenses import migrate as supervisor_migrate
        supervisor_migrate(db)
        from supervisor_bills import migrate as bills_migrate
        bills_migrate(db)
        from review_flow import migrate as review_migrate
        review_migrate(db)
        from wage_registers import migrate as registers_migrate
        registers_migrate(db)
        from field_links import migrate as links_migrate
        links_migrate(db)
        db.execute("PRAGMA user_version=8")
        db.execute("UPDATE document SET status='Queued' WHERE status='Reading'")
    (DATA/"files").mkdir(exist_ok=True)

@contextmanager
def transaction():
    db=connect()
    try:
        db.execute("BEGIN IMMEDIATE")
        yield db
        db.commit()
    except BaseException:
        db.rollback()
        raise
    finally:
        db.close()

def rows(db,sql,args=()):
    return [dict(r) for r in db.execute(sql,args)]

def one(db,sql,args=()):
    r=db.execute(sql,args).fetchone()
    require(r is not None,"Record could not be found.")
    return dict(r)

def insert(db,table,**data):
    keys=",".join(data)
    marks=",".join("?" for _ in data)
    return db.execute(f"INSERT INTO {table}({keys}) VALUES({marks})",tuple(data.values())).lastrowid

def audit(db,actor,event,entity,entity_id,detail=""):
    insert(db,"audit",actor=actor,event=event,entity=entity,entity_id=entity_id,detail=detail,time=now())

def balances(db,cid):
    stage=one(db,"SELECT stage FROM claim WHERE id=?",(cid,))["stage"]
    gross=ded=rejected=held=Decimal(0)
    for line in rows(db,"SELECT l.id,l.gross,r.decision FROM line l LEFT JOIN line_review r ON r.line=l.id WHERE l.claim=?",(cid,)):
        value=Decimal(line["gross"])
        reduction=sum((Decimal(r[0]) for r in db.execute("SELECT amount FROM deduction WHERE line=? AND status='Approved'",(line["id"],))),Decimal(0))
        gross+=value;ded+=reduction
        if line["decision"]=="Rejected" or stage=="Rejected":rejected+=value-reduction
        elif stage=="On hold" or line["decision"] in {"On hold","Clarification requested"}:held+=value-reduction
    offsets={"Advance issued":Decimal(0),"Company QR":Decimal(0),"Bank payment":Decimal(0)}
    for kind,value in db.execute("SELECT p.type,a.amount FROM allocation a JOIN payment p ON p.id=a.payment WHERE a.claim=?",(cid,)):
        offsets[kind]=offsets.get(kind,Decimal(0))+Decimal(value)
    paid=sum(offsets.values());net=gross-ded-rejected
    balance=net-held-paid
    return {k:fmt(v) for k,v in dict(gross=gross,deductions=ded,rejected=rejected,hold_amount=held,approved_net=net,
        allocated=paid,advances=offsets["Advance issued"],qr=offsets["Company QR"],direct=offsets["Bank payment"],
        balance=balance,payable=max(Decimal(0),balance),recoverable=max(Decimal(0),-balance)).items()}

def apply_rate(db,category,ulb,when,qty,gross):
    # Choose location and effective date before looking for the appropriate band.
    cards=rows(db,"SELECT * FROM rate WHERE category=? COLLATE NOCASE AND (ulb=? COLLATE NOCASE OR ulb='*') AND start<=? ORDER BY (ulb='*'),start DESC,id",(category,ulb,when))
    if not cards: return None,None
    head=cards[0]
    for card in cards:
        if (card['ulb'],card['start']) != (head['ulb'],head['start']): break
        if qty < Decimal(card['min_qty']) or (card['method']!='Capped units' and card['max_qty'] and qty>Decimal(card['max_qty'])): continue
        limit=Decimal(card['value'])
        if card['method']=='Per unit': limit*=qty
        if card['method']=='Capped units': limit*=min(qty,Decimal(card['max_qty']))
        return card['id'],fmt(min(gross,limit))
    return None,None

