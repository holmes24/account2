"""Read-only registers, dashboard metrics, audit log and report exports.

Claimed, approved, allocated and paid amounts are always reported separately. Nothing
here changes data.
"""
import io
import json
from datetime import date
from decimal import Decimal

from database import FINANCE, balances, fmt, one, require, rows

READERS = FINANCE | {"Auditor"}


def reader(u):
    require(u["role"] in READERS, "An Accounts, Signatory or Auditor login is required.")


def _today():
    return date.today().isoformat()


def _in(value, start, end):
    return (not start or (value or "") >= start) and (not end or (value or "")[:10] <= end)


# ---------------------------------------------------------------------------
# Advances
# ---------------------------------------------------------------------------

def advance_register(db, u, start="", end="", ulb="", person=""):
    reader(u)
    today = _today()
    out = []
    for p in rows(db, "SELECT p.*,e.name employee,e.ulb FROM payment p JOIN person e ON e.id=p.person WHERE p.type='Advance issued' ORDER BY p.date DESC,p.id DESC"):
        if not _in(p["date"], start, end) or (ulb and p["ulb"] != ulb) or (person and str(p["person"]) != str(person)):
            continue
        settled = sum((Decimal(a["amount"]) for a in rows(db, "SELECT a.amount FROM allocation a JOIN claim c ON c.id=a.claim WHERE a.payment=? AND c.kind!='Advances'", (p["id"],))), Decimal(0))
        outstanding = Decimal(p["amount"]) - settled
        request = db.execute("SELECT c.id,c.title FROM allocation a JOIN claim c ON c.id=a.claim WHERE a.payment=? AND c.kind='Advances'", (p["id"],)).fetchone()
        submitted = db.execute("SELECT min(h.submitted) FROM claim c JOIN sheet_header h ON h.claim=c.id WHERE c.person=? AND c.kind='Expenses' AND h.submitted>=? AND c.stage!='Rejected'",
                               (p["person"], p["date"])).fetchone()[0]
        if outstanding <= 0:
            status = "Settled"
        elif submitted:
            status = "Expenses submitted, awaiting settlement"
        elif p["due"] and p["due"] < today:
            status = f"Overdue {(date.fromisoformat(today) - date.fromisoformat(p['due'])).days} day(s)"
        else:
            status = f"Expenses due {p['due']}" if p["due"] else "Open"
        out.append(dict(payment=p["id"], ref=p["ref"], person=p["person"], employee=p["employee"], ulb=p["ulb"], issued=p["date"],
                        amount=p["amount"], settled=fmt(settled), outstanding=fmt(outstanding), due=p["due"], expense_submitted=submitted,
                        request=request["id"] if request else None, status=status,
                        overdue=bool(outstanding > 0 and not submitted and p["due"] and p["due"] < today)))
    requests = []
    for c in rows(db, "SELECT c.*,e.name employee FROM claim c JOIN person e ON e.id=c.person WHERE c.kind='Advances' ORDER BY c.id DESC"):
        if not _in(c["start"], start, end) or (ulb and c["ulb"] != ulb) or (person and str(c["person"]) != str(person)):
            continue
        b = balances(db, c["id"])
        issued = db.execute("SELECT p.ref,p.date FROM allocation a JOIN payment p ON p.id=a.payment WHERE a.claim=? AND p.type='Advance issued'", (c["id"],)).fetchone()
        requests.append(dict(claim=c["id"], employee=c["employee"], ulb=c["ulb"], title=c["title"], stage=c["stage"], requested=b["gross"],
                             approved=b["approved_net"] if c["stage"] in {"Approved", "Paid"} else None,
                             issued_ref=issued["ref"] if issued else None, issued_on=issued["date"] if issued else None))
    return dict(advances=out, requests=requests,
                totals=dict(issued=fmt(sum((Decimal(a["amount"]) for a in out), Decimal(0))),
                            outstanding=fmt(sum((Decimal(a["outstanding"]) for a in out), Decimal(0))),
                            overdue=sum(1 for a in out if a["overdue"])))


