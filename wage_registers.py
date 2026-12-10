"""Two registers asked for in the Dec 2026 process sheet, both on Wages.

Entry books: field staff keep receipt / entry books with serial numbers. Accounts records each book when it is
given out and when it comes back with the weekly data. The register shows books still not received and gaps in
book numbers (a number between two recorded books that was never recorded), so a missing book can be named.

Back-dated plates: plates done in an earlier period that were not counted in that period's wage sheet. Each entry
keeps the work date and the date it was added, so the difference in days shows, and has its own report. A
Signatory approves it before it is paid. It is paid like regular wages: the worker's saved bank account (Wages >
Bank details) is picked on the entry, a bank payment sheet with merged narration is downloaded for approved entries,
and the filled sheet (UTR, paid on) is uploaded back, or one entry is marked paid by hand. The account paid to is
copied onto the entry, so later edits to bank details never change it. Nothing here changes a wage sheet.
"""
import re
from datetime import date
from decimal import Decimal, ROUND_HALF_UP

from database import amount, audit, clean, day, fmt, insert, now, one, require, rows

SCHEMA = """
CREATE TABLE IF NOT EXISTS entry_book(id INTEGER PRIMARY KEY, ulb TEXT NOT NULL, staff TEXT NOT NULL, book_no TEXT NOT NULL,
  serial_from TEXT NOT NULL DEFAULT '', serial_to TEXT NOT NULL DEFAULT '', issued_on TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'Given out',
  received_on TEXT, period_from TEXT, period_to TEXT, note TEXT NOT NULL DEFAULT '', author INTEGER REFERENCES person,
  created TEXT NOT NULL, modified TEXT NOT NULL);
CREATE UNIQUE INDEX IF NOT EXISTS ux_entry_book ON entry_book(ulb, book_no);
CREATE TABLE IF NOT EXISTS backdated_plates(id INTEGER PRIMARY KEY, ulb TEXT NOT NULL, worker TEXT NOT NULL, work_from TEXT NOT NULL,
  work_to TEXT NOT NULL, plates INTEGER NOT NULL, rate TEXT NOT NULL, amount TEXT NOT NULL, reason TEXT NOT NULL,
  added_on TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'Waiting for approval', decided_by INTEGER REFERENCES person, decided_at TEXT,
  decide_note TEXT NOT NULL DEFAULT '', paid_on TEXT, reference TEXT NOT NULL DEFAULT '', paid_from TEXT NOT NULL DEFAULT '',
  author INTEGER REFERENCES person, created TEXT NOT NULL);
"""
FINANCE = {"Accounts", "Signatory"}


BANK_COLUMNS = {"beneficiary": "INTEGER REFERENCES beneficiary", "paid_holder": "TEXT NOT NULL DEFAULT ''",
                "paid_account": "TEXT NOT NULL DEFAULT ''", "paid_ifsc": "TEXT NOT NULL DEFAULT ''", "paid_bank": "TEXT NOT NULL DEFAULT ''",
                "pay_source": "TEXT NOT NULL DEFAULT ''", "paid_by": "INTEGER REFERENCES person", "paid_at": "TEXT"}


def migrate(db):
    db.executescript(SCHEMA)
    have = {r["name"] for r in db.execute("PRAGMA table_info(backdated_plates)")}
    for name, kind in BANK_COLUMNS.items():
        if name not in have:
            db.execute(f"ALTER TABLE backdated_plates ADD COLUMN {name} {kind}")


def _fin(u):
    require(u["role"] in FINANCE, "An Accounts or Signatory login is needed.")


def _read(u):
    require(u["role"] in FINANCE or u["role"] in ("Auditor", "PCS"), "Sign in to see this register.")


def _ddmm(d):
    d = str(d or "")[:10]
    return f"{d[8:10]}/{d[5:7]}/{d[:4]}" if len(d) == 10 else ""


# ---------------------------------------------------------------- entry books

