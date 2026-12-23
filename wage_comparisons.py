"""Wage comparison: field supervisor counts against a Scanify snapshot or an Accounts workbook.

Workflow: Draft -> Submitted -> (Coordinator confirmed) -> Approved.
* Each H/S/L/D/M category is compared separately; the accepted count is the lower one.
* A missing or unmapped count blocks submission. It is never treated as zero.
* Accounts rates are used. A supervisor's rate is recorded only to show the difference.
* Each payee's amount is rounded half-up to the nearest rupee separately.
* A team's accepted plates count once in the unique plate total, however many people are paid.
* Approval does not create a claim or a payment. Claims are created by a separate action.
"""
import json
import re
from decimal import Decimal, ROUND_HALF_UP

from accounts import allow_doc, finance, sign
from database import amount, audit, clean, day, fmt, insert, now, one, require, rows

SCHEMA = """
CREATE TABLE IF NOT EXISTS wage_comparison(
 id INTEGER PRIMARY KEY, ulb TEXT NOT NULL, app_id TEXT, period_from TEXT NOT NULL, period_to TEXT NOT NULL,
 wage_type TEXT NOT NULL, accounts_source TEXT NOT NULL, snapshot INTEGER REFERENCES scanify_snapshot,
 accounts_doc INTEGER REFERENCES document, field_doc INTEGER REFERENCES document, pcs INTEGER REFERENCES person,
 mapping TEXT NOT NULL DEFAULT '{}', status TEXT NOT NULL, unique_plates TEXT NOT NULL DEFAULT '0',
 workers INTEGER NOT NULL DEFAULT 0, total TEXT NOT NULL DEFAULT '0', field_total_amount TEXT, blocking INTEGER NOT NULL DEFAULT 0,
 note TEXT NOT NULL DEFAULT '', revises INTEGER REFERENCES wage_comparison,
 author INTEGER REFERENCES person, created TEXT NOT NULL, modified TEXT NOT NULL, version INTEGER NOT NULL DEFAULT 1,
 submitted_by INTEGER REFERENCES person, submitted TEXT, confirmed_by INTEGER REFERENCES person, confirmed TEXT,
 confirm_note TEXT NOT NULL DEFAULT '', approved_by INTEGER REFERENCES person, approved TEXT,
 approve_note TEXT NOT NULL DEFAULT '', closed_reason TEXT NOT NULL DEFAULT '');
CREATE INDEX IF NOT EXISTS ix_wage_comparison_period ON wage_comparison(ulb,period_from,status);
CREATE TABLE IF NOT EXISTS wage_comparison_line(
 id INTEGER PRIMARY KEY, comparison INTEGER NOT NULL REFERENCES wage_comparison, position INTEGER NOT NULL,
 label TEXT NOT NULL, role TEXT NOT NULL, basis TEXT NOT NULL, team_rate TEXT, qr_emp_id INTEGER, scanify_name TEXT NOT NULL DEFAULT '',
 actual_staff TEXT NOT NULL DEFAULT '', identity TEXT NOT NULL DEFAULT '[]', book_ref TEXT NOT NULL DEFAULT '',
 field_h INTEGER, field_s INTEGER, field_l INTEGER, field_d INTEGER, field_m INTEGER,
 acct_h INTEGER, acct_s INTEGER, acct_l INTEGER, acct_d INTEGER, acct_m INTEGER, acct_status TEXT NOT NULL,
 accepted_h INTEGER, accepted_s INTEGER, accepted_l INTEGER, accepted_d INTEGER, accepted_m INTEGER,
 accepted_total INTEGER, days TEXT, field_rate TEXT, field_amount TEXT, rate_source TEXT NOT NULL,
 proposed TEXT NOT NULL, difference TEXT, remarks TEXT NOT NULL DEFAULT '', explanation TEXT NOT NULL,
 issues TEXT NOT NULL DEFAULT '[]', UNIQUE(comparison,position));
CREATE INDEX IF NOT EXISTS ix_wc_worker ON wage_comparison_line(qr_emp_id,comparison);
CREATE INDEX IF NOT EXISTS ix_wc_period ON wage_comparison(app_id,wage_type,period_from,period_to);
CREATE TABLE IF NOT EXISTS wage_comparison_payee(
 id INTEGER PRIMARY KEY, line INTEGER NOT NULL REFERENCES wage_comparison_line, position INTEGER NOT NULL,
 name TEXT NOT NULL, person INTEGER REFERENCES person, beneficiary INTEGER REFERENCES beneficiary,
 rate TEXT NOT NULL, units TEXT NOT NULL, unrounded TEXT NOT NULL, amount TEXT NOT NULL, claim INTEGER REFERENCES claim,
 UNIQUE(line,position));
"""

CATS = ("h", "s", "l", "d", "m")
ROLES = {"Worker", "Team", "Contractor", "Other than contractor", "Photographer", "Local supervisor", "FE", "Scanning", "Other"}
BASES = {"Per FE unit", "Per plate", "Per day", "Fixed amount"}
WAGE_TYPES = {"Regular wages", "FE wages", "Scanning"}
OPEN = {"Draft"}


def rupee(value):
    return value.quantize(Decimal("1"), rounding=ROUND_HALF_UP)


def norm(text):
    return " ".join(str(text or "").casefold().split())


def _count(value, label):
    if value in (None, ""):
        return None
    text = str(value).strip()
    require(text.isdigit() and len(text) <= 9, f"{label} must be a whole, non-negative count.")
    return int(text)


def _snapshot_records(db, snapshot_id, app_id, start, end):
    import scanify
    snap = one(db, "SELECT * FROM scanify_snapshot WHERE id=?", (snapshot_id,))
    require(snap["kind"] == "property_counts", "Choose a property-count snapshot.")
    require(snap["app_id"] == app_id, "The snapshot belongs to a different ULB.")
    require(snap["from_date"] == start and snap["to_date"] == end,
            "The snapshot period must match the work period exactly. Fetch or import Scanify data for this period.")
    records = {}
    for r in rows(db, "SELECT * FROM scanify_property_count WHERE snapshot=?", (snapshot_id,)):
        r["issues"] = json.loads(r["issues"])
        records.setdefault(r["qr_emp_id"], []).append(r)
    return snap, records, scanify.active_mapping(db)


