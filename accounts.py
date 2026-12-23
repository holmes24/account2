from decimal import Decimal
from database import *
from worksheets import hydrate_header, hydrate_lines, save_header, save_line

def finance(u):
    require(u["role"] in FINANCE,"An Accounts or Signatory login is required.")

def sign(u):
    require(u["role"]=="Signatory","An authorized signatory must perform this action.")

def visible(u, rec):
    return u["role"] in FINANCE or rec.get("person")==u["id"] or rec.get("pcs")==u["id"]

def allow_doc(db,u,did):
    doc=one(db,"SELECT * FROM document WHERE id=?",(did,))
    owner=one(db,"SELECT * FROM person WHERE id=?",(doc["owner"],))
    allowed=(u["role"] in FINANCE or doc["owner"]==u["id"] or owner["pcs"]==u["id"])
    require(allowed,"This document belongs to another team.")
    return doc

def person_create(db,u,p):
    finance(u)
    name=clean(p.get("name")); role=p.get("role"); pcs=p.get("pcs") or None
    require(name and role in ROLES,"Enter a name and a valid role.")
    if role in FIELD_ROLES: require(pcs and one(db,"SELECT role FROM person WHERE id=?",(pcs,))["role"]=="PCS","Choose the responsible PCS.")
    else: pcs=None
    if role in FINANCE or role=="Auditor": sign(u)
    ident=insert(db,"person",name=name,role=role,pcs=pcs,ulb=clean(p.get("ulb")),state=clean(p.get("state")),city=clean(p.get("city")))
    if p.get("login"):
        insert(db,"account",person=ident,login=clean(p["login"],80),password=password_hash(p.get("password","")))
    audit(db,u["id"],"Added team member","person",ident)
    return ident

def beneficiary_create(db,u,p):
    finance(u)
    name=clean(p.get("name")); require(name,"Enter the beneficiary name.")
    ident=insert(db,"beneficiary",name=name,bank=clean(p.get("bank")),account_no=clean(p.get("account_no")),ifsc=clean(p.get("ifsc")))
    audit(db,u["id"],"Added beneficiary","beneficiary",ident)
    return ident

def verify_mapping(db,u,p):
    finance(u)
    require(clean(p.get("note")),"Record the verification evidence or confirmation reference.")
    db.execute("INSERT INTO mapping VALUES(?,?,?,?,?)",(p["person"],p["beneficiary"],u["id"],now(),clean(p["note"])))
    audit(db,u["id"],"Verified payee mapping","person",p["person"],clean(p["note"]))
    return p["person"]

def rate_create(db,u,p):
    finance(u)
    cat=clean(p.get("category")); ulb=clean(p.get("ulb")) or "*"; start=day(p.get("start"))
    method=p.get("method"); require(cat and method in {"Per unit","Band cap","Capped units"},"Choose a category and calculation method.")
    low=amount(p.get("min_qty") or "0"); high=amount(p["max_qty"]) if p.get("max_qty") else None
    require(high is None or high>=low,"Maximum quantity must be at least the minimum.")
    require(method!="Capped units" or (high is not None and low==0),"For capped units, enter a maximum quantity and a minimum of zero.")
    require(p.get("source"),"Attach the authorized rate card.")
    allow_doc(db,u,p["source"])
    for prev in rows(db,"SELECT * FROM rate WHERE category=? COLLATE NOCASE AND ulb=? COLLATE NOCASE AND start=?",(cat,ulb,start)):
        a=Decimal(prev["min_qty"]); b=Decimal(prev["max_qty"]) if prev["max_qty"] else None
        require((b is not None and low>b) or (high is not None and high<a),"This band overlaps an existing band on this effective date.")
    ident=insert(db,"rate",category=cat,ulb=ulb,start=start,method=method,value=fmt(amount(p["value"])),min_qty=fmt(low),max_qty=fmt(high) if high is not None else None,source=p["source"],author=u["id"],created=now())
    audit(db,u["id"],"Published dated rate","rate",ident,cat)
    return ident

