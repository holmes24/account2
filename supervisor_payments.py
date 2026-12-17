"""Approval and payment of field supervisor expense sheets, following the wage-sheet flow.

Steps
1. Draft: Accounts enters bills, compares the supervisor's own sheet, corrects lines.
2. Sent for approval: Accounts sends the sheet. It is locked: no bill, correction, merge or delete.
3. Approved: a Signatory approves. The payable amount at that moment is fixed as the approved amount,
   so a later rule change never changes what is owed. Return to draft (with a reason) unlocks it again
   as long as nothing has been paid.
4. Paid: Accounts records each payment with how it was paid (bank transfer, UPI, cash or cheque), its
   reference (UTR, UPI transaction ID, cash voucher or cheque number), the paid date and the account paid
   from, on the sheet, or by uploading the filled bank payment sheet. Unpaid / Part paid / Paid follows
   from the payments against the approved amount.

Differences from wages, on purpose
* Part payments are allowed (amount up to the balance), because a supervisor is sometimes paid an
  advance or part of a claim first. Wages pay each worker's full amount once.
* A sheet that overlaps another sheet of the same supervisor, or has an uploaded supervisor sheet
  still to decide, cannot be sent for approval, so the same expense is never paid twice.

Payments are never deleted. Cancel marks one reversed with the reason. The bank account is copied
onto each payment, so later edits to bank details never change a recorded payment.
"""
import re
import secrets
from decimal import Decimal

from accounts import allow_doc, finance, sign
from database import DATA, audit, clean, day, fmt, insert, now, one, require, rows

STATUSES = ["Draft", "Submitted", "Approved", "Rejected"]
COLUMNS = {
    "status": "TEXT NOT NULL DEFAULT 'Draft'",
    "submitted_by": "INTEGER REFERENCES person",
    "submitted_at": "TEXT",
    "approved_by": "INTEGER REFERENCES person",
    "approved_at": "TEXT",
    "approve_note": "TEXT NOT NULL DEFAULT ''",
    "approved_amount": "TEXT",
    "status_note": "TEXT NOT NULL DEFAULT ''",
    "beneficiary": "INTEGER REFERENCES beneficiary",
}
SCHEMA = """
CREATE TABLE IF NOT EXISTS fs_payment(
 id INTEGER PRIMARY KEY, sheet INTEGER NOT NULL REFERENCES fs_expense_sheet, batch TEXT NOT NULL,
 amount TEXT NOT NULL, paid_on TEXT NOT NULL, utr TEXT NOT NULL, paid_from TEXT NOT NULL DEFAULT '',
 beneficiary INTEGER REFERENCES beneficiary, holder TEXT NOT NULL DEFAULT '', account_no TEXT NOT NULL DEFAULT '',
 ifsc TEXT NOT NULL DEFAULT '', bank TEXT NOT NULL DEFAULT '', note TEXT NOT NULL DEFAULT '', source TEXT NOT NULL DEFAULT 'Manual',
 author INTEGER REFERENCES person, created TEXT NOT NULL,
 reversed TEXT, reversed_by INTEGER REFERENCES person, reverse_reason TEXT NOT NULL DEFAULT '');
CREATE INDEX IF NOT EXISTS ix_fs_payment_sheet ON fs_payment(sheet);
CREATE INDEX IF NOT EXISTS ix_fs_payment_utr ON fs_payment(utr);
CREATE TABLE IF NOT EXISTS fs_import_row(payment INTEGER PRIMARY KEY REFERENCES fs_payment, digest TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS ix_fs_import_digest ON fs_import_row(digest);
CREATE INDEX IF NOT EXISTS ix_fs_payment_date ON fs_payment(paid_on);
"""
# How money reached the supervisor. Only a bank transfer needs the saved bank account.
MODES = ["Bank transfer", "UPI", "Cash", "Cheque"]
REF_LABEL = {"Bank transfer": "UTR", "UPI": "UPI transaction ID", "Cash": "voucher no.", "Cheque": "cheque no."}


def pay_mode(value, default="Bank transfer"):
    v = clean(value, 30) or default
    found = next((m for m in MODES if m.casefold() == v.casefold()), None)
    require(found, "Choose how it was paid: " + ", ".join(MODES) + ".")
    return found


def reference(mode, value):
    """UTR for a bank transfer, UPI transaction ID, cheque number; a cash voucher number is optional."""
    if mode == "Cash" and not str(value or "").strip():
        return ""
    import wage_payments as wp
    try:
        return wp._utr(value)
    except ValueError:
        raise ValueError(f"Enter the {REF_LABEL[mode]} (4 to 40 letters or digits)." if mode != "Bank transfer" else
                         "Enter the UTR / reference number (4 to 40 letters or digits).")


def describe(mode, ref):
    mode = mode or "Bank transfer"
    return f"{mode}" + (f" {REF_LABEL[mode]} {ref}" if ref else "")