def compute(db, p, *, historical=False):
    """Validate and calculate a comparison. Nothing is saved here."""
    import scanify
    ulb = clean(p.get("ulb"), 120)
    require(ulb, "Select the ULB.")
    start, end = day(p.get("period_from")), day(p.get("period_to"))
    require(start <= end, "Check the work period.")
    wage_type = clean(p.get("wage_type")) or "Regular wages"
    require(wage_type in WAGE_TYPES, "Choose Regular wages, FE wages or Scanning.")
    app_id = clean(p.get("app_id"), 20) or None
    snapshot = p.get("snapshot") or None
    snap = records = mapping = None
    fe = None
    fe_plates = False
    legacy_fe = False
    if snapshot:
        require(app_id, "Select the Scanify ULB for the snapshot.")
        meta = one(db, "SELECT * FROM scanify_snapshot WHERE id=?", (snapshot,))
        if meta["kind"] == "fe_work":
            require(wage_type == "FE wages" and meta["app_id"] == app_id and meta["from_date"] == start and meta["to_date"] == end, "FE snapshot must match the wage type, ULB and period.")
            snap = meta
            summary = scanify.snapshot_detail(db, snapshot)["summary"]
            fe = {json.dumps([r["emp_code"], r["emp_type"]], ensure_ascii=False, separators=(",",":")):r for r in summary}
        else:
            require(historical or meta["kind"] == "property_counts", "Use Property counts for new wage sheets.")
            snap, records, mapping = _snapshot_records(db, int(snapshot), app_id, start, end)
            # FE wages from Property counts are still plate based when a saved
            # draft is revalidated for submission. `historical` only relaxes
            # identity/classification checks; it must not switch this snapshot
            # into the old FE-work summary path.
            fe_plates = wage_type == "FE wages"
            legacy_fe = False
            if fe_plates:
                require(not p.get("field_doc") and not p.get("accounts_doc"), "FE wages use Scanify counts only.")
        source = "Scanify snapshot"
    else:
        require(wage_type != "FE wages" or historical, "Choose a Scanify Property counts snapshot for FE wages.")
        require(p.get("accounts_doc"), "Select a Scanify snapshot, or attach the Accounts workbook used for manual Accounts counts.")
        source = "Accounts workbook"
    items = p.get("lines")
    require(isinstance(items, list) and 0 < len(items) <= 300, "Add between 1 and 300 workers or teams.")
    lines, issues_all = [], []
    seen_ids, seen_labels = set(), set()
    unique_plates = Decimal(0)
    workers = 0
    total = Decimal(0)
    field_total_amount = Decimal(0)
    field_amount_seen = False
    for pos, item in enumerate(items, 1):
        require(isinstance(item, dict), "A worker row is incomplete.")
        label = clean(item.get("label"), 200)
        require(label, f"Row {pos}: enter the worker or team name from the field sheet.")
        role = clean(item.get("role")) or ("Team" if len(item.get("payees") or []) > 1 else "Worker")
        require(role in ROLES, f"Row {pos}: choose a valid worker type.")
        basis = clean(item.get("basis")) or "Per plate"
        require(basis in BASES, f"Row {pos}: choose per plate, per day or fixed amount.")
        team_rate = None
        if item.get("team_rate") is not None:
            require(fe_plates, "A team rate requires FE property counts.")
            team_rate = amount(item["team_rate"], positive=True)
        issues = []
        key = norm(label)
        require(key not in seen_labels, f"Row {pos}: {label} appears twice. Combine the rows or use distinct team names.")
        seen_labels.add(key)
        qr = item.get("qr_emp_id")
        qr = int(qr) if qr not in (None, "") and str(qr).isdigit() else None
        field = {c: _count(item.get("field", {}).get(c), f"Row {pos} field {c.upper()}") for c in CATS}
        acct, status = {}, {}
        scanify_name = ""
        identity = []
        if fe is not None and fe:
            code = item.get("book_ref")
            require(code in fe and code not in seen_ids, "Choose each matched FE employee once.")
            seen_ids.add(code)
            if not historical:
                role = "FE"
            evidence = fe[code]
            require(basis in {"Per day","Per FE unit"}, "Select the FE pay basis.")
            if evidence["issues"]:
                issues.append("Review flagged FE records in Scanify before submission.")
            scanify_name = evidence["emp_name"]
            fe_payees = item.get("payees") or []
            require(len(fe_payees) == 1 and norm(fe_payees[0].get("name")) == norm(scanify_name), "The FE wage row must use the employee from Scanify.")
            acct = dict.fromkeys(CATS)
            status = dict.fromkeys(CATS,"FE work")
        elif fe is not None or legacy_fe:
            code = item.get("book_ref")
            evidence = next((record for record in scanify.snapshot_detail(db, snapshot)["summary"]
                             if json.dumps([record["emp_code"], record["emp_type"]], ensure_ascii=False, separators=(",",":")) == code), None)
            require(evidence is not None, "Choose an employee from the historical FE snapshot.")
            scanify_name = evidence["emp_name"]
            require(basis in {"Per day","Per FE unit"}, "Select the FE pay basis.")
            if evidence["issues"]:
                issues.append("Review flagged FE records in Scanify before submission.")
            acct = dict.fromkeys(CATS)
            status = dict.fromkeys(CATS,"FE work")
        elif (snap and wage_type == "Regular wages" and role in ("Photographer", "Local supervisor")
              and basis in ("Per day", "Fixed amount") and item.get("qr_emp_id") in (None, "")):
            field = dict.fromkeys(CATS)
            acct = dict.fromkeys(CATS)
            status = dict.fromkeys(CATS, "Manual staff wages")
        elif snap:
            require(qr is not None, f"Row {pos}: select the Scanify employee ID for {label}.")
            require(qr not in seen_ids, f"Row {pos}: Scanify ID {qr} is already used on another row. A team's counts are entered once.")
            found = records.get(qr) or []
            if not historical or fe_plates:
                require(len(found) == 1, "Select a unique worker from this Scanify snapshot.")
                expected = "FE" if fe_plates else "Regular"
                require(scanify.worker_type(found[0]["emp_name"]) == expected, f"{label} does not belong on a {expected} wage sheet.")
            if len(found) != 1:
                issues.append(f"Scanify ID {qr} is {'missing from' if not found else 'repeated in'} the snapshot.")
                acct = {c: None for c in CATS}
                status = {c: "Missing" for c in CATS}
            else:
                record = found[0]
                scanify_name = record["emp_name"]
                if not historical:
                    scanify.classify_workers(db, app_id, [record], "emp_name", "qr_emp_id")
                    role = "FE" if fe_plates else record["engagement"]
                if record["issues"]:
                    issues.append("Scanify row needs review: " + "; ".join(record["issues"]))
                mapped = scanify.map_counts(record, mapping)
                for c in CATS:
                    acct[c] = mapped[c.upper()]["value"]
                    status[c] = mapped[c.upper()]["status"]
            if fe_plates:
                require(basis == "Per plate", "Use a per-plate rate for Scanify property counts.")
                if team_rate is None:
                    require(len(item.get("payees") or []) == 1 and norm(item["payees"][0].get("name")) == norm(scanify_name), "Use the Scanify worker name for FE wages.")
                field = dict.fromkeys(CATS)
            if field["m"]:
                issues.append("Assign supervisor master plates to house, street or liquid before comparing. Enter zero in the separate M column once allocated.")
            identity = scanify.identity_on(db, app_id, qr, end)
            actual = clean(item.get("actual_staff"), 200)
            if scanify_name and actual and norm(actual) != norm(scanify_name):
                names = {norm(i["actual_name"]) for i in identity}
                staff_names = re.split(r"\s*&\s*|\s+[x×]\s+", actual, flags=re.I)
                if norm(actual) not in names and not all(norm(n) in names for n in staff_names):
                    issues.append(f"Identity not confirmed: Scanify ID {qr} belongs to {scanify_name}; field sheet names {actual}. Confirm the mapping in Scanify counts.")
        else:
            if qr is not None:
                require(qr not in seen_ids, f"Row {pos}: Scanify ID {qr} is already used on another row.")
            for c in CATS:
                acct[c] = _count(item.get("accounts", {}).get(c), f"Row {pos} Accounts {c.upper()}")
                status[c] = "Manual" if acct[c] is not None else "Missing"
        if qr is not None:
            seen_ids.add(qr)
        accepted = {}
        explanation = []
        for c in CATS:
            f, a = field[c], acct[c]
            if fe_plates:
                accepted[c] = a
                if a is None:
                    issues.append(f"{c.upper()}: review missing Scanify counts or mapping.")
            elif f is None or a is None:
                accepted[c] = None
                why = "field count missing" if f is None else ("no approved mapping" if status[c] == "Unmapped" else "Accounts count missing")
                if basis == "Per plate":
                    issues.append(f"{c.upper()}: {why}. Enter the count or resolve the mapping; missing is not zero.")
                explanation.append(f"{c.upper()}: {why}")
            else:
                accepted[c] = min(f, a)
                if f != a:
                    explanation.append(f"{c.upper()}: field {f}, Accounts {a} -> accepted {accepted[c]} (lower)")
        accepted_total = sum(accepted.values()) if all(v is not None for v in accepted.values()) else None
        payees_in = item.get("payees") or []
        require(isinstance(payees_in, list) and 0 < len(payees_in) <= 20, f"Row {pos}: add each payee (one per worker).")
        names = [norm(x.get("name")) for x in payees_in if isinstance(x, dict)]
        require(len(names) == len(payees_in) and all(names) and len(set(names)) == len(names), f"Row {pos}: enter each payee name once.")
        days = None
        if fe is not None or legacy_fe:
            if not evidence:
                evidence = next(record for record in scanify.snapshot_detail(db, snapshot)["summary"]
                                if json.dumps([record["emp_code"], record["emp_type"]], ensure_ascii=False, separators=(",",":")) == item.get("book_ref"))
            days = Decimal(str(evidence["days"] if basis == "Per day" else evidence["total"]))
            explanation = [f"{evidence['emp_code']}: {evidence['days']} Scanify work dates; reported Total {evidence['total']}."]
        elif basis == "Per day":
            days = amount(item.get("days") or "0")
            require(days > 0, f"Row {pos}: enter the approved number of days.")
        rate_source = clean(item.get("rate_source"), 300)
        field_rate = fmt(amount(item["field_rate"])) if item.get("field_rate") not in (None, "") else None
        payees = []
        line_total = Decimal(0)
        for ppos, payee in enumerate(payees_in, 1):
            if team_rate is not None:
                rate = amount(payee.get("share"))
                require(rate == rupee(rate), "Enter each FE wage share in whole rupees.")
                units, unrounded = Decimal(1), rate
                explanation.append(f"{payee['name']}: assigned Rs.{fmt(rate)} of the team wage.")
            else:
                rate = amount(payee.get("rate"), positive=True)
                if basis == "Per plate":
                    units = Decimal(accepted_total) if accepted_total is not None else Decimal(0)
                    unrounded = units * rate
                    explanation.append(f"{clean(payee.get('name'))}: {units} plates x Rs.{fmt(rate)} = Rs.{fmt(unrounded)} -> Rs.{fmt(rupee(unrounded))}")
                elif basis in {"Per day","Per FE unit"}:
                    require(days is not None or historical, "FE units require an FE snapshot.")
                    units = days
                    unrounded = units * rate
                    explanation.append(f"{clean(payee.get('name'))}: {fmt(units)} ({basis}) x Rs.{fmt(rate)} = Rs.{fmt(unrounded)} -> Rs.{fmt(rupee(unrounded))}")
                else:
                    units = Decimal(1)
                    unrounded = rate
                    explanation.append(f"{clean(payee.get('name'))}: approved fixed amount Rs.{fmt(rate)}")
            if field_rate is not None and Decimal(field_rate) != rate:
                explanation.append(f"Supervisor rate Rs.{field_rate} differs; Accounts rate Rs.{fmt(rate)} used.")
            person = payee.get("person") or None
            if person:
                one(db, "SELECT id FROM person WHERE id=?", (person,))
            beneficiary = payee.get("beneficiary") or None
            payees.append(dict(position=ppos, name=clean(payee.get("name"), 200), person=person, beneficiary=beneficiary,
                               rate=fmt(rate), units=fmt(units), unrounded=fmt(unrounded), amount=fmt(rupee(unrounded))))
            line_total += rupee(unrounded)
        if team_rate is not None:
            require(accepted_total is not None, "Resolve missing Scanify counts before splitting the wage.")
            team_total = rupee(Decimal(accepted_total) * team_rate)
            require(line_total == team_total, f"Row {pos}: shares must add up to Rs.{fmt(team_total)}.")
            explanation.insert(0, f"{accepted_total} plates x Rs.{fmt(team_rate)} = Rs.{fmt(team_total)} after rounding.")
        workers += len(payees)
        if basis == "Per plate" and accepted_total is not None:
            unique_plates += accepted_total
        field_amount = fmt(amount(item["field_amount"])) if item.get("field_amount") not in (None, "") else None
        difference = fmt(line_total - Decimal(field_amount)) if field_amount is not None else None
        if field_amount is not None:
            field_amount_seen = True
            field_total_amount += Decimal(field_amount)
            if Decimal(difference) != 0:
                explanation.append(f"Proposed Rs.{fmt(line_total)} vs field sheet Rs.{field_amount}: difference Rs.{difference}")
        total += line_total
        lines.append(dict(position=pos, label=label, role=role, basis=basis, team_rate=fmt(team_rate) if team_rate is not None else None, qr_emp_id=qr, scanify_name=scanify_name,
                          actual_staff=clean(item.get("actual_staff"), 200), identity=identity, book_ref=clean(item.get("book_ref"), 200),
                          field=field, accounts=acct, acct_status=status, accepted=accepted, accepted_total=accepted_total,
                          days=fmt(days) if days is not None else None, field_rate=field_rate, field_amount=field_amount,
                          rate_source=rate_source, proposed=fmt(line_total), difference=difference,
                          remarks=clean(item.get("remarks"), 1000), explanation=explanation, issues=issues, payees=payees))
        issues_all.extend(f"{label}: {x}" for x in issues)
    return dict(ulb=ulb, app_id=app_id, period_from=start, period_to=end, wage_type=wage_type, accounts_source=source,
                snapshot=int(snapshot) if snapshot else None, snapshot_status=snap["status"] if snap else None,
                mapping=mapping or {}, lines=lines, issues=issues_all, unique_plates=fmt(unique_plates), workers=workers,
                total=fmt(total), field_total_amount=fmt(field_total_amount) if field_amount_seen else None,
                blocking=len(issues_all))


