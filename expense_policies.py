"""Dated expense policies and line verification.

Policies loaded from the supplied business documents start as "Pending confirmation".
Only a Signatory can confirm one, and confirmation needs an effective date. A pending
policy is shown for reference but never used in a calculation.

Verification produces an eligible amount and a *proposed* deduction. Proposed deductions
reduce nothing until a Signatory approves them through the existing claim workflow.
"""
import json
import re
from datetime import date, timedelta
from decimal import Decimal, ROUND_HALF_UP

from accounts import allow_doc, detail, finance, sign
from database import amount, audit, clean, day, fmt, insert, now, one, require, rows

SCHEMA = """
CREATE TABLE IF NOT EXISTS policy(
 id INTEGER PRIMARY KEY, code TEXT NOT NULL, label TEXT NOT NULL, params TEXT NOT NULL,
 effective_from TEXT, effective_to TEXT, status TEXT NOT NULL, requires_authorization INTEGER NOT NULL DEFAULT 0,
 source_note TEXT NOT NULL, source_doc INTEGER REFERENCES document, created_by INTEGER REFERENCES person, created TEXT NOT NULL,
 confirmed_by INTEGER REFERENCES person, confirmed TEXT, confirm_note TEXT NOT NULL DEFAULT '');
CREATE INDEX IF NOT EXISTS ix_policy_code ON policy(code,status,effective_from);
CREATE TABLE IF NOT EXISTS expense_check(
 id INTEGER PRIMARY KEY, claim INTEGER NOT NULL REFERENCES claim, line INTEGER NOT NULL REFERENCES line,
 rule TEXT NOT NULL, policy INTEGER REFERENCES policy, claimed TEXT NOT NULL, eligible TEXT, proposed_deduction TEXT,
 explanation TEXT NOT NULL, issues TEXT NOT NULL, deduction INTEGER REFERENCES deduction,
 checked_by INTEGER REFERENCES person, checked TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS ix_expense_check_claim ON expense_check(claim,line);
"""

CODES = {
    "petrol_per_km": "Petrol reimbursement per verified km",
    "car_per_km": "Car travel per verified km (special authorization)",
    "auto_band_chart": "Auto charges by distance band",
    "water_bottle": "Water bottle per eligible day",
    "water_can": "Water can rate range",
    "room_accessory": "Room accessories: maximum rate and units",
    "fooding_daily_rate": "Fooding within expense claims: approved daily rates",
    "weekly_meal_rates": "Weekly fooding roster: breakfast, lunch and dinner rates",
}

AUTO_BANDS = [("0.00", "1.50", "30")] + [(f"{k - 0.49:.2f}", f"{k + 0.5:.2f}", str(30 + 10 * (k - 1))) for k in range(2, 24)]

ROOM_ITEMS = [("Bucket (big)", "160", 1), ("Bucket (small)", "80", 2), ("Mug", "40", 2), ("Tube light", "200", 2), ("Bulb", "50", 2),
              ("Broom (jhadu)", "120", 1), ("Supali", "40", 1), ("Water heater", "350", 1), ("Fan", "1250", 2), ("Mop (pocha)", "120", 1),
              ("Footrest", "50", 2), ("Bathroom brush", "60", 1), ("Harpic", "80", 1)]

