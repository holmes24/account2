"""The weekly fooding list: every fooding staff member of a week on one sheet, as the office does it on paper.

From the "Process-Fooding dt.12.12.26" sheet:

    Accounts prepares the list -> coordinators check it -> Signatory approves -> Accounts pays the advance on Monday
    -> last week's leave is recorded -> its amount comes off the next list

* Only people on the fooding staff list get fooding. Each has their own breakfast, lunch and dinner rate.
* Each person's week is one fooding_roster row, so one person can be held, changed or cancelled without stopping the rest.
* Accounts' decision and the coordinator's decision are kept separately. A coordinator without a login is recorded by
  Accounts on their behalf, with what the coordinator said.
* Leave is recorded against a week already paid. Its amount is taken off the person's next draft list by itself; what
  does not fit stays owed for the week after. It never touches wages or salary.
* Recording a payment here does not move money.
"""
import difflib
import json
import re
import secrets
from datetime import date, timedelta
from decimal import Decimal
from io import BytesIO

import fooding_rosters as fr
from accounts import allow_doc, finance, person_create, sign
from database import DATA, FINANCE, amount, audit, clean, day, fmt, insert, now, one, require, rows

MEALS = fr.MEALS

SCHEMA = """
CREATE TABLE IF NOT EXISTS fooding_staff(
 person INTEGER PRIMARY KEY REFERENCES person, unit TEXT NOT NULL DEFAULT '', breakfast TEXT NOT NULL DEFAULT '0',
 lunch TEXT NOT NULL DEFAULT '0', dinner TEXT NOT NULL DEFAULT '0', active INTEGER NOT NULL DEFAULT 1,
 beneficiary INTEGER REFERENCES beneficiary, note TEXT NOT NULL DEFAULT '', author INTEGER REFERENCES person,
 created TEXT NOT NULL, modified TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS fooding_leave(
 id INTEGER PRIMARY KEY, roster INTEGER NOT NULL REFERENCES fooding_roster, person INTEGER NOT NULL REFERENCES person,
 day TEXT NOT NULL, breakfast INTEGER NOT NULL, lunch INTEGER NOT NULL, dinner INTEGER NOT NULL, amount TEXT NOT NULL,
 reason TEXT NOT NULL DEFAULT '', author INTEGER REFERENCES person, created TEXT NOT NULL, UNIQUE(roster,day));
CREATE INDEX IF NOT EXISTS ix_fooding_leave_person ON fooding_leave(person);
CREATE TABLE IF NOT EXISTS fooding_payment(
 id INTEGER PRIMARY KEY, roster INTEGER NOT NULL REFERENCES fooding_roster, batch TEXT NOT NULL, amount TEXT NOT NULL,
 paid_on TEXT NOT NULL, mode TEXT NOT NULL, utr TEXT NOT NULL DEFAULT '', paid_from TEXT NOT NULL DEFAULT '',
 beneficiary INTEGER REFERENCES beneficiary, holder TEXT NOT NULL DEFAULT '', account_no TEXT NOT NULL DEFAULT '',
 ifsc TEXT NOT NULL DEFAULT '', bank TEXT NOT NULL DEFAULT '', author INTEGER REFERENCES person, created TEXT NOT NULL,
 reversed TEXT, reversed_by INTEGER REFERENCES person, reverse_reason TEXT NOT NULL DEFAULT '');
CREATE UNIQUE INDEX IF NOT EXISTS ux_fooding_payment ON fooding_payment(roster) WHERE reversed IS NULL;
"""


def migrate(db):
    db.executescript(SCHEMA)
    have = {r["name"] for r in db.execute("PRAGMA table_info(fooding_roster)")}
    for name, ddl in (("coord_decision", "TEXT NOT NULL DEFAULT ''"), ("coord_note", "TEXT NOT NULL DEFAULT ''"),
                      ("coord_by", "INTEGER REFERENCES person"), ("coord_at", "TEXT NOT NULL DEFAULT ''"),
                      ("coord_seen", "INTEGER NOT NULL DEFAULT 1"), ("held_by", "TEXT NOT NULL DEFAULT ''")):
        if name not in have:
            db.execute(f"ALTER TABLE fooding_roster ADD COLUMN {name} {ddl}")


def _reader(u):
    require(u["role"] in FINANCE or u["role"] in ("PCS", "Auditor"), "Sign in with an Accounts, Signatory or coordinator login.")


def _ddmm(d):
    return f"{d[8:10]}/{d[5:7]}/{d[:4]}" if d else ""


def _monday(value):
    start = date.fromisoformat(day(value))
    require(start.weekday() == 0, "A fooding week starts on Monday.")
    return start


# ---------------------------------------------------------------- fooding staff

def staff(db, u):
    finance(u)
    return rows(db, """SELECT f.*,p.name,p.ulb,p.pcs,p.role,coalesce(c.name,'') coordinator_name,coalesce(b.name,'') holder,
                       coalesce(b.account_no,'') account_no FROM fooding_staff f JOIN person p ON p.id=f.person
                       LEFT JOIN person c ON c.id=p.pcs LEFT JOIN beneficiary b ON b.id=f.beneficiary
                       ORDER BY f.active DESC,p.ulb,p.name""")


def _beneficiary(db, value):
    if not value:
        return None
    k = one(db, "SELECT * FROM beneficiary WHERE id=?", (value,))
    require(not k["archived"], "These bank details are archived. Restore them first.")
    return k["id"]


