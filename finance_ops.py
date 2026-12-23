"""Accounts review batches group existing payables. Recording an actual transfer remains a separate action."""
from decimal import Decimal
from database import audit, balances, claim_totals, clean, fmt, insert, now, one, require, rows
from accounts import finance, sign, check_wage_payment

SCHEMA = """
CREATE TABLE IF NOT EXISTS payment_batch(id INTEGER PRIMARY KEY, name TEXT NOT NULL,
 status TEXT NOT NULL, author INTEGER REFERENCES person, created TEXT NOT NULL, version INTEGER NOT NULL DEFAULT 1);
CREATE TABLE IF NOT EXISTS batch_item(batch INTEGER REFERENCES payment_batch, claim INTEGER REFERENCES claim,
 opening_balance TEXT NOT NULL, PRIMARY KEY(batch,claim));
CREATE TABLE IF NOT EXISTS wage_approval_sheet(
 id INTEGER PRIMARY KEY, ulb TEXT NOT NULL, period TEXT NOT NULL, status TEXT NOT NULL,
 payload TEXT NOT NULL, workbook_doc INTEGER REFERENCES document, field_doc INTEGER REFERENCES document,
 accounts_doc INTEGER REFERENCES document, author INTEGER REFERENCES person,
 created TEXT NOT NULL, reviewer INTEGER REFERENCES person, reviewed TEXT, version INTEGER NOT NULL DEFAULT 1);
CREATE TABLE IF NOT EXISTS wage_check(id INTEGER PRIMARY KEY,line INTEGER NOT NULL REFERENCES line,field_doc INTEGER REFERENCES document,
 system_doc INTEGER REFERENCES document,field_config TEXT NOT NULL,system_config TEXT NOT NULL,field_key TEXT,system_key TEXT,field_count TEXT,system_count TEXT,
 approved_count TEXT NOT NULL,field_rate TEXT,system_rate TEXT,approved_rate TEXT NOT NULL,pay_units TEXT NOT NULL,
 confirmation TEXT NOT NULL,reviewer INTEGER REFERENCES person,created TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS original_line(line INTEGER PRIMARY KEY REFERENCES line,amount TEXT NOT NULL);
"""
STEPS={"Draft":"Pending Verification","Pending Verification":"Verified","Verified":"Awaiting Approval","Awaiting Approval":"Approved","Approved":"Payment Processing"}

def _batch_items(db, bid):
    items = rows(db, """SELECT i.claim,i.opening_balance,c.title,c.kind,c.ulb,c.person,c.stage,p.name employee
                        FROM batch_item i JOIN claim c ON c.id=i.claim JOIN person p ON p.id=c.person
                        WHERE i.batch=? ORDER BY p.name,c.id""", (bid,))
    totals = claim_totals(db, [dict(id=i["claim"], stage=i["stage"]) for i in items])
    for item in items:
        current = totals[item["claim"]][0]
        item["remaining"] = current["payable"]
        item["recovery"] = current["recoverable"]
        item["changed"] = item["stage"] != "Approved" or Decimal(item["remaining"]) != Decimal(item["opening_balance"])
    return items


def batches(db,u):
    finance(u)
    result=rows(db,"SELECT b.*,p.name creator FROM payment_batch b JOIN person p ON p.id=b.author ORDER BY b.id DESC")
    for batch in result:
        items = _batch_items(db, batch["id"])
        batch["stale"] = batch["status"] not in {"Payment Processing", "Rejected"} and any(i["changed"] for i in items)
        batch["recovery"] = fmt(sum(Decimal(i["recovery"]) for i in items))
        opening=sum(Decimal(i["opening_balance"]) for i in items)
        remaining=sum(Decimal(i["remaining"]) for i in items)
        batch.update(items=items,opening=fmt(opening),remaining=fmt(remaining))
        batch["payment_status"]=batch["status"]
        if batch["status"]=="Payment Processing":
            if Decimal(batch["recovery"]) > 0: batch["payment_status"]="Recovery due"
            elif remaining==0: batch["payment_status"]="Paid"
            elif remaining<opening: batch["payment_status"]="Partially Paid"
    return result

def create_batch(db,u,p):
    finance(u)
    name=clean(p.get("name")); items=p.get("claims",[])
    require(name and isinstance(items,list) and 0<len(items)<=200,"Name the batch and choose up to 200 approved claims.")
    require(len(items)==len(set(map(str,items))),"A claim can appear only once in a batch.")
    bid=insert(db,"payment_batch",name=name,status="Draft",author=u["id"],created=now())
    for cid in items:
        c=one(db,"SELECT * FROM claim WHERE id=?",(cid,))
        if c["kind"]=="Wages": check_wage_payment(db,cid)
        net=balances(db,cid)["balance"]
        require(c["stage"]=="Approved" and Decimal(net)>0,"A selected claim is no longer payable.")
        require(not db.execute("SELECT 1 FROM batch_item i JOIN payment_batch b ON b.id=i.batch WHERE i.claim=? AND b.status!='Rejected'",(cid,)).fetchone(),"A selected claim already belongs to a payment batch.")
        insert(db,"batch_item",batch=bid,claim=cid,opening_balance=net)
    audit(db,u["id"],"Created payment batch","batch",bid,name)
    return bid

def change_batch(db,u,bid,p):
    finance(u); b=one(db,"SELECT * FROM payment_batch WHERE id=?",(bid,))
    target=p.get("status"); note=clean(p.get("note"));current=b["status"]
    require(b["version"]==p.get("version"),"This batch changed. Reload before reviewing.")
    allowed={STEPS[current]} if current in STEPS else set()
    if current in STEPS: allowed.update(("On Hold","Rejected"))
    if current=="On Hold": allowed.update(("Draft","Rejected"))
    require(target in allowed,"Invalid payment batch transition.")
    if target=="Approved":sign(u)
    if target not in {"On Hold", "Rejected"}:
        items = _batch_items(db, bid)
        require(items, "This batch has no claims.")
        for item in items:
            if item["kind"]=="Wages": check_wage_payment(db,item["claim"])
            require(not item["changed"], f"FL-{item['claim']:05d} changed after batching. Reject this batch and regroup the remaining balances.")
    if target in {"Rejected","On Hold"}:require(note,"Give a reason.")
    db.execute("UPDATE payment_batch SET status=?,version=version+1 WHERE id=?",(target,bid))
    audit(db,u["id"],target,"batch",bid,note)
    return bid
