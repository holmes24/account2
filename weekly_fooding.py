"""Weekly fooding advance: one list for the whole team, Monday to Sunday.

The office's own steps (Process-Fooding sheet):
  Accounts prepare the week -> the coordinator approves or holds each person -> the Signatory approves ->
  Accounts pay it as an advance -> leave taken in the paid week comes off the next list.

* Only people on the fooding staff list get fooding. Each has their own breakfast, lunch and dinner rate.
* Accounts' side (days, hold, cancel) and the coordinator's side (approve, hold) are kept in separate columns,
  and holding one person never stops the others.
* Leave is typed in against the week that was paid. Whatever is not yet recovered comes off the next open list.
* A payment is never deleted: cancelling it keeps the row with the reason.

The older one-worker roster (fooding_rosters.py) is separate and unchanged. The Excel files are in fooding_excel.py.
"""
import re
import secrets
from datetime import date, timedelta
from decimal import Decimal, InvalidOperation

from accounts import finance, sign
from database import amount, audit, clean, day, fmt, insert, now, one, require, rows

MEALS = ("breakfast", "lunch", "dinner")
SCHEMA = """
CREATE TABLE IF NOT EXISTS fooding_staff(
 id INTEGER PRIMARY KEY, name TEXT NOT NULL, unit TEXT NOT NULL DEFAULT '', ulb TEXT NOT NULL DEFAULT '',
 pcs INTEGER REFERENCES person, breakfast TEXT NOT NULL DEFAULT '0', lunch TEXT NOT NULL DEFAULT '0', dinner TEXT NOT NULL DEFAULT '0',
 beneficiary INTEGER REFERENCES beneficiary, phone TEXT NOT NULL DEFAULT '', note TEXT NOT NULL DEFAULT '',
 created TEXT NOT NULL, modified TEXT NOT NULL, archived TEXT);
CREATE TABLE IF NOT EXISTS fooding_item(
 id INTEGER PRIMARY KEY, staff INTEGER NOT NULL REFERENCES fooding_staff, week_start TEXT NOT NULL, week_end TEXT NOT NULL,
 unit TEXT NOT NULL DEFAULT '', ulb TEXT NOT NULL DEFAULT '', pcs INTEGER REFERENCES person,
 breakfast_days INTEGER NOT NULL DEFAULT 0, lunch_days INTEGER NOT NULL DEFAULT 0, dinner_days INTEGER NOT NULL DEFAULT 0,
 breakfast TEXT NOT NULL DEFAULT '0', lunch TEXT NOT NULL DEFAULT '0', dinner TEXT NOT NULL DEFAULT '0',
 gross TEXT NOT NULL DEFAULT '0', leave_cut TEXT NOT NULL DEFAULT '0', other_cut TEXT NOT NULL DEFAULT '0', payable TEXT NOT NULL DEFAULT '0',
 details TEXT NOT NULL DEFAULT '', stage TEXT NOT NULL DEFAULT 'Draft',
 hold INTEGER NOT NULL DEFAULT 0, hold_note TEXT NOT NULL DEFAULT '', cancelled INTEGER NOT NULL DEFAULT 0, cancel_note TEXT NOT NULL DEFAULT '',
 decision TEXT NOT NULL DEFAULT '', decision_note TEXT NOT NULL DEFAULT '', decided_by INTEGER REFERENCES person, decided_at TEXT,
 approved_by INTEGER REFERENCES person, approved_at TEXT,
 author INTEGER REFERENCES person, created TEXT NOT NULL, modified TEXT NOT NULL, version INTEGER NOT NULL DEFAULT 1,
 UNIQUE(staff,week_start));
CREATE INDEX IF NOT EXISTS ix_fooding_item_week ON fooding_item(week_start,stage);
CREATE TABLE IF NOT EXISTS fooding_leave(
 id INTEGER PRIMARY KEY, staff INTEGER NOT NULL REFERENCES fooding_staff, item INTEGER NOT NULL REFERENCES fooding_item, day TEXT NOT NULL,
 breakfast INTEGER NOT NULL DEFAULT 0, lunch INTEGER NOT NULL DEFAULT 0, dinner INTEGER NOT NULL DEFAULT 0,
 amount TEXT NOT NULL, reason TEXT NOT NULL DEFAULT '', author INTEGER REFERENCES person, created TEXT NOT NULL);
CREATE UNIQUE INDEX IF NOT EXISTS ux_fooding_leave ON fooding_leave(staff,day);
CREATE TABLE IF NOT EXISTS fooding_leave_use(
 leave INTEGER NOT NULL REFERENCES fooding_leave(id) ON DELETE CASCADE, item INTEGER NOT NULL REFERENCES fooding_item,
 amount TEXT NOT NULL, PRIMARY KEY(leave,item));
CREATE INDEX IF NOT EXISTS ix_fooding_leave_use ON fooding_leave_use(item);
CREATE TABLE IF NOT EXISTS fooding_payment(
 id INTEGER PRIMARY KEY, item INTEGER NOT NULL REFERENCES fooding_item, batch TEXT NOT NULL, amount TEXT NOT NULL, paid_on TEXT NOT NULL,
 mode TEXT NOT NULL DEFAULT 'Bank transfer', utr TEXT NOT NULL DEFAULT '', paid_from TEXT NOT NULL DEFAULT '',
 beneficiary INTEGER REFERENCES beneficiary, holder TEXT NOT NULL DEFAULT '', account_no TEXT NOT NULL DEFAULT '', ifsc TEXT NOT NULL DEFAULT '',
 bank TEXT NOT NULL DEFAULT '', author INTEGER REFERENCES person, created TEXT NOT NULL,
 reversed TEXT, reversed_by INTEGER REFERENCES person, reverse_reason TEXT NOT NULL DEFAULT '');
CREATE UNIQUE INDEX IF NOT EXISTS ux_fooding_payment ON fooding_payment(item) WHERE reversed IS NULL;
CREATE INDEX IF NOT EXISTS ix_fooding_payment_utr ON fooding_payment(utr);
CREATE TABLE IF NOT EXISTS fooding_notice(
 id INTEGER PRIMARY KEY, week_start TEXT NOT NULL, actor INTEGER REFERENCES person, action TEXT NOT NULL, names TEXT NOT NULL,
 note TEXT NOT NULL DEFAULT '', at TEXT NOT NULL, seen TEXT, seen_by INTEGER REFERENCES person);
CREATE INDEX IF NOT EXISTS ix_fooding_notice ON fooding_notice(seen);
"""


