"""Settlement of a field supervisor's expense sheet, the way the accountant works it out on paper.

    Total expense                       5,872.31
    Less deductions (red cuts on lines)  - 418.00   -> passed 5,454.31
    Less advance given (19/08)          - 2,000.00
    Less paid by company QR (21/08)     - 3,000.00
    Net payable                            454.31
    Payable                                454.31    (exact; rounding to whole rupees is off, see ROUND_PAYABLE)

Deductions are the accountant's own cuts on each amount (``details.cuts`` on a line). The Rate master
only suggests a cut; it never changes the payable by itself.

Advances given to a supervisor are kept in a small register (fs_advance). Adjusting one against a sheet
records how much of it this sheet uses (fs_adjust), so the rest stays outstanding for the next sheet.
A company QR payment made directly (for example the hotel paid by QR) is entered on the sheet the same way.
Lines whose "who paid" is the company QR are also counted as paid by company.

The last paid expense of the supervisor (date, amount, period) is shown on every sheet, from the payments
recorded here, or typed in from the paper file while older payments are not in the app.
"""
import json
from decimal import Decimal, ROUND_HALF_UP

from database import amount, audit, clean, day, fmt, insert, now, one, require, rows

SCHEMA = """
CREATE TABLE IF NOT EXISTS fs_advance(id INTEGER PRIMARY KEY, supervisor INTEGER NOT NULL REFERENCES fs_supervisor, date TEXT NOT NULL,
  amount TEXT NOT NULL, paid_from TEXT NOT NULL DEFAULT '', reference TEXT NOT NULL DEFAULT '', note TEXT NOT NULL DEFAULT '',
  author INTEGER REFERENCES person, created TEXT NOT NULL, cancelled TEXT, cancel_reason TEXT NOT NULL DEFAULT '');
CREATE INDEX IF NOT EXISTS ix_fs_advance_sup ON fs_advance(supervisor);
CREATE TABLE IF NOT EXISTS fs_prior_settlement(advance INTEGER PRIMARY KEY REFERENCES fs_advance(id),
  amount TEXT NOT NULL, date TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS fs_adjust(id INTEGER PRIMARY KEY, sheet INTEGER NOT NULL REFERENCES fs_expense_sheet, kind TEXT NOT NULL,
  advance INTEGER REFERENCES fs_advance, date TEXT NOT NULL, amount TEXT NOT NULL, reference TEXT NOT NULL DEFAULT '',
  note TEXT NOT NULL DEFAULT '', author INTEGER REFERENCES person, created TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS ix_fs_adjust_sheet ON fs_adjust(sheet);
CREATE INDEX IF NOT EXISTS ix_fs_adjust_adv ON fs_adjust(advance);
CREATE TABLE IF NOT EXISTS fs_advance_back(id INTEGER PRIMARY KEY, advance INTEGER NOT NULL REFERENCES fs_advance, date TEXT NOT NULL,
  amount TEXT NOT NULL, mode TEXT NOT NULL DEFAULT '', reference TEXT NOT NULL DEFAULT '', note TEXT NOT NULL DEFAULT '',
  author INTEGER REFERENCES person, created TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS ix_fs_advance_back ON fs_advance_back(advance);
"""
# hold: part of this sheet kept back (reason required); release: a hold from an earlier sheet paid out on this one.
# "Advance for QR payments": money given so the supervisor can pay day-to-day items by QR; kept apart from an
# advance for expenses so each has its own register and printed form.
ADVANCE_KINDS = ["Advance", "Advance for QR payments", "Paid before bill"]
# An advance not settled within this many days of being given is overdue (Bank advance form: expense report due in 7 days).
DUE_DAYS = 7
KINDS = {"advance": "Advance adjusted", "qr": "Paid by company QR", "hold": "Amount held", "release": "Held amount released",
         "oldbal": "Old balance deducted"}


def migrate(db):
    import supervisor_qr
    import qr_inbox
    db.executescript(SCHEMA + supervisor_qr.SCHEMA + qr_inbox.SCHEMA)
    if "bank" not in {r["name"] for r in db.execute("PRAGMA table_info(fs_qr_upload)")}:
        db.execute("ALTER TABLE fs_qr_upload ADD COLUMN bank TEXT NOT NULL DEFAULT ''")
    if "last_paid" not in {r["name"] for r in db.execute("PRAGMA table_info(fs_expense_sheet)")}:
        db.execute("ALTER TABLE fs_expense_sheet ADD COLUMN last_paid TEXT NOT NULL DEFAULT ''")
    if "hold_ref" not in {r["name"] for r in db.execute("PRAGMA table_info(fs_adjust)")}:
        db.execute("ALTER TABLE fs_adjust ADD COLUMN hold_ref INTEGER REFERENCES fs_adjust")
    adv_cols = {r["name"] for r in db.execute("PRAGMA table_info(fs_advance)")}
    # mode: how the money was given (Bank transfer, UPI, Cash, Cheque). kind: an advance before the work, or an
    # expense paid at once whose bill or sheet comes later. Both are settled the same way: taken off a sheet or returned.
    for name, ddl in (("mode", "TEXT NOT NULL DEFAULT ''"), ("kind", "TEXT NOT NULL DEFAULT 'Advance'")):
        if name not in adv_cols:
            db.execute(f"ALTER TABLE fs_advance ADD COLUMN {name} {ddl}")