def migrate(db):
    have = {r["name"] for r in db.execute("PRAGMA table_info(fs_expense_sheet)")}
    for name, ddl in COLUMNS.items():
        if name not in have:
            db.execute(f"ALTER TABLE fs_expense_sheet ADD COLUMN {name} {ddl}")
    db.executescript(SCHEMA)
    pay_cols = {r["name"] for r in db.execute("PRAGMA table_info(fs_payment)")}
    for name, ddl in (("mode", "TEXT NOT NULL DEFAULT 'Bank transfer'"), ("paid_to", "TEXT NOT NULL DEFAULT ''")):
        if name not in pay_cols:
            db.execute(f"ALTER TABLE fs_payment ADD COLUMN {name} {ddl}")


def _d(x):
    return Decimal(str(x or "0"))


def _money(x):
    """Rupees as typed: whole rupees stay whole, otherwise two decimals."""
    try:
        x = _d(x)
    except ArithmeticError:
        raise ValueError("Enter the amount in rupees, for example 1500.")
    require(x.is_finite(), "Enter the amount in rupees, for example 1500.")
    return x.quantize(Decimal(1)) if x == x.to_integral_value() else x.quantize(Decimal("0.01"))


def _ddmm(d):
    return f"{d[8:10]}/{d[5:7]}/{d[0:4]}" if d and len(d) >= 10 else (d or "")


def _inr(n):
    import supervisor_expenses as se
    return "₹" + se._inr(_d(n))


def paid_total(db, sheet_id):
    r = db.execute("SELECT amount FROM fs_payment WHERE sheet=? AND reversed IS NULL", (sheet_id,)).fetchall()
    return sum((_d(x["amount"]) for x in r), Decimal(0))


def state(s, paid):
    """Plain status an accountant reads: Draft, Waiting for approval, Unpaid, Part paid, Paid, Rejected."""
    st = s.get("status") or "Draft"
    if st == "Approved":
        approved = _d(s.get("approved_amount"))
        # Approved at nothing to pay (the advance covered it all) needs no payment: it is settled.
        return "Paid" if paid >= approved else "Part paid" if paid > 0 else "Unpaid"
    return {"Draft": "Draft", "Submitted": "Waiting for approval", "Rejected": "Rejected"}.get(st, st)


def summary(db, s):
    """Approval and payment block for one sheet (s from supervisor_expenses.detail)."""
    paid = paid_total(db, s["id"])
    approved = _d(s.get("approved_amount")) if s.get("status") == "Approved" else None
    bank = None
    if s.get("beneficiary"):
        bank = dict(db.execute("SELECT id,name,bank,account_no,ifsc,relation,employee_name,archived FROM beneficiary WHERE id=?",
                               (s["beneficiary"],)).fetchone() or {}) or None
    who = lambda pid: (db.execute("SELECT name FROM person WHERE id=?", (pid,)).fetchone() or {"name": ""})["name"] if pid else ""
    pays = rows(db, "SELECT w.*,a.name author_name,r.name reversed_name FROM fs_payment w LEFT JOIN person a ON a.id=w.author "
                    "LEFT JOIN person r ON r.id=w.reversed_by WHERE w.sheet=? ORDER BY w.paid_on,w.id", (s["id"],))
    used_before = [r["beneficiary"] for r in rows(db, "SELECT DISTINCT beneficiary FROM fs_expense_sheet WHERE supervisor=? AND beneficiary IS NOT NULL AND id!=? "
                                                     "UNION SELECT DISTINCT w.beneficiary FROM fs_payment w JOIN fs_expense_sheet e ON e.id=w.sheet "
                                                     "WHERE e.supervisor=? AND w.beneficiary IS NOT NULL", (s["supervisor"], s["id"], s["supervisor"]))]
    blockers = []
    if (s.get("status") or "Draft") == "Draft":
        blockers = _blockers(db, s)
    last = db.execute("SELECT id,file_name,settled_at,final FROM fs_upload WHERE sheet=? AND status='Settled' ORDER BY id DESC LIMIT 1", (s["id"],)).fetchone()
    compared = None
    if last:
        import json
        compared = dict(id=last["id"], file=last["file_name"], settled_at=last["settled_at"], total=(json.loads(last["final"] or "{}") or {}).get("total"))
    return dict(status=s.get("status") or "Draft", state=state(s, paid), approved_amount=fmt(approved) if approved is not None else None,
                paid=fmt(paid), balance=fmt(max(approved - paid, Decimal(0))) if approved is not None else None,
                submitted_by=who(s.get("submitted_by")), submitted_at=s.get("submitted_at"), approved_by=who(s.get("approved_by")),
                approved_at=s.get("approved_at"), approve_note=s.get("approve_note") or "", status_note=s.get("status_note") or "",
                bank=bank, payments=pays, used_before=used_before, blockers=blockers, compared=compared,
                open_upload=(db.execute("SELECT max(id) FROM fs_upload WHERE status='Open' AND (sheet=? OR (supervisor=? AND period_start=? AND period_end=?))",
                                        (s["id"], s["supervisor"], s["period_start"], s["period_end"])).fetchone()[0]))