def books(db, u, ulb="", status=""):
    _read(u)
    sql, args = "SELECT * FROM entry_book", []
    where = []
    if ulb:
        where.append("ulb=?"); args.append(ulb)
    if status:
        where.append("status=?"); args.append(status)
    items = rows(db, sql + (" WHERE " + " AND ".join(where) if where else "") + " ORDER BY ulb, staff, book_no", args)
    today = date.today()
    for b in items:
        b["days_out"] = (today - date.fromisoformat(b["issued_on"])).days if b["status"] == "Given out" else None
    return dict(items=items, gaps=gaps(db), ulbs=[r[0] for r in db.execute("SELECT DISTINCT ulb FROM entry_book ORDER BY ulb")])


def gaps(db):
    """Book numbers never recorded between two recorded books of the same ULB (numbers only)."""
    out = []
    by_ulb = {}
    for b in rows(db, "SELECT ulb,book_no,staff FROM entry_book"):
        m = re.fullmatch(r"\D*(\d+)\D*", b["book_no"].strip())
        if m:
            by_ulb.setdefault(b["ulb"], {})[int(m.group(1))] = b["staff"]
    for ulb, nums in by_ulb.items():
        found = sorted(nums)
        for a, b in zip(found, found[1:]):
            if 1 < b - a <= 50:
                for n in range(a + 1, b):
                    out.append(dict(ulb=ulb, book_no=str(n), between=f"after book {a} ({nums[a]}) and before book {b} ({nums[b]})"))
    return out


def add_book(db, u, p):
    _fin(u)
    ulb, staff, book = clean(p.get("ulb"), 120), clean(p.get("staff"), 120), clean(p.get("book_no"), 40)
    require(ulb and staff and book, "Enter the ULB, the field staff name and the book number.")
    require(not db.execute("SELECT 1 FROM entry_book WHERE ulb=? AND book_no=?", (ulb, book)).fetchone(),
            f"Book {book} is already recorded for {ulb}.")
    stamp = now()
    bid = insert(db, "entry_book", ulb=ulb, staff=staff, book_no=book, serial_from=clean(p.get("serial_from"), 20),
                 serial_to=clean(p.get("serial_to"), 20), issued_on=day(p.get("issued_on") or date.today().isoformat()),
                 note=clean(p.get("note"), 300), author=u["id"], created=stamp, modified=stamp)
    audit(db, u["id"], "Entry book given out", "entry_book", bid, f"{ulb} · book {book} to {staff}")
    return dict(id=bid)


def update_book(db, u, bid, p):
    _fin(u)
    b = one(db, "SELECT * FROM entry_book WHERE id=?", (bid,))
    act = clean(p.get("action"), 20)
    if act == "received":
        when = day(p.get("received_on") or date.today().isoformat())
        start = day(p["period_from"]) if p.get("period_from") else None
        end = day(p["period_to"]) if p.get("period_to") else None
        db.execute("UPDATE entry_book SET status='Received',received_on=?,period_from=?,period_to=?,note=?,modified=? WHERE id=?",
                   (when, start, end, clean(p.get("note"), 300) or b["note"], now(), bid))
        event = f"Received on {_ddmm(when)}"
    elif act == "missing":
        note = clean(p.get("note"), 300)
        require(len(note) >= 3, "Say what is known about the missing book (for example: staff says lost, informed PC).")
        db.execute("UPDATE entry_book SET status='Missing',note=?,modified=? WHERE id=?", (note, now(), bid))
        event = f"Marked missing: {note}"
    elif act == "reopen":
        db.execute("UPDATE entry_book SET status='Given out',received_on=NULL,modified=? WHERE id=?", (now(), bid))
        event = "Marked as still with the field staff"
    else:
        raise ValueError("Unknown action.")
    audit(db, u["id"], "Entry book updated", "entry_book", bid, f"{b['ulb']} · book {b['book_no']}: {event}")
    return dict(id=bid)


# ---------------------------------------------------------------- back-dated plates

def _ref(bid):
    return f"BP-{bid:05d}"


def _bank(db, r):
    """The saved bank account picked on this entry, complete enough to pay to."""
    require(r["beneficiary"], f"Pick {r['worker']}'s bank account first (from Wages > Bank details).")
    k = one(db, "SELECT * FROM beneficiary WHERE id=?", (r["beneficiary"],))
    require(k["account_no"] and k["ifsc"], "These bank details have no account number or IFSC. Save complete bank details.")
    return k