def _store(db, cid, result):
    for line in result["lines"]:
        lid = insert(db, "wage_comparison_line", comparison=cid, position=line["position"], label=line["label"], role=line["role"],
                     basis=line["basis"], team_rate=line["team_rate"], qr_emp_id=line["qr_emp_id"], scanify_name=line["scanify_name"], actual_staff=line["actual_staff"],
                     identity=json.dumps([{"id": i["id"], "actual_name": i["actual_name"], "relation": i["relation"]} for i in line["identity"]]),
                     book_ref=line["book_ref"], acct_status=json.dumps(line["acct_status"]),
                     accepted_total=line["accepted_total"], days=line["days"], field_rate=line["field_rate"], field_amount=line["field_amount"],
                     rate_source=line["rate_source"], proposed=line["proposed"], difference=line["difference"], remarks=line["remarks"],
                     explanation=json.dumps(line["explanation"]), issues=json.dumps(line["issues"]),
                     **{f"field_{c}": line["field"][c] for c in CATS}, **{f"acct_{c}": line["accounts"][c] for c in CATS},
                     **{f"accepted_{c}": line["accepted"][c] for c in CATS})
        for payee in line["payees"]:
            insert(db, "wage_comparison_payee", line=lid, **payee)


def _header(result):
    return dict(ulb=result["ulb"], app_id=result["app_id"], period_from=result["period_from"], period_to=result["period_to"],
                wage_type=result["wage_type"], accounts_source=result["accounts_source"], snapshot=result["snapshot"],
                mapping=json.dumps(result["mapping"]), unique_plates=result["unique_plates"], workers=result["workers"],
                total=result["total"], field_total_amount=result["field_total_amount"], blocking=result["blocking"])


