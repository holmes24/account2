"""Review submitted expense sheets using their evidence, applicable rates and sheet allocation."""
from decimal import Decimal

import expense_policies as policies
from database import amount, audit, balances, clean, fmt, insert, now, one, require, rows
from worksheets import hydrate_lines

SCHEMA = """
CREATE TABLE IF NOT EXISTS expense_submission(
 claim INTEGER PRIMARY KEY REFERENCES claim, stated_total TEXT, contact TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS expense_budget(
 claim INTEGER PRIMARY KEY REFERENCES claim, allocated TEXT NOT NULL, reference TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS expense_audit_line(
 line INTEGER PRIMARY KEY REFERENCES line, verified_km TEXT, source INTEGER REFERENCES document,
 deduction INTEGER REFERENCES deduction);
"""


def reviewer(user):
    require(user["role"] in {"Auditor", "Accounts", "Signatory"}, "An expense reviewer login is required.")


def listing(db, user):
    reviewer(user)
    return rows(db, """SELECT c.id,c.title,c.ulb,c.start,c.end,c.stage,p.name employee,
        count(l.id) lines,count(r.line) reviewed FROM claim c JOIN person p ON p.id=c.person
        JOIN line l ON l.claim=c.id LEFT JOIN line_review r ON r.line=l.id
        WHERE c.kind='Expenses' GROUP BY c.id ORDER BY c.id DESC""")


def sheet(db, cid):
    return one(db, """SELECT c.*,p.name employee FROM claim c JOIN person p ON p.id=c.person
                      WHERE c.id=? AND c.kind='Expenses'""", (cid,))


def editable(db, user, cid, payload):
    reviewer(user)
    c = sheet(db, cid)
    require(c["stage"] in {"Submitted", "Verified", "On hold"}, "This sheet is closed.")
    require(user["id"] != c["person"], "Another reviewer must audit your own expenses.")
    require(str(c["version"]) == str(payload.get("version")), "The sheet changed. Reload it before saving.")
    return c


def record_change(db, user, cid, event, note):
    db.execute("""UPDATE claim SET version=version+1,
        stage=CASE WHEN stage='Verified' THEN 'Submitted' ELSE stage END WHERE id=?""", (cid,))
    audit(db, user["id"], event, "claim", cid, note)


def save_budget(db, user, cid, payload):
    editable(db, user, cid, payload)
    allocated = fmt(amount(payload.get("allocated")))
    reference = clean(payload.get("reference"))
    require(reference, "Enter the allocation reference for this sheet and work period.")
    db.execute("INSERT OR REPLACE INTO expense_budget VALUES(?,?,?)", (cid, allocated, reference))
    record_change(db, user, cid, "Recorded expense budget", f"Allocated Rs.{allocated} · {reference}")


def evidence(db, cid, did):
    return one(db, """SELECT d.* FROM document d JOIN evidence e ON e.doc=d.id
                     WHERE e.claim=? AND d.id=?""", (cid, did))


def detail(db, user, cid):
    reviewer(user)
    c = sheet(db, cid)
    c["lines"] = rows(db, """SELECT l.*,o.amount original_claimed,a.verified_km,a.source audit_source,
        a.deduction audit_deduction FROM line l LEFT JOIN original_line o ON o.line=l.id
        LEFT JOIN expense_audit_line a ON a.line=l.id WHERE l.claim=? ORDER BY l.date,l.id""", (cid,))
    hydrate_lines(db, c)
    for line in c["lines"]:
        line["deductions"] = rows(db, "SELECT id,amount,status FROM deduction WHERE line=? ORDER BY id", (line["id"],))
        line["check"] = check_line(db, c, line, line["verified_km"])
    c["budget"] = next(iter(rows(db, "SELECT allocated,reference FROM expense_budget WHERE claim=?", (cid,))), None)
    submitted = db.execute("SELECT stated_total,contact FROM expense_submission WHERE claim=?", (cid,)).fetchone()
    c["stated_total"] = submitted["stated_total"] if submitted else None
    c["contact"] = submitted["contact"] if submitted else ""
    original_total = sum((Decimal(line["original_claimed"] or line["gross"]) for line in c["lines"]), Decimal(0))
    c["original_total"] = fmt(original_total)
    c["stated_difference"] = (fmt(Decimal(c["stated_total"]) - original_total)
                             if c["stated_total"] is not None else None)
    c["evidence"] = rows(db, "SELECT d.id,d.name FROM document d JOIN evidence e ON d.id=e.doc WHERE e.claim=?", (cid,))
    c.update(balances(db, cid))
    pending = sum((Decimal(d["amount"]) for line in c["lines"]
                   if (line["review"] or {}).get("decision") not in {"Rejected","On hold","Clarification requested"}
                   for d in line["deductions"] if d["status"] == "Proposed"), Decimal(0))
    c["pending"] = fmt(pending)
    c["projected_passing"] = (fmt(Decimal(c["approved_net"]) - Decimal(c["hold_amount"]) - pending)
                              if c["stage"] not in {"On hold", "Rejected"} else "0")
    c["projected_balance"] = fmt(Decimal(c["projected_passing"]) - Decimal(c["allocated"]))
    if c["budget"]:
        c["budget"]["remaining"] = fmt(Decimal(c["budget"]["allocated"]) - Decimal(c["gross"]))
        c["budget"]["after_review"] = fmt(Decimal(c["budget"]["allocated"]) - Decimal(c["projected_passing"]))
    return c