def migrate(db):
    db.executescript(SCHEMA)


def dec(v):
    return Decimal(str(v or "0"))


def ddmm(d):
    return f"{d[8:10]}/{d[5:7]}/{d[:4]}" if d else ""


def inr(v):
    import supervisor_expenses as se
    return "₹" + se._inr(dec(v))


def span(start, end):
    return f"{ddmm(start)} to {ddmm(end)}"


def key(v):
    return " ".join(re.sub(r"[^\w\s]", " ", str(v or "")).casefold().split())


def people(n):
    return f"{n} {'person' if n == 1 else 'people'}"


def rates_text(r):
    return ", ".join(f"{m} {inr(r[m])}" for m in MEALS if dec(r[m]))


def reader(u):
    require(u["role"] in {"Accounts", "Signatory", "Auditor", "PCS"}, "An Accounts, Signatory, coordinator or Auditor login is needed for weekly fooding.")


def monday(value):
    start = date.fromisoformat(day(value))
    require(start.weekday() == 0, "A fooding week starts on Monday. Choose a Monday.")
    return start.isoformat(), (start + timedelta(days=6)).isoformat()


def this_week():
    t = date.today()
    return (t - timedelta(days=t.weekday())).isoformat()


# ---------------------------------------------------------------- the staff list

STAFF_SQL = """SELECT s.*,coalesce(c.name,'') pcs_name,b.name holder,b.bank,b.ifsc,b.account_no,b.archived bank_archived
 FROM fooding_staff s LEFT JOIN person c ON c.id=s.pcs LEFT JOIN beneficiary b ON b.id=s.beneficiary"""


def staff_list(db, u, archived=False):
    reader(u)
    out = rows(db, STAFF_SQL + ("" if archived else " WHERE s.archived IS NULL") + " ORDER BY s.name COLLATE NOCASE")
    if u["role"] == "PCS":
        out = [s for s in out if s["pcs"] == u["id"]]
    for s in out:
        s["per_day"] = fmt(sum((dec(s[m]) for m in MEALS), Decimal(0)))
        s["leave_due"] = fmt(leave_due(db, s["id"]))
        number = s.pop("account_no") or ""
        s["last_four"] = number[-4:]
        if u["role"] == "PCS":
            s["holder"] = s["bank"] = s["ifsc"] = s["last_four"] = ""
    return out


def coordinators(db):
    return rows(db, "SELECT id,name FROM person WHERE role='PCS' ORDER BY name COLLATE NOCASE")


def coordinator_id(db, p):
    if p.get("pcs"):
        person = one(db, "SELECT id,role FROM person WHERE id=?", (int(p["pcs"]),))
        require(person["role"] == "PCS", "Choose a project coordinator.")
        return person["id"]
    name = clean(p.get("pcs_name"), 200)
    if not name:
        return None
    for c in coordinators(db):
        if key(c["name"]) == key(name):
            return c["id"]
    import supervisor_expenses as se
    return se._sync_pc(db, se.pc_id(db, name))


def _rate(v, meal):
    try:
        value = amount(v if v not in (None, "") else "0")
    except (ValueError, InvalidOperation):
        raise ValueError(f"Enter the {meal} rate in rupees, for example 100.")
    require(0 <= value <= 2000, f"The {meal} rate should be between 0 and 2,000 rupees.")
    return fmt(value)


def _staff_fields(db, p, old=None):
    old = old or {}
    get = lambda k: p[k] if k in p else old.get(k)
    name = clean(get("name"), 200)
    require(name, "Enter the name of the staff member.")
    fields = dict(name=name, unit=clean(get("unit"), 60), ulb=clean(get("ulb"), 120), phone=clean(get("phone"), 20), note=clean(get("note"), 500))
    require(fields["ulb"], "Enter the ULB or place where they work.")
    for m in MEALS:
        fields[m] = _rate(get(m), m)
    require(any(dec(fields[m]) for m in MEALS), "Enter at least one meal rate.")
    fields["pcs"] = coordinator_id(db, p) if ("pcs" in p or "pcs_name" in p) else old.get("pcs")
    require(fields["pcs"], "Choose the coordinator who approves this person's fooding.")
    bank = get("beneficiary") or None
    if bank:
        b = one(db, "SELECT id,archived FROM beneficiary WHERE id=?", (int(bank),))
        require(not b["archived"] or b["id"] == old.get("beneficiary"), "This bank account is archived. Choose another one.")
        bank = b["id"]
    fields["beneficiary"] = bank
    return fields