def _d(x):
    return Decimal(str(x or "0"))


def _ddmm(d):
    return f"{d[8:10]}/{d[5:7]}/{d[:4]}" if d and len(d) >= 10 else (d or "")


def _inr(n):
    import supervisor_expenses as se
    return "₹" + se._inr(_d(n))


# Rounding the payable to whole rupees ("say Rs. 454/-") is switched off on 4 Dec 2026: charan wants exact
# amounts for now and may turn it on later. Set FIELDLEDGER_ROUND_PAYABLE=1 to round half up to the rupee.
import os
ROUND_PAYABLE = os.environ.get("FIELDLEDGER_ROUND_PAYABLE") == "1"


def say(n):
    """Rupees to pay: exact (paise kept) unless ROUND_PAYABLE is on, then the nearest whole rupee."""
    if ROUND_PAYABLE:
        return _d(n).quantize(Decimal(1), rounding=ROUND_HALF_UP)
    return _d(n)


# ---------------- Advances register ----------------

def sheet_over(db, sheet_id):
    """How much more was taken off a sheet than it passes (the supervisor owes this). 0 when the sheet is not negative."""
    import supervisor_expenses as se
    x = se._sheet_row(db, sheet_id)
    lines = se._lines(db, sheet_id)
    _, total = se._totals(lines)
    c = se.checks(db, dict(supervisor=x["supervisor"], lines=lines))
    return _d(figures(db, dict(x, lines=lines, total=total), c, light=True)["excess"])


def carried(db, sheet_id):
    """A negative sheet: the amount it is short is put back on its advances (latest taken off first), so it stays
    owed on the Advances list until it is taken off a later sheet or returned. {adjustment id: amount carried}."""
    over = sheet_over(db, sheet_id)
    out = {}
    if over <= 0:
        return out
    for j in rows(db, "SELECT id,amount FROM fs_adjust WHERE sheet=? AND kind='advance' ORDER BY id DESC", (sheet_id,)):
        part = min(over, _d(j["amount"]))
        if part > 0:
            out[j["id"]] = part
            over -= part
    return out


def _advance_used(db, aid, exclude_adjust=None):
    """Taken off expense sheets plus given back by the supervisor. What a negative sheet could not cover still counts as owed."""
    r = rows(db, "SELECT id,sheet,amount FROM fs_adjust WHERE advance=? AND id!=?", (aid, exclude_adjust or 0))
    back = db.execute("SELECT amount FROM fs_advance_back WHERE advance=?", (aid,)).fetchall()
    prior = db.execute("SELECT amount FROM fs_prior_settlement WHERE advance=?", (aid,)).fetchone()
    used = sum((_d(x["amount"]) for x in [*r, *back]), _d(prior[0]) if prior else Decimal(0))
    for sheet_id in {x["sheet"] for x in r}:
        c = carried(db, sheet_id)
        used -= sum((c.get(x["id"], Decimal(0)) for x in r if x["sheet"] == sheet_id), Decimal(0))
    return used


def advances(db, u, supervisor=None, open_only=False):
    import supervisor_expenses as se
    se.reader(u)
    sql = ("SELECT a.*,s.name supervisor_name,s.code supervisor_code,s.ulb,coalesce(p.name,'') pc_name,coalesce(w.name,'') author_name "
           "FROM fs_advance a JOIN fs_supervisor s ON s.id=a.supervisor LEFT JOIN fs_pc p ON p.id=s.pc LEFT JOIN person w ON w.id=a.author")
    args = ()
    if supervisor:
        sql += " WHERE a.supervisor=?"
        args = (int(supervisor),)
    out = []
    for a in rows(db, sql + " ORDER BY a.date DESC,a.id DESC", args):
        used = _advance_used(db, a["id"])
        a["adjusted"] = fmt(used)
        a["outstanding"] = fmt(Decimal(0) if a["cancelled"] else _d(a["amount"]) - used)
        a["recovered"] = fmt(sum((_d(x["amount"]) for x in db.execute("SELECT amount FROM fs_advance_back WHERE advance=?", (a["id"],))), Decimal(0)))
        a["returns"] = rows(db, "SELECT date,amount,mode,reference FROM fs_advance_back WHERE advance=? ORDER BY id", (a["id"],))
        a["adjusted"] = fmt(used - _d(a["recovered"]))
        a["against"] = rows(db, "SELECT j.sheet,j.amount,e.period_start,e.period_end,coalesce(e.status,'Draft') status FROM fs_adjust j JOIN fs_expense_sheet e ON e.id=j.sheet "
                                "WHERE j.advance=? ORDER BY j.id", (a["id"],))
        a["can_edit"] = not a["cancelled"] and _d(a["recovered"]) == 0 and all(x["status"] == "Draft" for x in a["against"]) and not db.execute("SELECT 1 FROM fs_prior_settlement WHERE advance=?", (a["id"],)).fetchone()
        a["due"] = _due(a["date"])
        a["overdue"] = not a["cancelled"] and _d(a["outstanding"]) > 0 and a["due"] < _today()
        if open_only and (a["cancelled"] or _d(a["outstanding"]) <= 0):
            continue
        out.append(a)
    return out


def _today():
    from datetime import date
    return date.today().isoformat()