def save_staff(db, u, p):
    """Add someone to the fooding staff list, or change their rates, bank account or active mark."""
    finance(u)
    pid = p.get("person")
    if not pid:
        pid = person_create(db, u, dict(name=p.get("name"), role=p.get("role") or "FS", pcs=p.get("pcs"), ulb=p.get("ulb")))
    who = one(db, "SELECT * FROM person WHERE id=?", (pid,))
    old = db.execute("SELECT * FROM fooding_staff WHERE person=?", (pid,)).fetchone()
    old = dict(old) if old else {}
    rates = {m: fmt(amount(p.get(m, old.get(m, "0")) or "0")) for m in MEALS}
    active = 1 if p.get("active", old.get("active", 1)) else 0
    require(not active or any(Decimal(r) > 0 for r in rates.values()), "Enter the rate of at least one meal.")
    note = clean(p.get("note", old.get("note", "")), 300)
    if old and note.startswith("Check the rates") and any(rates[m] != old[m] for m in MEALS):
        note = ""  # the upload asked for this check and the rates were corrected
    ulb = clean(p.get("ulb"), 120) if "ulb" in p else who["ulb"]
    require(ulb, "Enter the ULB / place.")
    pcs = p.get("pcs") or who["pcs"]
    require(pcs and one(db, "SELECT role FROM person WHERE id=?", (pcs,))["role"] == "PCS", "Choose the coordinator.")
    db.execute("UPDATE person SET ulb=?,pcs=? WHERE id=?", (ulb, pcs, pid))
    from supervisor_expenses import follow_person
    follow_person(db, pid)
    fields = dict(unit=clean(p.get("unit", old.get("unit", "")), 40), **rates, active=active,
                  beneficiary=_beneficiary(db, p.get("beneficiary", old.get("beneficiary"))),
                  note=note, modified=now())
    if old:
        db.execute("UPDATE fooding_staff SET " + ",".join(f"{k}=?" for k in fields) + " WHERE person=?", (*fields.values(), pid))
    else:
        insert(db, "fooding_staff", person=pid, author=u["id"], created=now(), **fields)
    audit(db, u["id"], "Fooding staff changed" if old else "Fooding staff added", "person", pid,
          f"{who['name']} · B ₹{rates['breakfast']} L ₹{rates['lunch']} D ₹{rates['dinner']}" + ("" if active else " · fooding stopped"))
    return pid


# ---------------------------------------------------------------- leave carried to the next list

def leave_due(db, person, exclude=0):
    """Leave amount not yet taken off a list. A held list keeps its deduction; a cancelled or rejected one gives it back."""
    total = sum((Decimal(r["amount"]) for r in db.execute("SELECT amount FROM fooding_leave WHERE person=?", (person,))), Decimal(0))
    for r in db.execute("SELECT payload FROM fooding_roster WHERE person=? AND id!=? AND status NOT IN ('Rejected','Cancelled')", (person, exclude)):
        total -= Decimal(json.loads(r["payload"] or "{}").get("leave_deduction") or "0")
    return total


def _leave_text(db, person):
    r = rows(db, "SELECT day,reason FROM fooding_leave WHERE person=? ORDER BY day DESC LIMIT 7", (person,))
    return "Leave " + ", ".join(_ddmm(x["day"]) for x in reversed(r)) if r else ""


def apply_leave(db, u, ident):
    """Set the leave deduction of one draft to what is owed, as far as this week's amount allows."""
    r = one(db, "SELECT * FROM fooding_roster WHERE id=?", (ident,))
    if r["status"] != "Draft":
        return Decimal(0)
    payload = json.loads(r["payload"])
    old = Decimal(payload.get("leave_deduction") or "0")
    manual = Decimal(r["adjustment"]) - old
    new = max(Decimal(0), min(leave_due(db, r["person"], ident), Decimal(r["gross"]) - manual))
    if new == old:
        return new
    payload["leave_deduction"] = fmt(new)
    if new:
        payload["leave_note"] = _leave_text(db, r["person"])
        payload["previous_week"] = payload.get("previous_week") or "Earlier paid week"
        payload["adjustment_reason"] = payload.get("adjustment_reason") or payload["leave_note"]
    else:
        payload.pop("leave_note", None)
        if not manual:
            payload["previous_week"] = payload["adjustment_reason"] = ""
    db.execute("UPDATE fooding_roster SET adjustment=?,payable=?,payload=?,version=version+1 WHERE id=?",
               (fmt(manual + new), fmt(Decimal(r["gross"]) - manual - new), json.dumps(payload), ident))
    audit(db, u["id"], "Leave deduction on fooding list", "fooding_roster", ident, f"{fmt(old)} -> {fmt(new)}")
    return new


def save_leave(db, u, ident, p):
    """Meals not taken in a week whose advance was already paid. Replaces what was recorded for that week."""
    finance(u)
    r = one(db, "SELECT * FROM fooding_roster WHERE id=?", (ident,))
    require(r["status"] == "Paid" or (r["status"] == "Approved" and Decimal(r["payable"]) == 0),
            "Leave is recorded after the week's advance is paid. Before that, edit the days on the list.")
    payload = json.loads(r["payload"])
    by_day = {d["date"]: d for d in payload["days"]}
    reason = clean(p.get("reason"), 300)
    items, seen = [], set()
    for x in p.get("days") or []:
        when = day(x.get("date"))
        require(when in by_day and when not in seen, "Choose each day of this week once.")
        seen.add(when)
        missed = {m: 1 if x.get(m) else 0 for m in MEALS}
        require(all(not missed[m] or by_day[when][m] for m in MEALS), f"A meal marked on {_ddmm(when)} was not on the list.")
        if any(missed.values()):
            items.append((when, missed, sum((Decimal(payload["rates"][m]) for m in MEALS if missed[m]), Decimal(0))))
    require(not items or len(reason) >= 3, "Say who confirmed the leave, or the reason.")
    db.execute("DELETE FROM fooding_leave WHERE roster=?", (ident,))
    for when, missed, value in items:
        insert(db, "fooding_leave", roster=ident, person=r["person"], day=when, amount=fmt(value), reason=reason,
               author=u["id"], created=now(), **missed)
    for x in rows(db, "SELECT id FROM fooding_roster WHERE person=? AND status='Draft' AND week_start>? ORDER BY week_start", (r["person"], r["week_start"])):
        apply_leave(db, u, x["id"])
    require(leave_due(db, r["person"]) >= 0, "Part of this leave is already taken off a later list. Return that list to draft or cancel it first.")
    total = fmt(sum((x[2] for x in items), Decimal(0)))
    audit(db, u["id"], "Fooding leave recorded", "fooding_roster", ident,
          (f"{len(items)} day(s), ₹{total} to take off the next list: {reason}" if items else "Leave removed"))
    return dict(id=ident, amount=total, due=fmt(leave_due(db, r["person"])))