def _pay(db, u, r, ref, when, paid_from, source):
    require(r["status"] == "Approved", f"{_ref(r['id'])} is not approved yet." if r["status"] == "Waiting for approval"
            else f"{_ref(r['id'])} is {r['status'].lower()}.")
    k = _bank(db, r)
    db.execute("UPDATE backdated_plates SET status='Paid',paid_on=?,reference=?,paid_from=?,paid_holder=?,paid_account=?,paid_ifsc=?,paid_bank=?,"
               "pay_source=?,paid_by=?,paid_at=? WHERE id=?", (when, ref, paid_from, k["name"], k["account_no"], k["ifsc"], k["bank"] or "", source, u["id"], now(), r["id"]))
    audit(db, u["id"], "Back-dated plates paid", "backdated_plates", r["id"],
          f"Paid on {_ddmm(when)}, UTR {ref}, ₹{r['amount']} to {k['name']} ····{k['account_no'][-4:]}" + (f" from {paid_from}" if paid_from else "")
          + (" (sheet upload)" if source == "Sheet upload" else ""))


def _days_late(r):
    return (date.fromisoformat(r["added_on"]) - date.fromisoformat(r["work_to"])).days


def backdated(db, u, ulb="", status=""):
    _read(u)
    sql, args, where = ("SELECT b.*,coalesce(p.name,'') decided_name,coalesce(a.name,'') author_name,"
                        "k.name holder,k.account_no,k.ifsc,k.bank,k.relation,k.employee_name,k.pc_name,k.archived bank_archived "
                        "FROM backdated_plates b LEFT JOIN person p ON p.id=b.decided_by LEFT JOIN person a ON a.id=b.author "
                        "LEFT JOIN beneficiary k ON k.id=b.beneficiary"), [], []
    if ulb:
        where.append("b.ulb=?"); args.append(ulb)
    if status:
        where.append("b.status=?"); args.append(status)
    items = rows(db, sql + (" WHERE " + " AND ".join(where) if where else "") + " ORDER BY b.work_from DESC, b.id DESC", args)
    for r in items:
        r["days_late"] = _days_late(r)
        r["ref"] = _ref(r["id"])
        if r["status"] == "Paid" and r["paid_account"]:
            r.update(holder=r["paid_holder"], account_no=r["paid_account"], ifsc=r["paid_ifsc"], bank=r["paid_bank"])
    total = sum((Decimal(r["amount"]) for r in items if r["status"] != "Rejected"), Decimal(0))
    return dict(items=items, total=fmt(total))


def add_backdated(db, u, p):
    _fin(u)
    ulb, worker = clean(p.get("ulb"), 120), clean(p.get("worker"), 120)
    require(ulb and worker, "Enter the ULB and the worker's name.")
    start = day(p.get("work_from") or "")
    end = day(p.get("work_to") or start)
    require(start <= end, "Check the work dates.")
    added = day(p.get("added_on") or date.today().isoformat())
    require(end < added, "Back-dated plates are work done before the day they are added.")
    plates = str(p.get("plates") or "").strip()
    require(plates.isdigit() and int(plates) > 0, "Enter the number of plates.")
    rate = amount(p.get("rate"), positive=True)
    reason = clean(p.get("reason"), 300)
    require(len(reason) >= 3, "Say why these plates were not in the regular sheet (for example: book received late).")
    total = (Decimal(plates) * rate).quantize(Decimal("1"), rounding=ROUND_HALF_UP)
    bid = insert(db, "backdated_plates", ulb=ulb, worker=worker, work_from=start, work_to=end, plates=int(plates), rate=fmt(rate),
                 amount=fmt(total), reason=reason, added_on=added, author=u["id"], created=now())
    audit(db, u["id"], "Back-dated plates added", "backdated_plates", bid,
          f"{ulb} · {worker} · {plates} plates of {_ddmm(start)} to {_ddmm(end)} at ₹{fmt(rate)} = ₹{fmt(total)}")
    return dict(id=bid)