# ---------------------------------------------------------------------------
# Payments and reconciliation
# ---------------------------------------------------------------------------

def payment_register(db, u, start="", end="", ulb="", person=""):
    reader(u)
    out = []
    for p in rows(db, "SELECT p.*,e.name employee,e.ulb,a.name recorded_by FROM payment p JOIN person e ON e.id=p.person LEFT JOIN person a ON a.id=p.author ORDER BY p.date DESC,p.id DESC"):
        if not _in(p["date"], start, end) or (ulb and p["ulb"] != ulb) or (person and str(p["person"]) != str(person)):
            continue
        allocations = rows(db, "SELECT a.claim,a.amount,c.kind,c.title FROM allocation a JOIN claim c ON c.id=a.claim WHERE a.payment=?", (p["id"],))
        used = sum((Decimal(a["amount"]) for a in allocations if a["kind"] != "Advances"), Decimal(0))
        if p["type"] == "Employee paid":
            status = "Employee-paid evidence (not a company payment)"
        elif used == 0:
            status = "Unallocated"
        elif used < Decimal(p["amount"]):
            status = "Partially allocated"
        else:
            status = "Fully allocated"
        out.append(dict(id=p["id"], date=p["date"], ref=p["ref"], type=p["type"], employee=p["employee"], ulb=p["ulb"], amount=p["amount"],
                        allocated=fmt(used), unallocated=fmt(Decimal(p["amount"]) - used) if p["type"] != "Employee paid" else "0",
                        status=status, purpose=p["purpose"], evidence=p["source"], recorded_by=p["recorded_by"], allocations=allocations))
    return out


def payables(db, u, ulb="", person=""):
    reader(u)
    out = []
    for c in rows(db, "SELECT c.*,e.name employee FROM claim c JOIN person e ON e.id=c.person WHERE c.stage IN ('Approved','Recovery due') AND c.kind!='Advances' ORDER BY c.id"):
        if (ulb and c["ulb"] != ulb) or (person and str(c["person"]) != str(person)):
            continue
        b = balances(db, c["id"])
        if Decimal(b["balance"]) == 0:
            continue
        out.append(dict(claim=c["id"], kind=c["kind"], employee=c["employee"], ulb=c["ulb"], period=f"{c['start']} to {c['end']}", stage=c["stage"],
                        claimed=b["gross"], approved_deductions=b["deductions"], approved=b["approved_net"], hold=b["hold_amount"],
                        advance_adjusted=b["advances"], company_paid=fmt(Decimal(b["qr"]) + Decimal(b["direct"])), remaining=b["payable"], recoverable=b["recoverable"]))
    return out


# ---------------------------------------------------------------------------
# Dashboard
# ---------------------------------------------------------------------------