def create_claim(db,u,p):
    person=one(db,"SELECT * FROM person WHERE id=?",(p.get("person"),))
    pcs=person["id"] if person["role"]=="PCS" else person["pcs"]
    require(visible(u,dict(person=person["id"],pcs=pcs)),"Select a member of your team.")
    kind=p.get("kind"); require(kind in KINDS|{"Advances"},"Choose a register.")
    start=day(p.get("start")); end=day(p.get("end") or start)
    require(start<=end,"Check the reporting period.")
    title=clean(p.get("title")); ulb=clean(p.get("ulb")) or person["ulb"]
    require(title and ulb,"Enter a description and ULB.")
    items=p.get("lines") or []
    require(0<len(items)<=200,"Add between 1 and 200 lines.")
    ident=insert(db,"claim",kind=kind,person=person["id"],pcs=pcs,ulb=ulb,beneficiary=p.get("beneficiary") or None,start=start,end=end,title=title,stage="Submitted",creator=u["id"],created=now())
    save_header(db,ident,person,ulb,start,end,pcs,p.get("submitted"))
    if kind == "Expenses":
        stated = p.get("stated_total")
        insert(db, "expense_submission", claim=ident,
               stated_total=fmt(amount(stated)) if stated not in (None, "") else None, contact=clean(p.get("contact"), 100))
    for item in items: add_line(db,u,ident,item,start,end,ulb,kind)
    for did in p.get("documents",[]):
        allow_doc(db,u,did)
        db.execute("INSERT OR IGNORE INTO evidence VALUES(?,?)",(ident,did))
    if clean(p.get("source_status")).lower()=="hold" or p.get("source_notice"):
        db.execute("UPDATE claim SET stage='On hold' WHERE id=?",(ident,))
        audit(db,u["id"],"Imported item held for clarification","claim",ident,clean(p.get("source_notice")) or "Source roster marked Hold.")
    audit(db,u["id"],"Submitted "+kind.lower(),"claim",ident,title)
    return ident

def add_line(db,u,cid,item,start,end,ulb,kind):
    when=day(item.get("date") or start); require(start<=when<=end,"A line date falls outside the reporting period.")
    cat=clean(item.get("category")); require(cat,"Enter a line category.")
    basis=clean(item.get("basis")) or "Claimed amount"
    qty=amount(item.get("qty") or "1")
    rate=amount(item.get("unit_rate") or "0")
    if basis in {"Per plate","Per day","Per meal","Per unit"}:
        gross=qty*rate
    else: gross=amount(item.get("gross",""))
    require(gross>0,"A line must have a positive amount.")
    # Bound stored values without rounding products to paise.
    gross=amount(fmt(gross))
    fields=item.get("fields") or {}
    if kind=="Advances":
        require(cat=="Advance request","Use the advance request line type.")
        require(clean(item.get("description")) and qty>0,"Enter the requested item or service and a positive quantity.")
        require(isinstance(fields,dict),"Complete the advance history check.")
        require(all(clean(fields.get(k)) for k in ("department","requested_period","advance_purpose")),
                "Enter the department, period this advance covers and its purpose.")
        advance_status=clean(fields.get("prior_advance_status"))
        expense_status=clean(fields.get("prior_expense_status"))
        require(advance_status in {"No previous advance","Settled","Outstanding"},
                "Check whether a previous advance exists and its status.")
        require(expense_status in {"Submitted","Not submitted"},
                "Check whether expenses for the previous advance were submitted.")
        if advance_status=="No previous advance":
            require(not fields.get("last_advance_date") and not fields.get("last_advance_amount"),
                    "Clear previous advance date and amount when there was no earlier advance.")
        else:
            require(fields.get("last_advance_date") and fields.get("last_advance_amount"),
                    "Enter the previous advance date and amount.")
            require(amount(fields["last_advance_amount"])>0,"Previous advance amount must be positive.")
            day(fields["last_advance_date"])
        if expense_status=="Submitted":
            require(fields.get("last_expense_submitted_date") and fields.get("last_expense_amount"),
                    "Enter the previous expense submission date and amount.")
            require(amount(fields["last_expense_amount"])>=0,"Previous expense amount cannot be negative.")
            day(fields["last_expense_submitted_date"])
        else:
            require(not fields.get("last_expense_submitted_date") and not fields.get("last_expense_amount"),
                    "Clear the previous expense date and amount when no expense was submitted.")
    rate_qty=qty
    if kind=="Expenses" and isinstance(fields,dict):
        distance=fields.get("tracko_km") if cat.casefold()=="petrol" else fields.get("distance_km") if cat.casefold()=="auto" else None
        if distance not in ("",None):rate_qty=amount(distance)
    rid,allowed=apply_rate(db,cat,ulb,when,rate_qty,gross)
    did=item.get("source") or None; loc=clean(item.get("locator"))
    if did:
        allow_doc(db,u,did)
        if loc:
            dupe=db.execute("SELECT c.id FROM line l JOIN claim c ON c.id=l.claim WHERE l.source=? AND l.locator=? AND c.stage!='Rejected'",(did,loc)).fetchone()
            require(not dupe,"This source line is already linked to a claim.")
        db.execute("INSERT OR IGNORE INTO evidence VALUES(?,?)",(cid,did))
    lid=insert(db,"line",claim=cid,date=when,category=cat,description=clean(item.get("description")),qty=fmt(qty),unit_rate=fmt(rate),basis=basis,gross=fmt(gross),rate_id=rid,allowed=allowed,source=did,locator=loc,work_id=clean(item.get("work_id")),work_count=fmt(amount(item["work_count"])) if item.get("work_count") else "",identity_note=clean(item.get("identity_note")))
    insert(db,"original_line",line=lid,amount=fmt(gross))
    save_line(db,lid,cid,item,kind,start,end,lambda did: allow_doc(db,u,did))