def decide_backdated(db, u, bid, p):
    r = one(db, "SELECT * FROM backdated_plates WHERE id=?", (bid,))
    act = clean(p.get("action"), 20)
    note = clean(p.get("note"), 300)
    if act in ("approve", "reject"):
        require(u["role"] == "Signatory", "A Signatory approves back-dated plates.")
        require(r["status"] == "Waiting for approval", "This entry is already decided.")
        if act == "reject":
            require(len(note) >= 3, "Give the reason for rejecting.")
        db.execute("UPDATE backdated_plates SET status=?,decided_by=?,decided_at=?,decide_note=? WHERE id=?",
                   ("Approved" if act == "approve" else "Rejected", u["id"], now(), note, bid))
        event = "Approved" if act == "approve" else f"Rejected: {note}"
    elif act == "bank":
        _fin(u)
        require(r["status"] in ("Waiting for approval", "Approved"), f"This entry is {r['status'].lower()}; its bank account cannot change.")
        kid = p.get("beneficiary") or None
        if kid:
            k = one(db, "SELECT id,name,account_no,ifsc,archived FROM beneficiary WHERE id=?", (kid,))
            require(not k["archived"], "These bank details are archived. Restore them first.")
            require(k["account_no"] and k["ifsc"], "These bank details have no account number or IFSC. Save complete bank details.")
            event = f"Bank account: BD-{k['id']:05d} {k['name']} ····{k['account_no'][-4:]}"
        else:
            require(r["beneficiary"], "No bank account is picked.")
            event = "Bank account removed"
        db.execute("UPDATE backdated_plates SET beneficiary=? WHERE id=?", (kid, bid))
    elif act == "paid":
        _fin(u)
        from wage_payments import _paid_on, _utr
        _pay(db, u, r, _utr(p.get("reference")), _paid_on(p.get("paid_on") or date.today().isoformat()), clean(p.get("paid_from"), 60), "Manual")
        return dict(id=bid)
    elif act == "unpay":
        _fin(u)
        require(r["status"] == "Paid", "This entry is not marked paid.")
        require(len(note) >= 3, "Give the reason (for example: returned by bank, wrong account).")
        db.execute("UPDATE backdated_plates SET status='Approved',paid_on=NULL,reference='',paid_from='',paid_holder='',paid_account='',paid_ifsc='',"
                   "paid_bank='',pay_source='',paid_by=NULL,paid_at=NULL WHERE id=?", (bid,))
        event = f"Payment cancelled (was UTR {r['reference']} on {_ddmm(r['paid_on'])}): {note}"
    else:
        raise ValueError("Unknown action.")
    audit(db, u["id"], "Back-dated plates updated", "backdated_plates", bid, event)
    return dict(id=bid)


def backdated_xlsx(db, u, ulb="", status=""):
    from io import BytesIO
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font, PatternFill
    from openpyxl.utils import get_column_letter
    data = backdated(db, u, ulb, status)
    safe = lambda v: "'" + v if isinstance(v, str) and v.lstrip().startswith(("=", "+", "-", "@")) else v
    book = Workbook()
    ws = book.active
    ws.title = "Back-dated plates"
    ws.append(["BACK-DATED PLATES (not added in the regular period)"])
    ws["A1"].font = Font(bold=True, size=13)
    ws.append(["Days late = days between the last work date and the date the plates were added."])
    ws.append([])
    head = ["Sr. No", "ULB", "Worker", "Work date from", "Work date to", "Added on", "Days late", "Plates", "Rate", "Amount", "Reason",
            "Status", "Approved / rejected by", "Paid on", "UTR / reference", "Paid to (account holder)", "Account number", "IFSC", "Entry ID"]
    ws.append(head)
    for c in ws[ws.max_row]:
        c.font = Font(bold=True, color="FFFFFF"); c.fill = PatternFill("solid", fgColor="1F3A5F"); c.alignment = Alignment(wrap_text=True)
    for n, r in enumerate(data["items"], 1):
        ws.append([n, safe(r["ulb"]), safe(r["worker"]), _ddmm(r["work_from"]), _ddmm(r["work_to"]), _ddmm(r["added_on"]), r["days_late"],
                   r["plates"], float(r["rate"]), float(r["amount"]), safe(r["reason"]), r["status"], r["decided_name"],
                   _ddmm(r["paid_on"]), safe(r["reference"]), safe(r["holder"] or ""), r["account_no"] or "", r["ifsc"] or "", r["ref"]])
        ws.cell(ws.max_row, 17).number_format = "@"
    ws.append([])
    ws.append(["", "", "", "", "", "", "", "", "TOTAL", float(Decimal(data["total"]))])
    for c in ws[ws.max_row]:
        c.font = Font(bold=True)
    for i, w in enumerate([6, 22, 22, 13, 13, 12, 9, 8, 8, 11, 36, 18, 20, 12, 18, 24, 20, 13, 11], 1):
        ws.column_dimensions[get_column_letter(i)].width = w
    out = BytesIO()
    book.save(out)
    return out.getvalue()