def dashboard(db, u, start="", end="", ulb=""):
    reader(u)
    claims = [c for c in rows(db, "SELECT * FROM claim") if (not ulb or c["ulb"] == ulb) and _in(c["end"], start, None) and _in(c["start"], None, end)]
    by_stage = {}
    for c in claims:
        by_stage.setdefault(c["stage"], []).append(c)
    pending_amount = lambda cs: fmt(sum((Decimal(balances(db, c["id"])["gross"]) for c in cs), Decimal(0)))
    approved = [c for c in by_stage.get("Approved", []) if c["kind"] != "Advances"]
    approved_payable = fmt(sum((Decimal(balances(db, c["id"])["payable"]) for c in approved), Decimal(0)))
    pay = [p for p in rows(db, "SELECT p.amount,p.date,e.ulb,'Payment register' AS source FROM payment p JOIN person e ON e.id=p.person WHERE p.type!='Employee paid'") if (not ulb or p["ulb"] == ulb) and _in(p["date"], start, end)]
    # Wage payees and field supervisor sheets are paid outside the claim register; count them too
    # so the overview matches what the Wages and Expenses pages show as paid.
    def _tbl(name):
        return db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (name,)).fetchone() is not None
    extra_pay = []
    if _tbl("wage_payment"):
        extra_pay += [p for p in rows(db, "SELECT w.amount,w.paid_on date,c.ulb,'Wage sheets' AS source FROM wage_payment w JOIN wage_comparison c ON c.id=w.comparison WHERE w.reversed IS NULL")
                      if (not ulb or p["ulb"] == ulb) and _in(p["date"], start, end)]
    if _tbl("fs_payment"):
        extra_pay += [p for p in rows(db, "SELECT w.amount,w.paid_on date,e.ulb,'Supervisor expense sheets' AS source FROM fs_payment w JOIN fs_expense_sheet e ON e.id=w.sheet WHERE w.reversed IS NULL")
                      if (not ulb or p["ulb"] == ulb) and _in(p["date"], start, end)]
    pay = pay + extra_pay
    source_totals = {}
    for payment in pay:
        source = payment["source"]
        source_totals[source] = source_totals.get(source, Decimal(0)) + Decimal(payment["amount"])
    paid_total = fmt(sum(source_totals.values(), Decimal(0)))
    extra_payable = Decimal(0)
    fs_waiting = 0
    if _tbl("wage_payment"):
        for c in rows(db, "SELECT id,ulb,period_from,period_to FROM wage_comparison WHERE status='Approved'"):
            if (ulb and c["ulb"] != ulb) or not (_in(c["period_to"], start, None) and _in(c["period_from"], None, end)):
                continue
            owed = sum((Decimal(r[0]) for r in db.execute("SELECT p.amount FROM wage_comparison_payee p JOIN wage_comparison_line l ON l.id=p.line WHERE l.comparison=?", (c["id"],))), Decimal(0))
            paid = sum((Decimal(r[0]) for r in db.execute("SELECT amount FROM wage_payment WHERE comparison=? AND reversed IS NULL", (c["id"],))), Decimal(0))
            extra_payable += max(owed - paid, Decimal(0))
    if _tbl("fs_payment"):
        for e in rows(db, "SELECT id,ulb,status,approved_amount,period_start,period_end FROM fs_expense_sheet WHERE status IN ('Approved','Submitted')"):
            if (ulb and e["ulb"] != ulb) or not (_in(e["period_end"], start, None) and _in(e["period_start"], None, end)):
                continue
            if e["status"] == "Submitted":
                fs_waiting += 1
                continue
            paid = sum((Decimal(r[0]) for r in db.execute("SELECT amount FROM fs_payment WHERE sheet=? AND reversed IS NULL", (e["id"],))), Decimal(0))
            extra_payable += max(Decimal(str(e["approved_amount"] or 0)) - paid, Decimal(0))
    approved_payable = fmt(Decimal(approved_payable) + extra_payable)
    register = payment_register(db, u, start, end, ulb)
    unallocated = [p for p in register if p["status"] in {"Unallocated", "Partially allocated"} and p["type"] != "Advance issued"]
    advances = advance_register(db, u, "", "", ulb)
    docs_pending = db.execute("SELECT count(*) FROM document d LEFT JOIN document_meta m ON m.document=d.id WHERE d.channel NOT LIKE 'Generated%' AND d.channel!='Supervisor link' AND (m.status IS NULL OR m.status!='Verified')").fetchone()[0]
    unverified = [c for c in claims if c["kind"] == "Expenses" and c["stage"] in {"Submitted", "On hold"}]
    comparisons = [c for c in rows(db, "SELECT * FROM wage_comparison") if (not ulb or c["ulb"] == ulb) and _in(c["period_to"], start, None) and _in(c["period_from"], None, end)]
    rosters = rows(db, "SELECT * FROM fooding_roster WHERE status IN ('Pending coordinator review','Coordinator confirmed')")
    pending_pcs = sum(1 for c in comparisons if c["status"] == "Submitted" and c["pcs"]) + sum(1 for r in rosters if r["status"] == "Pending coordinator review")
    pending_sign = (sum(1 for c in comparisons if (c["status"] == "Coordinator confirmed") or (c["status"] == "Submitted" and not c["pcs"]))
                    + sum(1 for r in rosters if r["status"] == "Coordinator confirmed") + len(by_stage.get("Verified", []))
                    + db.execute("SELECT count(*) FROM deduction WHERE status='Proposed'").fetchone()[0] + fs_waiting)
    sync_failures = db.execute("SELECT count(*) FROM scanify_job AS job WHERE status IN ('Failed','Partially failed') AND id>(SELECT coalesce(max(id),0) FROM scanify_job WHERE status='Succeeded' AND kind=job.kind)").fetchone()[0]
    week = {}
    for p in pay:
        d = date.fromisoformat(p["date"])
        monday = date.fromordinal(d.toordinal() - d.weekday()).isoformat()
        week.setdefault(monday, Decimal(0))
        week[monday] += Decimal(p["amount"])
    exceptions = []
    for a in advances["advances"]:
        if a["overdue"]:
            exceptions.append(dict(kind="Overdue advance", text=f"{a['employee']}: {a['ref']} expenses were due {a['due']}", link=f"payment:{a['payment']}"))
    for c in comparisons:
        if c["status"] == "Draft" and c["blocking"]:
            n = c["blocking"]
            exceptions.append(dict(kind="Wage sheet needs fixing", text=f"{c['wage_type']} draft for {c['ulb']} has {n} problem{'s' if n != 1 else ''} to fix before it can be sent", link=f"wage_comparison:{c['id']}"))
    for c in by_stage.get("Recovery due", []):
        exceptions.append(dict(kind="Recovery due", text=f"FL-{c['id']:05d} {c['title']}", link=f"claim:{c['id']}"))
    recent = rows(db, "SELECT a.event,a.entity,a.entity_id,a.time,p.name FROM audit a LEFT JOIN person p ON p.id=a.actor ORDER BY a.id DESC LIMIT 12")
    return dict(
        metrics=[
            dict(key="documents", label="Documents awaiting review", value=docs_pending, kind="count"),
            dict(key="unverified_expenses", label="Unverified expenses", value=len(unverified), amount=pending_amount(unverified), kind="count"),
            dict(key="pending_wage", label="Wage sheets not yet approved", value=sum(1 for c in comparisons if c["status"] in {"Draft", "Submitted", "Coordinator confirmed"}), kind="count"),
            dict(key="pending_pcs", label="Waiting for PC confirmation", value=pending_pcs, kind="count"),
            dict(key="pending_sign", label="Waiting for Signatory approval", value=pending_sign, kind="count"),
            dict(key="approved_payable", label="Approved, not yet paid", value=approved_payable, kind="money"),
            dict(key="paid", label="Paid (recorded payments)", value=paid_total, kind="money"),
            dict(key="advances", label="Outstanding advances", value=advances["totals"]["outstanding"], kind="money"),
            dict(key="overdue", label="Advances overdue for bills", value=advances["totals"]["overdue"], kind="count"),
            dict(key="unallocated", label="Payments not matched to a claim", value=len(unallocated), amount=fmt(sum((Decimal(p["unallocated"]) for p in unallocated), Decimal(0))), kind="count"),
            dict(key="sync_failures", label="Scanify fetches that failed", value=sync_failures, kind="count"),
        ],
        payment_sources=[dict(label=k, amount=fmt(v)) for k, v in sorted(source_totals.items())],
        weekly_payments=[dict(week=k, amount=fmt(v)) for k, v in sorted(week.items())[-8:]],
        exceptions=exceptions[:30], recent=recent,
        note="Each box is a separate figure: waiting, approved and paid amounts are never added together. Click a box to open that work.")


