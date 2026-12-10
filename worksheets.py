"""Worksheet persistence and the local Scanify adapter boundary."""
from decimal import Decimal
from typing import Protocol
from database import amount, clean, day, fmt, insert, now, require, rows

SCHEMA = """
CREATE TABLE IF NOT EXISTS sheet_header(
 claim INTEGER PRIMARY KEY REFERENCES claim, employee_name TEXT, employee_id TEXT,
 total_code TEXT, designation TEXT, pcs_name TEXT, submitted TEXT, source TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS line_worksheet(
 line INTEGER PRIMARY KEY REFERENCES line, frequency TEXT, workers INTEGER,
 source_person TEXT, remarks TEXT, fields TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS wage_day(
 line INTEGER REFERENCES line, date TEXT NOT NULL, h INTEGER, s INTEGER, l INTEGER,
 d INTEGER, m INTEGER, PRIMARY KEY(line,date));
CREATE TABLE IF NOT EXISTS line_attachment(
 line INTEGER REFERENCES line, document INTEGER REFERENCES document, PRIMARY KEY(line,document));
CREATE TABLE IF NOT EXISTS line_review(
 line INTEGER PRIMARY KEY REFERENCES line, decision TEXT NOT NULL, note TEXT NOT NULL,
 reviewer INTEGER REFERENCES person, reviewed TEXT NOT NULL);
"""
PROPERTY_KEYS = ("h","s","l","d","m")
DETAIL_FIELDS = {"unit", "bill_number", "bill_date", "vendor", "payment_method", "payer", "remarks",
                "from_location", "to_location", "distance_km", "ticket_number", "mode",
                "litres", "pump_rate", "tracko_km", "owner", "deposit", "item", "unit_price",
                "meal", "days", "approved_share", "vehicle", "unit_count_source", "department",
                "last_advance_date", "last_advance_amount", "last_expense_submitted_date",
                "last_expense_amount", "requested_period", "advance_purpose", "prior_advance_status",
                "prior_expense_status", "native_place", "exception_ref", "authorization_ref", "separate_auto",
                "payment_reference"}
FREQUENCIES = {"Regular wages": {"Daily","Weekly","Monthly","Work period"},
               "FE wages": {"Weekly","Monthly"}, "Scanning": {"Daily","Weekly","Monthly"}}

class ScanifyProvider(Protocol):
    def employee(self, person: dict, ulb: str, start: str, end: str) -> dict: ...
    def working_records(self, employee_id: str, start: str, end: str) -> list: ...

class LocalDirectory:
    """Local identities until Scanify supplies its documented lookup and report contract."""
    def employee(self, person, ulb, start, end):
        return dict(employee_name=person["name"],employee_id=None,total_code=None,
                    designation=person["role"],source="Local team · Scanify pending")

    def working_records(self, employee_id, start, end):
        raise ValueError("Scanify is awaiting configuration. Use a labelled file import.")

provider: ScanifyProvider = LocalDirectory()

def save_header(db, claim, person, ulb, start, end, pcs, submitted):
    lead=db.execute("SELECT name FROM person WHERE id=?",(pcs,)).fetchone()
    insert(db,"sheet_header",claim=claim,pcs_name=lead[0] if lead else None,
           submitted=day(submitted or now()[:10]),**provider.employee(person,ulb,start,end))

def hydrate_header(db, claim):
    header=db.execute("SELECT * FROM sheet_header WHERE claim=?",(claim["id"],)).fetchone()
    if header:
        claim.update({k:header[k] for k in header.keys() if k!="claim"})
    else:
        person=db.execute("SELECT name,role FROM person WHERE id=?",(claim["person"],)).fetchone()
        lead=db.execute("SELECT name FROM person WHERE id=?",(claim["pcs"],)).fetchone()
        claim.update(employee_name=person["name"],designation=person["role"],employee_id=None,
                     total_code=None,pcs_name=lead[0] if lead else None,submitted=claim["created"][:10],source="Legacy local record")

def count(value):
    require(str(value).isascii() and str(value).isdigit() and len(str(value)) <= 9,"Enter a non-negative whole property or worker count.")
    return int(value)