def _blockers(db, s):
    out = []
    if not s.get("lines"):
        out.append("The sheet has no expense lines.")
    if s.get("overlaps"):
        out.append("Another sheet of this supervisor has overlapping dates. Merge or delete it first, so the same expense is not paid twice.")
    open_up = db.execute("SELECT count(*) FROM fs_upload WHERE status='Open' AND (sheet=? OR (supervisor=? AND period_start=? AND period_end=?))",
                         (s["id"], s["supervisor"], s["period_start"], s["period_end"])).fetchone()[0]
    if open_up:
        out.append("The supervisor's uploaded sheet has not been compared and settled yet. Open the comparison and save the final sheet first.")
    st = s.get("settlement") or {}
    if _d(st.get("excess")) > 0:
        # A minus sheet is allowed when advances make it minus: the supervisor owes the difference, which stays on Advances.
        import supervisor_settlement
        rest = _d(st["excess"]) - sum(supervisor_settlement.carried(db, s["id"]).values(), Decimal(0))
        if rest > 0:
            out.append(f"The company QR payments and other amounts taken off are {_inr(rest)} more than the passed amount. Reduce them first.")
    elif _d((s.get("checks") or {}).get("payable_total")) <= 0 and not st.get("adjustments") and _d(st.get("faulty_hold")) <= 0:
        out.append("Nothing is payable to the supervisor on this sheet.")
    return out


def _sheet(db, sheet_id):
    import supervisor_expenses as se
    return se._sheet_row(db, sheet_id)


def _bump(db, sheet_id):
    db.execute("UPDATE fs_expense_sheet SET version=version+1,modified=? WHERE id=?", (now(), sheet_id))
    return one(db, "SELECT version FROM fs_expense_sheet WHERE id=?", (sheet_id,))["version"]


def action(db, u, sheet_id, p):
    """Send for approval, approve, return to draft or reject."""
    import supervisor_expenses as se
    s = se.detail(db, u, sheet_id)
    if p.get("version") is not None:
        require(int(p["version"]) == s["version"], "This sheet changed since you opened it. Reload and try again.")
    act = clean(p.get("action"), 20)
    note = clean(p.get("note"), 500)
    st = s.get("status") or "Draft"
    stamp = now()
    payable = _d(s["checks"]["payable_total"])
    if act == "Submit":
        finance(u)
        require(st == "Draft", "Only a draft sheet can be sent for approval.")
        # Advances given within the sheet's dates and not yet taken off anywhere are taken off now, automatically.
        import supervisor_settlement
        if supervisor_settlement.auto_adjust_period_advances(db, u, sheet_id):
            s = se.detail(db, u, sheet_id)
            payable = _d(s["checks"]["payable_total"])
        blockers = _blockers(db, s)
        require(not blockers, " ".join(blockers))
        db.execute("UPDATE fs_expense_sheet SET status='Submitted',submitted_by=?,submitted_at=?,status_note=? WHERE id=?", (u["id"], stamp, note, sheet_id))
        event, detail = "Sent for approval", f"Payable {_inr(payable)}" + (f". {note}" if note else "")
    elif act == "Approve":
        sign(u)
        require(st == "Submitted", "This sheet is not waiting for approval.")
        import review_flow
        review_flow.require_stage(db, review_flow.EXPENSE, sheet_id, review_flow.SIGN)
        held = (s.get("settlement") or {}).get("faulty_lines") or []
        require(not held, f"{len(held)} bill(s) are marked faulty and their amount is held ({_inr(sum((_d(f['held']) for f in held), Decimal(0)))}). "
                "On each, press \"Bill is fine now\" (pay it) or \"Don't pay this bill\" (cut it) before approving.")
        require(payable > 0 or s.get("settlement", {}).get("adjustments"), "Nothing is payable on this sheet.")
        db.execute("UPDATE fs_expense_sheet SET status='Approved',approved_by=?,approved_at=?,approve_note=?,approved_amount=? WHERE id=?",
                   (u["id"], stamp, note, fmt(payable), sheet_id))
        event, detail = "Approved for payment", f"Approved {_inr(payable)}" + (f". {note}" if note else "")
    elif act == "Return":
        finance(u)
        require(st in ("Submitted", "Approved", "Rejected"), "This sheet is already a draft.")
        require(paid_total(db, sheet_id) == 0, "Part of this sheet is already paid. Cancel those payments first, with the reason, before changing it.")
        require(len(note) >= 3, "Give the reason for returning this sheet to draft.")
        db.execute("UPDATE fs_expense_sheet SET status='Draft',submitted_by=NULL,submitted_at=NULL,approved_by=NULL,approved_at=NULL,"
                   "approve_note='',approved_amount=NULL,status_note=? WHERE id=?", (note, sheet_id))
        event, detail = "Returned to draft", note
        import review_flow
        review_flow.void(db, review_flow.EXPENSE, sheet_id, "Returned to draft: " + note)
    elif act == "Reject":
        finance(u)
        require(st in ("Draft", "Submitted"), "Only a draft or a sheet waiting for approval can be rejected.")
        require(len(note) >= 3, "Give the reason for rejecting this sheet.")
        db.execute("UPDATE fs_expense_sheet SET status='Rejected',status_note=? WHERE id=?", (note, sheet_id))
        import review_flow
        review_flow.void(db, review_flow.EXPENSE, sheet_id, "Rejected: " + note)
        event, detail = "Rejected", note
    else:
        raise ValueError("Unknown action.")
    version = _bump(db, sheet_id)
    se._history(db, u, sheet_id, version, event, detail)
    if act == "Return":
        # Back in draft: advances given inside the sheet's period and not yet taken off anywhere are matched now,
        # the same as when a sheet is first created.
        import supervisor_settlement
        if supervisor_settlement.auto_adjust_period_advances(db, u, sheet_id):
            version = one(db, "SELECT version FROM fs_expense_sheet WHERE id=?", (sheet_id,))["version"]
    return dict(id=sheet_id, version=version)