REFERENCE = [
    ("petrol_per_km", {"rate": "2.12"}, None, 0,
     "Work SOP for Expenses and handwritten note on the auto/petrol chart: Rs.2.12 x Tracko-field km, whichever is less. Effective date not stated."),
    ("car_per_km", {"rate": "6"}, None, 1,
     "Work SOP for Expenses: local car travel Rs.6/km after confirmation by special authority. Applicable roles and authority not stated."),
    ("auto_band_chart", {"bands": [dict(min=a, max=b, amount=c) for a, b, c in AUTO_BANDS], "max_decimals": 2}, "2026-01-01", 0,
     "List of Auto Charges chart, effective 1 January 2026. No rule above 23.50 km. Separate auto requires senior authority permission."),
    ("water_bottle", {"rate": "20", "per_day": 1}, None, 0,
     "Work SOP: one bottle a day at Rs.20, no bill; not for native-place staff; not with water can or expense fooding. 2-3 bottles only by special instruction."),
    ("water_can", {"min_rate": "30", "max_rate": "50"}, None, 0,
     "Work SOP: Rs.30-50 per 15-20 litre can every 2-3 days, coordinator approval. Which rate applies where is not stated."),
    ("room_accessory", {"items": [dict(item=i, max_rate=r, max_units=n) for i, r, n in ROOM_ITEMS],
                        "unlisted": ["Mattress", "Key lock", "Cooler"]}, None, 0,
     "List of Room Accessories.xlsx. The SOP also mentions mattress, key lock and cooler, which have no chart rate."),
    ("fooding_daily_rate", {"rates": ["210", "310", "350"]}, None, 0,
     "Work SOP: Rs.210, 310 or 350 per day as previously decided; conflicts with other rates in Fooding Format 4.11.26.xlsx (e.g. Rs.250). Confirm per worker."),
]

RULES = [
    (r"petrol", "petrol_per_km"), (r"\bcar\b|car travel", "car_per_km"), (r"\bauto\b", "auto_band_chart"),
    (r"water\s*bottle", "water_bottle"), (r"water\s*can", "water_can"), (r"room\s*accessor|accessor", "room_accessory"),
    (r"food|meal", "fooding_daily_rate"),
]
NO_BILL = {"water_bottle", "fooding_daily_rate", "auto_band_chart"}


def rule_for(category):
    text = str(category or "").casefold()
    for pattern, code in RULES:
        if re.search(pattern, text):
            return code
    return None


# ---------------------------------------------------------------------------
# Policy register
# ---------------------------------------------------------------------------

def listing(db):
    data = rows(db, "SELECT p.*,a.name created_name,c.name confirmed_name FROM policy p LEFT JOIN person a ON a.id=p.created_by LEFT JOIN person c ON c.id=p.confirmed_by ORDER BY p.code,p.effective_from DESC,p.id DESC")
    for p in data:
        p["params"] = json.loads(p["params"])
        p["label"] = CODES.get(p["code"], p["label"])
    return data


def load_reference(db, u):
    finance(u)
    made = []
    for code, params, start, auth, note in REFERENCE:
        if db.execute("SELECT 1 FROM policy WHERE code=? AND source_note=?", (code, note)).fetchone():
            continue
        made.append(insert(db, "policy", code=code, label=CODES[code], params=json.dumps(params), effective_from=start, status="Pending confirmation",
                           requires_authorization=auth, source_note=note, created_by=u["id"], created=now()))
    if made:
        audit(db, u["id"], "Loaded reference policies", "policy", None, f"{len(made)} policies pending confirmation")
    return made


def _validate_params(code, params):
    require(isinstance(params, dict), "Policy parameters are incomplete.")
    if code in {"petrol_per_km", "car_per_km"}:
        amount(params.get("rate"), positive=True)
    elif code == "auto_band_chart":
        bands = params.get("bands")
        require(isinstance(bands, list) and bands, "Enter the distance bands.")
        previous = None
        for b in bands:
            low, high, value = amount(b["min"]), amount(b["max"]), amount(b["amount"], positive=True)
            require(high >= low and (previous is None or low > previous), "Distance bands must ascend without overlapping.")
            previous = high
    elif code == "water_bottle":
        amount(params.get("rate"), positive=True)
        require(str(params.get("per_day", "")).isdigit() and int(params["per_day"]) > 0, "Enter bottles per day.")
    elif code == "water_can":
        require(amount(params.get("min_rate")) <= amount(params.get("max_rate"), positive=True), "Check the water can rate range.")
    elif code == "room_accessory":
        for item in params.get("items") or []:
            require(clean(item.get("item")) and str(item.get("max_units", "")).isdigit(), "Each item needs a name and maximum units.")
            amount(item.get("max_rate"), positive=True)
    elif code == "weekly_meal_rates":
        for meal in ("breakfast", "lunch", "dinner"):
            amount(params.get(meal))
    elif code == "fooding_daily_rate":
        require(params.get("rates") and all(amount(r, positive=True) for r in params["rates"]), "Enter the approved daily rates.")
    else:
        raise ValueError("Unknown policy type.")