def detail(db,u,cid):
    c=one(db,"SELECT * FROM claim WHERE id=?",(cid,)); require(visible(u,c),"This claim belongs to another team.")
    c.update(balances(db,cid))
    c["lines"]=rows(db,"SELECT l.*,r.start rate_date,r.value policy_rate FROM line l LEFT JOIN rate r ON r.id=l.rate_id WHERE l.claim=?",(cid,))
    hydrate_header(db,c)
    hydrate_lines(db,c)
    for l in c["lines"]:
        original=db.execute("SELECT amount FROM original_line WHERE line=?",(l["id"],)).fetchone()
        l["original_claimed"]=original[0] if original else None
        l["checks"]=rows(db,"SELECT w.*,p.name reviewer_name FROM wage_check w JOIN person p ON p.id=w.reviewer WHERE w.line=? ORDER BY w.id DESC",(l["id"],)) if c["kind"]=="Wages" else []
        for check in l["checks"]:
            for key in ("field","system"):
                rate=check[key+"_rate"]
                units=check[key+"_count"] if l["basis"]=="Per plate" else check["pay_units"] if l["basis"] in {"Per day","Per unit"} else None
                check[key+"_gross"]=fmt(Decimal(rate)*Decimal(units)) if rate is not None and units is not None else None
                check[key+"_gross_difference"]=fmt(Decimal(l["gross"])-Decimal(check[key+"_gross"])) if check[key+"_gross"] is not None else None
    c["deduction_rows"]=rows(db,"SELECT d.*,p.name reviewer_name,a.name approver_name,s.name source_name FROM deduction d JOIN line l ON l.id=d.line JOIN person p ON p.id=d.reviewer LEFT JOIN person a ON a.id=d.approver JOIN document s ON s.id=d.source WHERE l.claim=?",(cid,))
    c["evidence"]=rows(db,"SELECT d.id,d.name,d.status FROM evidence e JOIN document d ON d.id=e.doc JOIN person o ON o.id=d.owner WHERE e.claim=? AND (? OR o.id=? OR o.pcs=?)",(cid,u["role"] in FINANCE,u["id"],u["id"]))
    c["payments"]=rows(db,"SELECT p.id,p.type,p.date,p.ref,a.amount FROM allocation a JOIN payment p ON p.id=a.payment WHERE a.claim=?",(cid,))
    c["history"]=rows(db,"SELECT a.event,a.detail,a.time,p.name FROM audit a LEFT JOIN person p ON p.id=a.actor WHERE a.entity='claim' AND a.entity_id=? ORDER BY a.id DESC",(cid,))
    if c["kind"]=="Advances":
        c["previous_advances"]=rows(db,"SELECT date,amount,ref FROM payment WHERE person=? AND type='Advance issued' AND date<=? ORDER BY date DESC,id DESC LIMIT 5",(c["person"],c["submitted"]))
        c["previous_expense"]=rows(db,"SELECT claim AS id,submitted FROM sheet_header WHERE claim IN (SELECT id FROM claim WHERE person=? AND kind='Expenses' AND id<?) ORDER BY submitted DESC LIMIT 1",(c["person"],cid))
        for prior in c["previous_expense"]:prior["amount"]=balances(db,prior["id"])["gross"]
    c["flags"]=[]
    if any(l["work_id"] and not l["identity_note"] for l in c["lines"]):
        c["flags"].append("Confirm the source work ID against the actual worker.")
    if not c["evidence"]: c["flags"].append("Supporting document missing")
    if db.execute("SELECT 1 FROM evidence e JOIN document d ON d.id=e.doc JOIN document f ON d.digest=f.digest JOIN evidence g ON f.id=g.doc JOIN claim x ON g.claim=x.id WHERE e.claim=? AND g.claim!=? AND x.stage!='Rejected'",(cid,cid)).fetchone():
        c["flags"].append("Evidence is also linked to another claim. Check the transaction and source line.")
    if any(l["allowed"] is not None and Decimal(l["allowed"])<Decimal(l["gross"]) for l in c["lines"]): c["flags"].append("A claimed amount exceeds its dated rate card")
    if db.execute("SELECT 1 FROM claim WHERE person=? AND kind=? AND start<=? AND end>=? AND id!=? AND stage!='Rejected'",(c["person"],c["kind"],c["end"],c["start"],cid)).fetchone(): c["flags"].append("Another submission overlaps this reporting period")
    if c["kind"] in {"Fooding","Expenses"} and db.execute("SELECT 1 FROM line l JOIN line x ON x.date=l.date JOIN claim b ON b.id=x.claim WHERE l.claim=? AND b.id!=? AND b.person=? AND b.stage!='Rejected' AND (b.kind='Fooding' OR lower(x.category) LIKE '%food%' OR lower(x.category) LIKE '%meal%') AND (?='Fooding' OR lower(l.category) LIKE '%food%' OR lower(l.category) LIKE '%meal%')",(cid,cid,c["person"],c["kind"])).fetchone(): c["flags"].append("Possible duplicate fooding entitlement")
    return c

