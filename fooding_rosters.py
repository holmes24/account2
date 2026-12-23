"""Weekly meal rosters. Approval is separate from recording the cash advance."""
import json
from datetime import date, timedelta
from decimal import Decimal
from io import BytesIO

from accounts import allow_doc, finance, sign
from database import amount, clean, day, fmt, insert, now, one, require, rows

SCHEMA = """
CREATE TABLE IF NOT EXISTS fooding_roster(
 id INTEGER PRIMARY KEY, person INTEGER NOT NULL REFERENCES person, pcs INTEGER REFERENCES person,
 ulb TEXT NOT NULL, week_start TEXT NOT NULL, week_end TEXT NOT NULL,
 status TEXT NOT NULL, gross TEXT NOT NULL, adjustment TEXT NOT NULL, payable TEXT NOT NULL,
 payload TEXT NOT NULL, source INTEGER REFERENCES document, creator INTEGER REFERENCES person,
 created TEXT NOT NULL, version INTEGER NOT NULL DEFAULT 1,
 reviewer INTEGER REFERENCES person, reviewed TEXT NOT NULL DEFAULT '', note TEXT NOT NULL DEFAULT '');
CREATE INDEX IF NOT EXISTS ix_fooding_week ON fooding_roster(week_start,ulb,status);
"""

MEALS = ("breakfast", "lunch", "dinner")

def _visible(u, roster):
    return u["role"] in {"Accounts", "Signatory"} or roster["person"] == u["id"] or roster["pcs"] == u["id"]

def _hydrate(db, roster):
    data = dict(roster)
    data["payload"] = json.loads(data["payload"] or "{}")
    p = one(db, "SELECT name,role FROM person WHERE id=?", (data["person"],))
    data["worker_name"] = p["name"]
    data["worker_role"] = p["role"]
    if data["pcs"]:
        data["coordinator_name"] = one(db, "SELECT name FROM person WHERE id=?", (data["pcs"],))["name"]
    if data["reviewer"]:
        data["reviewer_name"] = one(db, "SELECT name FROM person WHERE id=?", (data["reviewer"],))["name"]
    if data["source"]:
        data["source_name"] = one(db, "SELECT name FROM document WHERE id=?", (data["source"],))["name"]
    return data

def list_rosters(db, u, week_start=""):
    sql = "SELECT * FROM fooding_roster"
    args = ()
    where = ""
    if u["role"] not in {"Accounts", "Signatory"}:
        where = " WHERE (person=? OR pcs=?)"
        args = (u["id"], u["id"])
    if week_start:
        where += " AND week_start=?" if where else " WHERE week_start=?"
        args += (day(week_start),)
    sql += where
    sql += " ORDER BY week_start DESC,id DESC LIMIT 500"
    return [_hydrate(db, r) for r in rows(db, sql, args)]

def get_roster(db, u, ident):
    roster = one(db, "SELECT * FROM fooding_roster WHERE id=?", (ident,))
    require(_visible(u, roster), "This fooding roster belongs to another team.")
    return _hydrate(db, roster)