# ---------------------------------------------------------------------------
# Audit log
# ---------------------------------------------------------------------------

def audit_log(db, u, entity="", actor="", start="", end="", search="", limit=500):
    reader(u)
    sql = "SELECT a.id,a.time,a.event,a.entity,a.entity_id,a.detail,p.name actor FROM audit a LEFT JOIN person p ON p.id=a.actor"
    where, args = [], []
    if entity:
        where.append("a.entity=?"); args.append(entity)
    if actor:
        where.append("a.actor=?"); args.append(actor)
    if start:
        where.append("a.time>=?"); args.append(start)
    if end:
        where.append("substr(a.time,1,10)<=?"); args.append(end)
    if search:
        where.append("(a.event LIKE ? OR a.detail LIKE ?)"); args += [f"%{search}%"] * 2
    return rows(db, sql + (" WHERE " + " AND ".join(where) if where else "") + " ORDER BY a.id DESC LIMIT ?", (*args, min(int(limit), 5000)))


# ---------------------------------------------------------------------------
# Reports
# ---------------------------------------------------------------------------

def _claims(db, kind, f):
    out = []
    for c in rows(db, "SELECT c.*,e.name employee,k.name coordinator FROM claim c JOIN person e ON e.id=c.person LEFT JOIN person k ON k.id=c.pcs WHERE c.kind=? ORDER BY c.start,c.id", (kind,)):
        if (f["ulb"] and c["ulb"] != f["ulb"]) or (f["person"] and str(c["person"]) != f["person"]) or (f["pcs"] and str(c["pcs"]) != f["pcs"]):
            continue
        if not (_in(c["end"], f["start"], None) and _in(c["start"], None, f["end"])) or (f["status"] and c["stage"] != f["status"]):
            continue
        out.append(c)
    return out