def _due(given):
    from datetime import date, timedelta
    return (date.fromisoformat(given[:10]) + timedelta(days=DUE_DAYS)).isoformat()


def add_advance(db, u, p):
    """Money given to a supervisor before the expense sheet: an advance, or an expense paid at once ("Paid before bill")."""
    import supervisor_expenses as se
    import supervisor_payments as sp
    se.writer(u)
    sup = one(db, "SELECT id,code,name FROM fs_supervisor WHERE id=?", (int(p.get("supervisor") or 0),))
    when = day(p.get("date") or "")
    amt = amount(str(p.get("amount") or "").replace(",", "").replace("₹", "").strip() or "0", positive=True)
    kind = clean(p.get("kind"), 30) or "Advance"
    require(kind in ADVANCE_KINDS, "Choose an advance for expenses, an advance for QR payments, or an expense paid before its bill.")
    mode = sp.pay_mode(p.get("mode"), default="") if p.get("mode") else ""
    reference = clean(p.get("reference"), 100)
    note = clean(p.get("note"), 500)
    if kind == "Paid before bill":
        require(len(note) >= 3, "Say what was paid for, so the bill can be matched later (for example: hotel at Panvel, 3 nights).")
    if kind == "Advance for QR payments":
        require(len(note) >= 3, "Say what the QR payments are for and for how many days (for example: daily auto and xerox, 1 to 7 Dec).")
    aid = insert(db, "fs_advance", supervisor=sup["id"], date=when, amount=fmt(amt), paid_from=clean(p.get("paid_from"), 60),
                 reference=reference, note=note, author=u["id"], created=now(), mode=mode, kind=kind)
    audit(db, u["id"], "Recorded advance given to field supervisor" if kind == "Advance" else "Recorded expense paid to field supervisor before the bill",
          "fs_advance", aid, f"{sup['code']} {sup['name']} · {_inr(amt)} on {_ddmm(when)}" + (f" by {mode}" if mode else "")
          + (f" · ref {reference}" if reference else ""))
    matching = rows(db, "SELECT id FROM fs_expense_sheet WHERE supervisor=? AND status='Draft' AND period_start<=? AND period_end>=?",
                    (sup["id"], when, when))
    if len(matching) == 1:
        auto_adjust_period_advances(db, u, matching[0]["id"])
    return dict(id=aid)


REMOVED = "Advance removed from expense sheet"


def auto_adjust_period_advances(db, u, sheet_id):
    """Apply unreturned money to the supervisor's one draft sheet covering its payment date."""
    import supervisor_expenses as se
    sheet = se._sheet_row(db, sheet_id)
    if (sheet.get("status") or "Draft") != "Draft":
        return []
    candidates = rows(db, "SELECT a.* FROM fs_advance a WHERE a.supervisor=? AND a.cancelled IS NULL "
                      "AND a.date>=? AND a.date<=? ORDER BY a.date,a.id",
                      (sheet["supervisor"], sheet["period_start"], sheet["period_end"]))
    results = []
    for advance in candidates:
        other = rows(db, "SELECT e.id,e.status FROM fs_adjust j JOIN fs_expense_sheet e ON e.id=j.sheet "
                         "WHERE j.advance=? AND j.sheet!=?", (advance["id"], sheet_id))
        if other:
            continue
        if db.execute("SELECT 1 FROM audit WHERE event=? AND entity='fs_advance' AND entity_id=? AND detail=?",
                      (REMOVED, advance["id"], f"sheet {sheet_id}")).fetchone():
            continue
        if db.execute("SELECT 1 FROM fs_adjust WHERE advance=? AND sheet=?", (advance["id"], sheet_id)).fetchone():
            continue  # already on this sheet; anything it could not cover stays owed for a later sheet
        used = _advance_used(db, advance["id"])
        left = _d(advance["amount"]) - used
        if left <= 0:
            continue
        # The whole advance comes off, even when it is more than the sheet passes: the sheet then shows
        # what the supervisor owes (charan, 11/12/2026: a minus payable is allowed).
        applied = left
        jid = insert(db, "fs_adjust", sheet=sheet_id, kind="advance", advance=advance["id"], date=advance["date"],
                     amount=fmt(applied), reference=advance["reference"],
                     note="Automatically matched to expense period", author=u["id"], created=now())
        name = "Paid before bill" if advance["kind"] == "Paid before bill" else "Advance"
        _bump_history(db, u, sheet_id, f"{name} automatically matched",
                      f"{_inr(applied)} applied to the expense sheet covering {_ddmm(advance['date'])}.")
        results.append(jid)
    return results