# ---------------------------------------------------------------- the week's list

def _next_step(r):
    return {"Draft": "Accounts: send to coordinator", "Pending coordinator review": "Coordinator to check", "Coordinator confirmed": "Signatory to approve",
            "Approved": "Accounts to pay" if Decimal(r["payable"]) else "Nothing to pay", "Paid": "Paid",
            "On hold": "Held by " + ("coordinator" if r["held_by"] == "Coordinator" else "Accounts")}.get(r["status"], r["status"])


def _details(payload, count):
    rate = sum((Decimal(payload["rates"][m]) for m in MEALS), Decimal(0))
    used = [d["date"] for d in payload["days"] if any(d[m] for m in MEALS)]
    text = f"₹{fmt(rate)} per day"
    if used and len(used) < 7:
        text += f", {_ddmm(used[0])} to {_ddmm(used[-1])}" if len(used) > 1 else f", {_ddmm(used[0])}"
    return text


def week(db, u, start):
    _reader(u)
    begin = _monday(start)
    start = begin.isoformat()
    where, args = "", [start]
    if u["role"] == "PCS":
        where, args = " AND r.pcs=?", [start, u["id"]]
    money = u["role"] in FINANCE
    paid = {x["roster"]: x for x in rows(db, "SELECT * FROM fooding_payment WHERE reversed IS NULL")}
    leave = {}
    for x in rows(db, "SELECT * FROM fooding_leave"):
        leave.setdefault(x["roster"], []).append(x)
    items, totals = [], dict(gross=Decimal(0), adjustment=Decimal(0), payable=Decimal(0), held=Decimal(0), to_pay=Decimal(0), paid=Decimal(0))
    for r in rows(db, """SELECT r.*,p.name worker_name,coalesce(c.name,'') coordinator_name,coalesce(k.name,'') coord_by_name,
                         coalesce(f.unit,'') unit,f.beneficiary,coalesce(b.name,'') holder,coalesce(b.account_no,'') account_no,coalesce(b.ifsc,'') ifsc
                         FROM fooding_roster r JOIN person p ON p.id=r.person LEFT JOIN person c ON c.id=r.pcs LEFT JOIN person k ON k.id=r.coord_by
                         LEFT JOIN fooding_staff f ON f.person=r.person LEFT JOIN beneficiary b ON b.id=f.beneficiary
                         WHERE r.week_start=?""" + where + " ORDER BY c.name,r.ulb,p.name", args):
        payload = json.loads(r.pop("payload"))
        days = {m: sum(d[m] for d in payload["days"]) for m in MEALS}
        out = {k: r[k] for k in ("id", "person", "pcs", "ulb", "status", "gross", "adjustment", "payable", "version", "worker_name", "coordinator_name",
                                 "unit", "coord_decision", "coord_note", "coord_by_name", "coord_at", "held_by")}
        out.update(on_leave=_on_leave(db, r["person"], start), source=r["source"], previous_week=payload.get("previous_week") or "", review_required=bool(payload.get("review_required")))
        out.update(days=days, rates=payload["rates"], meal_days=payload["days"], next=_next_step(r), leave_deduction=payload.get("leave_deduction") or "0",
                   deduction_reason=payload.get("adjustment_reason") or "", details=_details(payload, days), note=payload.get("account_note") or "",
                   accounts_decision={"Cancelled": "Cancelled", "Rejected": "Rejected"}.get(r["status"], "Hold" if r["held_by"] == "Accounts" and r["status"] == "On hold"
                                                                                           else "Draft" if r["status"] == "Draft" else "Include"),
                   accounts_note=payload.get("hold_reason") or "" if r["status"] == "On hold" and r["held_by"] == "Accounts"
                   else payload.get("cancel_reason") or "" if r["status"] == "Cancelled" else "",
                   unseen=bool(r["coord_at"] and not r["coord_seen"]), leave=leave.get(r["id"], []))
        if money:
            y = paid.get(r["id"])
            out.update(beneficiary=r["beneficiary"], holder=r["holder"], account_no=r["account_no"], has_bank=bool(r["account_no"] and r["ifsc"]),
                       payment=dict(id=y["id"], paid_on=y["paid_on"], utr=y["utr"], mode=y["mode"], paid_from=y["paid_from"]) if y else None)
        items.append(out)
        if r["status"] in ("Cancelled", "Rejected"):
            continue
        if r["status"] == "On hold":
            totals["held"] += Decimal(r["payable"])
            continue
        for k in ("gross", "adjustment", "payable"):
            totals[k] += Decimal(r[k])
        if r["status"] == "Approved":
            totals["to_pay"] += Decimal(r["payable"])
        if r["status"] == "Paid":
            totals["paid"] += Decimal(r["payable"])
    missing = []
    if money:
        listed = {x["person"] for x in items}
        missing = [dict(person=s["person"], name=s["name"], ulb=s["ulb"], coordinator_name=s["coordinator_name"], due=fmt(leave_due(db, s["person"])))
                   for s in staff(db, u) if s["active"] and s["person"] not in listed]
    return dict(week_start=start, week_end=(begin + timedelta(days=6)).isoformat(), items=items, missing=missing,
                totals={k: fmt(v) for k, v in totals.items()}, unseen=sum(1 for x in items if x["unseen"]) if money else 0)


