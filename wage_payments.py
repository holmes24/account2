"""Payments made against approved wage sheets.

After finance transfers the money, Accounts records each payee as paid with the paid date, the
bank UTR / reference and the account it was paid from. This is the payment record for wage-sheet
payees; it does not need team members, mappings or wage claims.

Rules
* Only payees on an approved wage sheet, with bank details assigned, can be marked paid.
* The full rounded amount on the sheet is paid; each payee can be paid once (until reversed).
* A UTR can cover several payees only when they are marked paid together (one bulk transfer).
  A UTR already used in an earlier payment cannot be reused.
* The paid date cannot be in the future.
* A payment is never deleted. Undo marks it reversed with the reason, and the payee becomes unpaid.
* The account paid to is copied onto the payment, so later edits to bank details never change it.
"""
import re
import secrets
from datetime import date
from decimal import Decimal

from accounts import allow_doc, finance
from database import DATA, audit, clean, day, insert, now, one, require, rows

SCHEMA = """
CREATE TABLE IF NOT EXISTS wage_payment(
 id INTEGER PRIMARY KEY, payee INTEGER NOT NULL REFERENCES wage_comparison_payee,
 comparison INTEGER NOT NULL REFERENCES wage_comparison, batch TEXT NOT NULL,
 amount TEXT NOT NULL, paid_on TEXT NOT NULL, utr TEXT NOT NULL, paid_from TEXT NOT NULL DEFAULT '',
 beneficiary INTEGER REFERENCES beneficiary, holder TEXT NOT NULL DEFAULT '', account_no TEXT NOT NULL DEFAULT '',
 ifsc TEXT NOT NULL DEFAULT '', bank TEXT NOT NULL DEFAULT '', note TEXT NOT NULL DEFAULT '', source TEXT NOT NULL DEFAULT 'Manual',
 author INTEGER REFERENCES person, created TEXT NOT NULL,
 reversed TEXT, reversed_by INTEGER REFERENCES person, reverse_reason TEXT NOT NULL DEFAULT '');
CREATE UNIQUE INDEX IF NOT EXISTS ux_wage_payment_active ON wage_payment(payee) WHERE reversed IS NULL;
CREATE INDEX IF NOT EXISTS ix_wage_payment_utr ON wage_payment(utr);
CREATE INDEX IF NOT EXISTS ix_wage_payment_date ON wage_payment(paid_on);
"""


def migrate(db):
    db.executescript(SCHEMA)


def _utr(value):
    text = re.sub(r"\s", "", str(value or "")).upper()
    if not text:
        return ""
    require(4 <= len(text) <= 40 and re.fullmatch(r"[A-Z0-9/_\-.]+", text or "-"),
            "Enter the UTR / reference number (4 to 40 letters or digits).")
    return text


def _paid_on(value):
    when = day(value)
    require(when <= date.today().isoformat(), "The paid date cannot be in the future.")
    return when


def _payee(db, pid):
    payee = one(db, "SELECT y.*,l.comparison,l.label,c.status,c.ulb,c.wage_type,c.period_from,c.period_to,"
                   "b.name holder,b.account_no,b.ifsc,b.bank,b.archived "
                   "FROM wage_comparison_payee y JOIN wage_comparison_line l ON l.id=y.line JOIN wage_comparison c ON c.id=l.comparison "
                   "LEFT JOIN beneficiary b ON b.id=y.beneficiary WHERE y.id=?", (pid,))
    require(not payee["claim"], f"Use wage claim FL-{payee['claim']} for this payment.")
    return payee