def set_bank(db, u, sheet_id, p):
    """Choose the saved bank account the supervisor is paid to. Allowed at any step until fully paid."""
    import supervisor_expenses as se
    finance(u)
    s = _sheet(db, sheet_id)
    require((s.get("status") or "Draft") != "Rejected", "This sheet is rejected.")
    if s.get("status") == "Approved":
        require(paid_total(db, sheet_id) < _d(s["approved_amount"]), "This sheet is fully paid. Its bank account can no longer change.")
    bid = p.get("beneficiary") or None
    if bid:
        b = one(db, "SELECT id,name,account_no,ifsc,archived FROM beneficiary WHERE id=?", (int(bid),))
        require(not b["archived"] or b["id"] == s.get("beneficiary"), "These bank details are archived. Restore them first.")
        require(b["account_no"] and b["ifsc"], "These bank details have no account number or IFSC. Save complete bank details.")
        detail = f"Pay to {b['name']} ····{b['account_no'][-4:]} {b['ifsc']}"
    else:
        require(s.get("beneficiary"), "No bank account is chosen.")
        detail = "Bank account removed"
    db.execute("UPDATE fs_expense_sheet SET beneficiary=? WHERE id=?", (int(bid) if bid else None, sheet_id))
    version = _bump(db, sheet_id)
    se._history(db, u, sheet_id, version, "Bank account chosen" if bid else "Bank account removed", detail)
    return dict(id=sheet_id, version=version)


# ---------------------------------------------------------------------------
# Payments
# ---------------------------------------------------------------------------

def _utr(value):
    import wage_payments as wp
    return wp._utr(value)


def _paid_on(value):
    import wage_payments as wp
    return wp._paid_on(value)


def _payable(db, sheet_id):
    s = one(db, "SELECT e.*,s.code supervisor_code,b.name holder,b.account_no,b.ifsc,b.bank bank_name FROM fs_expense_sheet e "
                "JOIN fs_supervisor s ON s.id=e.supervisor LEFT JOIN beneficiary b ON b.id=e.beneficiary WHERE e.id=?", (sheet_id,))
    s["paid"] = paid_total(db, sheet_id)
    s["balance"] = max(_d(s["approved_amount"]) - s["paid"], Decimal(0)) if s["status"] == "Approved" else Decimal(0)
    return s


def mark_paid(db, u, p, source="Manual"):
    """items: [{sheet, utr, amount?}] with one paid_on / paid_from / mode. Amount defaults to the balance;
    a smaller amount is a part payment. The same UTR on several items means one bulk transfer.
    mode: Bank transfer (needs the saved bank account and UTR), UPI (UPI transaction ID; paid_to = UPI ID or phone),
    Cash (voucher number optional; paid_to = who received it) or Cheque (cheque number)."""
    finance(u)
    require(p.get("signed_sheet") is True, "Confirm that the final expense sheet was signed before recording payment.")
    items = p.get("items")
    require(isinstance(items, list) and 0 < len(items) <= 2000, "Choose the sheets to mark as paid.")
    paid_on = _paid_on(p.get("paid_on"))
    paid_from = clean(p.get("paid_from"), 60)
    mode = pay_mode(p.get("mode"))
    note = clean(p.get("note"), 500)
    batch = secrets.token_hex(8)
    done, total, seen = [], Decimal(0), set()
    for item in items:
        sid = int(item.get("sheet"))
        require(sid not in seen, "A sheet is listed twice.")
        seen.add(sid)
        s = _payable(db, sid)
        who = f"{s['name']} ({_ddmm(s['period_start'])} to {_ddmm(s['period_end'])})"
        require(s["status"] == "Approved", f"{who}: the sheet is not approved yet.")
        if mode == "Bank transfer":
            require(s["beneficiary"] and s["account_no"], f"{who}: choose the bank account before marking paid by bank transfer.")
        require(s["balance"] > 0, f"{who} is already fully paid.")
        amount = s["balance"] if item.get("amount") in (None, "") else _money(re.sub(r"[,₹\s]", "", str(item["amount"])))
        require(amount > 0, f"{who}: enter the amount paid.")
        require(amount <= s["balance"], f"{who}: {_inr(amount)} is more than the {_inr(s['balance'])} still to pay.")
        utr = reference(mode, item.get("utr"))
        if utr:
            clash = db.execute("SELECT e.name FROM fs_payment w JOIN fs_expense_sheet e ON e.id=w.sheet "
                               "WHERE w.utr=? AND w.reversed IS NULL AND w.batch!=? LIMIT 1", (utr, batch)).fetchone()
            require(not clash, f"{REF_LABEL[mode].capitalize()} {utr} is already recorded for {clash['name']}. Check the reference." if clash else "")
        bank = mode == "Bank transfer"
        paid_to = clean(item.get("paid_to") or p.get("paid_to"), 100)
        wid = insert(db, "fs_payment", sheet=sid, batch=batch, amount=fmt(amount), paid_on=paid_on, utr=utr, paid_from=paid_from,
                     beneficiary=s["beneficiary"] if bank else None, holder=(s["holder"] or "") if bank else (paid_to or s["name"]),
                     account_no=(s["account_no"] or "") if bank else "", ifsc=(s["ifsc"] or "") if bank else "",
                     bank=(s["bank_name"] or "") if bank else "", note=note, source=source, author=u["id"], created=now(),
                     mode=mode, paid_to=paid_to)
        left = s["balance"] - amount
        import supervisor_expenses as se
        version = _bump(db, sid)
        to = f"to {s['holder']} ····{(s['account_no'] or '')[-4:]}" if bank else f"to {paid_to or s['name']}"
        se._history(db, u, sid, version, "Payment recorded" if not left else "Part payment recorded",
                    f"Signed sheet confirmed. {_inr(amount)} paid {_ddmm(paid_on)} by {describe(mode, utr)} {to}"
                    + (f" from {paid_from}" if paid_from else "") + (f". {_inr(left)} still to pay." if left else ". Fully paid."))
        done.append(wid)
        total += amount
    return dict(ids=done, count=len(done), total=fmt(total))