def _on_leave(db, person, start):
    """Days of the week this person is marked on leave under Sheets being checked, Holidays and leave."""
    last = (date.fromisoformat(start) + timedelta(days=6)).isoformat()
    return [r["day"] for r in rows(db, "SELECT DISTINCT day FROM review_holiday WHERE person=? AND day BETWEEN ? AND ? ORDER BY day", (person, start, last))]


def summary(db, u):
    """One line per week for Home, Approvals and Payments: how many staff and how much at each step."""
    _reader(u)
    out = {}
    where, args = (" WHERE pcs=?", (u["id"],)) if u["role"] == "PCS" else ("", ())
    for r in rows(db, "SELECT week_start,week_end,status,payable FROM fooding_roster" + where + " ORDER BY week_start", args):
        w = out.setdefault(r["week_start"], dict(week_start=r["week_start"], week_end=r["week_end"], draft=0, coordinator=0, sign=0, sign_amount=Decimal(0),
                                                 approved=Decimal(0), paid=Decimal(0), to_pay=0, held=0))
        value, status = Decimal(r["payable"]), r["status"]
        if status == "Draft":
            w["draft"] += 1
        elif status == "Pending coordinator review":
            w["coordinator"] += 1
        elif status == "Coordinator confirmed":
            w["sign"] += 1
            w["sign_amount"] += value
        elif status == "On hold":
            w["held"] += 1
        elif status in ("Approved", "Paid"):
            w["approved"] += value
            w["to_pay"] += 1 if status == "Approved" and value > 0 else 0
            w["paid"] += value if status == "Paid" else 0
    return [{k: fmt(v) if isinstance(v, Decimal) else v for k, v in w.items()} for w in out.values()]


def prepare(db, u, p):
    """Make a draft for everyone on the fooding staff list who is not on this week yet."""
    finance(u)
    begin = _monday(p.get("week_start"))
    people = {int(x) for x in p.get("people") or []}
    todo = [m for m in week(db, u, begin.isoformat())["missing"] if not people or m["person"] in people]
    require(todo, "Everyone on the fooding staff list is already on this week.")
    allowed = {s["person"]: s for s in staff(db, u)}
    away = []
    for x in todo:
        s = allowed[x["person"]]
        off = _on_leave(db, s["person"], begin.isoformat())
        if len(off) == 7:
            away.append(s["name"])
            continue
        days = []
        for i in range(7):
            when = (begin + timedelta(days=i)).isoformat()
            days.append(dict(date=when, reason="On leave" if when in off else "", **{m: 1 if Decimal(s[m]) > 0 and when not in off else 0 for m in MEALS}))
        fr.create_roster(db, u, dict(person=s["person"], ulb=s["ulb"], week_start=begin.isoformat(), days=days,
                                             rates={m: s[m] for m in MEALS}, note="Rates from the fooding staff list"))
    check = [allowed[x["person"]]["name"] for x in todo if allowed[x["person"]]["note"].startswith("Check the rates") and x["name"] not in away]
    return dict(count=len(todo) - len(away), away=away, check=check)


def act(db, u, p):
    """One decision for several people. All of them change, or none."""
    _reader(u)
    items = p.get("items") or []
    require(0 < len(items) <= 300, "Select the staff first.")
    for x in items:
        fr.roster_action(db, u, int(x["id"]), dict(action=p.get("action"), version=x.get("version"), note=p.get("note"),
                                                   on_behalf=p.get("on_behalf"), eligibility_reviewed=p.get("eligibility_reviewed")))
    return dict(count=len(items))


def mark_seen(db, u, p):
    finance(u)
    db.execute("UPDATE fooding_roster SET coord_seen=1 WHERE week_start=?", (_monday(p.get("week_start")).isoformat(),))
    return dict(ok=True)


# ---------------------------------------------------------------- payment

def pay(db, u, p):
    """Record advances already sent. One reference may cover several people only when recorded together."""
    from supervisor_payments import pay_mode, reference
    from wage_payments import _paid_on
    finance(u)
    items = p.get("items") or []
    require(0 < len(items) <= 300, "Select the staff first.")
    mode, when, source = pay_mode(p.get("mode")), _paid_on(p.get("paid_on")), clean(p.get("paid_from"), 60)
    batch, total = secrets.token_hex(6), Decimal(0)
    for x in items:
        r = one(db, "SELECT r.*,p.name FROM fooding_roster r JOIN person p ON p.id=r.person WHERE r.id=?", (x["id"],))
        require(int(x.get("version") or 0) == r["version"], f"{r['name']}'s week changed. Refresh and check it again.")
        require(r["status"] == "Approved", f"{r['name']} is not approved for payment.")
        require(Decimal(r["payable"]) > 0, f"{r['name']} has nothing to pay this week.")
        ref = reference(mode, x.get("utr"))
        if ref:
            for table in ("fooding_payment", "wage_payment", "fs_payment"):
                clash = db.execute(f"SELECT 1 FROM {table} WHERE utr=? AND reversed IS NULL" + (" AND batch!=?" if table == "fooding_payment" else ""),
                                   (ref, batch) if table == "fooding_payment" else (ref,)).fetchone()
                require(not clash, f"Reference {ref} is already recorded on another payment.")
        k = {}
        if mode == "Bank transfer":
            b = db.execute("SELECT b.* FROM fooding_staff f JOIN beneficiary b ON b.id=f.beneficiary WHERE f.person=?", (r["person"],)).fetchone()
            require(b and b["account_no"] and b["ifsc"], f"Pick {r['name']}'s bank account on the Fooding staff tab first.")
            k = dict(beneficiary=b["id"], holder=b["name"], account_no=b["account_no"], ifsc=b["ifsc"], bank=b["bank"] or "")
        insert(db, "fooding_payment", roster=r["id"], batch=batch, amount=r["payable"], paid_on=when, mode=mode, utr=ref, paid_from=source,
               author=u["id"], created=now(), **k)
        db.execute("UPDATE fooding_roster SET status='Paid',version=version+1 WHERE id=?", (r["id"],))
        total += Decimal(r["payable"])
        audit(db, u["id"], "Fooding advance paid", "fooding_roster", r["id"], f"₹{r['payable']} on {_ddmm(when)}, {mode} {ref}".strip())
    return dict(count=len(items), total=fmt(total))