def edit_advance(db, u, aid, p):
    import supervisor_expenses as se
    import supervisor_payments as sp
    se.writer(u)
    current = one(db, "SELECT * FROM fs_advance WHERE id=?", (aid,))
    require(not db.execute("SELECT 1 FROM fs_prior_settlement WHERE advance=?", (aid,)).fetchone(), "This advance has a prior settlement.")
    require(not db.execute("SELECT 1 FROM fs_qr_entry WHERE advance=?", (aid,)).fetchone(), "Remove linked QR spending before changing this advance.")
    require(not current["cancelled"], "Cancelled entries cannot be edited.")
    require(not db.execute("SELECT 1 FROM fs_advance_back WHERE advance=?", (aid,)).fetchone(),
            "This entry has a recorded return. Correct the return first.")
    used = rows(db, "SELECT j.id,j.sheet,j.amount,e.status,e.period_start,e.period_end FROM fs_adjust j "
                   "JOIN fs_expense_sheet e ON e.id=j.sheet WHERE j.advance=?", (aid,))
    for row in used:
        require((row["status"] or "Draft") == "Draft",
                "Return each matched sheet to Draft before editing this entry.")
    sup = one(db, "SELECT id,code,name FROM fs_supervisor WHERE id=?", (current["supervisor"],))
    when = day(p.get("date") or "")
    amt = amount(str(p.get("amount") or "").replace(",", "").replace("₹", "").strip() or "0", positive=True)
    kind = clean(p.get("kind"), 30)
    require(kind in ADVANCE_KINDS, "Choose an advance for expenses, an advance for QR payments, or an expense paid before its bill.")
    mode = sp.pay_mode(p.get("mode"), default="") if p.get("mode") else ""
    reference = clean(p.get("reference"), 100)
    note = clean(p.get("note"), 500)
    if kind == "Paid before bill":
        require(len(note) >= 3, "Say what was paid for, so the bill can be matched later.")
    reason = clean(p.get("reason"), 500)
    require(len(reason) >= 3, "Give a reason for this correction.")
    for row in used:
        db.execute("DELETE FROM fs_adjust WHERE id=?", (row["id"],))
        _bump_history(db, u, row["sheet"], "Advance entry returned for editing",
                      f"Previous adjustment {_inr(row['amount'])} removed while correcting advance {aid}.")
    db.execute("UPDATE fs_advance SET date=?,amount=?,kind=?,mode=?,paid_from=?,reference=?,note=? WHERE id=?",
               (when, fmt(amt), kind, mode, clean(p.get("paid_from"), 60), reference, note, aid))
    audit(db, u["id"], "Edited advance entry", "fs_advance", aid,
          f"{sup['code']} {sup['name']} · {_inr(amt)} on {_ddmm(when)} · {kind}. Reason: {reason}")
    matching = rows(db, "SELECT id FROM fs_expense_sheet WHERE supervisor=? AND status='Draft' AND period_start<=? AND period_end>=?",
                    (sup["id"], when, when))
    if len(matching) == 1:
        auto_adjust_period_advances(db, u, matching[0]["id"])
    return dict(id=aid)


def cancel_advance(db, u, aid, p):
    import supervisor_expenses as se
    se.writer(u)
    a = one(db, "SELECT * FROM fs_advance WHERE id=?", (aid,))
    require(not a["cancelled"], "This advance is already cancelled.")
    require(not db.execute("SELECT 1 FROM fs_prior_settlement WHERE advance=?", (aid,)).fetchone(), "This advance has a prior settlement.")
    require(not db.execute("SELECT 1 FROM fs_qr_entry WHERE advance=?", (aid,)).fetchone(), "Remove linked QR spending before changing this advance.")
    require(not db.execute("SELECT 1 FROM fs_advance_back WHERE advance=?", (aid,)).fetchone(),
            "Part of this money is recorded as returned by the supervisor. Remove that first.")
    # A mistaken entry (wrong amount, entered twice) can be cancelled even after it was taken off a sheet,
    # as long as that sheet is not approved yet: the amount goes back on the sheet, with a line in its history.
    used = rows(db, "SELECT j.id,j.sheet,j.amount,e.period_start,e.period_end,coalesce(e.status,'Draft') status FROM fs_adjust j "
                    "JOIN fs_expense_sheet e ON e.id=j.sheet WHERE j.advance=?", (aid,))
    for j in used:
        require(j["status"] in ("Draft", "Submitted"),
                f"This money is taken off the sheet for {_ddmm(j['period_start'])} to {_ddmm(j['period_end'])}, which is already "
                + ("approved. Return that sheet to draft first, with the reason." if j["status"] == "Approved" else "rejected."))
    reason = clean(p.get("reason"), 500)
    require(len(reason) >= 3, "Give the reason for cancelling this advance (for example, entered twice).")
    what = "Advance" if a["kind"] != "Paid before bill" else "Paid before bill"
    for j in used:
        db.execute("DELETE FROM fs_adjust WHERE id=?", (j["id"],))
        _bump_history(db, u, j["sheet"], f"{what} entry cancelled",
                      f"{_inr(j['amount'])} of {_ddmm(a['date'])} put back on this sheet: {reason}")
    db.execute("UPDATE fs_advance SET cancelled=?,cancel_reason=? WHERE id=?", (now(), reason, aid))
    audit(db, u["id"], "Cancelled advance entry", "fs_advance", aid, f"{_inr(a['amount'])} on {_ddmm(a['date'])}: {reason}"
          + (f" (put back on {len(used)} sheet{'s' if len(used) > 1 else ''})" if used else ""))
    return dict(id=aid, sheets=[j["sheet"] for j in used])