def reverse(db, u, wid, p):
    import supervisor_expenses as se
    finance(u)
    w = one(db, "SELECT w.*,e.name FROM fs_payment w JOIN fs_expense_sheet e ON e.id=w.sheet WHERE w.id=?", (wid,))
    require(not w["reversed"], "This payment is already cancelled.")
    reason = clean(p.get("reason"), 500)
    require(len(reason) >= 5, "Give the reason for cancelling this payment (for example, transfer returned by the bank).")
    db.execute("UPDATE fs_payment SET reversed=?,reversed_by=?,reverse_reason=? WHERE id=?", (now(), u["id"], reason, wid))
    version = _bump(db, w["sheet"])
    se._history(db, u, w["sheet"], version, "Payment cancelled", f"{_inr(w['amount'])} {describe(w['mode'], w['utr'])}: {reason}")
    return wid


LIST_SQL = """SELECT w.id,w.sheet,w.amount,w.paid_on,w.utr,w.mode,w.paid_to,w.paid_from,w.holder,w.account_no,w.ifsc,w.bank,w.note,w.source,w.created,
 w.reversed,w.reverse_reason,e.name supervisor_name,s.code supervisor_code,e.ulb,e.pc_name,e.period_start,e.period_end,e.approved_amount,
 a.name author_name,r.name reversed_name
 FROM fs_payment w JOIN fs_expense_sheet e ON e.id=w.sheet JOIN fs_supervisor s ON s.id=e.supervisor
 LEFT JOIN person a ON a.id=w.author LEFT JOIN person r ON r.id=w.reversed_by"""


def listing(db, u, start="", end="", search="", pc="", include_reversed=False, mode=""):
    finance(u)
    where, args = [], []
    if mode:
        where.append("w.mode=?"); args.append(pay_mode(mode))
    if not include_reversed:
        where.append("w.reversed IS NULL")
    if start:
        where.append("w.paid_on>=?"); args.append(day(start))
    if end:
        where.append("w.paid_on<=?"); args.append(day(end))
    if pc:
        where.append("e.pc_name LIKE ?"); args.append(f"%{clean(pc, 100)}%")
    if search:
        like = f"%{clean(search, 100)}%"
        where.append("(e.name LIKE ? OR s.code LIKE ? OR w.holder LIKE ? OR w.utr LIKE ? OR e.ulb LIKE ?)"); args += [like] * 5
    found = rows(db, LIST_SQL + (" WHERE " + " AND ".join(where) if where else "") + " ORDER BY w.paid_on DESC,w.id DESC LIMIT 5000", args)
    total = sum((_d(x["amount"]) for x in found if not x["reversed"]), Decimal(0))
    return dict(items=found, total=fmt(total), count=sum(1 for x in found if not x["reversed"]))


def xlsx(db, u, **filters):
    from io import BytesIO
    from openpyxl import Workbook
    from openpyxl.styles import Font, PatternFill
    from openpyxl.utils import get_column_letter
    data = listing(db, u, **filters)
    safe = lambda v: "'" + v if isinstance(v, str) and v.lstrip().startswith(("=", "+", "-", "@")) else v
    book = Workbook()
    sheet = book.active
    sheet.title = "Paid supervisor expenses"
    sheet.append(["Paid on", "How paid", "UTR / reference", "Field supervisor", "Supervisor ID", "Account holder", "Account number", "IFSC", "Bank",
                  "Amount paid", "Paid from", "ULB", "PC", "Expense period", "Approved amount", "Recorded by"])
    for cell in sheet[1]:
        cell.font = Font(bold=True)
        cell.fill = PatternFill("solid", fgColor="DDEBF7")
    for x in data["items"]:
        sheet.append([_ddmm(x["paid_on"]), x["mode"], x["utr"], safe(x["supervisor_name"]), x["supervisor_code"], safe(x["holder"]), x["account_no"], x["ifsc"],
                      safe(x["bank"]), float(_d(x["amount"])), safe(x["paid_from"]), safe(x["ulb"]), safe(x["pc_name"]),
                      f"{_ddmm(x['period_start'])} to {_ddmm(x['period_end'])}", float(_d(x["approved_amount"])), safe(x["author_name"] or "")])
        sheet.cell(sheet.max_row, 7).number_format = "@"
    sheet.append(["Total", "", "", "", "", "", "", "", "", float(_d(data["total"]))])
    for cell in sheet[sheet.max_row]:
        cell.font = Font(bold=True)
    for i, w in enumerate([11, 13, 22, 24, 12, 24, 20, 13, 24, 12, 14, 20, 18, 24, 14, 16], 1):
        sheet.column_dimensions[get_column_letter(i)].width = w
    out = BytesIO()
    book.save(out)
    return out.getvalue()