def report(db, u, name, f):
    reader(u)
    f = {k: str(f.get(k) or "") for k in ("ulb", "person", "pcs", "start", "end", "status")}
    if name == "ulb-wage-summary":
        data = [c for c in rows(db, "SELECT * FROM wage_comparison ORDER BY ulb,period_from") if (not f["ulb"] or c["ulb"] == f["ulb"]) and (not f["status"] or c["status"] == f["status"]) and _in(c["period_to"], f["start"], None) and _in(c["period_from"], None, f["end"])]
        return "ULB-wise wage summary", ["Comparison", "ULB", "From", "To", "Type", "Unique plates", "Workers", "Proposed wages", "Status"], \
            [[f"WC-{c['id']:05d}", c["ulb"], c["period_from"], c["period_to"], c["wage_type"], c["unique_plates"], c["workers"], c["total"], c["status"]] for c in data]
    if name in {"employee-wage-report", "fe-wage-register"}:
        sql = "SELECT w.id,w.ulb,w.period_from,w.period_to,w.wage_type,w.status,l.label,l.basis,p.name,p.units,p.rate,p.amount,p.claim,p.person FROM wage_comparison_payee p JOIN wage_comparison_line l ON l.id=p.line JOIN wage_comparison w ON w.id=l.comparison ORDER BY p.name,w.period_from"
        data = [r for r in rows(db, sql) if (not f["ulb"] or r["ulb"] == f["ulb"]) and (not f["person"] or str(r["person"]) == f["person"]) and (not f["status"] or r["status"] == f["status"])
                and _in(r["period_to"], f["start"], None) and _in(r["period_from"], None, f["end"]) and (name != "fe-wage-register" or r["wage_type"] == "FE wages")]
        return ("FE wage register" if name == "fe-wage-register" else "Employee-wise wage report"), ["Payee", "Comparison", "ULB", "From", "To", "Type", "Worker / Team", "Basis", "Units", "Rate", "Amount", "Status", "Claim"], \
            [[r["name"], f"WC-{r['id']:05d}", r["ulb"], r["period_from"], r["period_to"], r["wage_type"], r["label"], r["basis"], r["units"], r["rate"], r["amount"], r["status"], r["claim"] or ""] for r in data]
    if name == "field-vs-scanify":
        sql = "SELECT w.id,w.ulb,w.period_from,w.period_to,w.status,l.* FROM wage_comparison_line l JOIN wage_comparison w ON w.id=l.comparison ORDER BY w.id,l.position"
        out = []
        for r in rows(db, sql):
            if (f["ulb"] and r["ulb"] != f["ulb"]) or not (_in(r["period_to"], f["start"], None) and _in(r["period_from"], None, f["end"])):
                continue
            out.append([f"WC-{r['comparison']:05d}", r["ulb"], r["period_from"], r["label"], r["qr_emp_id"] or ""] +
                       [f"{r['field_' + c]}/{r['acct_' + c]}/{r['accepted_' + c]}" for c in "hsldm"] + [r["accepted_total"], r["proposed"], r["status"]])
        return "Field versus Scanify comparison", ["Comparison", "ULB", "From", "Worker / Team", "Scanify ID", "H field/acct/accepted", "S", "L", "D", "M", "Accepted plates", "Proposed", "Status"], out
    if name == "fe-work-summary":
        from scanify import fe_summary
        out = []
        for s in rows(db, "SELECT s.*,u.name ulb_name FROM scanify_snapshot s LEFT JOIN scanify_ulb u ON u.app_id=s.app_id WHERE s.kind='fe_work' AND s.status='Current' ORDER BY s.from_date"):
            if (f["ulb"] and f["ulb"] not in {s["ulb_name"], s["app_id"]}) or not (_in(s["to_date"], f["start"], None) and _in(s["from_date"], None, f["end"])):
                continue
            for r in fe_summary(rows(db, "SELECT * FROM scanify_fe_work WHERE snapshot=?", (s["id"],))):
                out.append([s["id"], s["ulb_name"] or s["app_id"], s["from_date"], s["to_date"], r["emp_code"], r["emp_name"], r["emp_type"], r["days"], r["total"], r["issues"]])
        return "FE work summary (Total meaning unconfirmed)", ["Snapshot", "ULB", "From", "To", "EmpCode", "EmpName", "EmpType", "Days with records", "Period Total", "Rows needing review"], out
    if name in {"expense-register", "category-expense-summary", "deduction-report"}:
        claims = _claims(db, "Expenses", f)
        ids = {c["id"]: c for c in claims}
        lines = [l for l in rows(db, "SELECT * FROM line ORDER BY date,id") if l["claim"] in ids]
        if name == "expense-register":
            out = []
            for l in lines:
                c = ids[l["claim"]]
                deds = rows(db, "SELECT amount,status FROM deduction WHERE line=?", (l["id"],))
                proposed = fmt(sum((Decimal(d["amount"]) for d in deds if d["status"] == "Proposed"), Decimal(0)))
                approved = fmt(sum((Decimal(d["amount"]) for d in deds if d["status"] == "Approved"), Decimal(0)))
                out.append([f"FL-{c['id']:05d}", c["employee"], c["ulb"], c["coordinator"] or "", l["date"], l["category"], l["description"], l["gross"], l["allowed"] or "", proposed, approved, c["stage"]])
            return "Expense register", ["Claim", "Employee", "ULB", "Coordinator", "Date", "Category", "Description", "Claimed", "Rate-card allowance", "Proposed deduction", "Approved deduction", "Status"], out
        if name == "category-expense-summary":
            totals = {}
            for l in lines:
                t = totals.setdefault(l["category"], [Decimal(0), Decimal(0), 0])
                t[0] += Decimal(l["gross"])
                t[1] += sum((Decimal(d[0]) for d in db.execute("SELECT amount FROM deduction WHERE line=? AND status='Approved'", (l["id"],))), Decimal(0))
                t[2] += 1
            return "Category-wise expense summary", ["Category", "Lines", "Claimed", "Approved deductions", "Net of approved deductions"], \
                [[k, v[2], fmt(v[0]), fmt(v[1]), fmt(v[0] - v[1])] for k, v in sorted(totals.items())]
        out = []
        for d in rows(db, "SELECT d.*,l.claim,l.category,l.date,r.name reviewer,a.name approver FROM deduction d JOIN line l ON l.id=d.line LEFT JOIN person r ON r.id=d.reviewer LEFT JOIN person a ON a.id=d.approver ORDER BY d.id"):
            if d["claim"] in ids and (not f["status"] or True):
                c = ids[d["claim"]]
                out.append([f"FL-{c['id']:05d}", c["employee"], c["ulb"], d["date"], d["category"], d["amount"], d["status"], d["reason"], d["reviewer"], d["approver"] or "", d["decided"] or ""])
        return "Deduction report", ["Claim", "Employee", "ULB", "Line date", "Category", "Amount", "Status", "Reason", "Proposed by", "Decided by", "Decided"], out
    if name == "fooding-roster-report":
        out = []
        for r in rows(db, "SELECT f.*,e.name employee,k.name coordinator FROM fooding_roster f JOIN person e ON e.id=f.person LEFT JOIN person k ON k.id=f.pcs ORDER BY f.week_start,e.name"):
            if (f["ulb"] and r["ulb"] != f["ulb"]) or (f["person"] and str(r["person"]) != f["person"]) or (f["pcs"] and str(r["pcs"]) != f["pcs"]) or (f["status"] and r["status"] != f["status"]) or not _in(r["week_start"], f["start"], f["end"]):
                continue
            days = json.loads(r["payload"])["days"]
            counts = [sum(d[m] for d in days) for m in ("breakfast", "lunch", "dinner")]
            out.append([r["week_start"], r["week_end"], r["employee"], r["ulb"], r["coordinator"] or "", *counts, r["gross"], r["adjustment"], r["payable"], r["status"]])
        return "Weekly fooding roster report", ["Week start", "Week end", "Worker", "ULB", "Coordinator", "Breakfasts", "Lunches", "Dinners", "Gross", "Prior-week adjustment", "Proposed amount", "Status (not payment)"], out
    if name in {"advance-register", "outstanding-advances"}:
        reg = advance_register(db, u, f["start"], f["end"], f["ulb"], f["person"])
        data = reg["advances"] if name == "advance-register" else [a for a in reg["advances"] if Decimal(a["outstanding"]) > 0]
        return ("Advance register" if name == "advance-register" else "Outstanding advances"), ["Reference", "Employee", "ULB", "Issued", "Amount", "Settled", "Outstanding", "Expenses due", "Expenses submitted", "Status"], \
            [[a["ref"], a["employee"], a["ulb"], a["issued"], a["amount"], a["settled"], a["outstanding"], a["due"] or "", a["expense_submitted"] or "", a["status"]] for a in data]
    if name in {"supervisor-advances-by-pc", "supervisor-advances"}:
        import supervisor_settlement as ss
        items = [a for a in ss.advances(db, u, open_only=True)
                 if (not f["ulb"] or a["ulb"] == f["ulb"]) and _in(a["date"], f["start"], f["end"])]
        if name == "supervisor-advances":
            return "Field supervisor advances still to adjust", ["PC", "Field supervisor", "Code", "ULB", "Given on", "Amount", "Taken off sheets", "Returned", "Still to adjust", "Reference"],                 [[a["pc_name"] or "No PC", a["supervisor_name"], a["supervisor_code"], a["ulb"], a["date"], a["amount"], a["adjusted"], a["recovered"], a["outstanding"], a["reference"]]
                 for a in sorted(items, key=lambda x: ((x["pc_name"] or "~").lower(), x["supervisor_name"].lower(), x["date"]))]
        by = {}
        for a in items:
            g = by.setdefault(a["pc_name"] or "No PC", dict(sups=set(), n=0, given=Decimal(0), left=Decimal(0), oldest=a["date"]))
            g["sups"].add(a["supervisor"]); g["n"] += 1
            g["given"] += Decimal(a["amount"]); g["left"] += Decimal(a["outstanding"]); g["oldest"] = min(g["oldest"], a["date"])
        out = [[pc, len(g["sups"]), g["n"], fmt(g["given"]), fmt(g["left"]), g["oldest"]] for pc, g in sorted(by.items(), key=lambda x: -x[1]["left"])]
        if out:
            out.append(["Total", sum(r[1] for r in out), sum(r[2] for r in out), fmt(sum((Decimal(r[3]) for r in out), Decimal(0))), fmt(sum((Decimal(r[4]) for r in out), Decimal(0))), ""])
        return "Field supervisor advances still to adjust, by PC", ["PC", "Supervisors", "Advances", "Amount given", "Still to adjust", "Oldest advance given on"], out
    if name in {"payment-register", "allocation-report"}:
        reg = payment_register(db, u, f["start"], f["end"], f["ulb"], f["person"])
        if name == "payment-register":
            return "Actual payment register", ["Date", "Reference", "Type", "Payee", "ULB", "Amount", "Allocated", "Unallocated", "Status", "Purpose", "Recorded by"], \
                [[p["date"], p["ref"], p["type"], p["employee"], p["ulb"], p["amount"], p["allocated"], p["unallocated"], p["status"], p["purpose"], p["recorded_by"] or ""] for p in reg]
        return "Payment allocation report", ["Payment reference", "Date", "Payee", "Claim", "Register", "Description", "Allocated amount"], \
            [[p["ref"], p["date"], p["employee"], f"FL-{a['claim']:05d}", a["kind"], a["title"], a["amount"]] for p in reg for a in p["allocations"]]
    if name == "outstanding-payables":
        data = payables(db, u, f["ulb"], f["person"])
        return "Outstanding payable report", ["Claim", "Register", "Employee", "ULB", "Period", "Status", "Claimed", "Approved deductions", "Approved amount", "Hold", "Advance adjusted", "Company paid", "Remaining payable", "Recoverable"], \
            [[f"FL-{c['claim']:05d}", c["kind"], c["employee"], c["ulb"], c["period"], c["stage"], c["claimed"], c["approved_deductions"], c["approved"], c["hold"], c["advance_adjusted"], c["company_paid"], c["remaining"], c["recoverable"]] for c in data]
    if name == "audit-exceptions":
        data = audit_log(db, u, start=f["start"], end=f["end"], limit=5000)
        keys = ("Hold", "Reject", "Decline", "Confirmed excess", "failed", "Revision", "Reopened", "Return", "Ended earlier", "changed", "Removed")
        return "Audit and exception report", ["Time", "Actor", "Event", "Record", "Detail"], \
            [[a["time"], a["actor"] or "", a["event"], f"{a['entity']} {a['entity_id'] or ''}", a["detail"]] for a in data if any(k.casefold() in a["event"].casefold() for k in keys)]
    raise ValueError("Unknown report.")