def create(db, u, p):
    finance(u)
    code = clean(p.get("code"))
    require(code in CODES, "Choose a policy type.")
    params = p.get("params")
    _validate_params(code, params)
    note = clean(p.get("source_note"), 1000)
    require(note, "Name the approved source of this policy.")
    if p.get("source_doc"):
        allow_doc(db, u, p["source_doc"])
    start = day(p["effective_from"]) if p.get("effective_from") else None
    pid = insert(db, "policy", code=code, label=CODES[code], params=json.dumps(params), effective_from=start, status="Pending confirmation",
                 requires_authorization=1 if p.get("requires_authorization") or code == "car_per_km" else 0, source_note=note,
                 source_doc=p.get("source_doc") or None, created_by=u["id"], created=now())
    audit(db, u["id"], "Proposed policy", "policy", pid, f"{code}: {note}")
    return pid


def revise(db, u, pid, p):
    """Change a rule's values. A rule awaiting confirmation is corrected in place; a confirmed rule is never
    overwritten: the change becomes a new version, awaiting confirmation, from the date given."""
    finance(u)
    pol = one(db, "SELECT * FROM policy WHERE id=?", (pid,))
    params = p.get("params")
    _validate_params(pol["code"], params)
    note = clean(p.get("note"), 1000)
    if pol["status"] == "Pending confirmation":
        require(json.loads(pol["params"]) != params or p.get("effective_from"), "Nothing changed.")
        start = day(p["effective_from"]) if p.get("effective_from") else pol["effective_from"]
        db.execute("UPDATE policy SET params=?,effective_from=? WHERE id=?", (json.dumps(params), start, pid))
        audit(db, u["id"], "Edited policy awaiting confirmation", "policy", pid, json.dumps(dict(before=json.loads(pol["params"]), after=params, note=note))[:4000])
        return pid
    require(pol["status"] == "Confirmed", "Only a confirmed rule or one awaiting confirmation can be changed.")
    require(p.get("effective_from"), "Enter the date the new values start.")
    require(note, "Say where the new values come from (memo, chart or who approved).")
    return create(db, u, dict(code=pol["code"], params=params, effective_from=p["effective_from"],
                              requires_authorization=pol["requires_authorization"], source_note=f"Revision of rule #{pid}: {note}"))


def decide(db, u, pid, p):
    sign(u)
    pol = one(db, "SELECT * FROM policy WHERE id=?", (pid,))
    decision = p.get("decision")
    note = clean(p.get("note"), 1000)
    if decision == "Retire":
        require(pol["status"] == "Confirmed", "Only a confirmed policy can be retired.")
        end = day(p.get("effective_to"))
        require(end >= pol["effective_from"] and note, "Enter the last effective date and the reason.")
        db.execute("UPDATE policy SET effective_to=?,status=CASE WHEN ?<date('now') THEN 'Retired' ELSE status END WHERE id=?", (end, end, pid))
    elif decision == "Reject":
        require(pol["status"] == "Pending confirmation" and note, "Give the reason for rejecting this policy.")
        db.execute("UPDATE policy SET status='Rejected',confirmed_by=?,confirmed=?,confirm_note=? WHERE id=?", (u["id"], now(), note, pid))
    elif decision == "Confirm":
        require(pol["status"] == "Pending confirmation", "This policy is not awaiting confirmation.")
        start = day(p.get("effective_from") or pol["effective_from"])
        require(note, "Record the approval reference for this policy.")
        clash = db.execute("SELECT id FROM policy WHERE code=? AND status='Confirmed' AND effective_from>=?", (pol["code"], start)).fetchone()
        require(not clash, "A confirmed policy of this type already starts on or after this date.")
        previous_end = (date.fromisoformat(start) - timedelta(days=1)).isoformat()
        db.execute("UPDATE policy SET effective_to=? WHERE code=? AND status='Confirmed' AND (effective_to IS NULL OR effective_to>=?)", (previous_end, pol["code"], start))
        db.execute("UPDATE policy SET status='Confirmed',effective_from=?,confirmed_by=?,confirmed=?,confirm_note=? WHERE id=?", (start, u["id"], now(), note, pid))
    else:
        raise ValueError("Confirm, reject or retire the policy.")
    audit(db, u["id"], decision + " policy", "policy", pid, note)
    return pid