def save_staff(db, u, p, sid=None):
    finance(u)
    old = one(db, "SELECT * FROM fooding_staff WHERE id=?", (sid,)) if sid else None
    if old and "archived" in p:
        db.execute("UPDATE fooding_staff SET archived=?,modified=? WHERE id=?", (now() if p["archived"] else None, now(), sid))
        audit(db, u["id"], "Took off the fooding staff list" if p["archived"] else "Put back on the fooding staff list", "fooding_staff", sid, old["name"])
        return sid
    fields = _staff_fields(db, p, old)
    for s in rows(db, "SELECT id,name,ulb,archived FROM fooding_staff WHERE id IS NOT ?", (sid,)):
        require((key(s["name"]), key(s["ulb"])) != (key(fields["name"]), key(fields["ulb"])),
                f"{s['name']} at {s['ulb']} is already on the fooding staff list" + (" (taken off earlier: put them back instead)." if s["archived"] else "."))
    if not old:
        sid = insert(db, "fooding_staff", created=now(), modified=now(), **fields)
        audit(db, u["id"], "Added to the fooding staff list", "fooding_staff", sid, f"{fields['name']} · {fields['ulb']} · {rates_text(fields)}")
        return sid
    words = dict(name="name", unit="unit", ulb="ULB", phone="phone", note="note", breakfast="breakfast rate", lunch="lunch rate", dinner="dinner rate",
                 pcs="coordinator", beneficiary="bank account")
    changed = [k for k in fields if str(fields[k] or "") != str(old[k] or "")]
    require(changed, "Nothing changed.")
    db.execute("UPDATE fooding_staff SET " + ",".join(k + "=?" for k in fields) + ",modified=? WHERE id=?", (*fields.values(), now(), sid))
    audit(db, u["id"], "Changed fooding staff details", "fooding_staff", sid,
          f"{fields['name']}: " + ", ".join(words[k] + (f" {inr(old[k])} to {inr(fields[k])}" if k in MEALS else "") for k in changed))
    # A list not yet sent follows the person's new coordinator and place. Its days and rates stay as prepared.
    db.execute("UPDATE fooding_item SET pcs=?,ulb=?,unit=?,modified=?,version=version+1 WHERE staff=? AND stage='Draft' AND cancelled=0",
               (fields["pcs"], fields["ulb"], fields["unit"], now(), sid))
    return sid


# ---------------------------------------------------------------- one person, one week

ITEM_SQL = """SELECT i.*,s.name,s.beneficiary,coalesce(c.name,'') pcs_name,coalesce(d.name,'') decided_name,coalesce(a.name,'') approved_name,
 b.name holder,b.account_no,b.ifsc,b.bank,b.archived bank_archived,p.id payment,p.amount paid_amount,p.paid_on,p.utr,p.mode,p.paid_from
 FROM fooding_item i JOIN fooding_staff s ON s.id=i.staff LEFT JOIN person c ON c.id=i.pcs LEFT JOIN person d ON d.id=i.decided_by
 LEFT JOIN person a ON a.id=i.approved_by LEFT JOIN beneficiary b ON b.id=s.beneficiary
 LEFT JOIN fooding_payment p ON p.item=i.id AND p.reversed IS NULL"""


def status(x):
    if x["cancelled"]:
        return "Cancelled"
    if x["payment"]:
        return "Paid"
    if x["hold"]:
        return "Held by Accounts"
    if x["decision"] == "Hold":
        return "Held by coordinator"
    if x["stage"] == "Approved":
        return "Approved for payment" if dec(x["payable"]) > 0 else "Nothing to pay"
    if x["stage"] == "Sent":
        return "Coordinator approved" if x["decision"] == "Approved" else "With coordinator"
    return "Draft"


def has_bank(x):
    return bool(x["account_no"] and not x["bank_archived"])


def get(db, iid):
    x = one(db, ITEM_SQL + " WHERE i.id=?", (int(iid or 0),))
    x["status"] = status(x)
    return x


def touch(db, iid, **fields):
    db.execute("UPDATE fooding_item SET " + "".join(k + "=?," for k in fields) + "modified=?,version=version+1 WHERE id=?", (*fields.values(), now(), iid))


def _open(x):
    """Leave may still change this row's amount: nobody has agreed to the figure yet."""
    return not x["cancelled"] and x["stage"] != "Approved" and x["decision"] != "Approved"


def work_out(db, iid):
    """Gross from days x rate, less any other deduction, less leave not yet recovered from earlier weeks."""
    x = one(db, "SELECT * FROM fooding_item WHERE id=?", (iid,))
    gross = sum((dec(x[m]) * x[m + "_days"] for m in MEALS), Decimal(0))
    other = dec(x["other_cut"])
    require(other <= gross, f"The deduction {inr(other)} is more than the week's fooding {inr(gross)}.")
    db.execute("DELETE FROM fooding_leave_use WHERE item=?", (iid,))
    left, taken = gross - other, Decimal(0)
    if not x["cancelled"]:
        for lv in rows(db, "SELECT id,amount FROM fooding_leave WHERE staff=? AND day<? ORDER BY day", (x["staff"], x["week_start"])):
            used = sum((dec(r[0]) for r in db.execute("SELECT amount FROM fooding_leave_use WHERE leave=?", (lv["id"],))), Decimal(0))
            take = min(dec(lv["amount"]) - used, left)
            if take > 0:
                insert(db, "fooding_leave_use", leave=lv["id"], item=iid, amount=fmt(take))
                left -= take
                taken += take
    touch(db, iid, gross=fmt(gross), leave_cut=fmt(taken), payable=fmt(left))