def _docs(db, u, p):
    for key in ("accounts_doc", "field_doc"):
        if p.get(key):
            allow_doc(db, u, p[key])
    pcs = p.get("pcs") or None
    if pcs:
        require(one(db, "SELECT role FROM person WHERE id=?", (pcs,))["role"] == "PCS", "Choose a project coordinator.")
    return pcs


def preview(db, u, p):
    finance(u)
    return compute(db, p)


def _guard_workers(db, result, cid=None, revises=None):
    if not result["snapshot"]:
        return
    ids = [line["qr_emp_id"] for line in result["lines"] if line["qr_emp_id"] is not None]
    require(len(ids) == len(set(ids)), "A Scanify ID occurs twice. Split the team on one line.")
    workers = set(ids)
    for row in db.execute("""SELECT c.id,l.qr_emp_id FROM wage_comparison c
        JOIN wage_comparison_line l ON l.comparison=c.id
        WHERE c.app_id=? AND c.wage_type=? AND c.period_from<=? AND c.period_to>=?
        AND c.id NOT IN (?,?) AND c.status NOT IN ('Revised','Rejected')
        AND c.snapshot IS NOT NULL""",
        (result["app_id"], result["wage_type"], result["period_to"], result["period_from"], cid or 0, revises or 0)):
        if row[1] in workers:
            require(False, f"Scanify ID {row[1]} already appears in WC-{row[0]:05d} for overlapping dates. Open that sheet or revise it.")