# ---------------------------------------------------------------- back-dated plates: bank payment sheet

BANK_HEAD = ["Sr. No", "PC NAME", "WORKER", "WORK DATES", "ADDED ON", "DAYS LATE", "PLATES", "RATE", "IN A/C", "ULB", "",
             "WORKER NAME", "BANK HOLDER NAME", "RELATION", "ACCOUNT NUMBER", "IFSC CODE", "BANK", "AMOUNT", "PARTICULARS", "WORK PLACE",
             "PAID FROM (BANK/GPAY)", "REMARK", "UTR / REFERENCE", "PAID ON", "PAYMENT STATUS", "ENTRY ID", "MERGED NARRATION"]
WORK = 10


def _short(d):
    return f"{int(d[8:10])}.{int(d[5:7])}.{d[2:4]}"


def particulars(r, label="BACK-DATED PLATES"):
    """Same wording as the wage bank sheet: what, work dates, plates@rate, and for whom when the holder differs."""
    from bank_details import _num
    period = _short(r["work_from"]) if r["work_from"] == r["work_to"] else f"{_short(r['work_from'])} to {_short(r['work_to'])}"
    holder = r.get("holder") or ""
    for_whom = "" if not holder or holder.casefold() == r["worker"].casefold() else f" FOR {r['worker'].upper()}"
    return f"{label} FROM {period} ({r['plates']}@{_num(r['rate'])}){for_whom}"