def _rework(db, staff):
    """Leave changed: work out this person's open weeks again, oldest first."""
    open_items = [x["id"] for x in rows(db, "SELECT * FROM fooding_item WHERE staff=? ORDER BY week_start", (staff,)) if _open(x)]
    for iid in open_items:
        db.execute("DELETE FROM fooding_leave_use WHERE item=?", (iid,))
    for iid in open_items:
        work_out(db, iid)


def new_item(db, u, s, start, end, **fields):
    data = dict(unit=s["unit"], ulb=s["ulb"], pcs=s["pcs"], **{m: s[m] for m in MEALS}, **{m + "_days": 7 if dec(s[m]) else 0 for m in MEALS})
    data.update(fields)
    iid = insert(db, "fooding_item", staff=s["id"], week_start=start, week_end=end, author=u["id"], created=now(), modified=now(), **data)
    work_out(db, iid)
    return iid


def prepare(db, u, p):
    """Put every person on the staff list on this week's list. Pressing it again only adds people who are missing."""
    finance(u)
    start, end = monday(p.get("week_start"))
    require(date.fromisoformat(start) <= date.today() + timedelta(days=28), "Prepare at most four weeks ahead.")
    found = rows(db, "SELECT * FROM fooding_staff s WHERE archived IS NULL AND NOT EXISTS(SELECT 1 FROM fooding_item i WHERE i.staff=s.id AND i.week_start=?) "
                     "ORDER BY name COLLATE NOCASE", (start,))
    require(found or db.execute("SELECT 1 FROM fooding_staff WHERE archived IS NULL").fetchone(), "Add people to the fooding staff list first.")
    require(found, "Everyone on the fooding staff list is already on this week's list.")
    for s in found:
        new_item(db, u, s, start, end)
    audit(db, u["id"], "Prepared weekly fooding list", "fooding_week", None, f"{span(start, end)}: {people(len(found))}")
    return dict(added=len(found))


def _days(v, meal):
    text = str(v if v not in (None, "") else "0").strip()
    require(re.fullmatch(r"[0-7]", text), f"Enter the {meal} days from 0 to 7.")
    return int(text)


def edit(db, u, iid, p):
    finance(u)
    x = get(db, iid)
    require(int(p.get("version") or 0) == x["version"], "This row changed while you were editing. Refresh and try again.")
    require(not x["cancelled"], f"{x['name']} is cancelled for this week.")
    require(x["stage"] == "Draft", f"{x['name']} is already sent. Press “Back to draft” first, so the coordinator sees the change.")
    fields = {}
    for m in MEALS:
        if m + "_days" in p:
            fields[m + "_days"] = _days(p[m + "_days"], m)
        if m in p:
            fields[m] = _rate(p[m], m)
        require(not fields.get(m + "_days", x[m + "_days"]) or dec(fields.get(m, x[m])) > 0, f"Enter the {m} rate, or make its days 0.")
    if "other_cut" in p:
        cut = amount(p["other_cut"] or "0")
        require(cut >= 0, "A deduction cannot be minus.")
        fields["other_cut"] = fmt(cut)
    if "details" in p:
        fields["details"] = clean(p["details"], 500)
    require(not dec(fields.get("other_cut", x["other_cut"])) or fields.get("details", x["details"]), "Write in Details what the other deduction is for.")
    touch(db, x["id"], **fields)
    work_out(db, x["id"])
    y = get(db, x["id"])
    audit(db, u["id"], "Changed weekly fooding", "fooding_item", x["id"], f"{x['name']}, {span(x['week_start'], x['week_end'])}: payable {inr(x['payable'])} to {inr(y['payable'])}")
    return y["version"]


# ---------------------------------------------------------------- send, approve, hold, cancel

EVENTS = {"Send": "Sent fooding to coordinator", "Coordinator approve": "Coordinator approved fooding", "Coordinator hold": "Coordinator held fooding",
          "Hold": "Accounts held fooding", "Release": "Accounts released fooding", "Cancel": "Cancelled fooding for the week", "Uncancel": "Restored cancelled fooding",
          "Approve": "Approved fooding for payment", "Back to draft": "Moved fooding back to draft"}
NO_DECISION = dict(decision="", decision_note="", decided_by=None, decided_at=None)
NO_APPROVAL = dict(approved_by=None, approved_at=None)