def recover_advance(db, u, aid, p):
    """The supervisor gives back advance money that was not spent (cash, GPay, bank)."""
    import supervisor_expenses as se
    se.writer(u)
    a = one(db, "SELECT a.*,s.code,s.name FROM fs_advance a JOIN fs_supervisor s ON s.id=a.supervisor WHERE a.id=?", (aid,))
    require(not a["cancelled"], "This advance entry is cancelled.")
    left = _d(a["amount"]) - _advance_used(db, aid)
    require(left > 0, "Nothing of this advance is outstanding.")
    raw = str(p.get("amount") or "").replace(",", "").replace("₹", "").strip()
    amt = amount(raw, positive=True) if raw else left
    require(amt <= left, f"Only {_inr(left)} of this advance is outstanding.")
    if a["kind"] == "Advance for QR payments":
        spent = sum(_d(x[0]) for x in db.execute("SELECT amount FROM fs_qr_entry WHERE advance=?", (aid,)))
        returned = sum(_d(x[0]) for x in db.execute("SELECT amount FROM fs_advance_back WHERE advance=?", (aid,)))
        require(spent + returned + amt <= _d(a["amount"]), "This includes money already spent against the QR advance.")
    when = day(p.get("date") or "")
    require(when >= a["date"], "The return date is before the advance was given.")
    import supervisor_payments as sp
    mode = sp.pay_mode(p.get("mode")) if p.get("mode") else ""
    bid = insert(db, "fs_advance_back", advance=aid, date=when, amount=fmt(amt), mode=mode,
                 reference=clean(p.get("reference"), 100), note=clean(p.get("note"), 300), author=u["id"], created=now())
    audit(db, u["id"], "Advance returned by field supervisor", "fs_advance", aid,
          f"{a['code']} {a['name']} · {_inr(amt)} returned {_ddmm(when)} of the advance of {_ddmm(a['date'])}")
    return dict(id=bid, outstanding=fmt(left - amt))


def _hold_released(db, hid, exclude=None):
    r = db.execute("SELECT amount FROM fs_adjust WHERE kind='release' AND hold_ref=? AND id!=?", (hid, exclude or 0)).fetchall()
    return sum((_d(x["amount"]) for x in r), Decimal(0))


def open_holds(db, supervisor, exclude_sheet=None):
    """Amounts held back on this supervisor's earlier sheets (sent or approved) and not yet released."""
    out = []
    for h in rows(db, "SELECT j.id,j.sheet,j.date,j.amount,j.note,e.period_start,e.period_end,e.status FROM fs_adjust j JOIN fs_expense_sheet e ON e.id=j.sheet "
                      "WHERE j.kind='hold' AND e.supervisor=? AND j.sheet!=? AND coalesce(e.status,'Draft') IN ('Submitted','Approved') ORDER BY j.date,j.id",
                  (supervisor, exclude_sheet or 0)):
        left = _d(h["amount"]) - _hold_released(db, h["id"])
        if left > 0:
            out.append(dict(h, left=fmt(left)))
    return out


# ---------------- Settlement of one sheet ----------------

def last_paid(db, s):
    """The supervisor's last expense payment before this sheet: from payments recorded here, else as typed in."""
    r = db.execute("SELECT e.id,e.period_start,e.period_end,max(w.paid_on) paid_on FROM fs_payment w JOIN fs_expense_sheet e ON e.id=w.sheet "
                   "WHERE e.supervisor=? AND e.id!=? AND w.reversed IS NULL GROUP BY e.id ORDER BY paid_on DESC,e.period_end DESC LIMIT 1",
                   (s["supervisor"], s["id"])).fetchone()
    if r:
        paid = db.execute("SELECT amount FROM fs_payment WHERE sheet=? AND reversed IS NULL", (r["id"],)).fetchall()
        return dict(source="app", date=r["paid_on"], amount=fmt(sum((_d(x["amount"]) for x in paid), Decimal(0))),
                    period_start=r["period_start"], period_end=r["period_end"], sheet=r["id"])
    typed = json.loads(s.get("last_paid") or "{}") if s.get("last_paid") else {}
    return dict(typed, source="typed") if typed else None


def _notes_on_last(s, last):
    if not last or not last.get("period_end"):
        return []
    if s["period_start"] <= last["period_end"]:
        return [f"This sheet starts on {_ddmm(s['period_start'])}, before the last paid period ended ({_ddmm(last['period_end'])}). "
                "Check that these days were not paid already."]
    return []