def bank_sheet(db, u, ulb="", paid_from="", remark=""):
    """Bank payment sheet for every approved, unpaid back-dated entry. Entries still missing a bank account are
    listed in red so nothing is left out silently. Not a payment record."""
    from io import BytesIO
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
    from openpyxl.utils import get_column_letter
    from bank_details import merged, _num
    _fin(u)
    items = backdated(db, u, ulb, "Approved")["items"]
    require(items, "No approved back-dated plates are waiting to be paid.")
    paid_from, remark = clean(paid_from, 60), clean(remark, 60) or "BACK-DATED PLATES"
    safe = lambda v: "'" + v if isinstance(v, str) and v.lstrip().startswith(("=", "+", "-", "@")) else v
    book = Workbook()
    ws = book.active
    ws.title = "Bank payments"
    ws.append(["BACK-DATED PLATES - BANK PAYMENT SHEET"])
    ws["A1"].font = Font(bold=True, size=14)
    ws.append([(ulb + " - " if ulb else "") + f"{len(items)} approved entr{'y' if len(items) == 1 else 'ies'} not paid yet"])
    ws.append(["Work details on the left, bank details on the right. After paying, fill UTR / REFERENCE and PAID ON (yellow), "
               "then upload this file in Wages > Back-dated plates to mark the rows paid. Do not change ENTRY ID."])
    ws.append([])
    ws.append(BANK_HEAD)
    top = ws.max_row
    work_fill, bank_fill = PatternFill("solid", fgColor="E2EFDA"), PatternFill("solid", fgColor="DDEBF7")
    red, yellow = PatternFill("solid", fgColor="F8CBAD"), PatternFill("solid", fgColor="FFF2CC")
    for i, cell in enumerate(ws[top], 1):
        cell.font = Font(bold=True)
        cell.alignment = Alignment(wrap_text=True, vertical="center")
        if BANK_HEAD[i - 1]:
            cell.fill = work_fill if i <= WORK else bank_fill
    thin = Side(style="thin", color="BFBFBF")
    total, plates, missing = Decimal(0), 0, 0
    for n, r in enumerate(items, 1):
        dates = _short(r["work_from"]) if r["work_from"] == r["work_to"] else f"{_short(r['work_from'])} to {_short(r['work_to'])}"
        text = particulars(r)
        miss = not r["beneficiary"]
        missing += miss
        total += Decimal(r["amount"])
        plates += r["plates"]
        ws.append([n, safe(r["pc_name"] or ""), safe(r["worker"]), dates, _short(r["added_on"]), r["days_late"], r["plates"], _num(r["rate"]),
                   _num(r["amount"]), safe(r["ulb"]), "", safe(r["worker"]), "BANK DETAILS MISSING" if miss else safe(r["holder"]), r["relation"] or "",
                   r["account_no"] or "", r["ifsc"] or "", safe(r["bank"] or ""), _num(r["amount"]), safe(text), safe(r["ulb"]), safe(paid_from),
                   safe(remark), "", "", "UNPAID", r["ref"], safe(merged(text, r["ulb"], r["ref"], remark))])
        row = ws.max_row
        ws.cell(row, 15).number_format = "@"
        ws.cell(row, 23).number_format = "@"
        for col in (23, 24):
            ws.cell(row, col).fill = yellow
        for col in range(1, len(BANK_HEAD) + 1):
            if BANK_HEAD[col - 1]:
                ws.cell(row, col).border = Border(top=thin, bottom=thin, left=thin, right=thin)
        if miss or not r["bank"]:
            for col in (13, 15, 16, 17):
                ws.cell(row, col).fill = red
    ws.append([])
    ws.append(["", "", f"Entries: {len(items)}" + (f" ({missing} missing bank details)" if missing else ""), "", "", "", plates, "TOTAL", _num(total)]
              + [""] * 8 + ["TOTAL", _num(total)])
    for cell in ws[ws.max_row]:
        cell.font = Font(bold=True)
    ws.append([])
    ws.append(["", "", "Checked by: Account Dept.", "", "", "", "", "", "Approved by: " + ", ".join(sorted({r["decided_name"] for r in items if r["decided_name"]}))])
    for i, w in enumerate([6, 16, 22, 20, 10, 8, 8, 7, 10, 18, 2, 22, 26, 10, 20, 13, 24, 10, 46, 18, 14, 18, 22, 11, 12, 10, 70], 1):
        ws.column_dimensions[get_column_letter(i)].width = w
    ws.freeze_panes = ws.cell(top + 1, 4)
    out = BytesIO()
    book.save(out)
    for r in items:
        audit(db, u["id"], "Downloaded bank payment sheet", "backdated_plates", r["id"], f"Back-dated plates sheet · {len(items)} entries · ₹{_num(total)}")
    return out.getvalue()


def _read_bank_sheet(raw):
    from io import BytesIO
    from openpyxl import load_workbook
    ws = load_workbook(BytesIO(raw), data_only=True, read_only=True).active
    head, out = None, []
    for row in ws.iter_rows(values_only=True):
        cells = ["" if v is None else v for v in row]
        if head is None:
            names = [str(c).strip().upper() for c in cells]
            require("PAYEE ID" not in names, "This is a wages bank payment sheet. Upload it under Wages > Paid wages.")
            require("SHEET ID" not in names, "This is a field supervisor expenses bank sheet. Upload it under Expenses > Pay supervisors.")
            if "ENTRY ID" in names:
                head = names
            continue
        rec = dict(zip(head, cells))
        if re.fullmatch(r"BP-\d+", str(rec.get("ENTRY ID", "")).strip().upper()):
            out.append(rec)
    require(head, "This is not a back-dated plates bank sheet. Download it from Wages > Back-dated plates, fill in the UTR column, and upload it.")
    return out