def claim_action(db,u,cid,p):
    c=detail(db,u,cid); action=p.get("action"); note=clean(p.get("note"))
    require(str(c["version"])==str(p.get("version")),"This record changed. Reopen it before continuing.")
    open_stage=c["stage"] in {"Submitted","Verified","On hold"}
    if action=="Evidence":
        require(open_stage,"This record is closed."); did=p["source"]; allow_doc(db,u,did)
        db.execute("INSERT OR IGNORE INTO evidence VALUES(?,?)",(cid,did))
    elif action=="Review line":
        finance(u); require(open_stage and note,"Review an open sheet and enter your reason.")
        line=one(db,"SELECT * FROM line WHERE id=? AND claim=?",(p["line"],cid))
        decision=p.get("decision")
        require(decision in {"Accepted","On hold","Clarification requested","Rejected"},"Choose a line decision.")
        db.execute("INSERT INTO line_review VALUES(?,?,?,?,?) ON CONFLICT(line) DO UPDATE SET decision=excluded.decision,note=excluded.note,reviewer=excluded.reviewer,reviewed=excluded.reviewed",(line["id"],decision,note,u["id"],now()))
        note=f"Line {line['id']} · {decision} · {note}"
    elif action=="Payee":
        finance(u); require(open_stage,"This record is closed.")
        db.execute("UPDATE claim SET beneficiary=? WHERE id=?",(p["beneficiary"],cid))
    elif action=="Correct amount":
        finance(u); require(open_stage and note,"Explain the correction on an open claim.")
        l=one(db,"SELECT * FROM line WHERE id=? AND claim=?",(p["line"],cid))
        require(l["basis"]=="Claimed amount","This line is calculated from units and rate.")
        require(not db.execute("SELECT 1 FROM deduction WHERE line=? AND status IN ('Proposed','Approved')",(l["id"],)).fetchone(),"Resolve deductions before correcting a line amount.")
        n=amount(p["amount"],True)
        allowed=None
        if l["rate_id"]:
            r=one(db,"SELECT * FROM rate WHERE id=?",(l["rate_id"],))
            meta=db.execute("SELECT fields FROM line_worksheet WHERE line=?",(l["id"],)).fetchone()
            values=json.loads(meta["fields"]) if meta else {}
            distance=values.get({"petrol":"tracko_km","auto":"distance_km"}.get(l["category"].casefold()))
            units=Decimal(distance if distance is not None else l["qty"])
            cap=Decimal(r["value"])*(units if r["method"]=="Per unit" else 1)
            if r["method"]=="Capped units": cap=Decimal(r["value"])*min(units,Decimal(r["max_qty"]))
            allowed=fmt(min(n,cap))
        db.execute("UPDATE line SET gross=?,allowed=? WHERE id=?",(fmt(n),allowed,l["id"]))
        note=f"Line {l['id']} · {l['gross']} → {fmt(n)}. "+note
    elif action=="Propose deduction":
        finance(u); require(open_stage and note and p.get("source"),"Provide evidence and a deduction reason on an open claim.")
        l=one(db,"SELECT * FROM line WHERE claim=? AND id=?",(cid,p["line"]))
        did=p["source"]; allow_doc(db,u,did); n=amount(p["amount"],True)
        require(n<=Decimal(l["gross"]),"Deduction exceeds the line amount.")
        db.execute("INSERT OR IGNORE INTO evidence VALUES(?,?)",(cid,did))
        insert(db,"deduction",line=l["id"],amount=fmt(n),reason=note,source=did,reviewer=u["id"],status="Proposed")
    elif action in {"Approve deduction","Decline deduction"}:
        sign(u); require(open_stage,"This record is closed.")
        d=one(db,"SELECT d.*,l.gross FROM deduction d JOIN line l ON l.id=d.line WHERE d.id=? AND l.claim=? AND d.status='Proposed'",(p["deduction"],cid))
        if action=="Approve deduction":
            prior=sum((Decimal(x[0]) for x in db.execute("SELECT amount FROM deduction WHERE line=? AND status='Approved'",(d["line"],))),Decimal(0))
            require(prior+Decimal(d["amount"])<=Decimal(d["gross"]),"Approved deductions would exceed this line.")
        db.execute("UPDATE deduction SET status=?,approver=?,decided=? WHERE id=?",("Approved" if action=="Approve deduction" else "Declined",u["id"],now(),d["id"]))
    elif action=="Record PCS confirmation":
        finance(u);require(open_stage and c["pcs"] and note and p.get("source"),"Attach the coordinator confirmation and enter its reference.")
        did=p["source"];allow_doc(db,u,did)
        db.execute("INSERT OR IGNORE INTO evidence VALUES(?,?)",(cid,did))
        note=f"PCS {c['pcs']} · Document {did} · "+note
    elif action in {"Verify","Approve","Hold","Reject","Resume","Confirm team"}:
        if action=="Confirm team":
            require(u["role"]=="PCS" and c["pcs"]==u["id"] and open_stage,"Only the assigned PCS can confirm an open claim.")
        else:
            finance(u); require(open_stage,"This record is closed.")
            if action=="Verify": require(c["stage"]=="Submitted","Submit or resume the record before verification.")
            if action=="Approve":
                if c["kind"] == "Expenses":
                    budget = db.execute("SELECT allocated FROM expense_budget WHERE claim=?", (cid,)).fetchone()
                    if budget:
                        require(all(line.get("review") for line in c["lines"]), "Review each expense line against the recorded allocation.")
                        require(Decimal(c["approved_net"]) <= Decimal(budget[0]), "Passing expenses exceed the sheet budget. Resolve the difference before approval.")
                require(all((line["review"] or {}).get("decision") not in {"On hold","Clarification requested"} for line in c["lines"]),"Resolve held or unclear lines before authorizing this submission.")
                require(Decimal(c["approved_net"])>0,"No positive amount remains to authorize.")
                sign(u); require(c["stage"]=="Verified","Accounts verification is required.")
                require(c["beneficiary"] and db.execute("SELECT 1 FROM mapping WHERE person=? AND beneficiary=?",(c["person"],c["beneficiary"])).fetchone(),"A verified employee–beneficiary mapping is required.")
                require(not any(d["status"]=="Proposed" for d in c["deduction_rows"]),"Decide each proposed deduction first.")
                if c["pcs"] and c["kind"] in {"Wages","Fooding"}:
                    confirmation=db.execute("SELECT max(id) FROM audit WHERE entity='claim' AND entity_id=? AND event IN ('Confirm team','Record PCS confirmation')",(cid,)).fetchone()[0]
                    amendment=db.execute("SELECT max(id) FROM audit WHERE entity='claim' AND entity_id=? AND event IN ('Payee','Correct amount','Approve deduction')",(cid,)).fetchone()[0]
                    require(confirmation and confirmation>(amendment or 0),"Record PCS confirmation for this wage or fooding submission after its last financial change.")
                require(not c["flags"] or note,"Explain how the flagged items were resolved.")
            if action in {"Hold","Reject"}: require(note,"Give the reason.")
            if action=="Resume": require(c["stage"]=="On hold","Only a held claim can be resumed.")
            stage={"Verify":"Verified","Approve":"Approved","Hold":"On hold","Reject":"Rejected","Resume":"Submitted"}[action]
            db.execute("UPDATE claim SET stage=? WHERE id=?",(stage,cid))
    else: raise ValueError("Unknown action.")
    if action in {"Review line","Payee","Propose deduction","Evidence","Approve deduction","Decline deduction","Correct amount"} and c["stage"]=="Verified":
        db.execute("UPDATE claim SET stage='Submitted' WHERE id=?",(cid,))
    db.execute("UPDATE claim SET version=version+1 WHERE id=?",(cid,))
    audit(db,u["id"],action,"claim",cid,note)
    return cid