def pay_states(db, ids):
    """{sheet id: (paid, state)} for the sheet list."""
    out = {}
    for start in range(0, len(ids), 500):
        group = ids[start:start+500]
        placeholders = ",".join("?" for _ in group)
        sheets = rows(db, f"SELECT id,status,approved_amount FROM fs_expense_sheet WHERE id IN ({placeholders})", group)
        payments = db.execute(f"SELECT sheet,amount FROM fs_payment WHERE reversed IS NULL AND sheet IN ({placeholders})", group)
        totals = {}
        for sheet, value in payments:
            totals[sheet] = totals.get(sheet, Decimal(0)) + _d(value)
        for s in sheets:
            i = s["id"]
            paid = totals.get(i, Decimal(0))
            out[i] = dict(status=s["status"] or "Draft", state=state(s, paid), paid=fmt(paid), approved_amount=s["approved_amount"],
                      balance=fmt(max(_d(s["approved_amount"]) - paid, Decimal(0))) if s["status"] == "Approved" else None)
    return out


def counts(db, u):
    finance(u)
    found = rows(db, "SELECT id,status,approved_amount FROM fs_expense_sheet")
    out = {"Draft": [0, Decimal(0)], "Waiting for approval": [0, Decimal(0)], "Unpaid": [0, Decimal(0)], "Part paid": [0, Decimal(0)], "Paid": [0, Decimal(0)]}
    for s in found:
        paid = paid_total(db, s["id"])
        st = state(s, paid)
        if st in out:
            out[st][0] += 1
            if st in ("Unpaid", "Part paid"):
                out[st][1] += _d(s["approved_amount"]) - paid
            elif st == "Paid":
                out[st][1] += paid
    return {k: dict(count=v[0], amount=fmt(v[1])) for k, v in out.items()}


# ---------------------------------------------------------------------------
# Bank payment sheet (one sheet, or every approved sheet in a week) and its upload after paying
# ---------------------------------------------------------------------------

HEAD = ["Sr. No", "PC NAME", "FIELD SUPERVISOR", "SUPERVISOR ID", "ULB", "EXPENSE PERIOD", "CLAIMED", "DEDUCTIONS", "ADVANCE ADJUSTED", "PAID BY COMPANY QR",
        "APPROVED AMOUNT", "ALREADY PAID", "", "BANK HOLDER NAME", "RELATION", "ACCOUNT NUMBER", "IFSC CODE", "BANK", "AMOUNT",
        "PARTICULARS", "PAID FROM (BANK/GPAY)", "REMARK", "PAID ON", "PAYMENT STATUS", "SHEET ID", "MERGED NARRATION"]
WORK_COLUMNS = 12


def _rows(db, u, ids, unpaid_only):
    import supervisor_expenses as se
    out = []
    for i in ids:
        s = se.detail(db, u, i)
        x = _payable(db, i)
        if unpaid_only and x["balance"] <= 0:
            continue
        holder = x["holder"] or ""
        for_whom = "" if not holder or holder.casefold() == s["name"].casefold() else f" FOR {s['name'].upper()}"
        period = f"{_ddmm(s['period_start'])} to {_ddmm(s['period_end'])}"
        out.append(dict(id=i, pc=s["pc_name"] or "", name=s["name"], code=s["supervisor_code"], ulb=s["ulb"] or "", period=period,
                        claimed=float(_d(s["total"])), qr=float(_d(s["settlement"]["company_qr"])), over=float(_d(s["settlement"]["deductions"])),
                        adv=float(_d(s["settlement"]["advance"])),
                        approved=float(_d(x["approved_amount"])), already=float(x["paid"]), amount=float(x["balance"]),
                        holder=holder, relation=(db.execute("SELECT relation FROM beneficiary WHERE id=?", (x["beneficiary"],)).fetchone() or {"relation": ""})["relation"] if x["beneficiary"] else "",
                        account=x["account_no"] or "", ifsc=x["ifsc"] or "", bank=x["bank_name"] or "", missing=not x["account_no"],
                        particulars=f"FS EXPENSES {period}{for_whom}", paid=x["balance"] <= 0,
                        state=state(x, x["paid"]).upper(), approved_by=(db.execute("SELECT name FROM person WHERE id=?", (x["approved_by"],)).fetchone() or {"name": ""})["name"]))
    return out