def figures(db, s, checks, light=False):
    """The paper settlement for one sheet. s needs id, supervisor, period, lines (with details) and total."""
    import supervisor_expenses as se
    claimed = _d(s["total"])
    cut_lines = []
    cuts = Decimal(0)
    for x in s["lines"]:
        c = (x.get("details") or {}).get("cuts") or {}
        if not c or se.company_paid(x["payment_mode"]):
            continue
        n = sum((_d(v) for v in c.values()), Decimal(0))
        cuts += n
        cut_lines.append(dict(line=x["id"], date=x["date"], description=x["description"], cuts=c, total=fmt(n),
                              reason=(x.get("details") or {}).get("cut_reason") or ""))
    adj = rows(db, "SELECT j.*,a.date advance_date,a.reference advance_ref,a.kind advance_kind,a.note advance_note,coalesce(p.name,'') author_name FROM fs_adjust j "
                   "LEFT JOIN fs_advance a ON a.id=j.advance LEFT JOIN person p ON p.id=j.author WHERE j.sheet=? ORDER BY j.kind,j.date,j.id", (s["id"],))
    adv = sum((_d(x["amount"]) for x in adj if x["kind"] == "advance"), Decimal(0))
    qr_entered = sum((_d(x["amount"]) for x in adj if x["kind"] == "qr"), Decimal(0))
    hold = sum((_d(x["amount"]) for x in adj if x["kind"] == "hold"), Decimal(0))
    release = sum((_d(x["amount"]) for x in adj if x["kind"] == "release"), Decimal(0))
    oldbal = sum((_d(x["amount"]) for x in adj if x["kind"] == "oldbal"), Decimal(0))
    qr_lines = _d(checks.get("company_paid"))
    passed = claimed - cuts
    # A bill marked faulty is held automatically: its amount (less any cut already on the line) is not paid
    # until a checker presses "Bill is fine now" or "Don't pay this bill".
    faulty_lines = []
    for x in s["lines"]:
        d = x.get("details") or {}
        if not d.get("bill_faulty") or se.company_paid(x["payment_mode"]):
            continue
        left = _d(x["total"]) - sum((_d(v) for v in (d.get("cuts") or {}).values()), Decimal(0))
        left -= sum((_d(v) for v in d.get("category_qr", {}).values()), Decimal(0))
        if left > 0:
            faulty_lines.append(dict(line=x["id"], date=x["date"], description=x["description"], held=fmt(left), reason=d["bill_faulty"].get("reason", "")))
    faulty_hold = sum((_d(f["held"]) for f in faulty_lines), Decimal(0))
    net = passed - adv - qr_entered - qr_lines + release - hold - oldbal - faulty_hold
    pay = say(net) if net > 0 else Decimal(0)
    last = None if light else last_paid(db, s)
    on_sheet = {x["advance"] for x in adj if x["kind"] == "advance"}
    open_adv = [] if light else [a for a in advances(db, dict(role="Accounts"), s["supervisor"], open_only=True) if a["id"] not in on_sheet]
    holds = [] if light else open_holds(db, s["supervisor"], s["id"])
    return dict(claimed=fmt(claimed), deductions=fmt(cuts), cut_lines=cut_lines, passed=fmt(passed), advance=fmt(adv),
                hold=fmt(hold), release=fmt(release), old_balance=fmt(oldbal), open_holds=holds,
                faulty_hold=fmt(faulty_hold), faulty_lines=faulty_lines,
                open_hold_total=fmt(sum((_d(h["left"]) for h in holds), Decimal(0))),
                qr_lines=fmt(qr_lines), qr_entered=fmt(qr_entered), company_qr=fmt(qr_lines + qr_entered), adjustments=adj,
                net=fmt(net), round_off=(fmt(pay - net) if pay != net else "0") if net > 0 else "0", payable=fmt(pay), excess=fmt(-net) if net < 0 else "0",
                last_paid=last, last_notes=_notes_on_last(s, last), open_advances=open_adv,
                open_advance_total=fmt(sum((_d(a["outstanding"]) for a in open_adv), Decimal(0))))


def _sheet_for_change(db, u, sheet_id, p):
    import supervisor_expenses as se
    se.writer(u)
    s = se._sheet_row(db, sheet_id)
    if p.get("version") is not None:
        require(int(p["version"]) == s["version"], "This sheet changed since you opened it. Reload and try again.")
    se.unlocked(s)
    return s


def _bump_history(db, u, sheet_id, event, detail):
    import supervisor_expenses as se
    db.execute("UPDATE fs_expense_sheet SET version=version+1,modified=? WHERE id=?", (now(), sheet_id))
    version = one(db, "SELECT version FROM fs_expense_sheet WHERE id=?", (sheet_id,))["version"]
    se._history(db, u, sheet_id, version, event, detail)
    return dict(id=sheet_id, version=version)