def record_payment(db,u,p):
    finance(u)
    typ=p.get("type"); require(typ in {"Advance issued","Company QR","Bank payment","Employee paid"},"Choose a payment type.")
    ref="".join(clean(p.get("ref")).upper().split()) or "INT-"+secrets.token_hex(8).upper(); require(len(ref)>=3,"Enter a unique bank, voucher or QR reference.")
    who=p["person"]; when=day(p["date"]); n=amount(p["amount"],True)
    desc=clean(p.get("purpose")); require(desc,"Enter the payment purpose.")
    ben=p.get("beneficiary") or None
    if typ in {"Advance issued","Bank payment"}:
        require(ben and db.execute("SELECT 1 FROM mapping WHERE person=? AND beneficiary=?",(who,ben)).fetchone(),"Verify the employee–beneficiary mapping first.")
    did=p.get("source") or None
    locator=clean(p.get("source_locator"))
    if did:
        document=allow_doc(db,u,did)
        require(not db.execute("SELECT 1 FROM payment p JOIN document d ON d.id=p.source WHERE d.digest=? AND (p.source_locator=? COLLATE NOCASE OR p.source_locator='' OR ?='')",(document["digest"],locator,locator)).fetchone(),"This payment evidence is already recorded. Select the existing transaction, or identify distinct source lines for separate payments.")
    from datetime import timedelta
    due=(day(p["due"]) if p.get("due") else (date.fromisoformat(when)+timedelta(days=7)).isoformat()) if typ=="Advance issued" else None
    require(due is None or due>=when,"Due date precedes payment.")
    ident=insert(db,"payment",type=typ,person=who,beneficiary=ben,amount=fmt(n),date=when,ref=ref,purpose=desc,due=due,source=did,source_locator=locator,author=u["id"])
    if p.get("claim"): allocate(db,u,dict(payment=ident,claim=p["claim"],amount=fmt(n)))
    audit(db,u["id"],"Recorded "+typ.lower(),"payment",ident,ref)
    return ident