def mark_paid(db, u, p, source="Manual"):
    """items: [{payee, utr}], with one paid_on / paid_from for the whole action.
    The same UTR on several items means one bulk transfer."""
    finance(u)
    items = p.get("items")
    require(isinstance(items, list) and 0 < len(items) <= 2000, "Select the payees to mark as paid.")
    paid_on = _paid_on(p.get("paid_on"))
    paid_from = clean(p.get("paid_from"), 60)
    note = clean(p.get("note"), 500)
    batch = secrets.token_hex(8)
    seen, done = set(), []
    for item in items:
        pid = int(item.get("payee"))
        require(pid not in seen, "A payee is listed twice.")
        seen.add(pid)
        y = _payee(db, pid)
        who = y["name"]
        require(y["status"] == "Approved", f"{who}: the wage sheet WC-{y['comparison']:05d} is not approved.")
        require(y["beneficiary"] and y["account_no"], f"{who}: add bank details before marking paid.")
        require(not db.execute("SELECT 1 FROM wage_payment WHERE payee=? AND reversed IS NULL", (pid,)).fetchone(), f"{who} is already marked paid.")
        utr = _utr(item.get("utr"))
        clash = db.execute("SELECT w.id,y.name FROM wage_payment w JOIN wage_comparison_payee y ON y.id=w.payee "
                           "WHERE w.utr<>'' AND w.utr=? AND w.reversed IS NULL AND w.batch!=? LIMIT 1", (utr, batch)).fetchone()
        require(not clash, f"UTR {utr} is already recorded for {clash['name']}. Check the reference." if clash else "")
        wid = insert(db, "wage_payment", payee=pid, comparison=y["comparison"], batch=batch, amount=y["amount"], paid_on=paid_on,
                     utr=utr, paid_from=paid_from, beneficiary=y["beneficiary"], holder=y["holder"] or "", account_no=y["account_no"] or "",
                     ifsc=y["ifsc"] or "", bank=y["bank"] or "", note=note, source=source, author=u["id"], created=now())
        audit(db, u["id"], "Marked wage paid", "wage_comparison", y["comparison"],
              f"{who} Rs.{y['amount']} paid {paid_on} UTR {utr} to {y['holder']} ····{(y['account_no'] or '')[-4:]}" + (f" from {paid_from}" if paid_from else ""))
        done.append(wid)
    total = sum(Decimal(one(db, "SELECT amount FROM wage_payment WHERE id=?", (w,))["amount"]) for w in done)
    return dict(ids=done, count=len(done), total=str(total))


def reverse(db, u, wid, p):
    finance(u)
    w = one(db, "SELECT w.*,y.name FROM wage_payment w JOIN wage_comparison_payee y ON y.id=w.payee WHERE w.id=?", (wid,))
    require(not w["reversed"], "This payment is already undone.")
    reason = clean(p.get("reason"), 500)
    require(len(reason) >= 5, "Give the reason for undoing this payment (for example, transfer returned by the bank).")
    db.execute("UPDATE wage_payment SET reversed=?,reversed_by=?,reverse_reason=? WHERE id=?", (now(), u["id"], reason, wid))
    audit(db, u["id"], "Undid wage payment", "wage_comparison", w["comparison"], f"{w['name']} Rs.{w['amount']} UTR {w['utr']}: {reason}")
    return wid


LIST_SQL = """SELECT w.id,w.payee,w.comparison,w.amount,w.paid_on,w.utr,w.paid_from,w.holder,w.account_no,w.ifsc,w.bank,w.note,w.source,
 w.created,w.reversed,w.reverse_reason,y.name payee_name,l.label team,c.ulb,c.wage_type,c.period_from,c.period_to,c.pc_name,
 a.name author_name,r.name reversed_name
 FROM wage_payment w JOIN wage_comparison_payee y ON y.id=w.payee JOIN wage_comparison_line l ON l.id=y.line
 JOIN wage_comparison c ON c.id=w.comparison LEFT JOIN person a ON a.id=w.author LEFT JOIN person r ON r.id=w.reversed_by"""


def listing(db, u, start="", end="", ulb="", wage_type="", search="", include_reversed=False, with_backdated=False):
    finance(u)
    if with_backdated and wage_type == "Back-dated plates":
        import wage_registers as wr
        found = sorted(wr.paid_items(db, start, end, ulb, search), key=lambda x: x["paid_on"], reverse=True)
        return dict(items=found, total=str(sum((Decimal(x["amount"]) for x in found), Decimal(0))), count=len(found))
    where, args = [], []
    if not include_reversed:
        where.append("w.reversed IS NULL")
    if start:
        where.append("w.paid_on>=?"); args.append(day(start))
    if end:
        where.append("w.paid_on<=?"); args.append(day(end))
    if ulb:
        where.append("c.ulb=?"); args.append(clean(ulb, 120))
    if wage_type:
        where.append("c.wage_type=?"); args.append(clean(wage_type, 40))
    if search:
        like = f"%{clean(search, 100)}%"
        where.append("(y.name LIKE ? OR w.holder LIKE ? OR w.utr LIKE ? OR c.pc_name LIKE ?)"); args += [like] * 4
    found = rows(db, LIST_SQL + (" WHERE " + " AND ".join(where) if where else "") + " ORDER BY w.paid_on DESC,w.id DESC LIMIT 5000", args)
    if with_backdated and not wage_type:
        import wage_registers as wr
        found = sorted(found + wr.paid_items(db, start, end, ulb, search), key=lambda x: (x["paid_on"], x["created"] or ""), reverse=True)
    total = sum((Decimal(x["amount"]) for x in found if not x["reversed"]), Decimal(0))
    return dict(items=found, total=str(total), count=sum(1 for x in found if not x["reversed"]))