def rate_history(db, u, app_id, wage_type, start):
    finance(u)
    require(app_id and wage_type in WAGE_TYPES, "Choose a ULB and wage type.")
    # A team share is a rupee amount, never a historical per-plate rate.
    return rows(db, """WITH history AS (
        SELECT c.id,c.period_to,l.qr_emp_id,l.scanify_name,l.role,l.basis,
        CASE WHEN l.team_rate IS NOT NULL THEN '' ELSE p.name END AS name,
        coalesce(l.team_rate,p.rate) AS rate,
        dense_rank() OVER (PARTITION BY l.qr_emp_id ORDER BY c.period_to DESC,c.id DESC) AS latest
        FROM wage_comparison c JOIN wage_comparison_line l ON l.comparison=c.id
        JOIN wage_comparison_payee p ON p.line=l.id
        WHERE c.app_id=? AND c.wage_type=? AND c.status='Approved' AND c.period_to<?
        AND l.qr_emp_id IS NOT NULL AND c.snapshot IS NOT NULL AND l.basis='Per plate'
        AND (c.wage_type!='FE wages' OR l.team_rate IS NOT NULL))
        SELECT DISTINCT id,period_to,qr_emp_id,scanify_name,role,basis,name,rate
        FROM history WHERE latest=1""", (app_id, wage_type, day(start)))


def create(db, u, p):
    finance(u)
    require(p.get("wage_type") != "Scanning", "Use Regular wages for scanning work.")
    pcs = _docs(db, u, p)
    result = compute(db, p)
    _guard_workers(db, result)
    stamp = now()
    cid = insert(db, "wage_comparison", status="Draft", accounts_doc=p.get("accounts_doc") or None, field_doc=p.get("field_doc") or None,
                 pcs=pcs, note=clean(p.get("note"), 1000), author=u["id"], created=stamp, modified=stamp, **_header(result))
    _store(db, cid, result)
    audit(db, u["id"], "Saved wage comparison", "wage_comparison", cid,
          f"{result['ulb']} {result['period_from']}..{result['period_to']} · {len(result['lines'])} rows · Rs.{result['total']}")
    return cid


def update(db, u, cid, p):
    finance(u)
    c = one(db, "SELECT * FROM wage_comparison WHERE id=?", (cid,))
    reviewing = c["status"] == "Submitted"
    if reviewing:
        import review_flow as rf
        review = rf.state(db, u, rf.WAGE, cid)
        require(review["can"]["check"], "Only the current checker can edit these wages.")
    else:
        require(c["status"] in OPEN, "Only drafts and sheets under first or second check can be edited.")
    require(str(c["version"]) == str(p.get("version")), "This comparison changed. Reopen it before saving.")
    pcs = _docs(db, u, p)
    legacy = not c["snapshot"] or one(db, "SELECT kind FROM scanify_snapshot WHERE id=?", (c["snapshot"],))["kind"] == "fe_work"
    result = compute(db, p, historical=legacy and str(c["snapshot"] or "") == str(p.get("snapshot") or ""))
    _guard_workers(db, result, cid, c["revises"])
    if reviewing:
        assigned = rows(db, "SELECT p.name,p.person,p.beneficiary FROM wage_comparison_payee p JOIN wage_comparison_line l ON l.id=p.line WHERE l.comparison=? AND p.beneficiary IS NOT NULL", (cid,))
        for line in result["lines"]:
            for payee in line["payees"]:
                if payee["beneficiary"]:
                    require(any(all(payee[k] == old[k] for k in ("name", "person", "beneficiary")) for old in assigned),
                            "Use bank details to change the account assigned to a worker.")
        require(not result["blocking"], "Resolve all wage issues before saving this check.")
        require(str(p.get("snapshot") or "") == str(c["snapshot"] or ""), "Return to draft to change the source snapshot.")
    for (lid,) in db.execute("SELECT id FROM wage_comparison_line WHERE comparison=?", (cid,)).fetchall():
        db.execute("DELETE FROM wage_comparison_payee WHERE line=?", (lid,))
    db.execute("DELETE FROM wage_comparison_line WHERE comparison=?", (cid,))
    header = _header(result)
    db.execute("UPDATE wage_comparison SET " + ",".join(f"{k}=?" for k in header) + ",accounts_doc=?,field_doc=?,pcs=?,note=?,modified=?,version=version+1 WHERE id=?",
               (*header.values(), p.get("accounts_doc") or None, p.get("field_doc") or None, pcs, clean(p.get("note"), 1000), now(), cid))
    _store(db, cid, result)
    audit(db, u["id"], review["stage"] + " edited wages" if reviewing else "Edited draft wage comparison", "wage_comparison", cid, f"Rs.{result['total']}")
    return cid