def _write(title, subtitle, items, paid_from, remark):
    from bank_details import merged
    from io import BytesIO
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
    from openpyxl.utils import get_column_letter
    safe = lambda v: "'" + v if isinstance(v, str) and v.lstrip().startswith(("=", "+", "-", "@")) else v
    book = Workbook()
    sheet = book.active
    sheet.title = "Bank payments"
    sheet.append([title])
    sheet["A1"].font = Font(bold=True, size=14)
    sheet.append([subtitle])
    sheet.append(["Expense details on the left, bank details on the right. After paying, fill PAID ON (yellow). "
                  "For a part payment, change AMOUNT to what was paid. Then upload this file in Expenses > Pay supervisors. Do not change SHEET ID."])
    sheet.append([])
    sheet.append(HEAD)
    top = sheet.max_row
    work_fill, bank_fill, red, yellow = (PatternFill("solid", fgColor=c) for c in ("E2EFDA", "DDEBF7", "F8CBAD", "FFF2CC"))
    for i, cell in enumerate(sheet[top], 1):
        cell.font = Font(bold=True)
        cell.alignment = Alignment(wrap_text=True, vertical="center")
        if HEAD[i - 1]:
            cell.fill = work_fill if i <= WORK_COLUMNS else bank_fill
    thin = Side(style="thin", color="BFBFBF")
    total, missing, approvers = Decimal(0), 0, set()
    for n, r in enumerate(items, 1):
        total += Decimal(str(r["amount"]))
        missing += 1 if r["missing"] else 0
        if r["approved_by"]:
            approvers.add(r["approved_by"])
        sheet.append([n, safe(r["pc"]), safe(r["name"]), r["code"], safe(r["ulb"]), r["period"], r["claimed"], r["over"] or None, r["adv"] or None, r["qr"] or None,
                      r["approved"], r["already"] or None, "", safe(r["holder"]) if not r["missing"] else "BANK DETAILS MISSING", r["relation"],
                      r["account"], r["ifsc"], safe(r["bank"]), r["amount"], safe(r["particulars"]), safe(paid_from), safe(remark),
                      "", r["state"], r["id"], safe(merged(r["particulars"], r["ulb"], r["code"], remark))])
        row = sheet.max_row
        sheet.cell(row, 16).number_format = "@"
        sheet.cell(row, 23).fill = yellow
        for col in range(1, len(HEAD) + 1):
            if HEAD[col - 1]:
                sheet.cell(row, col).border = Border(top=thin, bottom=thin, left=thin, right=thin)
        if r["missing"]:
            for col in (14, 16, 17, 18):
                sheet.cell(row, col).fill = red
    sheet.append([])
    sheet.append(["", "", f"Supervisors: {len(items)}" + (f" ({missing} missing bank details)" if missing else ""), "", "", "", "", "", "", "", "", "", "",
                  "", "", "", "", "TOTAL", float(total)])
    for cell in sheet[sheet.max_row]:
        cell.font = Font(bold=True)
    sheet.append([])
    sheet.append(["", "", "Checked by: Account Dept.", "", "", "", "", "", "", "Approved by: " + ", ".join(sorted(approvers))])
    widths = [6, 18, 24, 12, 18, 22, 10, 11, 11, 11, 11, 10, 2, 26, 10, 20, 13, 24, 11, 40, 16, 14, 11, 13, 9, 60]
    for i, w in enumerate(widths, 1):
        sheet.column_dimensions[get_column_letter(i)].width = w
    sheet.freeze_panes = sheet.cell(top + 1, 4)
    out = BytesIO()
    book.save(out)
    return out.getvalue(), total, len(items)


def bank_sheet(db, u, sheet_id, paid_from="", remark=""):
    finance(u)
    s = _payable(db, sheet_id)
    require(s["status"] == "Approved", "Approve the sheet before preparing its bank payment sheet.")
    require(s["account_no"], "Choose the bank account for this supervisor first.")
    require(s["balance"] > 0, "This sheet is already fully paid.")
    items = _rows(db, u, [sheet_id], True)
    raw, total, n = _write("FIELD SUPERVISOR EXPENSES - BANK PAYMENT SHEET", f"{s['name']} ({s['supervisor_code']}) - {items[0]['period']}",
                           items, clean(paid_from, 60), clean(remark, 60) or "FS EXPENSES")
    audit(db, u["id"], "Downloaded bank payment sheet", "fs_expense_sheet", sheet_id, f"{_inr(total)}")
    return raw, f"Bank-payment-{s['supervisor_code']}-{s['period_start']}.xlsx"


def period_sheet(db, u, start, end, paid_from="", remark="", unpaid_only=True):
    """Every approved supervisor sheet whose expense period lies inside start..end, in one Excel.
    Supervisors still missing bank details are listed and highlighted red, so nobody is silently left out."""
    finance(u)
    start, end = day(start), day(end)
    require(start <= end, "Check the dates.")
    ids = [r["id"] for r in rows(db, "SELECT id FROM fs_expense_sheet WHERE status='Approved' AND period_start>=? AND period_end<=? "
                                     "ORDER BY pc_name COLLATE NOCASE,name COLLATE NOCASE", (start, end))]
    require(ids, "No approved supervisor expense sheets have an expense period inside these dates.")
    items = _rows(db, u, ids, unpaid_only)
    require(items, "Every approved supervisor sheet in these dates is already fully paid.")
    raw, total, n = _write("FIELD SUPERVISOR EXPENSES - BANK PAYMENT SHEET", f"{_ddmm(start)} to {_ddmm(end)} - {n_sheets(len(items))}",
                           items, clean(paid_from, 60), clean(remark, 60) or "FS EXPENSES")
    for r in items:
        audit(db, u["id"], "Downloaded bank payment sheet", "fs_expense_sheet", r["id"], f"Combined sheet {start}..{end}")
    return raw