def act(db, u, p):
    """One action for one or many people: items is [{id, version}]. Nobody else on the list is touched."""
    reader(u)
    action, note = clean(p.get("action"), 40), clean(p.get("note"), 400)
    require(action in EVENTS, "Choose what to do.")
    asked = p.get("items")
    require(isinstance(asked, list) and 0 < len(asked) <= 500, "Tick at least one person first.")
    coordinator = u["role"] == "PCS"
    by_coordinator = action in {"Coordinator approve", "Coordinator hold"}
    if by_coordinator:
        require(coordinator or u["role"] in {"Accounts", "Signatory"}, "Only the coordinator, or Accounts writing down the coordinator's answer, can do this.")
        require(coordinator or note, "Write how the coordinator told you, for example “OK on WhatsApp, 10:30 am”.")
    elif action == "Approve":
        sign(u)
    else:
        finance(u)
    if action in {"Coordinator hold", "Hold", "Cancel", "Back to draft"}:
        require(len(note) >= 3, "Write the reason. It is kept with the row.")
    found = []
    for a in asked:
        x = get(db, a.get("id"))
        require(int(a.get("version") or 0) == x["version"], f"{x['name']}'s row changed meanwhile. Refresh and check it again.")
        found.append(x)
    require(len({x["id"] for x in found}) == len(found), "A person is ticked twice.")
    told = {}
    for x in found:
        who, st = x["name"], x["status"]
        require(st != "Paid", f"{who} is already paid. Cancel the payment first.")
        require(action == "Uncancel" or not x["cancelled"], f"{who} is cancelled for this week.")
        fields = {}
        if action == "Send":
            require(x["stage"] == "Draft", f"{who} is already sent.")
            require(not x["hold"], f"{who} is on hold. Release them first, or untick them.")
            require(dec(x["gross"]) > 0, f"{who} has no days. Enter the days, or cancel them for this week.")
            require(x["pcs"], f"{who} has no coordinator. Choose one on the Fooding staff tab.")
            fields = dict(stage="Sent", **NO_DECISION)
        elif by_coordinator:
            require(not coordinator or x["pcs"] == u["id"], f"{who} belongs to another coordinator.")
            require(x["stage"] != "Draft", f"{who} is not sent to the coordinator yet.")
            decision = "Approved" if action == "Coordinator approve" else "Hold"
            require(x["decision"] != decision, f"{who} is already {'approved' if decision == 'Approved' else 'held'} by the coordinator.")
            word = "held" if decision == "Hold" else "released from hold and approved" if x["decision"] == "Hold" else "approved"
            told.setdefault((x["week_start"], word), []).append(who)
            fields = dict(decision=decision, decision_note=note, decided_by=u["id"], decided_at=now())
        elif action == "Hold":
            require(not x["hold"], f"{who} is already on hold.")
            fields = dict(hold=1, hold_note=note)
        elif action == "Release":
            require(x["hold"], f"{who} is not held by Accounts" + (". The coordinator is holding them." if x["decision"] == "Hold" else "."))
            fields = dict(hold=0, hold_note="")
        elif action == "Approve":
            require(st == "Coordinator approved", f"{who}: {st.lower()}. The Signatory approves only after the coordinator has approved, and not while someone is on hold.")
            fields = dict(stage="Approved", approved_by=u["id"], approved_at=now())
        elif action == "Back to draft":
            require(x["stage"] != "Draft", f"{who} is already a draft.")
            fields = dict(stage="Draft", **NO_DECISION, **NO_APPROVAL)
        elif action == "Cancel":
            fields = dict(cancelled=1, cancel_note=note)
            db.execute("DELETE FROM fooding_leave_use WHERE item=?", (x["id"],))
        elif action == "Uncancel":
            require(x["cancelled"], f"{who} is not cancelled.")
            fields = dict(cancelled=0, cancel_note="", stage="Draft", hold=0, hold_note="", **NO_DECISION, **NO_APPROVAL)
        touch(db, x["id"], **fields)
        if action in {"Cancel", "Uncancel", "Back to draft"}:
            _rework(db, x["staff"])  # Leave that this row had taken off moves to the next open week, or comes back here.
        audit(db, u["id"], EVENTS[action] + (" (written down by Accounts)" if by_coordinator and not coordinator else ""), "fooding_item", x["id"],
              f"{who}, {span(x['week_start'], x['week_end'])}, {inr(x['payable'])}" + (f". {note}" if note else ""))
    if coordinator:
        for (start, word), names in told.items():
            insert(db, "fooding_notice", week_start=start, actor=u["id"], action=word, names=", ".join(names), note=note, at=now())
    return dict(count=len(found))


# ---------------------------------------------------------------- leave

def _locked(db, leave):
    """Already taken off a list that the coordinator or Signatory agreed to."""
    return any(not _open(r) for r in rows(db, "SELECT i.* FROM fooding_leave_use l JOIN fooding_item i ON i.id=l.item WHERE l.leave=?", (leave,)))


def leave_form(db, u, iid):
    """The seven days of a paid week with the meals already marked as missed."""
    finance(u)
    x = get(db, iid)
    marked = {r["day"]: r for r in rows(db, "SELECT * FROM fooding_leave WHERE staff=? AND day BETWEEN ? AND ?", (x["staff"], x["week_start"], x["week_end"]))}
    first = date.fromisoformat(x["week_start"])
    days = []
    for n in range(7):
        d = (first + timedelta(days=n)).isoformat()
        m = marked.get(d)
        days.append(dict(date=d, locked=bool(m and _locked(db, m["id"])), **{k: bool(m and m[k]) for k in MEALS}))
    return dict(id=x["id"], name=x["name"], status=x["status"], week_start=x["week_start"], week_end=x["week_end"], days=days,
                rates={m: x[m] for m in MEALS}, meals=[m for m in MEALS if x[m + "_days"]], reason=next((r["reason"] for r in marked.values()), ""))