def unpay(db, u, ident, p):
    finance(u)
    note = clean(p.get("note"), 300)
    require(len(note) >= 3, "Give the reason (for example: returned by bank).")
    y = db.execute("SELECT * FROM fooding_payment WHERE roster=? AND reversed IS NULL", (ident,)).fetchone()
    require(y, "This week is not marked paid.")
    require(not db.execute("SELECT 1 FROM fooding_leave WHERE roster=?", (ident,)).fetchone(), "Remove the leave recorded for this week first.")
    db.execute("UPDATE fooding_payment SET reversed=?,reversed_by=?,reverse_reason=? WHERE id=?", (now(), u["id"], note, y["id"]))
    db.execute("UPDATE fooding_roster SET status='Approved',version=version+1 WHERE id=?", (ident,))
    audit(db, u["id"], "Fooding payment cancelled", "fooding_roster", ident, f"{y['mode']} {y['utr']} ₹{y['amount']}: {note}")
    return dict(id=ident)


# ---------------------------------------------------------------- Excel: the office list and the bank sheet

def _safe(v):
    return "'" + v if isinstance(v, str) and v.lstrip().startswith(("=", "+", "-", "@")) else v


def _book(title):
    from openpyxl import Workbook
    book = Workbook()
    ws = book.active
    ws.title = title
    ws.page_setup.orientation, ws.page_setup.paperSize = "landscape", ws.PAPERSIZE_A4
    ws.page_setup.fitToWidth, ws.page_setup.fitToHeight = 1, 0
    ws.sheet_properties.pageSetUpPr.fitToPage = True
    return book, ws


def _bytes(book):
    out = BytesIO()
    book.save(out)
    return out.getvalue()


LIST_HEAD = ["Unit", "ULB/PLACE", "NAME", "Co-ordinator", "Accounts", "Co-ordinator decision", "No.of Days", "Rate", "Breakfast", "No.of Days", "Rate", "Lunch",
             "No.of Days", "Rate", "Dinner", "Current Week Total", "Deductions (Old/Other)", "Payable Total", "Details"]


def week_xlsx(db, u, start):
    """The Fooding List in the office format, for printing and signing. Held staff are listed apart, outside the total."""
    from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
    from openpyxl.utils import get_column_letter as col
    from bank_details import _num
    d = week(db, u, start)
    require(d["items"], "Nobody is on this week's list yet.")
    book, ws = _book("Fooding list")
    bold, thin = Font(bold=True), Side(style="thin", color="808080")
    ws.append(["Fooding List [ Field Supervisor & Staff ]"])
    ws["A1"].font = Font(bold=True, size=14)
    ws.append([f"For the period : {_ddmm(d['week_start'])} to {_ddmm(d['week_end'])}"])
    ws.append(LIST_HEAD)
    for c in ws[3]:
        c.font, c.fill = bold, PatternFill("solid", fgColor="DDEBF7")

    def line(r):
        n = ws.max_row + 1
        details = " · ".join(x for x in (r["details"], f"Less ₹{r['adjustment']}: {r['deduction_reason']}" if Decimal(r["adjustment"]) else "",
                                         r["coord_note"] or r["accounts_note"]) if x)
        row = [_safe(r["unit"]), _safe(r["ulb"]), _safe(r["worker_name"]), _safe(r["coordinator_name"]), r["accounts_decision"], r["coord_decision"] or "Waiting"]
        for i, m in enumerate(MEALS):
            a, b = col(7 + 3 * i), col(8 + 3 * i)
            row += [r["days"][m], _num(r["rates"][m]), f"={a}{n}*{b}{n}"]
        ws.append(row + [f"=I{n}+L{n}+O{n}", _num(r["adjustment"]), f"=P{n}-Q{n}", _safe(details)])

    def total(first, label):
        last = ws.max_row
        ws.append([""] * 7 + [label] + [""] * 11)
        n = ws.max_row
        for c in "ILOPQR":
            ws[f"{c}{n}"] = f"=SUM({c}{first}:{c}{last})"
        for c in ws[n]:
            c.font = bold

    main = [r for r in d["items"] if r["status"] not in ("On hold", "Cancelled", "Rejected")]
    held = [r for r in d["items"] if r["status"] == "On hold"]
    if main:
        for r in main:
            line(r)
        total(4, "Total :")
    if held:
        ws.append([])
        ws.append(["ON HOLD (not in the total above, not to be paid)"])
        ws.cell(ws.max_row, 1).font = Font(bold=True, color="C00000")
        first = ws.max_row + 1
        for r in held:
            line(r)
        total(first, "Held :")
    last = ws.max_row
    for row in ws.iter_rows(min_row=3, max_row=last):
        for c in row:
            c.alignment = Alignment(wrap_text=True, vertical="center")
            c.border = Border(top=thin, bottom=thin, left=thin, right=thin)
    ws.append([])
    ws.append(["", "Name of the Co-ordinator", "", "Sign."])
    for c in ws[ws.max_row]:
        c.font = bold
    for name in sorted({r["coordinator_name"] for r in main + held if r["coordinator_name"]}):
        ws.append(["", _safe(name), "", ""])
        ws.row_dimensions[ws.max_row].height = 24
    ws.append([])
    ws.append(["", "Checked by (Account Dept.)"] + [""] * 9 + ["Authorised Signature"])
    for i, w in enumerate([7, 16, 28, 22, 10, 13, 7, 7, 10, 7, 7, 10, 7, 7, 10, 11, 12, 11, 44], 1):
        ws.column_dimensions[col(i)].width = w
    ws.freeze_panes = "D4"
    ws.print_title_rows = "1:3"
    return _bytes(book)