def n_sheets(n):
    return f"{n} approved supervisor sheet{'s' if n != 1 else ''}"


def _read_sheet(raw):
    from io import BytesIO
    from openpyxl import load_workbook
    sheet = load_workbook(BytesIO(raw), data_only=True, read_only=True).active
    head, out = None, []
    for row in sheet.iter_rows(values_only=True):
        cells = ["" if v is None else v for v in row]
        if head is None:
            names = [str(c).strip().upper() for c in cells]
            require("PAYEE ID" not in names, "This is a wages bank payment sheet. Upload it under Wages > Paid wages.")
            if "SHEET ID" in names:
                head = names
            continue
        rec = dict(zip(head, cells))
        if str(rec.get("SHEET ID", "")).strip().isdigit():
            out.append(rec)
    require(head, "This is not a FieldLedger supervisor bank payment sheet. Download it from Expenses > Pay supervisors, fill in the PAID ON column, and upload it.")
    return out


def import_preview(db, u, document, default_paid_on="", default_paid_from="", commit=False, signed_sheet=False):
    import wage_payments as wp
    finance(u)
    doc = allow_doc(db, u, document)
    records = _read_sheet((DATA / "files" / doc["digest"]).read_bytes())
    ready, skipped, utr_count = [], [], {}
    for r in records:
        utr = re.sub(r"\s", "", str(r.get("UTR / REFERENCE", "") or "")).upper()
        if utr:
            utr_count[utr] = utr_count.get(utr, 0) + 1
    for r in records:
        sid = int(str(r["SHEET ID"]).strip())
        utr = re.sub(r"\s", "", str(r.get("UTR / REFERENCE", "") or "")).upper()
        if not utr and not str(r.get("PAID ON") or "").strip():
            continue
        row = dict(sheet=sid, name=str(r.get("FIELD SUPERVISOR") or f"Sheet {sid}"), period=str(r.get("EXPENSE PERIOD") or ""), utr=utr,
                   amount="", balance="", paid_on="", paid_from="", reason="", part=False)
        try:
            if not utr:
                prior = db.execute("SELECT 1 FROM fs_import_row i JOIN fs_payment p ON p.id=i.payment WHERE i.digest=? AND p.sheet=? AND p.reversed IS NULL", (doc["digest"], sid)).fetchone()
                require(not prior, "This payment was already recorded from this file.")
            s = _payable(db, sid)
            row["name"], row["balance"] = s["name"], fmt(s["balance"])
            amount = r.get("AMOUNT")
            amount = s["balance"] if amount in (None, "") else _money(str(amount).replace(",", ""))
            row["amount"], row["part"] = fmt(amount), amount < s["balance"]
            row["paid_on"] = _paid_on(wp._date_cell(r.get("PAID ON")) or default_paid_on)
            row["paid_from"] = clean(r.get("PAID FROM (BANK/GPAY)") or default_paid_from, 60)
            _utr(utr)
            require(s["status"] == "Approved", "The sheet is not approved.")
            require(s["account_no"], "No bank account chosen for this supervisor.")
            require(s["balance"] > 0, "Already fully paid.")
            require(0 < amount <= s["balance"], f"Amount {_inr(amount)} is more than the {_inr(s['balance'])} still to pay.")
            require(not db.execute("SELECT 1 FROM fs_payment WHERE utr<>'' AND utr=? AND reversed IS NULL", (utr,)).fetchone(), f"UTR {utr} is already recorded.")
            ready.append(row)
        except (ValueError, LookupError, ArithmeticError) as e:
            row["reason"] = str(e) or "Not found."
            skipped.append(row)
    if commit:
        require(ready, "No rows are ready to mark paid.")
        groups = {}
        for row in ready:
            groups.setdefault((row["paid_on"], row["paid_from"]), []).append(row)
        count, total = 0, Decimal(0)
        for (paid_on, paid_from), group in groups.items():
            res = mark_paid(db, u, dict(signed_sheet=signed_sheet, paid_on=paid_on, paid_from=paid_from, note=f"Imported from {doc['name']}",
                                        items=[dict(sheet=x["sheet"], utr=x["utr"], amount=x["amount"]) for x in group]), source="Sheet upload")
            db.executemany("INSERT INTO fs_import_row(payment,digest) VALUES (?,?)", [(pid, doc["digest"]) for pid in res["ids"]])
            count += res["count"]
            total += _d(res["total"])
        return dict(count=count, total=fmt(total), skipped=skipped)
    return dict(ready=ready, skipped=skipped, total=fmt(sum((_d(x["amount"]) for x in ready), Decimal(0))),
                file=doc["name"], utr_shared=[k for k, v in utr_count.items() if v > 1])