def by_payee(db, cid):
    return {r["payee"]: r for r in rows(db, "SELECT * FROM wage_payment WHERE comparison=? AND reversed IS NULL", (cid,))}


def status_counts(db, u):
    """Per wage sheet: payees, paid payees and paid amount."""
    finance(u)
    found = rows(db, """SELECT l.comparison id, y.amount, y.claim, w.amount paid_amount
                     FROM wage_comparison_payee y JOIN wage_comparison_line l ON l.id=y.line
                     LEFT JOIN wage_payment w ON w.payee=y.id AND w.reversed IS NULL""")
    out = {}
    for row in found:
        r = out.setdefault(str(row["id"]), dict(id=row["id"], payees=0, paid=0, paid_amount=0, direct_amount=0, linked=0))
        if row["claim"]:
            r["linked"] += 1
            continue
        r["payees"] += 1
        r["direct_amount"] += Decimal(row["amount"])
        if row["paid_amount"] is not None:
            r["paid"] += 1
            r["paid_amount"] += Decimal(row["paid_amount"])
    for r in out.values():
        r["state"] = ("Via claims" if not r["payees"] else "Paid" if r["paid"] == r["payees"]
                      else "Part paid" if r["paid"] else "Unpaid")
    return out


def xlsx(db, u, **filters):
    from io import BytesIO
    from openpyxl import Workbook
    from openpyxl.styles import Font, PatternFill
    from openpyxl.utils import get_column_letter
    data = listing(db, u, with_backdated=True, **filters)
    safe = lambda v: "'" + v if isinstance(v, str) and v.lstrip().startswith(("=", "+", "-", "@")) else v
    book = Workbook()
    sheet = book.active
    sheet.title = "Paid wages"
    head = ["Paid on", "UTR / reference", "Working staff", "Team / worker", "Account holder", "Account number", "IFSC", "Bank", "Amount",
            "Paid from", "ULB", "PC name", "Wage type", "Work period", "Wage sheet", "Recorded by"]
    sheet.append(head)
    for cell in sheet[1]:
        cell.font = Font(bold=True)
        cell.fill = PatternFill("solid", fgColor="DDEBF7")
    for x in data["items"]:
        sheet.append([x["paid_on"], x["utr"], safe(x["payee_name"]), safe(x["team"]), safe(x["holder"]), x["account_no"], x["ifsc"], safe(x["bank"]),
                      float(Decimal(x["amount"])), safe(x["paid_from"]), safe(x["ulb"]), safe(x["pc_name"]), x["wage_type"],
                      f"{x['period_from']} to {x['period_to']}", f"WC-{x['comparison']:05d}" if x["comparison"] else x["ref"], safe(x["author_name"] or "")])
        sheet.cell(sheet.max_row, 6).number_format = "@"
    sheet.append(["Total", "", "", "", "", "", "", "", float(Decimal(data["total"]))])
    for cell in sheet[sheet.max_row]:
        cell.font = Font(bold=True)
    for i, w in enumerate([11, 22, 24, 26, 24, 20, 13, 24, 11, 14, 22, 16, 13, 24, 11, 16], 1):
        sheet.column_dimensions[get_column_letter(i)].width = w
    out = BytesIO()
    book.save(out)
    return out.getvalue()


# ---------------------------------------------------------------------------
# Upload the bank payment sheet back after finance has filled in the UTRs
# ---------------------------------------------------------------------------

def _read_sheet(raw):
    from io import BytesIO
    from openpyxl import load_workbook
    sheet = load_workbook(BytesIO(raw), data_only=True, read_only=True).active
    head, out = None, []
    for row in sheet.iter_rows(values_only=True):
        cells = ["" if v is None else v for v in row]
        if head is None:
            require("SHEET ID" not in [str(c).strip().upper() for c in cells],
                    "This is a field supervisor expenses bank sheet. Upload it under Expenses > Pay supervisors.")
            require("ENTRY ID" not in [str(c).strip().upper() for c in cells],
                    "This is a back-dated plates bank sheet. Upload it under Wages > Back-dated plates.")
            if "PAYEE ID" in [str(c).strip().upper() for c in cells]:
                head = [str(c).strip().upper() for c in cells]
            continue
        rec = dict(zip(head, cells))
        if str(rec.get("PAYEE ID", "")).strip().isdigit() or re.fullmatch(r"BP-\d+", str(rec.get("PAYEE ID", "")).strip().upper()):
            out.append(rec)
    require(head, "This is not a FieldLedger bank payment sheet. Download the sheet from the app, fill in the PAID ON column, and upload it.")
    return out