def active(db, code, when, provisional=False):
    """The confirmed policy in force on a date. With provisional=True, fall back to the newest policy still awaiting
    confirmation, so screens that only flag (never deduct) can warn before a Signatory confirms the rules."""
    r = db.execute("SELECT * FROM policy WHERE code=? AND status IN ('Confirmed','Retired') AND effective_from<=? AND (effective_to IS NULL OR effective_to>=?) ORDER BY effective_from DESC,id DESC LIMIT 1",
                   (code, when, when)).fetchone()
    if not r and provisional:
        r = db.execute("SELECT * FROM policy WHERE code=? AND status='Pending confirmation' AND coalesce(effective_from,'')<=? ORDER BY coalesce(effective_from,'') DESC,id DESC LIMIT 1",
                       (code, when)).fetchone()
    if not r:
        return None
    r = dict(r)
    r["params"] = json.loads(r["params"])
    return r


# ---------------------------------------------------------------------------
# Line evaluation
# ---------------------------------------------------------------------------

def _dec(value):
    if value in (None, ""):
        return None
    return amount(value)


def evaluate(db, line, provisional=False):
    """Return the policy result for one expense line. No data is written."""
    when = day(line.get("date"))
    claimed = amount(line.get("claimed") or "0")
    code = rule_for(line.get("category"))
    out = dict(rule=code, rule_label=CODES.get(code, "Manual verification"), claimed=fmt(claimed), eligible=None,
               proposed_deduction=None, policy=None, explanation=[], issues=[], manual_review=False)
    if str(line.get("payer") or "").casefold().startswith("company"):
        out.update(eligible="0", proposed_deduction=fmt(claimed), manual_review=True)
        out["issues"].append("Paid by the company (for example a company QR payment). It must not be reimbursed again; record it under Payments if not already recorded.")
        return out
    if not code:
        out["manual_review"] = True
        out["explanation"].append("No automatic rule for this category. Accounts verifies the bill and records any deduction with a reason.")
        return out
    pol = active(db, code, when, provisional)
    if pol and pol["status"] == "Pending confirmation":
        out["provisional"] = True
    if not pol:
        pending = db.execute("SELECT 1 FROM policy WHERE code=? AND status='Pending confirmation'", (code,)).fetchone()
        out["manual_review"] = True
        out["issues"].append(f"No confirmed {CODES[code].lower()} policy on {when}." + (" A policy is awaiting Signatory confirmation." if pending else ""))
        return out
    out["policy"] = pol["id"]
    params = pol["params"]
    verified = _dec(line.get("verified_km"))
    claimed_km = _dec(line.get("claimed_km"))
    native = str(line.get("native_place") or "").casefold() in {"1", "true", "yes"}
    exception = clean(line.get("exception_ref"))
    eligible = None
    if code in {"petrol_per_km", "car_per_km"}:
        rate = Decimal(params["rate"])
        if code == "car_per_km" and not clean(line.get("authorization_ref")):
            out["issues"].append("Car travel needs the special authority's confirmation reference.")
            out["manual_review"] = True
        if verified is None:
            out["issues"].append("Enter the Tracko-field verified distance (km) and attach the evidence.")
            out["manual_review"] = True
        else:
            limit = verified * rate
            eligible = min(claimed, limit)
            out["explanation"].append(f"Verified {fmt(verified)} km x Rs.{fmt(rate)} = Rs.{fmt(limit)}; claimed Rs.{fmt(claimed)}; eligible is the lower: Rs.{fmt(eligible)}.")
            if claimed_km is not None and claimed_km != verified:
                out["explanation"].append(f"Claimed distance {fmt(claimed_km)} km differs from verified {fmt(verified)} km.")
    elif code == "auto_band_chart":
        distance = verified if verified is not None else claimed_km
        if distance is None:
            out["issues"].append("Enter the journey distance in km.")
            out["manual_review"] = True
        elif -distance.as_tuple().exponent > int(params.get("max_decimals", 2)):
            out["issues"].append(f"{distance} km has more than two decimal places. Accounts decides the applicable band.")
            out["manual_review"] = True
        else:
            band = next((b for b in params["bands"] if Decimal(b["min"]) <= distance <= Decimal(b["max"])), None)
            if band is None:
                out["issues"].append(f"{fmt(distance)} km is outside the approved chart. The chart is not extrapolated; manual review is needed.")
                out["manual_review"] = True
            else:
                cap = Decimal(band["amount"])
                eligible = min(claimed, cap)
                out["explanation"].append(f"{fmt(distance)} km falls in the {band['min']}-{band['max']} km band (Rs.{band['amount']}); claimed Rs.{fmt(claimed)}; eligible Rs.{fmt(eligible)}.")
        if line.get("separate_auto"):
            out["issues"].append("Separate auto arrangement: needs senior authority permission.")
            out["manual_review"] = True
    elif code == "water_bottle":
        days = _dec(line.get("days")) or _dec(line.get("qty")) or Decimal(1)
        cap = days * Decimal(params["rate"]) * int(params.get("per_day", 1))
        if native:
            eligible = Decimal(0)
            out["issues"].append("Native-place staff are not eligible for water bottles.")
        else:
            eligible = min(claimed, cap)
            out["explanation"].append(f"{fmt(days)} day(s) x {params.get('per_day', 1)} bottle x Rs.{params['rate']} = Rs.{fmt(cap)}; eligible Rs.{fmt(eligible)}.")
        if exception:
            out["issues"].append(f"Special bottle allowance cited ({exception}). Accounts decides whether more than the standard amount is allowed.")
            out["manual_review"] = True
    elif code == "water_can":
        qty = _dec(line.get("qty")) or Decimal(1)
        unit = claimed / qty if qty else claimed
        low, high = Decimal(params["min_rate"]), Decimal(params["max_rate"])
        cap = qty * high
        eligible = min(claimed, cap)
        out["explanation"].append(f"{fmt(qty)} can(s); approved range Rs.{params['min_rate']}-{params['max_rate']} per can; eligible up to Rs.{fmt(cap)}.")
        if unit < low or unit > high:
            out["issues"].append(f"Rate per can Rs.{fmt(unit.quantize(Decimal('0.01'), rounding=ROUND_HALF_UP))} is outside the approved range.")
        out["issues"].append("Coordinator approval of the water can arrangement is required.")
        out["manual_review"] = True
    elif code == "room_accessory":
        item = clean(line.get("item") or line.get("description")).casefold()
        match = next((i for i in params["items"] if i["item"].casefold() == item or re.sub(r"[^a-z]", "", i["item"].casefold()) == re.sub(r"[^a-z]", "", item)), None)
        if not match:
            out["issues"].append(f"'{line.get('item') or line.get('description')}' is not on the approved accessories chart. Manual review needed.")
            out["manual_review"] = True
        else:
            qty = _dec(line.get("qty")) or Decimal(1)
            units = min(qty, Decimal(match["max_units"]))
            unit_price = _dec(line.get("unit_price")) or (claimed / qty if qty else claimed)
            cap = units * min(unit_price, Decimal(match["max_rate"]))
            eligible = min(claimed, cap)
            out["explanation"].append(f"{match['item']}: {fmt(units)} unit(s) allowed (max {match['max_units']}) x up to Rs.{match['max_rate']} = Rs.{fmt(cap)}; eligible Rs.{fmt(eligible)}.")
    elif code == "fooding_daily_rate":
        days = _dec(line.get("days")) or Decimal(1)
        rate = _dec(line.get("unit_rate"))
        if native:
            eligible = Decimal(0)
            out["issues"].append("Native-place staff are not eligible for expense fooding.")
        elif rate is None or fmt(rate) not in {fmt(Decimal(r)) for r in params["rates"]}:
            out["issues"].append(f"The daily rate must be one of the approved rates (Rs.{', Rs.'.join(params['rates'])}) confirmed with the coordinator.")
            out["manual_review"] = True
        else:
            cap = days * rate
            eligible = min(claimed, cap)
            out["explanation"].append(f"{fmt(days)} day(s) x Rs.{fmt(rate)} = Rs.{fmt(cap)}; eligible Rs.{fmt(eligible)}.")
    if eligible is not None:
        out["eligible"] = fmt(eligible)
        out["proposed_deduction"] = fmt(claimed - eligible)
    if code not in NO_BILL and not line.get("has_evidence"):
        out["issues"].append("Supporting bill or evidence is missing.")
    return out