def save_leave(db, u, iid, p):
    finance(u)
    x = get(db, iid)
    require(x["stage"] == "Approved" and not x["cancelled"],
            "Leave is marked against a week that is approved or paid. This week can still be changed: edit its days instead.")
    given = p.get("days")
    require(isinstance(given, list) and all(isinstance(d, dict) for d in given), "Tick the meals that were missed.")
    reason = clean(p.get("reason"), 300)
    counts = {m: 0 for m in MEALS}
    old = {r["day"]: r for r in rows(db, "SELECT * FROM fooding_leave WHERE staff=? AND day BETWEEN ? AND ?", (x["staff"], x["week_start"], x["week_end"]))}
    seen_days, total = set(), Decimal(0)
    for d in given:
        when = day(d.get("date"))
        require(x["week_start"] <= when <= x["week_end"] and when not in seen_days, "The leave dates must be inside this week.")
        seen_days.add(when)
        missed = {m: int(bool(d.get(m))) for m in MEALS}
        for m in MEALS:
            counts[m] += missed[m]
            require(counts[m] <= x[m + "_days"], f"{x['name']} was given {m} for {x[m + '_days']} days that week, so no more than that can be missed.")
        value = sum((dec(x[m]) for m in MEALS if missed[m]), Decimal(0))
        total += value
        was = old.get(when)
        if was and all(was[m] == missed[m] for m in MEALS):
            continue
        if was:
            require(not _locked(db, was["id"]), f"The leave on {ddmm(when)} is already taken off an approved list, so it cannot be changed.")
            db.execute("DELETE FROM fooding_leave_use WHERE leave=?", (was["id"],))
            db.execute("DELETE FROM fooding_leave WHERE id=?", (was["id"],))
        if value:
            insert(db, "fooding_leave", staff=x["staff"], item=x["id"], day=when, amount=fmt(value), reason=reason, author=u["id"], created=now(), **missed)
    _rework(db, x["staff"])
    audit(db, u["id"], "Marked fooding leave", "fooding_item", x["id"],
          f"{x['name']}, {span(x['week_start'], x['week_end'])}: {inr(total)} for missed meals" + (f". {reason}" if reason else ""))
    target = db.execute("SELECT max(i.week_start) FROM fooding_item i JOIN fooding_leave_use l ON l.item=i.id JOIN fooding_leave v ON v.id=l.leave WHERE v.item=?", (x["id"],)).fetchone()[0]
    return dict(total=fmt(total), waiting=fmt(leave_due(db, x["staff"])), taken_week=target or "")


def leave_due(db, staff):
    """Leave marked but not yet taken off any list."""
    due = sum((dec(r[0]) for r in db.execute("SELECT amount FROM fooding_leave WHERE staff=?", (staff,))), Decimal(0))
    used = sum((dec(r[0]) for r in db.execute("SELECT u.amount FROM fooding_leave_use u JOIN fooding_leave l ON l.id=u.leave WHERE l.staff=?", (staff,))), Decimal(0))
    return due - used


def leave_text(db, iid):
    out = []
    for r in rows(db, "SELECT l.day,l.breakfast,l.lunch,l.dinner,l.reason,u.amount FROM fooding_leave_use u JOIN fooding_leave l ON l.id=u.leave WHERE u.item=? ORDER BY l.day", (iid,)):
        meals = ", ".join(m for m in MEALS if r[m])
        out.append(f"{ddmm(r['day'])} {meals} {inr(r['amount'])}" + (f" ({r['reason']})" if r["reason"] else ""))
    return "; ".join(out)


# ---------------------------------------------------------------- the list on screen

def week(db, u, start=""):
    reader(u)
    start, end = monday(start or this_week())
    items = rows(db, ITEM_SQL + " WHERE i.week_start=? ORDER BY c.name COLLATE NOCASE,s.name COLLATE NOCASE", (start,))
    if u["role"] == "PCS":
        items = [x for x in items if x["pcs"] == u["id"] and x["stage"] != "Draft"]
    total = {k: Decimal(0) for k in ("payable", "to_pay", "paid", "held")}
    counts = {}
    for x in items:
        x["status"] = status(x)
        x["leave_text"] = leave_text(db, x["id"]) if dec(x["leave_cut"]) else ""
        x["per_day"] = fmt(sum((dec(x[m]) for m in MEALS), Decimal(0)))
        x["bank_ok"] = has_bank(x)
        x["last_four"] = (x.pop("account_no") or "")[-4:]
        if u["role"] == "PCS":
            for k in ("holder", "ifsc", "bank", "last_four", "utr", "paid_from"):
                x[k] = ""
        counts[x["status"]] = counts.get(x["status"], 0) + 1
        if x["status"] == "Cancelled":
            continue
        if x["status"].startswith("Held"):
            total["held"] += dec(x["payable"])
            continue
        total["payable"] += dec(x["payable"])
        if x["status"] == "Paid":
            total["paid"] += dec(x["paid_amount"])
        elif x["status"] == "Approved for payment":
            total["to_pay"] += dec(x["payable"])
    listed = {x["staff"] for x in items}
    missing = [] if u["role"] == "PCS" else [r["name"] for r in rows(db, "SELECT id,name FROM fooding_staff WHERE archived IS NULL ORDER BY name COLLATE NOCASE") if r["id"] not in listed]
    weeks = [r[0] for r in db.execute("SELECT DISTINCT week_start FROM fooding_item ORDER BY week_start DESC LIMIT 60")]
    return dict(week_start=start, week_end=end, items=items, totals={k: fmt(v) for k, v in total.items()}, counts=counts, missing=missing, weeks=weeks,
                this_week=this_week())


def summary(db, u):
    """What is waiting in weekly fooding, one line per week: for Home, Approvals and Payments."""
    if u["role"] not in {"Accounts", "Signatory", "Auditor", "PCS"}:
        return dict(weeks=[])
    out = {}
    for x in rows(db, ITEM_SQL + " ORDER BY i.week_start"):
        if u["role"] == "PCS" and (x["pcs"] != u["id"] or x["stage"] == "Draft"):
            continue
        w = out.setdefault(x["week_start"], dict(week_start=x["week_start"], week_end=x["week_end"], draft=0, coordinator=0, sign=0, sign_amount=Decimal(0), pay=0,
                                                 pay_amount=Decimal(0), paid=0, paid_amount=Decimal(0), approved_amount=Decimal(0), held=0, no_bank=0))
        st, value = status(x), dec(x["payable"])
        if st == "Draft":
            w["draft"] += 1
        elif st == "With coordinator":
            w["coordinator"] += 1
        elif st == "Coordinator approved":
            w["sign"] += 1
            w["sign_amount"] += value
        elif st == "Approved for payment":
            w["pay"] += 1
            w["pay_amount"] += value
            w["approved_amount"] += value
            w["no_bank"] += 0 if has_bank(x) else 1
        elif st == "Paid":
            w["paid"] += 1
            w["paid_amount"] += dec(x["paid_amount"])
            w["approved_amount"] += dec(x["paid_amount"])
        elif st.startswith("Held"):
            w["held"] += 1
    return dict(weeks=[{k: fmt(v) if isinstance(v, Decimal) else v for k, v in w.items()} for w in out.values()])