def add_adjustment(db, u, sheet_id, p):
    """Adjust an advance against this sheet, or enter a company QR payment made directly."""
    import supervisor_expenses as se
    s = _sheet_for_change(db, u, sheet_id, p)
    kind = clean(p.get("kind"), 10)
    require(kind in KINDS, "Choose what to take off or add: advance, company QR payment, hold or release of a hold.")
    if kind == "oldbal":
        # An old balance the supervisor owes (from earlier sheets or advances not accounted) is taken off this sheet
        # only with a Signatory's confirmation.
        require(u["role"] == "Signatory", "Only a Signatory can confirm taking an old balance off this sheet.")
        require(len(clean(p.get("note"), 300)) >= 3, "Say which old balance this is (for example: advance of 02/10 not settled).")
    detail = se.detail(db, u, sheet_id)
    room = _d(detail["settlement"]["net"])
    raw = str(p.get("amount") or "").replace(",", "").replace("₹", "").strip()
    if kind == "advance":
        a = one(db, "SELECT * FROM fs_advance WHERE id=?", (int(p.get("advance") or 0),))
        require(a["supervisor"] == s["supervisor"], "That advance was given to another supervisor.")
        require(not a["cancelled"], "That advance entry is cancelled.")
        left = _d(a["amount"]) - _advance_used(db, a["id"])
        require(left > 0, f"The advance of {_inr(a['amount'])} given on {_ddmm(a['date'])} is already fully adjusted.")
        require(not carried(db, sheet_id) or not db.execute("SELECT 1 FROM fs_adjust WHERE advance=? AND sheet=?", (a["id"], sheet_id)).fetchone(),
                "This advance is already taken off this sheet, and the sheet is in minus. What is left stays owed for a later sheet, or record it as money returned.")
        amt = amount(raw, positive=True) if raw else left
        require(amt <= left, f"Only {_inr(left)} of that advance is still to adjust.")
        when, ref = a["date"], a["reference"]
        label = (f"Advance of {_ddmm(a['date'])}" if a["kind"] != "Paid before bill" else f"Paid before bill on {_ddmm(a['date'])}")
        aid = a["id"]
    elif kind == "release":
        h = one(db, "SELECT j.*,e.supervisor,e.status FROM fs_adjust j JOIN fs_expense_sheet e ON e.id=j.sheet WHERE j.id=? AND j.kind='hold'",
                (int(p.get("hold") or 0),))
        require(h["supervisor"] == s["supervisor"], "That hold is on another supervisor's sheet.")
        require(h["sheet"] != sheet_id, "That amount is held on this same sheet. Remove the hold instead.")
        require((h["status"] or "Draft") in ("Submitted", "Approved"), "That sheet is still a draft. Remove the hold there instead.")
        left = _d(h["amount"]) - _hold_released(db, h["id"])
        require(left > 0, "That held amount is already released.")
        amt = amount(raw, positive=True) if raw else left
        require(amt <= left, f"Only {_inr(left)} of that hold is still held.")
        when, ref, aid = day(p.get("date") or "") if p.get("date") else s["period_end"], clean(p.get("reference"), 100), None
        label = f"Held amount of {_ddmm(h['date'])} released"
    else:
        amt = amount(raw or "0", positive=True)
        require(p.get("date") or kind in ("hold", "oldbal"), "Give the date the company paid by QR.")
        when, ref, aid = day(p.get("date")) if p.get("date") else s["period_end"], clean(p.get("reference"), 100), None
        label = {"qr": f"Company QR payment of {_ddmm(when)}", "oldbal": "Old balance deducted"}.get(kind, "Amount held")
        if kind == "hold":
            require(len(clean(p.get("note"), 300)) >= 3, "Give the reason for holding this amount (for example: bill to be verified with the PC).")
    if kind not in ("release", "advance"):
        require(amt <= room, f"{_inr(amt)} is more than the {_inr(room)} left on this sheet after deductions and earlier adjustments.")
    jid = insert(db, "fs_adjust", sheet=sheet_id, kind=kind, advance=aid, date=when, amount=fmt(amt), reference=ref,
                 note=clean(p.get("note"), 300), author=u["id"], created=now(), hold_ref=h["id"] if kind == "release" else None)
    note = clean(p.get("note"), 300)
    out = _bump_history(db, u, sheet_id, KINDS[kind], f"{label}: {_inr(amt)} " + ("added back" if kind == "release" else "taken off")
                        + (f" (ref {ref})" if ref else "") + (f". Reason: {note}" if note and kind in ("hold", "oldbal") else ""))
    out["adjustment"] = jid
    return out


def remove_adjustment(db, u, jid, p):
    j = one(db, "SELECT * FROM fs_adjust WHERE id=?", (jid,))
    _sheet_for_change(db, u, j["sheet"], p)
    require(not db.execute("SELECT 1 FROM fs_adjust WHERE hold_ref=?", (jid,)).fetchone(),
            "Part of this held amount is already released on a later sheet. Remove that release first.")
    require(not db.execute("SELECT 1 FROM fs_qr_entry q JOIN fs_expense_line l ON l.id=q.line WHERE q.advance=? AND l.sheet=?", (j["advance"], j["sheet"])).fetchone(),
            "Remove the linked QR spending first.")
    db.execute("DELETE FROM fs_adjust WHERE id=?", (jid,))
    if j["kind"] == "advance" and j["advance"]:
        # Remembered so the automatic matching never puts back an advance the accountant took off this sheet.
        audit(db, u["id"], REMOVED, "fs_advance", j["advance"], f"sheet {j['sheet']}")
    return _bump_history(db, u, j["sheet"], f"{KINDS[j['kind']]} removed", f"{_inr(j['amount'])} of {_ddmm(j['date'])} put back")


def set_last_paid(db, u, sheet_id, p):
    """Type in the last paid expense from the paper file, for supervisors whose earlier payments are not in the app."""
    _sheet_for_change(db, u, sheet_id, p)
    if not p.get("date") and not p.get("amount"):
        db.execute("UPDATE fs_expense_sheet SET last_paid='' WHERE id=?", (sheet_id,))
        return _bump_history(db, u, sheet_id, "Last paid expense cleared", "")
    rec = dict(date=day(p.get("date") or ""), amount=fmt(amount(str(p.get("amount") or "").replace(",", "").strip() or "0", positive=True)))
    if p.get("period_start") or p.get("period_end"):
        rec["period_start"], rec["period_end"] = day(p.get("period_start") or ""), day(p.get("period_end") or "")
        require(rec["period_start"] <= rec["period_end"], "The last paid period must start on or before it ends.")
    db.execute("UPDATE fs_expense_sheet SET last_paid=? WHERE id=?", (json.dumps(rec), sheet_id))
    return _bump_history(db, u, sheet_id, "Last paid expense noted",
                         f"Paid {_ddmm(rec['date'])}, {_inr(rec['amount'])}" + (f", for {_ddmm(rec['period_start'])} to {_ddmm(rec['period_end'])}" if rec.get("period_start") else ""))