def check_row(db, rec, default_paid_on="", default_paid_from="", id_column="ENTRY ID"):
    """One filled bank-sheet row for a back-dated entry: returns what will be marked paid, or raises why not.
    Used by this tab's own sheet and by the weekly wage sheet (where the id sits in PAYEE ID)."""
    from wage_payments import _date_cell, _paid_on, _utr
    utr = re.sub(r"\s", "", str(rec.get("UTR / REFERENCE", "") or "")).upper()
    if not utr:
        return None
    bid = int(str(rec[id_column]).strip().upper()[3:])
    row = dict(id=bid, ref=_ref(bid), worker=str(rec.get("WORKER NAME") or rec.get("WORKING STAFF NAME") or rec.get("WORKER") or ""), utr=utr,
               amount="", paid_on="", paid_from="", reason="")
    try:
        r = one(db, "SELECT * FROM backdated_plates WHERE id=?", (bid,))
        row.update(worker=r["worker"], amount=r["amount"])
        sheet_amount = rec.get("AMOUNT")
        if sheet_amount not in (None, "") and Decimal(str(sheet_amount)) != Decimal(r["amount"]):
            raise ValueError(f"Amount on the sheet ({sheet_amount}) differs from the approved amount ({r['amount']}).")
        row["paid_on"] = _paid_on(_date_cell(rec.get("PAID ON")) or default_paid_on or date.today().isoformat())
        row["paid_from"] = clean(rec.get("PAID FROM (BANK/GPAY)") or default_paid_from, 60)
        _utr(utr)
        require(r["status"] != "Paid", "Already marked paid.")
        require(r["status"] == "Approved", f"Status is {r['status'].lower()}.")
        _bank(db, r)
    except (ValueError, LookupError, ArithmeticError) as e:
        row["reason"] = str(e) or "Not found."
    return row


def pay_row(db, u, row, source="Sheet upload"):
    _pay(db, u, one(db, "SELECT * FROM backdated_plates WHERE id=?", (row["id"],)), row["utr"], row["paid_on"], row["paid_from"], source)


def import_sheet(db, u, document, default_paid_on="", default_paid_from="", commit=False):
    """Read UTRs from the filled back-dated plates bank sheet. Preview first; commit marks the ready rows paid."""
    from accounts import allow_doc
    from database import DATA
    _fin(u)
    doc = allow_doc(db, u, document)
    ready, skipped = [], []
    for rec in _read_bank_sheet((DATA / "files" / doc["digest"]).read_bytes()):
        row = check_row(db, rec, default_paid_on, default_paid_from)
        if row:
            (skipped if row["reason"] else ready).append(row)
    total = sum((Decimal(x["amount"]) for x in ready), Decimal(0))
    if commit:
        require(ready, "No rows are ready to mark paid.")
        for x in ready:
            pay_row(db, u, x)
        return dict(count=len(ready), total=fmt(total), skipped=skipped)
    return dict(ready=ready, skipped=skipped, total=fmt(total), file=doc["name"])


# ---------------------------------------------------------------- back-dated plates inside the other wage views

def wage_sheet_group(db, u, start, end, unpaid_only=True):
    """Back-dated entries for the weekly wage bank sheet, as one group of rows in the wage sheet's own layout.
    Not paid yet: every approved entry added up to the end date. With paid rows: also those paid, added in the dates."""
    from bank_details import _num
    sql = ("SELECT id FROM backdated_plates WHERE (status='Approved' AND added_on<=?)"
           + ("" if unpaid_only else " OR (status='Paid' AND added_on>=? AND added_on<=?)") + " ORDER BY ulb,worker,id")
    ids = {r["id"] for r in rows(db, sql, [end] if unpaid_only else [end, start, end])}
    items = [r for r in backdated(db, u)["items"] if r["id"] in ids]
    out = []
    for r in items:
        dates = _short(r["work_from"]) if r["work_from"] == r["work_to"] else f"{_short(r['work_from'])} to {_short(r['work_to'])}"
        paid = r["status"] == "Paid"
        out.append(dict(ref=r["ref"], pc=r["pc_name"] or "", team=f"Back-dated plates ({r['days_late']} days late)", first=True, staff=r["worker"],
                        hm=None, sl=None, d=None, units=r["plates"], rate=_num(r["rate"]), amount=_num(r["amount"]), period=dates, ulb=r["ulb"],
                        holder=r["holder"] or "", account=r["account_no"] or "", ifsc=r["ifsc"] or "", bank=r["bank"] or "", payee=r["ref"],
                        paid=paid, utr=r["reference"] if paid else "", paid_on=r["paid_on"] if paid else "", paid_from_actual=r["paid_from"] if paid else "",
                        relation=r["relation"] or "", missing=not r["beneficiary"], particulars=particulars(r), plates=r["plates"], team_size=1))
    approvers = sorted({r["decided_name"] for r in items if r["decided_name"]})
    return (dict(approved_name=", ".join(approvers), ulb=""), out) if out else None