def check_line(db, c, line, km):
    inputs = policies._line_input(db, c, line)
    # Supervisor-entered kilometres are evidence to check, not the auditor's measurement.
    inputs["verified_km"] = km
    if policies.rule_for(line["category"]) == "auto_band_chart" and km is None:
        inputs["claimed_km"] = None
    company_paid = str(inputs.get("payer") or "").casefold().startswith("company")
    if company_paid:
        inputs["payer"] = ""
    result = policies.evaluate(db, inputs)
    if result["policy"] is None and result["rule"] and result["eligible"] is None:
        result["issues"].append("A Signatory can confirm the dated rates under Expense limits.")
    if company_paid:
        result["issues"].append("Match the company payment in Payments. Its allocation offsets this sheet separately.")
    result["issues"] += policies.duplicate_bills(db, c["id"], line)
    result["issues"] += policies.overlaps(db, c, line, result["rule"])
    if result["rule"] == "water_bottle" and db.execute("""SELECT 1 FROM line l JOIN claim c ON c.id=l.claim
        WHERE c.person=? AND l.date=? AND l.id!=? AND lower(l.category) LIKE '%water%bottle%'
        AND c.stage!='Rejected'""", (c["person"], line["date"], line["id"])).fetchone():
        result["issues"].append("Another bottle entry covers the same person and day. Check the combined daily allowance.")
    return result


def review_line(db, user, cid, lid, payload, preview=False):
    c = editable(db, user, cid, payload)
    line = one(db, "SELECT * FROM line WHERE id=? AND claim=?", (lid, cid))
    c["lines"] = [line]
    hydrate_lines(db, c)
    km = payload.get("verified_km")
    km = fmt(amount(km)) if km not in ("", None) else None
    result = check_line(db, c, line, km)
    if preview:
        return result
    decision = payload.get("decision")
    require(decision in {"Accepted", "Clarification requested", "On hold", "Rejected"}, "Select the audit decision.")
    note = clean(payload.get("note"), 1000)
    require(note, "Record the evidence checked and the reason for your decision.")
    source = payload.get("source") or None
    if source:
        evidence(db, cid, source)
    prior = db.execute("SELECT deduction FROM expense_audit_line WHERE line=?", (lid,)).fetchone()
    old = prior[0] if prior else None
    if old:
        db.execute("UPDATE deduction SET status='Withdrawn' WHERE id=? AND status='Proposed'", (old,))
    new = None
    if decision == "Accepted":
        passing = amount(payload.get("passing"))
        gross = Decimal(line["gross"])
        committed = sum((Decimal(r[0]) for r in db.execute(
            "SELECT amount FROM deduction WHERE line=? AND status IN ('Approved','Proposed')", (lid,))), Decimal(0))
        require(passing <= gross-committed, "Passing amount exceeds the line after its existing deductions.")
        difference = gross-committed-passing
        if difference:
            require(source, "Select the sheet or evidence supporting this deduction.")
            new = insert(db, "deduction", line=lid, amount=fmt(difference), reason=note,
                         source=source, reviewer=user["id"], status="Proposed")
    db.execute("INSERT OR REPLACE INTO expense_audit_line VALUES(?,?,?,?)", (lid, km, source, new))
    db.execute("INSERT OR REPLACE INTO line_review VALUES(?,?,?,?,?)", (lid, decision, note, user["id"], now()))
    record_change(db, user, cid, "Audited expense line", f"Line {lid} · {decision} · {note} · "
                  f"passing {fmt(passing) if decision == 'Accepted' else 'pending or excluded'} · "
                  f"verified km {km or '—'} · evidence {source or '—'}")
    return {"ok": True}