def get(db, u, cid):
    finance(u)
    c = one(db, "SELECT w.*,a.name author_name,s.name submitted_name,k.name confirmed_name,g.name approved_name,p.name pcs_name FROM wage_comparison w LEFT JOIN person a ON a.id=w.author LEFT JOIN person s ON s.id=w.submitted_by LEFT JOIN person k ON k.id=w.confirmed_by LEFT JOIN person g ON g.id=w.approved_by LEFT JOIN person p ON p.id=w.pcs WHERE w.id=?", (cid,))
    c["mapping"] = json.loads(c["mapping"])
    c["lines"] = rows(db, "SELECT * FROM wage_comparison_line WHERE comparison=? ORDER BY position", (cid,))
    for line in c["lines"]:
        for key in ("identity", "acct_status", "explanation", "issues"):
            line[key] = json.loads(line[key])
        line["payees"] = rows(db, "SELECT * FROM wage_comparison_payee WHERE line=? ORDER BY position", (line["id"],))
        line["mismatch"] = [x for x in CATS if line[f"field_{x}"] is not None and line[f"acct_{x}"] is not None and line[f"field_{x}"] != line[f"acct_{x}"]]
    c["history"] = rows(db, "SELECT a.event,a.detail,a.time,p.name FROM audit a LEFT JOIN person p ON p.id=a.actor WHERE a.entity='wage_comparison' AND a.entity_id=? ORDER BY a.id DESC", (cid,))
    c["claims"] = rows(db, "SELECT DISTINCT y.claim id FROM wage_comparison_payee y JOIN wage_comparison_line l ON l.id=y.line WHERE l.comparison=? AND y.claim IS NOT NULL", (cid,))
    return c


def listing(db, u, status="", ulb=""):
    finance(u)
    sql = "SELECT id,ulb,app_id,period_from,period_to,wage_type,accounts_source,snapshot,status,unique_plates,workers,total,blocking,created,approved,revises,pcs FROM wage_comparison"
    where, args = [], []
    if status:
        where.append("status=?"); args.append(status)
    if ulb:
        where.append("ulb=?"); args.append(ulb)
    return rows(db, sql + (" WHERE " + " AND ".join(where) if where else "") + " ORDER BY id DESC LIMIT 500", args)


def _verify_unchanged(db, c):
    """Re-run the calculation from stored inputs. Stored totals must still match."""
    stored = get(db, {"role": "Signatory"}, c["id"])
    payload = dict(ulb=c["ulb"], app_id=c["app_id"], period_from=c["period_from"], period_to=c["period_to"], wage_type=c["wage_type"],
                   snapshot=c["snapshot"], accounts_doc=c["accounts_doc"], field_doc=c["field_doc"],
                   lines=[dict(label=l["label"], role=l["role"], basis=l["basis"], team_rate=l["team_rate"], qr_emp_id=l["qr_emp_id"], actual_staff=l["actual_staff"],
                               book_ref=l["book_ref"], field={x: l[f"field_{x}"] for x in CATS}, accounts={x: l[f"acct_{x}"] for x in CATS},
                               days=l["days"], field_rate=l["field_rate"], field_amount=l["field_amount"], rate_source=l["rate_source"],
                               remarks=l["remarks"], payees=[dict(name=y["name"], person=y["person"], beneficiary=y["beneficiary"], rate=y["rate"], share=y["amount"]) for y in l["payees"]])
                          for l in stored["lines"]])
    fresh = compute(db, payload, historical=True)
    _guard_workers(db, fresh, c["id"], c["revises"])
    require(fresh["total"] == c["total"] and fresh["unique_plates"] == c["unique_plates"],
            "The stored totals no longer match the source data or the approved mapping. Revise the comparison.")
    return fresh


def _check_replacement(db, original):
    # A draft can stay open while Accounts settles the original. Check again
    # inside the same write transaction that approves the replacement.
    require(original["status"] in {"Submitted", "Coordinator confirmed", "Approved"},
            "The original comparison is no longer eligible for replacement.")
    if original["revises"]:
        parent = one(db, "SELECT status FROM wage_comparison WHERE id=?", (original["revises"],))
        require(parent["status"] == "Revised",
                "An earlier revision is still open. Return the current sheet to draft and edit it.")
    require(not db.execute("SELECT 1 FROM wage_payment WHERE comparison=? AND reversed IS NULL LIMIT 1",
                           (original["id"],)).fetchone(),
            "This wage sheet has recorded payments. Reconcile them before replacing it.")
    require(not db.execute("""SELECT 1 FROM wage_comparison_payee y JOIN wage_comparison_line l ON l.id=y.line
                              WHERE l.comparison=? AND y.claim IS NOT NULL LIMIT 1""", (original["id"],)).fetchone(),
            "This wage sheet has linked claims. Resolve corrections through those claims.")