# ---------------------------------------------------------------------------
# Claim checks
# ---------------------------------------------------------------------------

def _line_input(db, claim, line):
    fields = line.get("fields") or {}
    has_evidence = bool(line.get("source") or line.get("attachments"))
    return dict(date=line["date"], category=line["category"], claimed=line["gross"], description=line["description"], qty=line["qty"],
                unit_rate=line["unit_rate"], verified_km=fields.get("tracko_km"), claimed_km=fields.get("distance_km"),
                days=fields.get("days"), item=fields.get("item"), unit_price=fields.get("unit_price"), payer=fields.get("payer"),
                native_place=fields.get("native_place"), exception_ref=fields.get("exception_ref"),
                authorization_ref=fields.get("authorization_ref"), separate_auto=fields.get("separate_auto"), has_evidence=has_evidence)


def _norm(text):
    return re.sub(r"[^a-z0-9]", "", str(text or "").casefold())


def duplicate_bills(db, claim_id, line):
    fields = line.get("fields") or {}
    number = _norm(fields.get("bill_number"))
    if not number:
        return []
    matches = []
    for other in rows(db, "SELECT l.id,l.claim,l.gross,l.date,w.fields FROM line l JOIN line_worksheet w ON w.line=l.id JOIN claim c ON c.id=l.claim WHERE l.id!=? AND c.stage!='Rejected'", (line.get("id") or -1,)):
        f = json.loads(other["fields"])
        if _norm(f.get("bill_number")) != number:
            continue
        same_vendor = _norm(f.get("vendor")) and _norm(f.get("vendor")) == _norm(fields.get("vendor"))
        same_date = f.get("bill_date") and f.get("bill_date") == fields.get("bill_date")
        same_amount = line.get("gross") not in (None, "") and Decimal(other["gross"]) == Decimal(str(line["gross"]))
        if same_vendor or same_date or same_amount:
            matches.append(f"Bill {fields.get('bill_number')} also appears on claim FL-{other['claim']:05d}, line {other['id']}")
    return matches