def _date_cell(v):
    from datetime import datetime
    if isinstance(v, datetime):
        return v.date().isoformat()
    if isinstance(v, date):
        return v.isoformat()
    text = str(v or "").strip()
    m = re.fullmatch(r"(\d{1,2})[./-](\d{1,2})[./-](\d{2,4})", text)
    if m:
        d, mo, y = m.groups()
        y = ("20" + y) if len(y) == 2 else y
        return f"{y}-{int(mo):02d}-{int(d):02d}"
    return text


def import_preview(db, u, document, default_paid_on="", default_paid_from="", commit=False):
    """Read UTRs from an uploaded bank payment sheet. Preview first; commit marks the ready rows paid."""
    finance(u)
    doc = allow_doc(db, u, document)
    records = _read_sheet((DATA / "files" / doc["digest"]).read_bytes())
    ready, skipped = [], []
    utr_count = {}
    for r in records:
        utr = re.sub(r"\s", "", str(r.get("UTR / REFERENCE", "") or "")).upper()
        if utr:
            utr_count[utr] = utr_count.get(utr, 0) + 1
    import wage_registers as wr
    backdated = []
    for r in [x for x in records if str(x["PAYEE ID"]).strip().upper().startswith("BP-")]:
        row = wr.check_row(db, r, default_paid_on, default_paid_from, id_column="PAYEE ID")
        if row:
            shown = dict(payee=row["ref"], name=f"{row['worker']} (back-dated plates {row['ref']})", utr=row["utr"], amount=row["amount"],
                         paid_on=row["paid_on"], paid_from=row["paid_from"], reason=row["reason"])
            (skipped if row["reason"] else ready).append(shown)
            if not row["reason"]:
                backdated.append(row)
    records = [x for x in records if str(x["PAYEE ID"]).strip().isdigit()]
    for r in records:
        pid = int(str(r["PAYEE ID"]).strip())
        name = str(r.get("WORKING STAFF NAME") or r.get("WORKING STAFF") or f"Payee {pid}")
        utr = re.sub(r"\s", "", str(r.get("UTR / REFERENCE", "") or "")).upper()
        if not utr and not str(r.get("PAID ON") or "").strip():
            continue
        row = dict(payee=pid, name=name, utr=utr, amount="", paid_on="", paid_from="", reason="")
        try:
            y = _payee(db, pid)
            row["amount"] = y["amount"]
            sheet_amount = r.get("AMOUNT")
            if sheet_amount not in (None, "") and Decimal(str(sheet_amount)) != Decimal(y["amount"]):
                raise ValueError(f"Amount on the sheet ({sheet_amount}) differs from the approved amount ({y['amount']}).")
            row["paid_on"] = _paid_on(_date_cell(r.get("PAID ON")) or default_paid_on)
            row["paid_from"] = clean(r.get("PAID FROM (BANK/GPAY)") or default_paid_from, 60)
            _utr(utr)
            require(y["status"] == "Approved", "Wage sheet is not approved.")
            require(y["beneficiary"] and y["account_no"], "No bank details assigned.")
            require(not db.execute("SELECT 1 FROM wage_payment WHERE payee=? AND reversed IS NULL", (pid,)).fetchone(), "Already marked paid.")
            used = db.execute("SELECT 1 FROM wage_payment WHERE utr<>'' AND utr=? AND reversed IS NULL", (utr,)).fetchone()
            require(not used, f"UTR {utr} is already recorded.")
            ready.append(row)
        except (ValueError, LookupError, ArithmeticError) as e:
            row["reason"] = str(e) or "Not found."
            skipped.append(row)
    if commit:
        require(ready, "No rows are ready to mark paid.")
        groups = {}
        for row in ready:
            if not str(row["payee"]).startswith("BP-"):
                groups.setdefault((row["paid_on"], row["paid_from"]), []).append(row)
        count, total = 0, Decimal(0)
        for row in backdated:
            wr.pay_row(db, u, row)
            count += 1
            total += Decimal(row["amount"])
        for (paid_on, paid_from), group in groups.items():
            r = mark_paid(db, u, dict(paid_on=paid_on, paid_from=paid_from, note=f"Imported from {doc['name']}",
                                      items=[dict(payee=x["payee"], utr=x["utr"]) for x in group]), source="Sheet upload")
            count += r["count"]
            total += Decimal(r["total"])
        return dict(count=count, total=str(total), skipped=skipped)
    return dict(ready=ready, skipped=skipped, total=str(sum((Decimal(x["amount"]) for x in ready), Decimal(0))),
                file=doc["name"], utr_shared=[k for k, v in utr_count.items() if v > 1])