def bank_sheet(db, u, start, paid_from=""):
    """Approved, unpaid staff with bank details and one merged narration. Missing bank details show in red."""
    from openpyxl.styles import Alignment, Font, PatternFill
    from openpyxl.utils import get_column_letter as col
    from bank_details import _num, merged
    finance(u)
    d = week(db, u, start)
    items = [r for r in d["items"] if r["status"] == "Approved" and Decimal(r["payable"]) > 0]
    require(items, "Nobody on this week is approved and waiting for payment.")
    banks = {b["id"]: b for b in rows(db, "SELECT * FROM beneficiary")}
    book, ws = _book("Bank payments")
    ws.append([f"FOODING ADVANCE - BANK PAYMENT SHEET ({_ddmm(d['week_start'])} to {_ddmm(d['week_end'])})"])
    ws["A1"].font = Font(bold=True, size=14)
    ws.append(["Not a payment record. After paying, record the UTR in Fooding > Weekly list."])
    ws.append(["Sr. No.", "Name", "ULB", "Payment Dep. on A/c.", "ACCOUNT NUMBER", "IFSC CODE", "BANK", "Amount", "Paid from", "Merged narration"])
    for c in ws[3]:
        c.font, c.fill, c.alignment = Font(bold=True), PatternFill("solid", fgColor="DDEBF7"), Alignment(wrap_text=True)
    for n, r in enumerate(items, 1):
        b = banks.get(r["beneficiary"]) or {}
        holder = b.get("name") or ""
        whom = f"for {r['worker_name']}" if holder and holder.casefold() != r["worker_name"].casefold() else ""
        ws.append([n, _safe(r["worker_name"]), _safe(r["ulb"]), _safe(holder) or "BANK DETAILS MISSING", b.get("account_no") or "", b.get("ifsc") or "",
                   _safe(b.get("bank") or ""), _num(r["payable"]), _safe(clean(paid_from, 60)),
                   merged(f"Fooding advance {_ddmm(d['week_start'])} to {_ddmm(d['week_end'])}", r["ulb"], whom, f"FR-{r['id']:05d}")])
        ws.cell(ws.max_row, 5).number_format = "@"
        if not r["has_bank"]:
            for c in range(4, 8):
                ws.cell(ws.max_row, c).fill = PatternFill("solid", fgColor="F8CBAD")
    ws.append(["", "", "", "", "", "", "TOTAL", _num(sum((Decimal(r["payable"]) for r in items), Decimal(0)))])
    for c in ws[ws.max_row]:
        c.font = Font(bold=True)
    for i, w in enumerate([7, 28, 18, 28, 22, 14, 28, 11, 14, 70], 1):
        ws.column_dimensions[col(i)].width = w
    audit(db, u["id"], "Downloaded fooding bank sheet", "fooding_roster", None, f"{d['week_start']} · {len(items)} staff")
    return _bytes(book)


# ---------------------------------------------------------------- Excel: read the office list

def _key(v):
    return re.sub(r"[^a-z]", "", str(v or "").casefold())


def _dates(text):
    out = []
    for a, b, c in re.findall(r"(\d{1,2})[./-](\d{1,2})[./-](\d{4}|\d{2})", str(text or "")):
        try:
            out.append(date(int(c) + (2000 if len(c) == 2 else 0), int(b), int(a)))
        except ValueError:
            pass
    return out


def _count(value):
    if value in (None, "") or isinstance(value, bool) or not str(value).strip():
        return 0
    try:
        n = Decimal(str(value).strip())
    except ArithmeticError:
        raise ValueError(f"'{value}' is not a number of days.")
    require(n == n.to_integral_value() and 0 <= n <= 7, f"{value} days: enter whole days from 0 to 7.")
    return int(n)


def read_list(raw):
    """Rows of the office Fooding Format. Amounts are worked out again from days and rates: the file's own formulas are not trusted."""
    from openpyxl import load_workbook
    try:
        ws = load_workbook(BytesIO(raw)).active
    except Exception:
        raise ValueError("This file could not be opened. Upload the fooding list as an Excel .xlsx file.")
    grid = [list(r) for r in ws.iter_rows(min_row=1, max_row=min(ws.max_row, 600), values_only=True)]
    top = next((i for i, r in enumerate(grid) if "name" in {_key(v) for v in r} and sum(_key(v) == "rate" for v in r) >= 3), None)
    require(top is not None, "The headings were not found. The sheet needs NAME, No.of Days, Rate, Breakfast, Lunch and Dinner columns.")
    head = [_key(v) for v in grid[top]]

    def at(*names):
        return next((i for i, h in enumerate(head) if h in names), None)
    meal = {m: at(m) for m in MEALS}
    require(all(v is not None and v >= 2 for v in meal.values()), "The Breakfast, Lunch and Dinner columns were not found.")
    c = dict(unit=at("unit"), ulb=at("ulbplace", "ulb", "place", "ulbname"), name=at("name", "staffname"), pc=at("coordinator", "coordinatorname"),
             decision=at("approvedhold", "accounts"), cut=at("deductionsoldother", "deductions"), details=at("details", "remark", "remarks"))
    period = [d for r in grid[:top] for v in r for d in _dates(v)]
    out = []
    for n, r in enumerate(grid[top + 1:], top + 2):
        get = lambda k: clean(str(r[c[k]]) if c[k] is not None and r[c[k]] is not None else "", 300)
        name = " ".join(get("name").split())
        if not name or not get("pc") or not get("ulb") or name.casefold().startswith("approval"):
            continue
        row = dict(row=n, unit=get("unit"), ulb=" ".join(get("ulb").split()), name=name, coordinator=" ".join(get("pc").split()),
                   hold=get("decision").casefold().startswith("hold"), details=get("details"), days={}, rates={}, cut="0", problem="", warn="")
        try:
            for m in MEALS:
                i = meal[m]
                count = r[i - 2]
                if count in (None, "") and re.search(rf"\bG{n}\b", str(r[i] or "")):  # these template rows use the breakfast days for every meal
                    count = r[meal["breakfast"] - 2]
                row["days"][m] = _count(count)
                row["rates"][m] = fmt(amount(r[i - 1] if r[i - 1] not in (None, "") else "0"))
            cut = r[c["cut"]] if c["cut"] is not None else None
            row["cut"] = fmt(amount(cut if cut not in (None, "") else "0"))
            gross = sum((row["days"][m] * Decimal(row["rates"][m]) for m in MEALS), Decimal(0))
            said = re.search(r"(\d{2,4})\s*(?:Rs\.?)?\s*/-\s*(?:Rs\.?\s*)?Per\s*Day", get("details"), re.I)
            added = sum((Decimal(v) for v in row["rates"].values()), Decimal(0))
            if said and Decimal(said[1]) != added:
                row["warn"] = f"Check the rates: they add to ₹{fmt(added)} a day, Details says ₹{said[1]}."
            bad = [m for m in MEALS if row["days"][m] and not Decimal(row["rates"][m])]
            row.update(gross=fmt(gross), payable=fmt(gross - Decimal(row["cut"])))
            if bad:
                row["problem"] = f"No rate for {', '.join(bad)}."
            elif not gross:
                row["problem"] = "No days filled in."
            elif Decimal(row["cut"]) > gross:
                row["problem"] = "The deduction is more than the week's total."
        except ValueError as e:
            row.update(problem=str(e), gross="0", payable="0")
        out.append(row)
    require(out, "No staff rows were found under the headings.")
    return dict(rows=out, period=[d.isoformat() for d in period[:2]])