def _build(db, u, p, exclude=None, ulb=None, pcs=None):
    """ulb and pcs: the place and coordinator written on the week's list, when they differ from the worker's own."""
    finance(u)
    worker = one(db, "SELECT * FROM person WHERE id=?", (p.get("person"),))
    listed, ulb = ulb, clean(ulb or p.get("ulb"), 120)
    require(ulb and (listed or ulb.casefold() == worker["ulb"].casefold()), "Choose the worker’s assigned ULB.")
    start = day(p.get("week_start"))
    begin = date.fromisoformat(start)
    require(begin.weekday() == 0, "A weekly fooding roster must start on Monday.")
    end = (begin + timedelta(days=6)).isoformat()
    day_rows = p.get("days")
    require(isinstance(day_rows, list) and len(day_rows) == 7, "Enter all seven days from Monday to Sunday.")
    normalized_days = []
    gross = Decimal(0)
    rates = p.get("rates") or {}
    normalized_rates = {}
    for meal in MEALS:
        rate = amount(rates.get(meal, "0"))
        require(rate >= 0, "Meal rates cannot be negative.")
        normalized_rates[meal] = fmt(rate)
    for i, row in enumerate(day_rows):
        stamp = day(row.get("date"))
        require(stamp == (begin + timedelta(days=i)).isoformat(), "Meal dates must be consecutive Monday through Sunday.")
        day_data = {"date": stamp, "reason": clean(row.get("reason"), 250)}
        for meal in MEALS:
            eligible = row.get(meal, False)
            require(eligible in (True, False, 0, 1), "Meal eligibility must be checked or unchecked.")
            count = 1 if eligible else 0
            day_data[meal] = count
            gross += Decimal(count) * Decimal(normalized_rates[meal])
        normalized_days.append(day_data)
    require(all(not any(d[m] for d in normalized_days) or Decimal(normalized_rates[m]) > 0 for m in MEALS),
            "Enter an approved rate for each meal that is included.")
    adjustment = amount(p.get("previous_adjustment") or "0")
    require(adjustment >= 0 and adjustment <= gross, "The prior-week adjustment must be between zero and this week’s meal total.")
    reason = clean(p.get("adjustment_reason"), 500)
    previous_week = clean(p.get("previous_week"), 80)
    require(adjustment == 0 or (reason and previous_week), "For a prior-week adjustment, enter the previous week and reason. The coordinator must confirm it before approval.")
    source = p.get("source") or None
    if source:
        allow_doc(db, u, source)
    note = clean(p.get("note"), 1000)
    require(source or note, "Add the approved fooding rate source or an Accounts note.")
    existing = db.execute("SELECT 1 FROM fooding_roster WHERE person=? AND week_start=? AND status!='Rejected' AND id IS NOT ?", (worker["id"], start, exclude)).fetchone()
    require(not existing, "A roster already exists for this worker and week.")
    payload = dict(rates=normalized_rates, days=normalized_days, previous_week=previous_week,
                   adjustment_reason=reason, account_note=note)
    if Decimal(p.get("leave_deduction") or "0") > 0:  # the part of the adjustment that came from recorded leave
        payload["leave_deduction"] = fmt(min(amount(p["leave_deduction"]), adjustment))
    for key in ("prepared_from", "review_required", "changed_days", "rate_policy", "rate_change", "leave_note"):
        if p.get(key) not in (None, "", []):
            payload[key] = p[key]
    return dict(person=worker["id"], pcs=pcs or worker["pcs"], ulb=ulb, week_start=start, week_end=end, gross=fmt(gross),
                adjustment=fmt(adjustment), payable=fmt(gross-adjustment), payload=json.dumps(payload), source=source)


def create_roster(db, u, p, ulb=None, pcs=None):
    fields = _build(db, u, p, ulb=ulb, pcs=pcs)
    ulb, start, gross = fields["ulb"], fields["week_start"], Decimal(fields["gross"])
    ident = insert(db, "fooding_roster", status="Draft", creator=u["id"], created=now(), **fields)
    from database import audit
    audit(db, u["id"], "Prepared weekly fooding roster", "fooding_roster", ident, f"{ulb} · {start} · {fmt(gross)}")
    from fooding_weeks import apply_leave
    apply_leave(db, u, ident)
    return ident

def edit_roster(db, u, ident, p):
    """Change a draft roster. Submitted and approved rosters are not edited."""
    r = one(db, "SELECT * FROM fooding_roster WHERE id=?", (ident,))
    require(r["status"] == "Draft", "Only a draft roster can be edited. Hold and resume it to return it to draft.")
    require(int(p.get("version", 0)) == r["version"], "This roster changed. Refresh and review it again.")
    old = json.loads(r["payload"] or "{}")
    for key in ("prepared_from", "review_required", "changed_days", "rate_policy", "rate_change", "leave_deduction", "leave_note"):
        if key in old and key not in p:
            p[key] = old[key]
    fields = _build(db, u, {**p, "person": r["person"], "week_start": r["week_start"]}, exclude=ident, ulb=r["ulb"], pcs=r["pcs"])
    db.execute("UPDATE fooding_roster SET " + ",".join(f"{k}=?" for k in fields) + ",version=version+1 WHERE id=?", (*fields.values(), ident))
    from database import audit
    audit(db, u["id"], "Edited weekly fooding roster", "fooding_roster", ident, f"{r['gross']} -> {fields['gross']}")
    from fooding_weeks import apply_leave
    apply_leave(db, u, ident)
    return ident


def prepare_next_week(db, u, ident):
    """Copy a roster into the following Monday-Sunday week. Accounts must review eligibility before submitting."""
    from expense_policies import active
    finance(u)
    r = one(db, "SELECT * FROM fooding_roster WHERE id=?", (ident,))
    payload = json.loads(r["payload"])
    begin = date.fromisoformat(r["week_start"]) + timedelta(days=7)
    worker = one(db, "SELECT * FROM person WHERE id=?", (r["person"],))
    days = []
    for i, d in enumerate(payload["days"]):
        days.append({"date": (begin + timedelta(days=i)).isoformat(), "reason": "", **{m: d.get(m, 0) for m in MEALS}})
    rates, policy, note = payload["rates"], None, payload.get("account_note") or ""
    pol = active(db, "weekly_meal_rates", begin.isoformat())
    if pol:
        rates = {m: pol["params"][m] for m in MEALS}
        policy = pol["id"]
        note = f"Rates from confirmed policy {pol['id']}: {pol['source_note']}"
    changed = [m for m in MEALS if Decimal(rates[m]) != Decimal(payload["rates"][m])]
    return create_roster(db, u, dict(person=r["person"], ulb=worker["ulb"], week_start=begin.isoformat(), days=days, rates=rates,
                                     source=r["source"], note=note or "Copied from previous week", prepared_from=ident, review_required=True,
                                     changed_days=[], rate_policy=policy, previous_adjustment="0",
                                     **({"rate_change": changed} if changed else {})))