def notices(db, u):
    """For the bell: what the coordinator decided (Accounts), or what waits for the coordinator."""
    out = []
    if u["role"] in {"Accounts", "Signatory"}:
        for n in rows(db, "SELECT n.*,coalesce(p.name,'') by_name FROM fooding_notice n LEFT JOIN person p ON p.id=n.actor WHERE n.seen IS NULL ORDER BY n.id DESC LIMIT 100"):
            names = n["names"].split(", ")
            out.append(dict(type="fooding", entity="fooding_week", id=n["week_start"], notice=n["id"], title="Weekly fooding", who=n["names"], period_from=n["week_start"],
                            period_to=(date.fromisoformat(n["week_start"]) + timedelta(days=6)).isoformat(), kind="On hold" if n["action"] == "held" else "Approved",
                            text=f"{n['by_name']} {n['action']} {people(len(names))}: {n['names']}", by_name=n["by_name"], at=n["at"], note=n["note"], mine=True))
    if u["role"] == "PCS":
        for w in summary(db, u)["weeks"]:
            if w["coordinator"]:
                out.append(dict(type="fooding", entity="fooding_week", id=w["week_start"], title="Weekly fooding", who="", period_from=w["week_start"], period_to=w["week_end"],
                                kind="Your turn", text=f"{people(w['coordinator'])} waiting for you to approve or hold", by_name="", at="", note="", mine=True))
    return out


def seen(db, u, nid):
    finance(u)
    db.execute("UPDATE fooding_notice SET seen=?,seen_by=? WHERE id=? AND seen IS NULL", (now(), u["id"], int(nid)))
    return dict(ok=True)


# ---------------------------------------------------------------- payment (an advance)

CLASHES = ("SELECT s.name FROM fooding_payment p JOIN fooding_item i ON i.id=p.item JOIN fooding_staff s ON s.id=i.staff WHERE p.utr=? AND p.reversed IS NULL",
           "SELECT e.name FROM fs_payment w JOIN fs_expense_sheet e ON e.id=w.sheet WHERE w.utr=? AND w.reversed IS NULL",
           "SELECT y.name FROM wage_payment w JOIN wage_comparison_payee y ON y.id=w.payee WHERE w.utr=? AND w.reversed IS NULL",
           "SELECT e.name FROM payment p JOIN person e ON e.id=p.person WHERE upper(p.ref)=?",
           "SELECT worker FROM backdated_plates WHERE status='Paid' AND upper(reference)=?")


def reference_owner(db, utr):
    """Who already has this reference, in any payment register."""
    return next((r[0] for r in (db.execute(sql + " LIMIT 1", (utr,)).fetchone() for sql in CLASHES) if r), "")


def pay(db, u, p):
    """Write down a payment already made at the bank. Several people ticked together share one reference (one bulk transfer)."""
    from supervisor_payments import REF_LABEL, describe, pay_mode, reference
    from wage_payments import _paid_on
    finance(u)
    asked = p.get("items")
    require(isinstance(asked, list) and 0 < len(asked) <= 500, "Tick the people who were paid.")
    paid_on, mode, paid_from = _paid_on(p.get("paid_on")), pay_mode(p.get("mode")), clean(p.get("paid_from"), 60)
    utr = reference(mode, p.get("utr"))
    require(utr or mode == "Cash", f"Enter the {REF_LABEL[mode]} of this payment.")
    owner = reference_owner(db, utr) if utr else ""
    require(not owner, f"{REF_LABEL[mode][0].upper() + REF_LABEL[mode][1:]} {utr} is already recorded for {owner}. Check the reference.")
    batch, total, done, bank = secrets.token_hex(8), Decimal(0), set(), mode == "Bank transfer"
    for a in asked:
        x = get(db, a.get("id"))
        require(x["id"] not in done, "A person is ticked twice.")
        done.add(x["id"])
        require(x["status"] != "Paid", f"{x['name']} is already marked paid for this week.")
        require(x["status"] == "Approved for payment", f"{x['name']}: {x['status'].lower()}. Only people approved for payment can be marked paid.")
        require(not bank or has_bank(x), f"{x['name']} has no bank account. Add it on the Fooding staff tab, or choose another way of paying.")
        insert(db, "fooding_payment", item=x["id"], batch=batch, amount=x["payable"], paid_on=paid_on, mode=mode, utr=utr, paid_from=paid_from,
               beneficiary=x["beneficiary"] if bank else None, holder=(x["holder"] or "") if bank else x["name"], account_no=x["account_no"] if bank else "",
               ifsc=(x["ifsc"] or "") if bank else "", bank=(x["bank"] or "") if bank else "", author=u["id"], created=now())
        touch(db, x["id"])
        total += dec(x["payable"])
        audit(db, u["id"], "Recorded fooding payment", "fooding_item", x["id"],
              f"{x['name']}, {span(x['week_start'], x['week_end'])}: {inr(x['payable'])} paid {ddmm(paid_on)} by {describe(mode, utr)}" + (f" from {paid_from}" if paid_from else ""))
    return dict(count=len(done), total=fmt(total))