def action(db, u, cid, p):
    c = one(db, "SELECT * FROM wage_comparison WHERE id=?", (cid,))
    require(str(c["version"]) == str(p.get("version")), "This comparison changed. Reopen it before continuing.")
    act = clean(p.get("action"))
    note = clean(p.get("note"), 1000)
    stamp = now()
    if act == "Submit":
        finance(u)
        require(c["status"] == "Draft", "Only a draft can be submitted.")
        fresh = _verify_unchanged(db, c)
        require(fresh["blocking"] == 0, "Resolve every missing count, unmapped category and unconfirmed identity before submitting: " + "; ".join(fresh["issues"][:5]))
        db.execute("UPDATE wage_comparison SET status='Submitted',submitted_by=?,submitted=? WHERE id=?", (u["id"], stamp, cid))
        if c["snapshot"]:
            from scanify import lock_snapshot
            lock_snapshot(db, c["snapshot"], u["id"], f"Used by wage comparison {cid}")
    elif act == "Confirm":
        require(u["role"] == "PCS" and c["pcs"] == u["id"], "Only the assigned project coordinator can confirm this comparison.")
        require(c["status"] == "Submitted" and note, "Confirm a submitted comparison and record what you checked.")
        import review_flow
        review_flow.require_stage(db, review_flow.WAGE, cid, review_flow.COORD)
        review_flow.add_step(db, u, review_flow.WAGE, cid, review_flow.COORD, note)
        db.execute("UPDATE wage_comparison SET status='Coordinator confirmed',confirmed_by=?,confirmed=?,confirm_note=? WHERE id=?", (u["id"], stamp, note, cid))
    elif act == "Approve":
        sign(u)
        require(c["status"] == ("Coordinator confirmed" if c["pcs"] else "Submitted"),
                "Coordinator confirmation is required first." if c["pcs"] and c["status"] == "Submitted" else "This comparison is not awaiting approval.")
        import review_flow
        review_flow.require_stage(db, review_flow.WAGE, cid, review_flow.SIGN)
        _verify_unchanged(db, c)
        if c["revises"]:
            _check_replacement(db, one(db, "SELECT * FROM wage_comparison WHERE id=?", (c["revises"],)))
        db.execute("UPDATE wage_comparison SET status='Approved',approved_by=?,approved=?,approve_note=? WHERE id=?", (u["id"], stamp, note, cid))
        if c["revises"]:
            reason = f"Replaced by comparison {cid}"
            db.execute("UPDATE wage_comparison SET status='Revised',closed_reason=?,version=version+1 WHERE id=?",
                       (reason, c["revises"]))
            audit(db, u["id"], "Comparison replaced", "wage_comparison", c["revises"], reason)
    elif act == "Return":
        finance(u)
        require(c["status"] in {"Submitted", "Coordinator confirmed"} and note, "Give the reason for returning this comparison to draft.")
        db.execute("UPDATE wage_comparison SET status='Draft',submitted_by=NULL,submitted=NULL,confirmed_by=NULL,confirmed=NULL,confirm_note='' WHERE id=?", (cid,))
        import review_flow
        review_flow.void(db, review_flow.WAGE, cid, "Returned to draft: " + note)
    elif act == "Reject":
        finance(u)
        require(c["status"] in {"Draft", "Submitted", "Coordinator confirmed"} and note, "Give the reason for rejecting this comparison.")
        db.execute("UPDATE wage_comparison SET status='Rejected',closed_reason=? WHERE id=?", (note, cid))
        import review_flow
        review_flow.void(db, review_flow.WAGE, cid, "Rejected: " + note)
    elif act == "Revise":
        finance(u)
        require(c["status"] in {"Submitted", "Coordinator confirmed", "Approved"} and note, "Explain why the comparison needs a revision.")
        _check_replacement(db, c)
        require(not db.execute("SELECT 1 FROM wage_comparison WHERE revises=? AND status IN ('Draft','Submitted','Coordinator confirmed')", (cid,)).fetchone(),
                "An open revision already exists.")
        fields = {k: c[k] for k in ("ulb", "app_id", "period_from", "period_to", "wage_type", "accounts_source", "snapshot", "accounts_doc", "field_doc",
                                    "pcs", "mapping", "unique_plates", "workers", "total", "field_total_amount", "blocking")}
        new = insert(db, "wage_comparison", status="Draft", note=note, revises=cid, author=u["id"], created=stamp, modified=stamp, **fields)
        for line in rows(db, "SELECT * FROM wage_comparison_line WHERE comparison=?", (cid,)):
            old = line.pop("id")
            line["comparison"] = new
            lid = insert(db, "wage_comparison_line", **line)
            for payee in rows(db, "SELECT * FROM wage_comparison_payee WHERE line=?", (old,)):
                payee.pop("id"); payee["line"] = lid; payee["claim"] = None
                insert(db, "wage_comparison_payee", **payee)
        audit(db, u["id"], "Revision opened", "wage_comparison", cid, f"Draft {new}: {note}")
        audit(db, u["id"], "Created revision", "wage_comparison", new, f"Revises {cid}: {note}")
        db.execute("UPDATE wage_comparison SET version=version+1 WHERE id=?", (cid,))
        return new
    else:
        raise ValueError("Unknown action.")
    db.execute("UPDATE wage_comparison SET version=version+1,modified=? WHERE id=?", (stamp, cid))
    audit(db, u["id"], act + " wage comparison", "wage_comparison", cid, note)
    return cid


def create_claims(db, u, cid, p):
    """Explicit, separate step: create submitted wage claims for mapped payees."""
    from accounts import create_claim
    finance(u)
    c = get(db, u, cid)
    require(c["status"] == "Approved", "Approve the comparison before creating wage claims.")
    require(str(c["version"]) == str(p.get("version")), "This comparison changed. Reopen it before continuing.")
    created, skipped = [], []
    for line in c["lines"]:
        for payee in line["payees"]:
            if payee["claim"]:
                continue
            if db.execute("SELECT 1 FROM wage_payment WHERE payee=? AND reversed IS NULL", (payee["id"],)).fetchone():
                skipped.append(f"{payee['name']} is already paid on this sheet")
                continue
            if not payee["person"]:
                skipped.append(f"{payee['name']} has no linked team member")
                continue
            person = one(db, "SELECT * FROM person WHERE id=?", (payee["person"],))
            evidence = [d for d in (c["field_doc"], c["accounts_doc"]) if d]
            basis_text = (f"{line['accepted_total']} accepted plates x Rs.{payee['rate']}" if line["basis"] == "Per plate" else
                          f"{payee['units']} days x Rs.{payee['rate']}" if line["basis"] == "Per day" else "Approved fixed amount")
            if line["team_rate"] is not None:
                basis_text = f"Share of team wage Rs.{line['proposed']} for {line['accepted_total']} plates at Rs.{line['team_rate']}"
            claim = create_claim(db, u, dict(
                kind="Wages", person=person["id"], ulb=c["ulb"], beneficiary=payee["beneficiary"],
                title=f"{c['wage_type']} · {c['ulb']} · {c['period_from']} to {c['period_to']}",
                start=c["period_from"], end=c["period_to"], documents=evidence,
                lines=[dict(date=c["period_from"], category=c["wage_type"], basis="Claimed amount", gross=payee["amount"], qty="1",
                            description=f"Wage comparison {cid}, row {line['position']} ({line['label']}): {basis_text}, rounded Rs.{payee['amount']}",
                            work_id=str(line["qr_emp_id"] or ""), work_count=str(line["accepted_total"]) if line["accepted_total"] is not None else "",
                            identity_note=f"Approved wage comparison {cid}" + (f"; Scanify {line['scanify_name']} -> {line['actual_staff']}" if line["actual_staff"] else ""))]))
            db.execute("UPDATE wage_comparison_payee SET claim=? WHERE id=?", (claim, payee["id"]))
            created.append(claim)
    require(created or skipped, "Claims already exist for every payee on this comparison.")
    db.execute("UPDATE wage_comparison SET version=version+1 WHERE id=?", (cid,))
    audit(db, u["id"], "Created wage claims from comparison", "wage_comparison", cid,
          f"Claims {', '.join(map(str, created)) or 'none'}" + (f"; skipped: {'; '.join(skipped)}" if skipped else ""))
    return dict(created=created, skipped=skipped)