def roster_action(db, u, ident, p):
    r = one(db, "SELECT * FROM fooding_roster WHERE id=?", (ident,))
    require(_visible(u, r), "This fooding roster belongs to another team.")
    require(int(p.get("version", 0)) == r["version"], "This roster changed. Refresh and review it again.")
    action = clean(p.get("action"))
    note = clean(p.get("note"), 1000)
    # A coordinator without a login is recorded by Accounts, who must write what the coordinator said.
    behalf = bool(p.get("on_behalf")) and u["role"] in {"Accounts", "Signatory"}
    transitions = {
        "Coordinator hold": ({"Pending coordinator review", "Coordinator confirmed"}, "On hold"),
        "Release": ("On hold", "Coordinator confirmed"),
        "Ask change": ("Pending coordinator review", "Draft"),
        "Cancel": ({"Draft", "Pending coordinator review", "Coordinator confirmed", "Approved", "On hold"}, "Cancelled"),
        "Uncancel": ("Cancelled", "Draft"),
        "Submit": ("Draft", "Pending coordinator review"),
        "Confirm": ("Pending coordinator review", "Coordinator confirmed"),
        "Approve": ("Coordinator confirmed", "Approved"),
        "Hold": ({"Draft", "Pending coordinator review", "Coordinator confirmed"}, "On hold"),
        "Resume": ("On hold", "Draft"),
        "Reject": ({"Draft", "Pending coordinator review", "Coordinator confirmed", "On hold"}, "Rejected"),
    }
    require(action in transitions, "Choose a valid roster action.")
    allowed, target = transitions[action]
    if isinstance(allowed, str):
        require(r["status"] == allowed, "This roster is not at the right step for that action.")
    else:
        require(r["status"] in allowed, "This roster is not at the right step for that action.")
    if action in {"Submit", "Hold", "Resume", "Reject", "Cancel", "Uncancel"}:
        finance(u)
    if action == "Submit":
        require(r["pcs"] is not None, "Assign a Project Coordinator first.")
    coordinator = action in {"Confirm", "Coordinator hold", "Release", "Ask change"}
    if coordinator:
        require((u["role"] == "PCS" and u["id"] == r["pcs"]) or behalf, "Only the assigned Project Coordinator can confirm this roster."
                if action == "Confirm" else "Only the assigned Project Coordinator can do this.")
        require(not behalf or len(note) >= 3, "Write what the coordinator said, and how (for example: WhatsApp, 3 Aug).")
    if action == "Release":
        require(r["held_by"] == "Coordinator", "Accounts put this on hold. Return it to draft to continue.")
    if action == "Submit" and json.loads(r["payload"] or "{}").get("review_required"):
        require(p.get("eligibility_reviewed") is True and note,
                "This roster was copied from the previous week. Confirm that you reviewed leave, additions, exits and meal changes, and note what changed.")
    if action == "Confirm":
        if Decimal(r["adjustment"]) > 0:
            require(note, "Confirm the previous-week attendance or issue before applying this adjustment.")
    if action == "Approve":
        sign(u)
        require(r["pcs"] is not None, "Assign a Project Coordinator before approval.")
    if action in {"Hold", "Reject", "Coordinator hold", "Ask change", "Cancel"}:
        require(note, {"Ask change": "Say what should change.", "Cancel": "Give a reason for cancelling."}.get(action, "Give a reason for holding or rejecting this roster."))
    payload = json.loads(r["payload"] or "{}")
    if action in {"Confirm", "Release"} and note:
        payload["coordinator_confirmation"] = note
    elif action == "Approve" and note:
        payload["approval_note"] = note
    elif action == "Cancel":
        payload["cancel_reason"] = note
    elif action in {"Hold", "Coordinator hold"} and note:
        payload["hold_reason"] = note
    elif action == "Reject" and note:
        payload["rejection_reason"] = note
    reviewer = u["id"] if action in {"Confirm", "Approve", "Hold", "Reject", "Coordinator hold", "Release", "Ask change", "Cancel"} else r["reviewer"]
    held_by = "" if target != "On hold" else "Coordinator" if coordinator else "Accounts"
    db.execute("UPDATE fooding_roster SET status=?,reviewer=?,reviewed=?,note=?,payload=?,held_by=?,version=version+1 WHERE id=?",
               (target, reviewer, now() if reviewer else r["reviewed"], note or r["note"], json.dumps(payload), held_by, ident))
    if coordinator:
        word = {"Confirm": "Approved", "Coordinator hold": "Hold", "Release": "Released", "Ask change": "Change asked"}[action]
        db.execute("UPDATE fooding_roster SET coord_decision=?,coord_note=?,coord_by=?,coord_at=?,coord_seen=? WHERE id=?",
                   (word, note, u["id"], now(), 1 if behalf else 0, ident))
    elif action in {"Submit", "Resume", "Uncancel"}:  # the coordinator has to answer again
        db.execute("UPDATE fooding_roster SET coord_decision='',coord_note='',coord_by=NULL,coord_at='',coord_seen=1 WHERE id=?", (ident,))
    from database import audit
    audit(db, u["id"], action + " weekly fooding roster", "fooding_roster", ident, ("On the coordinator's behalf: " if coordinator and behalf else "") + note)
    from fooding_weeks import apply_leave, leave_due
    if action in {"Cancel", "Reject"}:  # a leave deduction on this list goes to the person's next draft instead
        for x in rows(db, "SELECT id FROM fooding_roster WHERE person=? AND status='Draft' ORDER BY week_start", (r["person"],)):
            apply_leave(db, u, x["id"])
    if action == "Uncancel":
        apply_leave(db, u, ident)
        require(leave_due(db, r["person"]) >= 0, "Its leave deduction was already taken on another list. Open that list first.")
    return ident