def _find(name, people):
    same = [p for p in people if _key(p["name"]) == _key(name)]
    if len(same) == 1:
        return same[0], None
    close = sorted(((difflib.SequenceMatcher(None, _key(name), _key(p["name"])).ratio(), p) for p in same or people), key=lambda x: -x[0])
    return None, close[0][1] if close and (same or close[0][0] >= 0.85) else None


def _place_days(begin, row):
    """The file gives a number of days, not which ones. Use the dates in Details when they fall in the week, else count from Monday."""
    most = max(row["days"].values())
    first = 0
    found = _dates(row["details"])
    if len(found) >= 2:
        a, b = (found[0] - begin).days, (found[1] - begin).days
        if 0 <= a and a + most <= 7:
            first = a
        elif 0 <= b <= 6 and b - most + 1 >= 0:
            first = b - most + 1
    return [dict(date=(begin + timedelta(days=i)).isoformat(), reason="", **{m: 1 if first <= i < first + row["days"][m] else 0 for m in MEALS}) for i in range(7)]


def import_list(db, u, p):
    """Preview an uploaded fooding list, then save it as this week's draft list. Coordinators still have to confirm it here."""
    finance(u)
    doc = allow_doc(db, u, p.get("document"))
    data = read_list((DATA / "files" / doc["digest"]).read_bytes())
    start = p.get("week_start") or (data["period"][0] if data["period"] else "")
    require(start, "The week was not found in the file. Choose the Monday it starts on.")
    begin = _monday(start)
    start = begin.isoformat()
    matches = p.get("matches") or {}
    people = rows(db, "SELECT * FROM person")
    pcs = [x for x in people if x["role"] == "PCS"]
    field = [x for x in people if x["role"] not in FINANCE | {"PCS", "Auditor"}]
    ask = {}

    def resolve(kind, name, pool):
        found, near = _find(name, pool)
        choice = matches.get(f"{kind}:{name}")
        if found:
            return found["id"]
        if choice and choice != "new":
            require(any(str(x["id"]) == str(choice) for x in pool), f"Choose who {name} is.")
            return int(choice)
        ask[f"{kind}:{name}"] = dict(key=f"{kind}:{name}", kind=kind, name=name, near=near and near["id"], near_name=near and near["name"], choice=choice or "")
        return "new" if choice == "new" or not near else None

    seen = set()
    for r in data["rows"]:
        r["pcs"] = resolve("coordinator", r["coordinator"], pcs)
        r["person"] = resolve("staff", r["name"], field)
        who = r["person"] if isinstance(r["person"], int) else _key(r["name"])
        if who in seen:
            r["problem"] = r["problem"] or "This person is on the list twice."
        seen.add(who)
        if isinstance(r["person"], int) and db.execute("SELECT 1 FROM fooding_roster WHERE person=? AND week_start=? AND status!='Rejected'", (r["person"], start)).fetchone():
            r["problem"] = r["problem"] or "Already on this week's list."
    ready = [r for r in data["rows"] if not r["problem"]]
    result = dict(week_start=start, week_end=(begin + timedelta(days=6)).isoformat(), rows=data["rows"], ask=list(ask.values()), ready=len(ready), file=doc["name"],
                  total=fmt(sum((Decimal(r["payable"]) for r in ready if not r["hold"]), Decimal(0))),
                  held=fmt(sum((Decimal(r["payable"]) for r in ready if r["hold"]), Decimal(0))))
    if not p.get("commit"):
        return result
    require(ready, "No row is ready to save.")
    unsure = sorted({r["name"] for r in data["rows"] if r["person"] is None} | {r["coordinator"] for r in data["rows"] if r["pcs"] is None})
    require(not unsure, "Say who these are first: " + ", ".join(unsure) + ".")
    made = {}
    staff_ids = {r["person"] for r in db.execute("SELECT person FROM fooding_staff")}
    for r in data["rows"]:
        if r["problem"] and not any(Decimal(v) for v in r["rates"].values()):
            continue
        boss = r["pcs"] if r["pcs"] != "new" else made.get(_key(r["coordinator"]))
        if not boss:
            boss = made[_key(r["coordinator"])] = person_create(db, u, dict(name=r["coordinator"], role="PCS"))
        pid = r["person"] if r["person"] != "new" else made.get("s" + _key(r["name"]))
        if not pid:
            pid = made["s" + _key(r["name"])] = person_create(db, u, dict(name=r["name"], role="FS", pcs=boss, ulb=r["ulb"]))
        if pid not in staff_ids and any(Decimal(v) for v in r["rates"].values()):
            save_staff(db, u, dict(person=pid, ulb=r["ulb"], pcs=boss, unit=r["unit"], note=r["warn"], **r["rates"]))
            staff_ids.add(pid)
        if r["problem"]:
            continue
        cut = Decimal(r["cut"])
        ident = fr.create_roster(db, u, dict(person=pid, week_start=start, days=_place_days(begin, r), rates=r["rates"], source=doc["id"],
                                             note=r["details"] or "From the uploaded fooding list", previous_adjustment=fmt(cut),
                                             previous_week="From the uploaded list" if cut else "", adjustment_reason=(r["details"] or "From the uploaded list") if cut else ""),
                                 ulb=r["ulb"], pcs=boss)
        if r["hold"]:
            fr.roster_action(db, u, ident, dict(action="Hold", version=one(db, "SELECT version FROM fooding_roster WHERE id=?", (ident,))["version"],
                                                note="Marked Hold on the uploaded list"))
    audit(db, u["id"], "Fooding list uploaded", "document", doc["id"], f"Week {start} · {len(ready)} staff")
    return dict(week_start=start, count=len(ready), skipped=len(data["rows"]) - len(ready))