# ---------------- One supervisor's account: advances and expense sheets together ----------------

def statement(db, u, supervisor):
    """Everything between the company and one field supervisor: money given before the sheet (advances and
    expenses paid before the bill), how each was settled (taken off a sheet or returned), and every expense
    sheet with what was approved, paid and is still to pay. The two balances net off into one position."""
    import supervisor_expenses as se
    se.reader(u)
    sup = one(db, "SELECT s.*,coalesce(p.name,'') pc_name FROM fs_supervisor s LEFT JOIN fs_pc p ON p.id=s.pc WHERE s.id=?", (int(supervisor),))
    advs = advances(db, u, sup["id"])
    entries = []
    for a in advs:
        if a["cancelled"]:
            continue
        what = {"Paid before bill": "Paid before bill", "Advance for QR payments": "Advance for QR payments given"}.get(a["kind"], "Advance given")
        entries.append(dict(date=a["date"], order=0, id=f"a{a['id']}", what=what, detail=" · ".join(x for x in (a["mode"], a["reference"], a["note"]) if x),
                            given=a["amount"], settled="", advance=a["id"]))
        for prior in rows(db, "SELECT amount,date FROM fs_prior_settlement WHERE advance=?", (a["id"],)):
            entries.append(dict(date=prior["date"], order=1, id=f"prior{a['id']}", what="Prior expense settlement",
                                detail="Applied before expense cleanup", given="", settled=prior["amount"], advance=a["id"]))
        for j in rows(db, "SELECT j.id,j.amount,j.created,e.id sheet,e.period_start,e.period_end,coalesce(e.status,'Draft') status FROM fs_adjust j "
                          "JOIN fs_expense_sheet e ON e.id=j.sheet WHERE j.advance=? ORDER BY j.id", (a["id"],)):
            entries.append(dict(date=j["period_end"], order=1, id=f"j{j['id']}", what="Taken off expense sheet",
                                detail=f"Sheet {_ddmm(j['period_start'])} to {_ddmm(j['period_end'])}" + (" (still a draft)" if j["status"] == "Draft" else ""),
                                given="", settled=j["amount"], advance=a["id"], sheet=j["sheet"]))
            back_on = carried(db, j["sheet"]).get(j["id"])
            if back_on:
                entries.append(dict(date=j["period_end"], order=1, id=f"k{j['id']}", what="Sheet went into minus: supervisor still owes this",
                                    detail=f"Sheet {_ddmm(j['period_start'])} to {_ddmm(j['period_end'])} passed less than the advance taken off",
                                    given=fmt(back_on), settled="", advance=a["id"], sheet=j["sheet"]))
        for b in rows(db, "SELECT id,date,amount,mode,reference FROM fs_advance_back WHERE advance=? ORDER BY id", (a["id"],)):
            entries.append(dict(date=b["date"], order=2, id=f"b{b['id']}", what="Money returned by supervisor",
                                detail=" · ".join(x for x in (b["mode"], b["reference"]) if x), given="", settled=b["amount"], advance=a["id"]))
    entries.sort(key=lambda e: (e["date"], e["order"], e["id"]))
    running = Decimal(0)
    for e in entries:
        running += _d(e["given"]) - _d(e["settled"])
        e["balance"] = fmt(running)
    sheets = se.listing(db, u, supervisor=str(sup["id"]))
    for x in sheets:
        x["pays"] = rows(db, "SELECT paid_on,amount,mode,utr FROM fs_payment WHERE sheet=? AND reversed IS NULL ORDER BY paid_on,id", (x["id"],))
    given = sum((_d(a["amount"]) for a in advs if not a["cancelled"]), Decimal(0))
    returned = sum((_d(a["recovered"]) for a in advs if not a["cancelled"]), Decimal(0))
    adjusted = sum((_d(a["adjusted"]) for a in advs if not a["cancelled"]), Decimal(0))
    outstanding = sum((_d(a["outstanding"]) for a in advs), Decimal(0))
    approved = sum((_d(x["approved_amount"]) for x in sheets if x["status"] == "Approved"), Decimal(0))
    paid = sum((_d(x["paid"]) for x in sheets), Decimal(0))
    to_pay = sum((_d(x["balance"]) for x in sheets if x.get("balance") is not None), Decimal(0))
    waiting = sum((_d(x["payable"]) for x in sheets if x["status"] in ("Draft", "Submitted")), Decimal(0))
    net = to_pay - outstanding
    return dict(supervisor=dict(id=sup["id"], code=sup["code"], name=sup["name"], phone=sup["phone"], ulb=sup["ulb"], pc_name=sup["pc_name"]),
                entries=entries, advances=[a for a in advs if not a["cancelled"]], sheets=sheets,
                totals=dict(given=fmt(given), adjusted=fmt(adjusted), returned=fmt(returned), outstanding=fmt(outstanding),
                            overdue=fmt(sum((_d(a["outstanding"]) for a in advs if a["overdue"]), Decimal(0))),
                            approved=fmt(approved), paid=fmt(paid), to_pay=fmt(to_pay), not_yet_approved=fmt(waiting),
                            net=fmt(abs(net)), net_side="company owes" if net > 0 else "supervisor holds" if net < 0 else "even"))