def overlaps(db, claim, line, rule):
    """Water bottles against water cans and fooding for the same person and day."""
    if rule != "water_bottle":
        return []
    found = []
    person, when = claim["person"], line["date"]
    others = rows(db, "SELECT l.id,l.category,c.kind,c.id claim FROM line l JOIN claim c ON c.id=l.claim WHERE c.person=? AND c.stage!='Rejected' AND l.id!=? AND l.date=?", (person, line["id"], when))
    for o in others:
        r = rule_for(o["category"])
        if r == "water_can":
            found.append(f"Water can also claimed on {when} (claim FL-{o['claim']:05d}); bottles are generally not allowed with water cans.")
        elif r == "fooding_daily_rate" or o["kind"] == "Fooding":
            found.append(f"Fooding also claimed on {when} (claim FL-{o['claim']:05d}); a separate water bottle claim is not allowed with expense fooding.")
    for roster in rows(db, "SELECT id,payload FROM fooding_roster WHERE person=? AND status NOT IN ('Rejected') AND week_start<=? AND week_end>=?", (person, when, when)):
        for d in json.loads(roster["payload"]).get("days", []):
            if d.get("date") == when and any(d.get(m) for m in ("breakfast", "lunch", "dinner")):
                found.append(f"Weekly fooding roster {roster['id']} covers {when}. Check whether a water bottle is also allowed.")
    return found