# ---------------------------------------------------------------- notices

def notices(db, u):
    """Bell items: lists waiting for the coordinator, coordinator answers for Accounts, approvals and payments due."""
    out = []

    def add(start, text, kind="fooding"):
        end = (date.fromisoformat(start) + timedelta(days=6)).isoformat()
        out.append(dict(type=kind, entity="fooding_week", id=start, title="Weekly fooding", who="", period_from=start, period_to=end, text=text, mine=True))
    if u["role"] == "PCS":
        for r in rows(db, "SELECT week_start,count(*) n FROM fooding_roster WHERE pcs=? AND status='Pending coordinator review' GROUP BY week_start ORDER BY week_start", (u["id"],)):
            add(r["week_start"], f"{r['n']} staff waiting for you to approve or hold")
        return out
    if u["role"] not in FINANCE:
        return out
    groups = {}
    for r in rows(db, """SELECT r.week_start,r.coord_decision,c.name FROM fooding_roster r LEFT JOIN person c ON c.id=r.pcs
                         WHERE r.coord_seen=0 AND r.coord_at!='' AND r.status NOT IN ('Approved','Paid','Cancelled','Rejected') ORDER BY r.week_start"""):
        g = groups.setdefault((r["week_start"], r["name"] or "Coordinator"), {})
        g[r["coord_decision"]] = g.get(r["coord_decision"], 0) + 1
    for (start, name), g in groups.items():
        add(start, f"{name} answered: " + ", ".join(f"{n} {k.lower()}" for k, n in sorted(g.items())))
    if u["role"] == "Signatory":
        for r in rows(db, "SELECT week_start,count(*) n FROM fooding_roster WHERE status='Coordinator confirmed' GROUP BY week_start ORDER BY week_start"):
            add(r["week_start"], f"{r['n']} staff waiting for your approval")
    for r in rows(db, "SELECT week_start,payable FROM fooding_roster WHERE status='Approved' ORDER BY week_start"):
        if Decimal(r["payable"]) > 0:
            groups.setdefault(("pay", r["week_start"]), []).append(Decimal(r["payable"]))
    for key, v in groups.items():
        if key[0] == "pay":
            add(key[1], f"{len(v)} staff approved, ₹{fmt(sum(v, Decimal(0)))} to pay")
    return out


def build_router(user):
    from fastapi import APIRouter, Depends
    from fastapi.responses import Response
    from database import connect, transaction
    r = APIRouter(prefix="/api/fooding-weeks")

    def excel(raw, name):
        return Response(raw, media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                        headers={"Content-Disposition": f'attachment; filename="{name}.xlsx"'})

    @r.get("")
    def get_week(start: str, u=Depends(user)):
        with connect() as db:
            return week(db, u, start)

    @r.get("/staff")
    def get_staff(u=Depends(user)):
        with connect() as db:
            return staff(db, u)

    @r.get("/summary")
    def get_summary(u=Depends(user)):
        with connect() as db:
            return summary(db, u)

    @r.get("/list.xlsx")
    def get_list(start: str, u=Depends(user)):
        with connect() as db:
            return excel(week_xlsx(db, u, start), f"Fooding-list-{day(start)}")

    @r.get("/bank.xlsx")
    def get_bank(start: str, paid_from: str = "", u=Depends(user)):
        with transaction() as db:
            return excel(bank_sheet(db, u, start, paid_from), f"Fooding-bank-{day(start)}")

    def post(path, fn):
        @r.post(path, name=fn.__name__)
        def run(p: dict, u=Depends(user)):
            with transaction() as db:
                out = fn(db, u, p)
                return out if isinstance(out, dict) else dict(id=out)
    for path, fn in (("/staff", save_staff), ("/prepare", prepare), ("/action", act), ("/seen", mark_seen), ("/pay", pay), ("/import", import_list)):
        post(path, fn)

    @r.post("/{ident}/leave")
    def post_leave(ident: int, p: dict, u=Depends(user)):
        with transaction() as db:
            return save_leave(db, u, ident, p)

    @r.post("/{ident}/unpay")
    def post_unpay(ident: int, p: dict, u=Depends(user)):
        with transaction() as db:
            return unpay(db, u, ident, p)

    return r