def cancel_payment(db, u, pid, p):
    finance(u)
    w = one(db, "SELECT p.*,s.name,i.week_start,i.week_end FROM fooding_payment p JOIN fooding_item i ON i.id=p.item JOIN fooding_staff s ON s.id=i.staff WHERE p.id=?", (pid,))
    require(not w["reversed"], "This payment is already cancelled.")
    reason = clean(p.get("reason"), 400)
    require(len(reason) >= 5, "Give the reason for cancelling this payment (for example, returned by the bank).")
    db.execute("UPDATE fooding_payment SET reversed=?,reversed_by=?,reverse_reason=? WHERE id=?", (now(), u["id"], reason, pid))
    touch(db, w["item"])
    audit(db, u["id"], "Cancelled fooding payment", "fooding_item", w["item"], f"{w['name']}, {span(w['week_start'], w['week_end'])}: {inr(w['amount'])} {w['utr']}. {reason}")
    return dict(ok=True)


def history(db, u, iid):
    """Payments (with cancelled ones) and every step of one row."""
    reader(u)
    x = get(db, iid)
    require(u["role"] != "PCS" or x["pcs"] == u["id"], "This person belongs to another coordinator.")
    pays = [] if u["role"] == "PCS" else rows(db, "SELECT p.id,p.amount,p.paid_on,p.mode,p.utr,p.paid_from,p.reversed,p.reverse_reason,coalesce(a.name,'') author,"
                                              "coalesce(r.name,'') reversed_name FROM fooding_payment p LEFT JOIN person a ON a.id=p.author "
                                              "LEFT JOIN person r ON r.id=p.reversed_by WHERE p.item=? ORDER BY p.id", (x["id"],))
    steps = [] if u["role"] == "PCS" else rows(db, "SELECT a.id,a.time,a.event,a.detail,coalesce(p.name,'') actor FROM audit a LEFT JOIN person p ON p.id=a.actor "
                                               "WHERE a.entity='fooding_item' AND a.entity_id=? ORDER BY a.id", (x["id"],))
    return dict(payments=pays, steps=steps)


# ---------------------------------------------------------------- web addresses

def build_router(user):
    from fastapi import APIRouter, Depends, File, Form, UploadFile
    from fastapi.responses import Response
    import fooding_excel as fx
    from database import connect, transaction
    r = APIRouter(prefix="/api/weekly-fooding")

    def excel(made):
        raw, name = made
        return Response(raw, media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", headers={"Content-Disposition": f'attachment; filename="{name}"'})

    @r.get("")
    def get_week(week_start: str = "", u=Depends(user)):
        with connect() as db:
            return week(db, u, week_start)

    @r.get("/summary")
    def get_summary(u=Depends(user)):
        with connect() as db:
            return summary(db, u)

    @r.get("/staff")
    def get_staff(archived: bool = False, u=Depends(user)):
        with connect() as db:
            return dict(items=staff_list(db, u, archived), coordinators=coordinators(db))

    @r.post("/staff")
    def add_staff(p: dict, u=Depends(user)):
        with transaction() as db:
            return dict(id=save_staff(db, u, p))

    @r.post("/staff/{sid}")
    def change_staff(sid: int, p: dict, u=Depends(user)):
        with transaction() as db:
            return dict(id=save_staff(db, u, p, sid))

    @r.post("/prepare")
    def post_prepare(p: dict, u=Depends(user)):
        with transaction() as db:
            return prepare(db, u, p)

    @r.post("/action")
    def post_action(p: dict, u=Depends(user)):
        with transaction() as db:
            return act(db, u, p)

    @r.post("/pay")
    def post_pay(p: dict, u=Depends(user)):
        with transaction() as db:
            return pay(db, u, p)

    @r.post("/payments/{pid}/cancel")
    def post_cancel(pid: int, p: dict, u=Depends(user)):
        with transaction() as db:
            return cancel_payment(db, u, pid, p)

    @r.post("/notices/{nid}/seen")
    def post_seen(nid: int, u=Depends(user)):
        with transaction() as db:
            return seen(db, u, nid)

    @r.post("/upload")
    def post_upload(file: UploadFile = File(...), week_start: str = Form(""), commit: bool = Form(False), u=Depends(user)):
        finance(u)
        raw = file.file.read(fx.MAX_FILE + 1)
        with transaction() as db:
            return fx.upload(db, u, raw, week_start, commit)

    @r.get("/list.xlsx")
    def get_list(week_start: str, u=Depends(user)):
        with transaction() as db:
            return excel(fx.list_xlsx(db, u, week_start))

    @r.get("/bank.xlsx")
    def get_bank(week_start: str, paid_from: str = "", u=Depends(user)):
        with transaction() as db:
            return excel(fx.bank_xlsx(db, u, week_start, paid_from))

    @r.post("/items/{iid}")
    def post_edit(iid: int, p: dict, u=Depends(user)):
        with transaction() as db:
            return dict(version=edit(db, u, iid, p))

    @r.get("/items/{iid}/history")
    def get_history(iid: int, u=Depends(user)):
        with connect() as db:
            return history(db, u, iid)

    @r.get("/items/{iid}/leave")
    def get_leave(iid: int, u=Depends(user)):
        with connect() as db:
            return leave_form(db, u, iid)

    @r.post("/items/{iid}/leave")
    def post_leave(iid: int, p: dict, u=Depends(user)):
        with transaction() as db:
            return save_leave(db, u, iid, p)

    return r