# ---------------------------------------------------------------------------
# Exports
# ---------------------------------------------------------------------------

HEADERS = ["Worker / Team", *[f"{c.upper()} Accepted" for c in CATS], "Total Accepted Plates", "Rate", "Wages", "Remarks"]


def _line_row(line):
    rates = sorted({p["rate"] for p in line["payees"]})
    return [line["label"], *[line[f"accepted_{c}"] for c in CATS], line["accepted_total"],
            line["team_rate"] or " / ".join(rates), line["proposed"], line["remarks"]]


def _status_line(c):
    paid = "Payment is recorded separately in Payments; this sheet is not a payment record."
    return [f"Status: {c['status']}" + (f" by {c.get('approved_name')} on {c['approved'][:10]}" if c["status"] == "Approved" else ""), paid]


def xlsx(db, u, cid):
    from io import BytesIO
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font, PatternFill
    c = get(db, u, cid)
    book = Workbook()
    sheet = book.active
    sheet.title = "Comparison"
    safe = lambda v: "'" + v if isinstance(v, str) and v.lstrip().startswith(("=", "+", "-", "@")) else v
    meta = [("Wage comparison", f"WC-{cid:05d}"), ("ULB", c["ulb"]), ("Work period", f"{c['period_from']} to {c['period_to']}"),
            ("Wage type", c["wage_type"]), ("Accounts source", c["accounts_source"] + (f" #{c['snapshot']}" if c["snapshot"] else "")),
            ("Unique accepted plates", c["unique_plates"]), ("Workers paid", c["workers"]), ("Proposed wages (Rs.)", c["total"])] + [(x, "") for x in _status_line(c)]
    for label, value in meta:
        sheet.append([safe(label), safe(value)])
    sheet.append([])
    sheet.append(HEADERS)
    head = sheet.max_row
    sources = book.create_sheet("Source counts")
    sources.append(["Worker / Team", "Scanify ID", "Actual working staff", "Source", *[c.upper() for c in CATS]])
    for line in c["lines"]:
        sheet.append([safe(v) for v in _line_row(line)])
        for label, prefix in [("Supervisor", "field"), ("Scanify" if c["snapshot"] else "Accounts", "acct")]:
            sources.append([safe(line["label"]), line["qr_emp_id"], safe(line["actual_staff"]), label,
                            *[line[f"{prefix}_{key}"] for key in CATS]])
    sheet.append(["Total", *[None]*len(CATS), c["unique_plates"], None, c["total"]])
    from openpyxl.utils import get_column_letter
    for index, width in enumerate([40,14,14,14,14,14,22,16,18,30], 1):
        sheet.column_dimensions[get_column_letter(index)].width = width
    for cell in sheet[head]:
        cell.font = Font(bold=True, color="FFFFFF")
        cell.fill = PatternFill("solid", fgColor="1F3A5F")
        cell.alignment = Alignment(wrap_text=True, vertical="center")
    sheet.freeze_panes = sheet.cell(head + 1, 2)
    payees = book.create_sheet("Payees")
    payees.append(["Worker / Team", "Payee", "Basis", "Units", "Accounts rate (average per plate for plate work)", "Unrounded", "Amount (half-up per payee)", "Rate source", "Claim"])
    for line in c["lines"]:
        for p in line["payees"]:
            payees.append([safe(v) for v in (line["label"], p["name"], "Team wage share" if line["team_rate"] is not None else line["basis"], p["units"], p["rate"], p["unrounded"], p["amount"], line["rate_source"], p["claim"] or "")])
    notes = book.create_sheet("Calculation notes")
    notes.append(["Worker / Team", "Explanation", "Issues"])
    for line in c["lines"]:
        notes.append([safe(line["label"]), safe("\n".join(line["explanation"])), safe("\n".join(line["issues"]))])
    notes.append([])
    notes.append(["Rule", "Accepted count = lower of field and Accounts count for each of H, S, L, D and M. Missing or unmapped counts are not zero."])
    notes.append(["API mapping", json.dumps(c["mapping"])])
    out = BytesIO()
    book.save(out)
    return out.getvalue(), c


def pdf(db, u, cid):
    from pdf import table_pdf
    c = get(db, u, cid)
    meta = [f"ULB: {c['ulb']}   Work period: {c['period_from']} to {c['period_to']}   Type: {c['wage_type']}",
            f"Accounts source: {c['accounts_source']}" + (f" #{c['snapshot']}" if c["snapshot"] else "") + f"   Unique accepted plates: {c['unique_plates']}   Workers paid: {c['workers']}   Proposed wages: Rs.{c['total']}",
            *_status_line(c)]
    data = [[("" if v is None else v) for v in _line_row(line)] for line in c["lines"]]
    footer = []
    for line in c["lines"]:
        for p in line["payees"]:
            footer.append(f"{line['label']} -> {p['name']}: Rs.{p['amount']} ({p['units']} x Rs.{p['rate']}, unrounded Rs.{p['unrounded']})")
    footer += ["", "Prepared by: ____________________   Checked by (Accounts): ____________________   Authorized signatory: ____________________"]
    widths = [100] + [42] * len(CATS) + [54, 45, 52, 80]
    return table_pdf(f"Wage comparison WC-{cid:05d}", meta, HEADERS, data, footer, widths, size=8), c