def save_line(db, lid, cid, item, kind, start, end, check_doc):
    import json
    freq=clean(item.get("frequency")); cat=item["category"]
    if kind=="Wages" and freq:
        require(freq in FREQUENCIES.get(cat,set()),"Choose a supported frequency for this wages type.")
    fields=item.get("fields") or {}
    require(isinstance(fields,dict) and set(fields)<=DETAIL_FIELDS,"Unsupported worksheet fields.")
    fields={k:clean(v,500) for k,v in fields.items() if v not in ("",None)}
    for key in ("distance_km","litres","pump_rate","tracko_km","unit_price","deposit","days","approved_share","last_advance_amount","last_expense_amount"):
        if key in fields: fields[key]=fmt(amount(fields[key]))
    for key in ("bill_date","last_advance_date","last_expense_submitted_date"):
        if fields.get(key): fields[key]=day(fields[key])
    workers=count(item["workers"]) if item.get("workers") not in ("",None) else None
    require(workers is None or workers>0,"Number of workers must be positive.")
    insert(db,"line_worksheet",line=lid,frequency=freq,workers=workers,
           source_person=clean(item.get("source_person")),remarks=clean(item.get("confirmation")),fields=json.dumps(fields))
    dates=set()
    for record in item.get("days") or []:
        require(kind=="Wages" and isinstance(record,dict),"Daily work belongs to a wages sheet.")
        stamp=day(record["date"])
        require(start<=stamp<=end and stamp not in dates,"Daily work dates must be unique within the line and inside the working period.")
        dates.add(stamp)
        # Empty source cells stay unknown. An explicit zero means zero activity.
        values={k:count(record[k]) if record.get(k) not in (None,"") else None for k in PROPERTY_KEYS}
        insert(db,"wage_day",line=lid,date=stamp,**values)
    docs=list(item.get("attachments") or [])
    if item.get("source"): docs.append(item["source"])
    for did in set(docs):
        check_doc(did)
        db.execute("INSERT OR IGNORE INTO line_attachment VALUES(?,?)",(lid,did))
        db.execute("INSERT OR IGNORE INTO evidence VALUES(?,?)",(cid,did))

def hydrate_lines(db, claim):
    import json
    for line in claim["lines"]:
        lid=line["id"]
        extra=db.execute("SELECT * FROM line_worksheet WHERE line=?",(lid,)).fetchone()
        if extra:
            line.update(frequency=extra["frequency"],workers=extra["workers"],source_person=extra["source_person"],
                        confirmation=extra["remarks"],fields=json.loads(extra["fields"]))
        line["days"]=rows(db,"SELECT date,h,s,l,d,m FROM wage_day WHERE line=? ORDER BY date",(lid,))
        line["attachments"]=[r[0] for r in db.execute("SELECT document FROM line_attachment WHERE line=?",(lid,))]
        review=db.execute("SELECT r.decision,r.note,p.name reviewer FROM line_review r JOIN person p ON r.reviewer=p.id WHERE line=?",(lid,)).fetchone()
        line["review"]=dict(review) if review else None

def demo_data():
    """Wholly fictional directory and teaching examples. These have no ledger IDs."""
    directory=[
        dict(key="demo-a",ulb_name="Paithan · Demo",employee_name="Anika Rao",employee_id="DEMO-007",total_code="0042",designation="FS",pcs_name="Dev Shah"),
        dict(key="demo-b",ulb_name="Paithan · Demo",employee_name="Kiran Sen",employee_id="DEMO-009",total_code=None,designation="LSS",pcs_name="Dev Shah"),
        dict(key="demo-c",ulb_name="Panvel · Demo",employee_name="Mira Das",employee_id="DEMO-014",total_code="0028",designation="PCS",pcs_name=None)]
    work=[dict(date=d,h=0,s=s,l=l,d=0,m=0) for d,s,l in [("2026-07-13",0,0),("2026-07-14",28,24),("2026-07-15",40,27)]]
    wage=dict(key="demo-a",days=work,qty="2",unit_rate="400",basis="Per day",source_person="Kiran Sen · DEMO-009",
              beneficiary="Ira Rao",confirmed_by="Demo coordinator",frequency="Work period")
    expense=[("Travel","40"),("Water bottle","200"),("Auto","1552.31"),("Hotel / room rent","3000"),("Food expenses","1080")]
    gross=sum(Decimal(v) for _,v in expense)
    advance,qr,proposal=map(Decimal,("2000","3000","418"))
    return dict(mode="demo",employees=directory,wage=wage,expense=dict(key="demo-c",categories=expense,advance=fmt(advance),
        qr=fmt(qr),proposal=fmt(proposal),gross=fmt(gross),before=fmt(gross-advance-qr),after=fmt(gross-advance-qr-proposal)))