def roster_xlsx(roster):
    from openpyxl import Workbook
    from openpyxl.styles import Font, PatternFill, Alignment
    from openpyxl.utils import get_column_letter
    book = Workbook()
    sheet = book.active
    sheet.title = "Weekly fooding"
    sheet.append(["WEEKLY FOODING ADVANCE ROSTER"])
    sheet.append(["Worker", roster["worker_name"], "ULB", roster["ulb"]])
    sheet.append(["Week", f"{roster['week_start']} to {roster['week_end']}", "Status", roster["status"]])
    sheet.append(["Project coordinator", roster.get("coordinator_name", ""), "Rate source", roster.get("source_name") or roster["payload"].get("account_note", "")])
    sheet.append(["Work date", "Breakfast", "Lunch", "Dinner", "Daily total", "Day note / change"])
    payload = roster["payload"]
    totals = {m: Decimal(0) for m in MEALS}
    for record in payload["days"]:
        row_total = Decimal(0)
        row = [record["date"]]
        for meal in MEALS:
            value = Decimal(record[meal]) * Decimal(payload["rates"][meal])
            totals[meal] += value
            row_total += value
            row.append(fmt(value) if record[meal] else "—")
        row.extend([fmt(row_total), record.get("reason", "")])
        sheet.append(row)
    sheet.append(["Meal totals", *(fmt(totals[m]) for m in MEALS), fmt(sum(totals.values(), Decimal(0)))])
    sheet.append(["Less: confirmed prior-week adjustment", roster["adjustment"]])
    sheet.append(["Net payable for this week", roster["payable"]])
    sheet.append(["Adjustment reason", payload.get("adjustment_reason", "")])
    sheet.append(["Previous week reference", payload.get("previous_week", "")])
    sheet.append(["Accounts note", payload.get("account_note", "")])
    sheet.append(["Coordinator confirmation", payload.get("coordinator_confirmation", "Pending") if roster["status"] in {"Coordinator confirmed", "Approved", "Paid"} else "Pending"])
    sheet.append(["Approved by", roster.get("reviewer_name", "") if roster["status"] in {"Approved", "Paid"} else "Pending"])
    sheet.append(["Approval note", payload.get("approval_note", "")])
    sheet.freeze_panes = "A6"
    sheet.auto_filter.ref = f"A5:F{5+len(payload['days'])}"
    for cell in sheet[1]:
        cell.font = Font(bold=True, color="FFFFFF", size=14)
        cell.fill = PatternFill("solid", fgColor="174F3B")
    for cell in sheet[5]:
        cell.font = Font(bold=True, color="FFFFFF")
        cell.fill = PatternFill("solid", fgColor="356A50")
    for col, width in enumerate((24, 20, 20, 20, 22, 38), start=1):
        sheet.column_dimensions[get_column_letter(col)].width = width
    for row in sheet.iter_rows():
        for cell in row:
            cell.alignment = Alignment(vertical="center", wrap_text=True)
    output = BytesIO()
    book.save(output)
    return output.getvalue()