REPORTS = ["ulb-wage-summary", "employee-wage-report", "field-vs-scanify", "fe-work-summary", "fe-wage-register", "expense-register",
           "category-expense-summary", "deduction-report", "fooding-roster-report", "advance-register", "outstanding-advances",
           "supervisor-advances-by-pc", "supervisor-advances",
           "payment-register", "allocation-report", "outstanding-payables", "audit-exceptions"]


def export(title, headers, data, fmt_, filters):
    safe = lambda v: "'" + v if isinstance(v, str) and v.lstrip().startswith(("=", "+", "-", "@")) else v
    scope = "Filters: " + (", ".join(f"{k}={v}" for k, v in filters.items() if v) or "none") + f" · Generated {_today()} · Approval and payment status as recorded in FieldLedger."
    if fmt_ == "pdf":
        from pdf import table_pdf
        return table_pdf(title, [scope], headers, [["" if v is None else v for v in r] for r in data]), "application/pdf", "pdf"
    from openpyxl import Workbook
    from openpyxl.styles import Font, PatternFill
    book = Workbook()
    sheet = book.active
    sheet.title = title[:31]
    sheet.append([title])
    sheet.append([scope])
    sheet.append(headers)
    for cell in sheet[3]:
        cell.font = Font(bold=True, color="FFFFFF")
        cell.fill = PatternFill("solid", fgColor="1F3A5F")
    for r in data:
        sheet.append([safe(v) for v in r])
    sheet.freeze_panes = "A4"
    sheet.auto_filter.ref = f"A3:{sheet.cell(3, len(headers)).column_letter}{sheet.max_row}"
    out = io.BytesIO()
    book.save(out)
    return out.getvalue(), "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", "xlsx"