def claim_check(db, u, cid):
    finance(u)
    c = detail(db, u, cid)
    require(c["kind"] == "Expenses", "Policy checks apply to expense claims.")
    out, claimed, eligible_total, proposed_total = [], Decimal(0), Decimal(0), Decimal(0)
    for line in c["lines"]:
        result = evaluate(db, _line_input(db, c, line))
        result["issues"] += duplicate_bills(db, cid, line)
        result["issues"] += overlaps(db, c, line, result["rule"])
        existing = [d for d in c["deduction_rows"] if d["line"] == line["id"] and d["status"] in {"Proposed", "Approved"}]
        result.update(line=line["id"], date=line["date"], category=line["category"], description=line["description"],
                      existing_deductions=[dict(id=d["id"], amount=d["amount"], status=d["status"]) for d in existing])
        claimed += Decimal(line["gross"])
        if result["eligible"] is not None:
            eligible_total += Decimal(result["eligible"])
            proposed_total += Decimal(result["proposed_deduction"])
        out.append(result)
    summary = dict(claimed=fmt(claimed), eligible_where_calculated=fmt(eligible_total), policy_deductions=fmt(proposed_total),
                   approved_deductions=c["deductions"], proposed_pending=fmt(sum((Decimal(d["amount"]) for d in c["deduction_rows"] if d["status"] == "Proposed"), Decimal(0))),
                   advances=c["advances"], company_payments=fmt(Decimal(c["qr"]) + Decimal(c["direct"])), hold=c["hold_amount"],
                   balance=c["balance"], manual_review=sum(1 for r in out if r["manual_review"]))
    return dict(claim=cid, version=c["version"], stage=c["stage"], lines=out, summary=summary)


def propose_deductions(db, u, cid, p):
    """Record policy shortfalls as *proposed* deductions. A Signatory decides them."""
    finance(u)
    check = claim_check(db, u, cid)
    require(str(check["version"]) == str(p.get("version")), "This claim changed. Reopen it before continuing.")
    require(check["stage"] in {"Submitted", "Verified", "On hold"}, "This claim is closed.")
    source = p.get("source")
    require(source, "Select the verification evidence (for example the Tracko-field report) for the deductions.")
    allow_doc(db, u, source)
    wanted = {int(x) for x in p.get("lines") or []}
    made = []
    for r in check["lines"]:
        if wanted and r["line"] not in wanted:
            continue
        if not r["proposed_deduction"] or Decimal(r["proposed_deduction"]) <= 0 or r["existing_deductions"]:
            continue
        reason = f"{r['rule_label']}: " + " ".join(r["explanation"]) + (" Issues: " + " ".join(r["issues"]) if r["issues"] else "")
        did = insert(db, "deduction", line=r["line"], amount=r["proposed_deduction"], reason=reason[:1500], source=source, reviewer=u["id"], status="Proposed")
        insert(db, "expense_check", claim=cid, line=r["line"], rule=r["rule"], policy=r["policy"], claimed=r["claimed"], eligible=r["eligible"],
               proposed_deduction=r["proposed_deduction"], explanation=" ".join(r["explanation"]), issues=json.dumps(r["issues"]),
               deduction=did, checked_by=u["id"], checked=now())
        made.append(did)
    require(made, "No new policy deductions to propose.")
    db.execute("INSERT OR IGNORE INTO evidence VALUES(?,?)", (cid, source))
    db.execute("UPDATE claim SET stage=CASE WHEN stage='Verified' THEN 'Submitted' ELSE stage END,version=version+1 WHERE id=?", (cid,))
    audit(db, u["id"], "Proposed policy deductions", "claim", cid, f"{len(made)} proposed deduction(s) from policy checks")
    return made


def preview_line(db, u, p):
    """Check a draft line before it is saved, including duplicate bill numbers."""
    finance(u)
    result = evaluate(db, p)
    result["issues"] += duplicate_bills(db, None, {"id": None, "gross": p.get("claimed"), "fields": {k: p.get(k) for k in ("bill_number", "vendor", "bill_date")}})
    return result