def unused(db,pm):
    assigned=sum((Decimal(r[0]) for r in db.execute("SELECT a.amount FROM allocation a JOIN claim c ON c.id=a.claim WHERE a.payment=? AND c.kind!='Advances'",(pm["id"],))),Decimal(0))
    return Decimal(pm["amount"])-assigned

def check_wage_payment(db, cid):
    # Older workspaces can contain a claim and a direct transfer for the same payee.
    paid = db.execute("""SELECT w.comparison FROM wage_comparison_payee y
                         JOIN wage_payment w ON w.payee=y.id
                         WHERE y.claim=? AND w.reversed IS NULL LIMIT 1""", (cid,)).fetchone()
    if paid:
        raise ValueError(f"FL-{int(cid):05d} already has a direct wage payment on WC-{paid[0]:05d}. Review Payment checks.")


def allocate(db,u,p):
    finance(u)
    c=detail(db,u,p["claim"]); pm=one(db,"SELECT * FROM payment WHERE id=?",(p["payment"],))
    require(c["stage"]=="Approved","Approve the claim before allocating a payment.")
    if c["kind"]=="Wages": check_wage_payment(db,c["id"])
    require(pm["person"]==c["person"] and pm["type"]!="Employee paid","Only a matching company payment can reduce a payable.")
    if pm["type"]=="Bank payment" or c["kind"]=="Advances":
        require(pm["beneficiary"]==c["beneficiary"],"The beneficiary must match the approved request.")
    if c["kind"]=="Advances":
        require(pm["type"]=="Advance issued","An advance request requires an issued advance.")
        require(not db.execute("SELECT 1 FROM allocation a JOIN claim c ON c.id=a.claim WHERE a.payment=? AND c.kind='Advances'",(pm["id"],)).fetchone(),"This advance already has an issuance request.")
    n=amount(p["amount"],True)
    room=Decimal(pm["amount"]) if c["kind"]=="Advances" else unused(db,pm)
    excess=n>Decimal(c["balance"])
    require(n<=room,"Allocation exceeds the available payment.")
    if p.get("confirm_recovery") is True:require(excess,"A recovery requires an evidenced excess above the remaining balance.")
    if excess:
        require(p.get("confirm_recovery") is True and c["kind"] in {"Expenses","Wages","Fooding"},"Allocation exceeds the claim balance.")
        sign(u)
        require(clean(p.get("note")) and p.get("source"),"Provide the reason and evidence for a confirmed overpayment.")
        allow_doc(db,u,p["source"])
        db.execute("INSERT OR IGNORE INTO evidence VALUES(?,?)",(c["id"],p["source"]))
        audit(db,u["id"],"Confirmed excess payment","claim",c["id"],f"{pm['ref']} · document {p['source']} · "+clean(p["note"]))
    db.execute("INSERT INTO allocation VALUES(?,?,?)",(pm["id"],c["id"],fmt(n)))
    if excess: db.execute("UPDATE claim SET stage='Recovery due' WHERE id=?",(c["id"],))
    elif n==Decimal(c["balance"]): db.execute("UPDATE claim SET stage='Paid' WHERE id=?",(c["id"],))
    db.execute("UPDATE claim SET version=version+1 WHERE id=?",(c["id"],))
    audit(db,u["id"],"Allocated payment","claim",c["id"],pm["ref"]+" · "+fmt(n))
    return c["id"]