def paid_items(db, start="", end="", ulb="", search=""):
    """Paid back-dated entries in the shape of the Paid wages list."""
    where, args = ["b.status='Paid'"], []
    if start:
        where.append("b.paid_on>=?"); args.append(day(start))
    if end:
        where.append("b.paid_on<=?"); args.append(day(end))
    if ulb:
        where.append("b.ulb=?"); args.append(clean(ulb, 120))
    if search:
        like = f"%{clean(search, 100)}%"
        where.append("(b.worker LIKE ? OR b.paid_holder LIKE ? OR b.reference LIKE ?)"); args += [like] * 3
    found = rows(db, "SELECT b.*,coalesce(p.name,'') author_name FROM backdated_plates b LEFT JOIN person p ON p.id=b.paid_by WHERE "
                 + " AND ".join(where), args)
    return [dict(id=None, backdated=r["id"], ref=_ref(r["id"]), payee=None, comparison=None, amount=r["amount"], paid_on=r["paid_on"], utr=r["reference"],
                 paid_from=r["paid_from"], holder=r["paid_holder"], account_no=r["paid_account"], ifsc=r["paid_ifsc"], bank=r["paid_bank"], note="",
                 source=r["pay_source"] or "Manual", created=r["paid_at"] or r["paid_on"], reversed=None, reverse_reason=None, payee_name=r["worker"],
                 team=f"Back-dated plates ({r['plates']}@{r['rate']})", ulb=r["ulb"], wage_type="Back-dated plates", period_from=r["work_from"],
                 period_to=r["work_to"], pc_name="", author_name=r["author_name"], reversed_name=None) for r in found]


def build_router(user):
    from fastapi import APIRouter, Depends
    from fastapi.responses import Response
    from database import connect, transaction
    r = APIRouter(prefix="/api/wage-registers")

    @r.get("/books")
    def get_books(ulb: str = "", status: str = "", u=Depends(user)):
        with connect() as db:
            return books(db, u, ulb, status)

    @r.post("/books")
    def post_book(p: dict, u=Depends(user)):
        with transaction() as db:
            return add_book(db, u, p)

    @r.post("/books/{bid}")
    def post_book_update(bid: int, p: dict, u=Depends(user)):
        with transaction() as db:
            return update_book(db, u, bid, p)

    @r.get("/backdated")
    def get_backdated(ulb: str = "", status: str = "", u=Depends(user)):
        with connect() as db:
            return backdated(db, u, ulb, status)

    @r.get("/backdated.xlsx")
    def get_backdated_xlsx(ulb: str = "", status: str = "", u=Depends(user)):
        with connect() as db:
            raw = backdated_xlsx(db, u, ulb, status)
        return Response(raw, media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                        headers={"Content-Disposition": 'attachment; filename="Back-dated-plates.xlsx"'})

    @r.get("/backdated/bank-sheet.xlsx")
    def get_backdated_bank_sheet(ulb: str = "", paid_from: str = "", remark: str = "", u=Depends(user)):
        with transaction() as db:
            raw = bank_sheet(db, u, ulb, paid_from, remark)
        return Response(raw, media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                        headers={"Content-Disposition": 'attachment; filename="Back-dated-plates-bank-payments.xlsx"'})

    @r.post("/backdated/import")
    def post_backdated_import(p: dict, u=Depends(user)):
        with transaction() as db:
            return import_sheet(db, u, p.get("document"), p.get("paid_on") or "", p.get("paid_from") or "", bool(p.get("commit")))

    @r.post("/backdated")
    def post_backdated(p: dict, u=Depends(user)):
        with transaction() as db:
            return add_backdated(db, u, p)

    @r.post("/backdated/{bid}")
    def post_backdated_decide(bid: int, p: dict, u=Depends(user)):
        with transaction() as db:
            return decide_backdated(db, u, bid, p)

    return r
