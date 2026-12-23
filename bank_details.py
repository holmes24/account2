"""Saved bank details for wage payees.

A bank-detail record is a reusable beneficiary account. The account holder can differ from the
employee who did the work (a friend's or family member's account), so the record keeps both names:
* ``name``           account holder name exactly as the bank has it (the existing beneficiary name)
* ``employee_name``  the employee as Scanify / FE / the field sheet shows them
* ``relation``       how the account holder relates to the employee
* ``pc_name``        project coordinator name, which can be filled in later

Bank details can be saved at any time, or while assigning them to a payee on a wage comparison
(regular or FE), including after the comparison is approved. Assigning bank details never changes
an amount, a count or an approval; it is audited. A bank payment sheet lists the approved payees with
their assigned accounts. It is not a payment record: the actual transfer is recorded under Payments.
"""
import re

from accounts import finance
from database import audit, clean, insert, now, one, require, rows

COLUMNS = {
    "employee_name": "TEXT NOT NULL DEFAULT ''",
    "emp_code": "TEXT NOT NULL DEFAULT ''",
    "ulb": "TEXT NOT NULL DEFAULT ''",
    "source": "TEXT NOT NULL DEFAULT ''",
    "relation": "TEXT NOT NULL DEFAULT ''",
    "pc_name": "TEXT NOT NULL DEFAULT ''",
    "phone": "TEXT NOT NULL DEFAULT ''",
    "note": "TEXT NOT NULL DEFAULT ''",
    "created": "TEXT NOT NULL DEFAULT ''",
    "modified": "TEXT NOT NULL DEFAULT ''",
    "archived": "TEXT",
}
SOURCES = ["Scanify", "FE", "Field supervisor"]  # Scanify = house/plate scanning staff; FE = Scanify FE work records
RELATIONS = ["Self", "Family", "Friend", "Contractor", "Other"]
IFSC = re.compile(r"^[A-Z]{4}0[A-Z0-9]{6}$")


def migrate(db):
    if "pc_name" not in {r["name"] for r in db.execute("PRAGMA table_info(wage_comparison)")}:
        db.execute("ALTER TABLE wage_comparison ADD COLUMN pc_name TEXT NOT NULL DEFAULT ''")
    have = {r["name"] for r in db.execute("PRAGMA table_info(beneficiary)")}
    for name, kind in COLUMNS.items():
        if name not in have:
            db.execute(f"ALTER TABLE beneficiary ADD COLUMN {name} {kind}")
    db.execute("CREATE INDEX IF NOT EXISTS ix_beneficiary_account ON beneficiary(account_no,ifsc)")
    import wage_payments
    wage_payments.migrate(db)


def _account(value):
    text = re.sub(r"[\s-]", "", str(value or ""))
    require(text.isdigit() and 6 <= len(text) <= 20, "Enter the bank account number (6 to 20 digits).")
    return text


def _ifsc(value):
    text = re.sub(r"\s", "", str(value or "")).upper()
    require(IFSC.match(text), "Enter a valid 11-character IFSC code, for example SBIN0001234.")
    return text


def _choice(value, allowed, default, label):
    text = clean(value, 40) or default
    require(text in allowed, f"Choose a valid {label}.")
    return text


def _public(r, full=False):
    r = dict(r)
    number = r.pop("account_no", "") or ""
    r["last_four"] = number[-4:]
    if full:
        r["account_no"] = number
    return r


def listing(db, u, search=""):
    finance(u)
    sql = ("SELECT b.*,(SELECT group_concat(DISTINCT y.name) FROM wage_comparison_payee y WHERE y.beneficiary=b.id) used_for,"
           "(SELECT count(*) FROM wage_comparison_payee y WHERE y.beneficiary=b.id) uses FROM beneficiary b")
    args = []
    if search:
        like = f"%{clean(search, 100)}%"
        sql += " WHERE b.name LIKE ? OR b.employee_name LIKE ? OR b.emp_code LIKE ? OR b.pc_name LIKE ? OR b.ulb LIKE ? OR b.account_no LIKE ?"
        args = [like] * 6
    # Finance users see the full account number: they need it to check and pay.
    return [_public(r, full=True) for r in rows(db, sql + " ORDER BY b.id DESC LIMIT 1000", args)]


def create(db, u, p):
    finance(u)
    holder = clean(p.get("name"), 200)
    require(holder, "Enter the account holder name as the bank shows it.")
    account, ifsc = _account(p.get("account_no")), _ifsc(p.get("ifsc"))
    require(clean(p.get("bank"), 120), "Enter the bank name, for example STATE BANK OF INDIA.")
    dup = db.execute("SELECT id,name,archived FROM beneficiary WHERE account_no=? AND ifsc=?", (account, ifsc)).fetchone()
    require(not dup, (f"This account is already saved as BD-{dup['id']:05d} ({dup['name']})" +
                      (". It is archived: restore it under Wages → Bank details." if dup and dup["archived"] else ". Select it instead.")) if dup else "")
    employee = clean(p.get("employee_name"), 200) or holder
    relation = _choice(p.get("relation"), RELATIONS, "Self" if employee.casefold() == holder.casefold() else "Other", "relation to the employee")
    stamp = now()
    bid = insert(db, "beneficiary", name=holder, bank=clean(p.get("bank"), 120), account_no=account, ifsc=ifsc,
                 employee_name=employee, emp_code=clean(p.get("emp_code"), 60), ulb=clean(p.get("ulb"), 120),
                 source=_choice(p.get("source"), SOURCES, "Scanify", "source"), relation=relation,
                 pc_name=clean(p.get("pc_name"), 200), phone=clean(p.get("phone"), 20), note=clean(p.get("note"), 1000),
                 created=stamp, modified=stamp)
    audit(db, u["id"], "Saved bank details", "beneficiary", bid, f"{employee} → {holder} ({relation}) ····{account[-4:]} {ifsc}")
    return bid


EDITABLE = ("employee_name", "emp_code", "ulb", "relation", "pc_name", "phone", "note", "bank", "source")


def update(db, u, bid, p):
    """Edit saved bank details, including the account holder, account number and IFSC.

    * Not yet used for a claim or payment: corrected in place (audited, old values kept in the log).
    * Already used for a wage claim, payment, mapping or identity: those records keep the old account.
      The corrected account is saved as new bank details, the old one is archived, and every wage
      sheet payee that used the old account moves to the corrected one.
    Returns the id that now holds the details."""
    finance(u)
    old = one(db, "SELECT * FROM beneficiary WHERE id=?", (bid,))
    require(not old["archived"], "Restore these bank details before editing them.")
    changes = {}
    if "name" in p:
        holder = clean(p.get("name"), 200)
        require(holder, "Enter the account holder name as the bank shows it.")
        if holder != old["name"]:
            changes["name"] = holder
    if "account_no" in p:
        account = _account(p.get("account_no"))
        if account != (old["account_no"] or ""):
            changes["account_no"] = account
    if "ifsc" in p:
        ifsc = _ifsc(p.get("ifsc"))
        if ifsc != (old["ifsc"] or ""):
            changes["ifsc"] = ifsc
    for key in EDITABLE:
        if key in p:
            value = clean(p.get(key), 1000 if key == "note" else 200)
            if key == "relation":
                value = _choice(value, RELATIONS, "Other", "relation to the employee")
            if key == "source":
                value = _choice(value, SOURCES, "Scanify", "source")
            if key == "bank":
                require(value, "Enter the bank name.")
            if value != (old[key] or ""):
                changes[key] = value
    require(changes, "Nothing changed.")
    if "account_no" in changes or "ifsc" in changes:
        acc, code = changes.get("account_no", old["account_no"]), changes.get("ifsc", old["ifsc"])
        dup = db.execute("SELECT id,name FROM beneficiary WHERE account_no=? AND ifsc=? AND id!=?", (acc, code, bid)).fetchone()
        require(not dup, f"That account is already saved as BD-{dup['id']:05d} ({dup['name']}). Select it instead." if dup else "")
    show = lambda k, v: ("····" + v[-4:]) if k == "account_no" and v else (v or "—")
    detail = "; ".join(f"{k}: {show(k, old[k])} → {show(k, v)}" for k, v in changes.items())
    bank_changed = any(k in changes for k in ("name", "account_no", "ifsc"))
    fixed = [x for x in _links(db, bid) if "payee" not in x]
    if bank_changed and fixed:
        keep = {k: old[k] for k in ("name", "bank", "account_no", "ifsc", *COLUMNS) if k not in ("archived", "created", "modified")}
        keep.update(changes)
        stamp = now()
        new = insert(db, "beneficiary", **keep, created=stamp, modified=stamp)
        db.execute("UPDATE beneficiary SET archived=?,modified=? WHERE id=?", (stamp, stamp, bid))
        moved = db.execute("UPDATE wage_comparison_payee SET beneficiary=? WHERE beneficiary=?", (new, bid)).rowcount
        moved += db.execute("UPDATE fs_expense_sheet SET beneficiary=? WHERE beneficiary=?", (new, bid)).rowcount
        moved += db.execute("UPDATE backdated_plates SET beneficiary=? WHERE beneficiary=? AND status IN ('Waiting for approval','Approved')", (new, bid)).rowcount
        audit(db, u["id"], "Archived bank details (replaced)", "beneficiary", bid, f"Replaced by BD-{new:05d}; kept for {', '.join(fixed)}")
        audit(db, u["id"], "Saved corrected bank details", "beneficiary", new, f"Replaces BD-{bid:05d}: {detail}; {moved} wage sheet payee(s) moved")
        return new
    db.execute("UPDATE beneficiary SET " + ",".join(f"{k}=?" for k in changes) + ",modified=? WHERE id=?", (*changes.values(), now(), bid))
    audit(db, u["id"], "Updated bank details", "beneficiary", bid, detail)
    return bid


def assign_payee(db, u, payee_id, p):
    """Attach saved bank details to a payee on a wage comparison, at any status. Amounts are unchanged."""
    finance(u)
    payee = one(db, "SELECT y.*,l.comparison FROM wage_comparison_payee y JOIN wage_comparison_line l ON l.id=y.line WHERE y.id=?", (payee_id,))
    c = one(db, "SELECT id,status FROM wage_comparison WHERE id=?", (payee["comparison"],))
    require(not db.execute("SELECT 1 FROM wage_payment WHERE payee=? AND reversed IS NULL", (payee_id,)).fetchone(),
            f"{payee['name']} is already marked paid. Undo the payment before changing bank details.")
    require(c["status"] not in {"Rejected", "Revised"}, "This comparison is closed. Assign bank details on its current version.")
    bid = p.get("beneficiary") or None
    if bid:
        b = one(db, "SELECT id,name,account_no,ifsc,archived FROM beneficiary WHERE id=?", (bid,))
        require(not b["archived"] or str(bid) == str(payee["beneficiary"]), "These bank details are archived. Restore them first.")
        require(b["account_no"] and b["ifsc"], "These bank details have no account number or IFSC. Save complete bank details.")
        detail = f"{payee['name']} → BD-{b['id']:05d} {b['name']} ····{(b['account_no'] or '')[-4:]}"
    else:
        require(payee["beneficiary"], "No bank details are assigned.")
        detail = f"{payee['name']}: bank details removed"
    db.execute("UPDATE wage_comparison_payee SET beneficiary=? WHERE id=?", (bid, payee_id))
    if payee["claim"] and bid:
        db.execute("UPDATE claim SET beneficiary=? WHERE id=? AND beneficiary IS NULL", (bid, payee["claim"]))
    audit(db, u["id"], "Assigned bank details", "wage_comparison", c["id"], detail)
    return payee_id


def suggestions(db, u, name="", code=""):
    """Saved bank details most likely to belong to this payee: same employee code, same employee
    name, or used for the same payee name before."""
    finance(u)
    key = clean(name, 200).casefold()
    code = clean(code, 60)
    found = rows(db, "SELECT DISTINCT b.* FROM beneficiary b LEFT JOIN wage_comparison_payee y ON y.beneficiary=b.id "
                     "WHERE b.archived IS NULL AND ((?!='' AND b.emp_code=?) OR (?!='' AND (lower(b.employee_name)=? OR lower(b.name)=? OR lower(y.name)=?))) ORDER BY b.id DESC",
                 (code, code, key, key, key, key))
    return [_public(r) for r in found]


def payees(db, u, cid):
    finance(u)
    return rows(db, "SELECT y.id,y.name,y.amount,y.beneficiary,y.claim,l.label,l.position,l.book_ref,l.qr_emp_id,l.scanify_name,"
                    "b.name holder,b.bank,b.account_no,b.ifsc,b.employee_name,b.relation,b.pc_name,"
                    "w.id payment,w.paid_on,w.utr,w.paid_from,w.holder paid_holder,w.account_no paid_account "
                    "FROM wage_comparison_payee y JOIN wage_comparison_line l ON l.id=y.line LEFT JOIN beneficiary b ON b.id=y.beneficiary "
                    "LEFT JOIN wage_payment w ON w.payee=y.id AND w.reversed IS NULL "
                    "WHERE l.comparison=? ORDER BY l.position,y.position", (cid,))


def _short(d):
    y, m, dd = d.split("-")
    return f"{int(dd)}.{int(m)}.{y[2:]}"


def _num(v):
    from decimal import Decimal
    d = Decimal(str(v))
    return int(d) if d == d.to_integral_value() else float(d)


def set_pc_name(db, u, cid, p):
    """PC name belongs to the wage sheet (team / ULB). It can be filled in at any time, even after approval."""
    finance(u)
    c = one(db, "SELECT id,pc_name FROM wage_comparison WHERE id=?", (cid,))
    name = clean(p.get("pc_name"), 200)
    require(name != (c["pc_name"] or ""), "Nothing changed.")
    db.execute("UPDATE wage_comparison SET pc_name=? WHERE id=?", (name, cid))
    audit(db, u["id"], "Set PC name", "wage_comparison", cid, f"{c['pc_name'] or '-'} -> {name or '-'}")
    return cid


def _sheet_rows(db, u, cid, remark=""):
    """One row per payee: work details and bank details side by side, as finance pays from them."""
    import wage_comparisons as wc
    c = wc.get(db, u, cid)
    banks = {x["id"]: x for x in payees(db, u, cid)}
    fe = c["wage_type"] == "FE wages"
    period = f"{_short(c['period_from'])} to {_short(c['period_to'])}"
    label = (remark or c["wage_type"]).upper()
    out = []
    for line in c["lines"]:
        hm = sl = dd = None
        plate_line = not fe and line["basis"] == "Per plate"
        if plate_line:
            val = lambda *k: sum(line[f"accepted_{x}"] or 0 for x in k)
            hm, sl, dd = val("h", "m"), val("s", "l"), val("d")
        units = line["days"] if line["basis"] in ("Per day", "Per FE unit") else line["accepted_total"]
        qty = _num(units) if units not in (None, "") else ""
        direct = [y for y in line["payees"] if not y["claim"]]
        for i, y in enumerate(direct):
            b = banks[y["id"]]
            paid = bool(b["payment"])
            holder = (b["paid_holder"] if paid else b["holder"]) or ""
            for_whom = "" if not holder or holder.casefold() == y["name"].casefold() else f" FOR {y['name'].upper()}"
            out.append(dict(
                ref=f"WC-{cid:05d}", pc=c.get("pc_name") or b["pc_name"] or "", team=line["label"], first=i == 0,
                staff=y["name"], hm=hm if i == 0 else None, sl=sl if i == 0 else None, d=dd if i == 0 else None,
                units=qty, rate=_num(y["rate"]), amount=_num(y["amount"]), period=period, ulb=c["ulb"],
                holder=holder, account=(b["paid_account"] if paid else b["account_no"]) or "", ifsc=b["ifsc"] or "", bank=b["bank"] or "",
                payee=y["id"], paid=paid, utr=b["utr"] or "", paid_on=b["paid_on"] or "", paid_from_actual=b["paid_from"] or "",
                relation=b["relation"] or "", missing=not b["beneficiary"],
                particulars=f"{label} FROM {period} ({qty}@{_num(y['rate'])}){for_whom}",
                plates=(line["accepted_total"] or 0) if (i == 0 and plate_line) else 0,
                team_rate=line.get("team_rate"), line_id=line["id"], role=line["role"], basis=line["basis"], remarks=line.get("remarks"),
                counts=[line.get("accepted_" + k) for k in ("h", "s", "l", "d", "m")],
                team_size=len(line["payees"])))
    return c, out


HEAD = ["Sr. No", "PC NAME", "WORKING STAFF", "TEAM / WORKER (sheet)", "H&M", "S&L", "D", "PLATES / UNITS", "RATE", "IN A/C", "PERIOD", "ULB", "",
        "WORKING STAFF NAME", "BANK HOLDER NAME", "RELATION", "ACCOUNT NUMBER", "IFSC CODE", "BANK", "AMOUNT", "PARTICULARS", "WORK PLACE",
        "PAID FROM (BANK/GPAY)", "REMARK", "WAGE SHEET", "PAID ON", "PAYMENT STATUS", "PAYEE ID", "MERGED NARRATION"]
WORK_COLUMNS = 12


def merged(*parts):
    """One narration line for the bank upload: particulars, work place, sheet and remark joined, in capitals."""
    return " - ".join(" ".join(str(p).split()) for p in parts if p and str(p).strip()).upper()


def _fe_weekly(book, items, period, paid_from, remark):
    from decimal import Decimal
    from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
    from openpyxl.utils import get_column_letter

    ws = book.create_sheet("FE weekly wages")
    ws.freeze_panes = "E4"
    ws.sheet_view.showGridLines = False
    ws.sheet_properties.pageSetUpPr.fitToPage = True
    ws.page_setup.orientation = "landscape"
    ws.page_setup.fitToWidth = 1
    ws.page_setup.fitToHeight = 0
    ws.print_title_rows = "1:3"
    widths = [20, 24, 32, 26, 10, 10, 10, 10, 15, 24, 3, 30, 30, 23, 15, 26, 15, 55, 22, 20, 20, 20]
    for i, width in enumerate(widths, 1):
        ws.column_dimensions[get_column_letter(i)].width = width
    for row, title in enumerate(["FE-WEEKLY WAGES", period], 1):
        ws.merge_cells(start_row=row, end_row=row, start_column=1, end_column=10)
        cell = ws.cell(row, 1, title)
        cell.font = Font(bold=True, size=14)
        cell.alignment = Alignment(horizontal="center")
        ws.row_dimensions[row].height = 24
    ws.append(["PC NAME", "REMARK", "WORKING STAFF", "ULB", "H&M", "RATE", "S&L", "RATE", "IN A/C.",
               "PERIOD", "", "WORKING STAFF NAME", "BANK HOLDER ACCOUNT", "ACCOUNT NUMBER", "IFSC CODE",
               "BANK", "Amount", "Particulars", "Work Place", "Bank/Gpay", "Remark1", "Remark2"])
    edge = Side(style="thin", color="596C70")
    total = Decimal(0)
    seen = set()
    for r in sorted(items, key=lambda x: (x["pc"], x["ulb"], x["ref"])):
        key = (r["ref"], r["line_id"])
        first = key not in seen
        seen.add(key)
        h, street, liquid, dump, master = r["counts"]
        plate = r["basis"] == "Per plate"
        rate = r["rate"]
        note = r["remarks"] or ""
        particulars = r["particulars"]
        if r["team_rate"]:
            rate = _num(r["team_rate"]) / r["team_size"]
            if abs(rate * r["units"] - r["amount"]) > 0.51:
                rate = r["amount"] / r["units"] if r["units"] else 0
            note = f"Team rate {r['team_rate']} · {r['team_size']} workers  {note}"
            particulars = merged("FE wages", r["period"], r["staff"], note, r["ref"])
        if dump:
            note = f"Dump: {dump}  {note}"
        if not plate:
            note = f"{r['basis']} · {r['units']} units  {note}"
        total += Decimal(str(r["amount"]))
        ws.append([r["pc"], note, r["staff"], r["ulb"], (h or 0)+(master or 0) if first and plate else None,
                   rate, (street or 0)+(liquid or 0) if first and plate else None, rate if plate else None,
                   r["amount"], r["period"], None, r["staff"], r["holder"] or "BANK DETAILS MISSING", r["account"],
                   r["ifsc"], r["bank"], r["amount"], particulars, r["ulb"], r["paid_from_actual"] or paid_from,
                   remark if remark != "WAGES" else "FE WAGES", r["ref"]])
        ws.cell(ws.max_row, 14).number_format = "@"
        if r["missing"]:
            ws.cell(ws.max_row, 13).fill = PatternFill("solid", fgColor="F8CBAD")
    ws.append(["Total"] + [None]*7 + [total] + [None]*7 + [total])
    for row in ws.iter_rows(min_row=3):
        ws.row_dimensions[row[0].row].height = 44
        for cell in row:
            if cell.column == 11:
                continue
            if isinstance(cell.value, str):
                cell.data_type = "s"
            cell.border = Border(left=edge, right=edge, top=edge, bottom=edge)
            cell.alignment = Alignment(vertical="center", wrap_text=True)
            if cell.row in (3, ws.max_row):
                cell.font = Font(bold=True)
                cell.fill = PatternFill("solid", fgColor="DCEEE7")
            if cell.column in (6, 8, 9, 17):
                cell.number_format = "#,##0.00"
    ws.print_area = f"A1:J{ws.max_row}"


def _final_wages(book, groups, period, paid_from, remark):
    """Accounts' combined wage, bank and voucher layout. Use approved amounts verbatim."""
    from decimal import Decimal
    from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
    from openpyxl.utils import get_column_letter

    ws = book.create_sheet("Final wages")
    ws.freeze_panes = "E6"
    ws.sheet_view.showGridLines = False
    ws.sheet_properties.pageSetUpPr.fitToPage = True
    ws.page_setup.orientation = "landscape"
    ws.page_setup.paperSize = ws.PAPERSIZE_A3
    ws.page_setup.fitToWidth = 1
    ws.page_setup.fitToHeight = 0
    widths = [7, 25, 22, 20, 12, 10, 11, 11, 11, 10, 10, 10, 11, 12, 14, 12, 13, 14, 14, 15, 32, 23,
              3, 14, 27, 23, 16, 26, 15, 55, 22, 18, 3, 3, 65]
    for i, width in enumerate(widths, 1):
        ws.column_dimensions[get_column_letter(i)].width = width

    def band(row, start, end, text):
        ws.merge_cells(start_row=row, end_row=row, start_column=start, end_column=end)
        cell = ws.cell(row, start, text)
        cell.font = Font(bold=True, color="FFFFFF", size=12)
        cell.fill = PatternFill("solid", fgColor="185448")
        cell.alignment = Alignment(horizontal="center")
        ws.row_dimensions[row].height = 22

    band(1, 1, 22, "REGULAR WAGES")
    band(2, 1, 22, "For the period " + period)
    headings = ["Sr. No.", "Name", "ULB", "Staff / Contractor / Photographer / Supervisor", "No. of Persons",
                "Scanning (S)", "House Count (H/M)", "Street Count (ST)", "Liquid Count (L)", "Dump Count (D)",
                "Slum Count plates (P)", "CT/PT/U Count", "Total Plates (P)", "Average per plate (Incl. PG.)",
                "Plates Amount", "Average per Scanning", "Scanning amount", "Photographer", "Local Supervisor Wages",
                "Net Amount", "Remark / Rate Per day", "Submission Period", "", "DATE", "Payment Dep. on A/c.",
                "ACCOUNT NUMBER", "IFSC CODE", "BANK", "Amount", "Narration", "Work Place", "BANK", "", "",
                "For Vouchers Narration"]
    sections = {"LIST-2 OF PLATE WORK (OTHER THAN CONTRACTORS)": [],
                "LIST-1 OF PLATE WORK BY CONTRACTORS": [], "FE WAGES": [], "BACK-DATED PLATES": []}
    other, contractor, fe, late = sections
    for comparison, items in groups:
        for item in items:
            section = other
            if "line_id" not in item:
                section = late
            elif comparison.get("wage_type") == "FE wages":
                section = fe
            elif item["role"] == "Contractor":
                section = contractor
            sections[section].append(item)

    net = Decimal(0)
    plates = 0
    edge = Side(style="thin", color="637577")
    grid = Border(left=edge, right=edge, top=edge, bottom=edge)
    if sections[fe]:
        _fe_weekly(book, sections[fe], period, paid_from, remark)
    if not any(sections[key] for key in (other, contractor, late)):
        book.remove(ws)
        return
    for title, items in sections.items():
        if title == fe:
            continue
        if not items:
            if title != late:
                band(ws.max_row + 1, 1, 22, title + "   |   No matching rows")
            continue
        top = ws.max_row + 1
        band(top, 1, 22, title)
        band(top + 1, 7, 14, "Plates")
        band(top + 1, 24, 32, "For Bank Payment Purpose")
        ws.cell(top + 1, 35, "For Voucher Purpose").font = Font(bold=True)
        ws.append(headings)
        ws.row_dimensions[ws.max_row].height = 65
        for cell in ws[ws.max_row]:
            if cell.value:
                cell.border = grid
                cell.font = Font(bold=True)
                cell.fill = PatternFill("solid", fgColor="DCEEE7" if cell.column < 23 else "DDEBF7")
                cell.alignment = Alignment(wrap_text=True, vertical="center", horizontal="center")
        seen = set()
        subtotal = Decimal(0)
        count = 0
        for number, r in enumerate(sorted(items, key=lambda x: (x["ulb"].casefold(), x["ref"])), 1):
            key = (r["ref"], r.get("line_id"))
            first = key not in seen
            seen.add(key)
            role = r.get("role", "Back-dated")
            basis = r.get("basis", "Per plate")
            scanning = role == "Scanning" or basis == "Per FE unit"
            plate = basis == "Per plate" and not scanning
            units = r["units"] if first else None
            house = street = liquid = dump = None
            if first and plate and r.get("counts"):
                h, street, liquid, dump, master = r["counts"]
                house = (h or 0) + (master or 0)
            if first and plate:
                count += int(units or 0)
            amount = r["amount"]
            subtotal += Decimal(str(amount))
            note = r.get("remarks") or remark or ""
            if basis == "Per day":
                note = f"{r['units']} days @ {r['rate']} " + note
            if title == late:
                note = r["team"]
            narration = merged(r["particulars"], r["ulb"], r["ref"], remark)
            voucher = merged("Being wages worked by", r["staff"], f"Rs. {amount}", r["ulb"], r["period"], note)
            ws.append([number, r["staff"], r["ulb"], role, r["team_size"] if first else None,
                       units if scanning else None, house, street, liquid, dump, None, None,
                       units if plate else None, amount / r["units"] if plate and r["units"] else None,
                       amount if plate else None, r["rate"] if scanning else None, amount if scanning else None,
                       amount if role == "Photographer" and not plate else None,
                       amount if role == "Local supervisor" and not plate else None, amount, note, r["period"], None,
                       _short(r["paid_on"]) if r["paid_on"] else None, r["holder"] or "BANK DETAILS MISSING",
                       r["account"], r["ifsc"], r["bank"], amount, narration, r["ulb"], r["paid_from_actual"] or paid_from,
                       None, None, voucher])
            row = ws.max_row
            ws.row_dimensions[row].height = 58
            for cell in ws[row]:
                if isinstance(cell.value, str):
                    cell.data_type = "s"
                cell.alignment = Alignment(wrap_text=True, vertical="center")
                if cell.column <= 22 or 24 <= cell.column <= 32 or cell.column == 35:
                    cell.border = grid
                if cell.column in (14, 15, 16, 17, 18, 19, 20, 29):
                    cell.number_format = "#,##0.00"
            if first:
                team_start = row
            else:
                for col in [4, 5, 7, 8, 9, 10, 11, 12, 13]:
                    ws.merge_cells(start_row=team_start, end_row=row, start_column=col, end_column=col)
                    ws.cell(team_start, col).alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
            ws.cell(row, 26).number_format = "@"
            if r["missing"]:
                ws.cell(row, 25).fill = PatternFill("solid", fgColor="F8CBAD")
        net += subtotal
        plates += count
        row = ws.max_row + 1
        summary = [(13, count), (19, "Total"), (20, subtotal)]
        for column, value in summary + [(29, subtotal)]:
            ws.cell(row, column, value).font = Font(bold=True)
        ws.append([])
    for label, value in [("NET AMOUNT", net), ("NET PLATES", plates), ("AVERAGE", round(net / plates, 2) if plates else None)]:
        row = ws.max_row + 1
        ws.cell(row, 18, label).font = Font(bold=True)
        ws.cell(row, 20, value).font = Font(bold=True)
    row = ws.max_row + 2
    for column in (2, 5, 8, 12):
        ws.cell(row, column, "Approved by" if column == 12 else "Checked by").font = Font(bold=True)
        if column != 12:
            ws.cell(row + 1, column, "Account Dept.")
    ws.print_area = f"A1:V{ws.max_row}"


def _write(title, subtitle, groups, paid_from, remark, period):
    """groups: list of (comparison, rows). Work details sit left, bank details right, one row per payee."""
    from decimal import Decimal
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
    sheet.append(["Work details on the left, bank details on the right. After paying, fill PAID ON (yellow), "
                  "then upload this file in Wages > Paid wages to mark the rows paid. Do not change PAYEE ID."])
    sheet.append([])
    sheet.append(HEAD)
    top = sheet.max_row
    work_fill, bank_fill = PatternFill("solid", fgColor="E2EFDA"), PatternFill("solid", fgColor="DDEBF7")
    red = PatternFill("solid", fgColor="F8CBAD")
    for i, cell in enumerate(sheet[top], 1):
        cell.font = Font(bold=True)
        cell.alignment = Alignment(wrap_text=True, vertical="center")
        if HEAD[i - 1]:
            cell.fill = work_fill if i <= WORK_COLUMNS else bank_fill
    thin = Side(style="thin", color="BFBFBF")
    total, plates, teams, others, missing, n = Decimal(0), 0, 0, 0, 0, 0
    approvers = set()
    for c, items in groups:
        if c.get("approved_name"):
            approvers.add(c["approved_name"])
        for r in items:
            n += 1
            if r["first"]:
                teams, others = (teams + 1, others) if r["team_size"] > 1 else (teams, others + 1)
            plates += r["plates"]
            total += Decimal(str(r["amount"]))
            missing += 1 if r["missing"] else 0
            sheet.append([n, safe(r["pc"]), safe(r["staff"]), safe(r["team"]) if r["first"] else "", r["hm"], r["sl"], r["d"] or None,
                          r["units"] if r["first"] else None, r["rate"], r["amount"], r["period"], safe(r["ulb"]), "",
                          safe(r["staff"]), safe(r["holder"]) if not r["missing"] else "BANK DETAILS MISSING", r["relation"],
                          r["account"], r["ifsc"], safe(r["bank"]), r["amount"], safe(r["particulars"]), safe(r["ulb"]),
                          safe(r["paid_from_actual"] or paid_from), safe(remark or ""), r["ref"],
                          _short(r["paid_on"]) if r["paid_on"] else "", "PAID" if r["paid"] else "UNPAID", r["payee"], safe(merged(r["particulars"], r["ulb"], r["ref"], remark))])
            row = sheet.max_row
            sheet.cell(row, 17).number_format = "@"
            if not r["paid"]:
                sheet.cell(row, 26).fill = PatternFill("solid", fgColor="FFF2CC")
            for col in range(1, len(HEAD) + 1):
                if HEAD[col - 1]:
                    sheet.cell(row, col).border = Border(top=thin, bottom=thin, left=thin, right=thin)
            if r["missing"] or not r["bank"]:
                for col in (15, 17, 18, 19):
                    sheet.cell(row, col).fill = red
    amount = _num(total)
    sheet.append([])
    sheet.append(["", "", f"No. of teams: {teams}", "", "", "", "", "", "TOTAL", amount] + [""] * 9 + ["TOTAL", amount])
    for cell in sheet[sheet.max_row]:
        cell.font = Font(bold=True)
    sheet.append(["", "", f"No. of others: {others}"])
    sheet.append(["", "", f"Total plates: {plates}"])
    sheet.append(["", "", "Average per plate: " + (f"{(total / plates):.2f}" if plates else "-")])
    sheet.append(["", "", f"Payees: {n}" + (f" ({missing} missing bank details)" if missing else "")])
    sheet.append([])
    sheet.append(["", "", "Checked by: Account Dept.", "", "", "", "", "", "", "Approved by: " + ", ".join(sorted(approvers))])
    widths = [6, 16, 26, 26, 7, 7, 5, 10, 7, 10, 18, 20, 2, 26, 26, 10, 20, 13, 26, 10, 46, 20, 14, 14, 11, 11, 12, 9, 70]
    for i, w in enumerate(widths, 1):
        sheet.column_dimensions[get_column_letter(i)].width = w
    sheet.freeze_panes = sheet.cell(top + 1, 4)
    _final_wages(book, groups, period, paid_from, remark)
    out = BytesIO()
    book.save(out)
    return out.getvalue(), total, n


def bank_sheet(db, u, cid, paid_from="", remark=""):
    """Bank payment sheet for one approved wage sheet. Not a payment record."""
    finance(u)
    status = one(db, "SELECT status FROM wage_comparison WHERE id=?", (cid,))["status"]
    require(status == "Approved", "Approve the comparison before preparing its bank payment sheet.")
    c, items = _sheet_rows(db, u, cid, remark)
    require(items, "Use the linked wage claims for payment.")
    missing = [x["staff"] for x in items if x["missing"]]
    require(not missing, "Add bank details for: " + ", ".join(missing[:10]) + (" ..." if len(missing) > 10 else ""))
    raw, total, n = _write(f"{c['wage_type'].upper()} - BANK PAYMENT SHEET",
                           f"{c['ulb']} - {items[0]['period'] if items else ''} - WC-{cid:05d}",
                           [(c, items)], clean(paid_from, 60), clean(remark, 60) or c["wage_type"].upper(), items[0]["period"] if items else "")
    audit(db, u["id"], "Downloaded bank payment sheet", "wage_comparison", cid, f"{n} payees - Rs.{total}")
    return raw


def period_sheet(db, u, start, end, wage_type="", paid_from="", remark="", unpaid_only=True):
    """One bank payment sheet for every approved wage sheet whose work period lies within start..end.
    Payees still missing bank details are listed and highlighted, so nothing is silently left out."""
    from database import day
    finance(u)
    start, end = day(start), day(end)
    require(start <= end, "Check the dates.")
    sql = "SELECT id FROM wage_comparison WHERE status='Approved' AND period_from>=? AND period_to<=?"
    args = [start, end]
    if wage_type:
        sql += " AND wage_type=?"
        args.append(clean(wage_type, 40))
    ids = [r["id"] for r in rows(db, sql + " ORDER BY ulb,id", args)]
    import wage_registers as wr
    extra = wr.wage_sheet_group(db, u, start, end, unpaid_only) if wage_type in ("", "Regular wages") else None
    require(ids or extra, "No approved wage sheets have a work period inside these dates.")
    groups = [_sheet_rows(db, u, i, remark) for i in ids]
    groups = [g for g in groups if g[1]]
    require(groups or extra, "Use the linked wage claims for payment.")
    if unpaid_only:
        groups = [(c, [r for r in items if not r["paid"]]) for c, items in groups]
        groups = [g for g in groups if g[1]]
        require(groups or extra, "Every payee in these approved wage sheets is already marked paid.")
    groups.sort(key=lambda g: (((g[1][0]["pc"] if g[1] else "") or "~").casefold(), g[0]["ulb"]))
    if extra:
        groups.append(extra)
    raw, total, n = _write(f"{(wage_type or 'Wages').upper()} - BANK PAYMENT SHEET",
                           f"{_short(start)} to {_short(end)} - {len(ids)} approved wage sheet(s)" + (f" + {len(extra[1])} back-dated plates entr{'y' if len(extra[1]) == 1 else 'ies'}" if extra else ""), groups,
                           clean(paid_from, 60), clean(remark, 60) or (wage_type or "WAGES").upper(), f"{_short(start)} to {_short(end)}")
    for i in ids:
        audit(db, u["id"], "Downloaded bank payment sheet", "wage_comparison", i, f"Combined sheet {start}..{end}")
    return raw


def employees(db, u, source="", ulb="", search="", limit=60):
    """Known employees to pick from instead of typing: Scanify employee list, FE work records and
    payees on wage sheets. Each comes with its code and ULB so the form fills itself."""
    finance(u)
    source = clean(source, 40)
    ulb_key = clean(ulb, 120).casefold()
    q = clean(search, 100).casefold()
    out, seen = [], set()

    def add(name, code, place, kind):
        name = clean(name, 200)
        code = str(code or "")
        if code.startswith("["):  # FE rows keep [emp_code, emp_type]
            try:
                code = str((__import__("json").loads(code) or [""])[0] or "")
            except ValueError:
                pass
        if not name:
            return
        if ulb_key and ulb_key not in (place or "").casefold():
            return
        if q and q not in name.casefold() and q not in str(code or "").casefold():
            return
        key = (name.casefold(), str(code or ""), (place or "").casefold(), kind)
        if key not in seen:
            seen.add(key)
            out.append(dict(name=name, code=str(code or ""), ulb=place or "", source=kind))

    if source in ("", "Scanify", "FE"):
        from scanify import worker_type
        workers = rows(db, "SELECT e.name,e.qr_emp_id code,coalesce(nullif(u.local_ulb,''),u.name,e.app_id) ulb FROM scanify_employee e "
                           "LEFT JOIN scanify_ulb u ON u.app_id=e.app_id WHERE e.missing_since IS NULL "
                           "UNION SELECT p.emp_name,p.qr_emp_id,coalesce(nullif(u.local_ulb,''),u.name,s.app_id) FROM scanify_property_count p "
                           "JOIN scanify_snapshot s ON s.id=p.snapshot LEFT JOIN scanify_ulb u ON u.app_id=s.app_id WHERE s.status='Current'")
        for r in workers:
            kind = "FE" if worker_type(r["name"]) == "FE" else "Scanify"
            if source in ("", kind):
                add(r["name"], r["code"], r["ulb"], kind)
    if source in ("", "Field supervisor"):
        for r in rows(db, "SELECT name,code,ulb FROM fs_supervisor WHERE archived IS NULL ORDER BY name COLLATE NOCASE"):
            add(r["name"], r["code"], r["ulb"], "Field supervisor")
    # Payees on earlier wage sheets: FE sheets count as FE, regular sheets as Scanify.
    for r in rows(db, "SELECT DISTINCT y.name,coalesce(nullif(l.book_ref,''),l.qr_emp_id,'') code,c.ulb,c.wage_type FROM wage_comparison_payee y "
                      "JOIN wage_comparison_line l ON l.id=y.line JOIN wage_comparison c ON c.id=l.comparison ORDER BY y.name COLLATE NOCASE"):
        kind = "FE" if r["wage_type"] == "FE wages" else "Scanify"
        if source in ("", kind):
            add(r["name"], r["code"], r["ulb"], kind)
    saved = rows(db, "SELECT lower(employee_name) n,emp_code FROM beneficiary WHERE archived IS NULL")
    names = {s["n"] for s in saved}
    codes = {s["emp_code"] for s in saved if s["emp_code"]}
    for e in out:
        e["has_bank"] = bool(e["name"].casefold() in names or (e["code"] and e["code"] in codes))
    out.sort(key=lambda e: (not (q and e["name"].casefold().startswith(q)), e["name"].casefold()))
    return out[:limit]


def ulbs(db, u):
    finance(u)
    found = rows(db, "SELECT DISTINCT name FROM (SELECT coalesce(nullif(local_ulb,''),name) name FROM scanify_ulb WHERE relevant=1 "
                     "UNION SELECT ulb_name FROM scanify_fe_work UNION SELECT ulb FROM wage_comparison UNION SELECT ulb FROM beneficiary WHERE ulb!='') "
                     "WHERE name IS NOT NULL AND name!='' ORDER BY name COLLATE NOCASE")
    return [r["name"] for r in found]


def _links(db, bid):
    checks = [("wage sheet payee", "SELECT count(*) FROM wage_comparison_payee WHERE beneficiary=?"),
              ("wage claim", "SELECT count(*) FROM claim WHERE beneficiary=?"),
              ("payment", "SELECT count(*) FROM payment WHERE beneficiary=?"),
              ("verified mapping", "SELECT count(*) FROM mapping WHERE beneficiary=?"),
              ("Scanify identity", "SELECT count(*) FROM scanify_identity WHERE beneficiary=?"),
              ("supervisor expense payee", "SELECT count(*) FROM fs_expense_sheet WHERE beneficiary=?"),
              ("supervisor expense payment", "SELECT count(*) FROM fs_payment WHERE beneficiary=?"),
              ("back-dated plates payee", "SELECT count(*) FROM backdated_plates WHERE beneficiary=?")]
    return [f"{n} {label}{'s' if n > 1 else ''}" for label, sql in checks for n in [db.execute(sql, (bid,)).fetchone()[0]] if n]


def remove(db, u, bid):
    """Delete unused bank details. Details already used on a wage sheet, claim or payment are archived
    instead: hidden from the pickers, but kept so earlier sheets still show the account they used."""
    finance(u)
    b = one(db, "SELECT * FROM beneficiary WHERE id=?", (bid,))
    links = _links(db, bid)
    label = f"{b['name']} ····{(b['account_no'] or '')[-4:]} {b['ifsc'] or ''}"
    if links:
        require(not b["archived"], "These bank details are already archived.")
        db.execute("UPDATE beneficiary SET archived=?,modified=? WHERE id=?", (now(), now(), bid))
        audit(db, u["id"], "Archived bank details", "beneficiary", bid, f"{label}; kept because used on {', '.join(links)}")
        return dict(deleted=False, archived=True, used_on=links)
    db.execute("DELETE FROM beneficiary WHERE id=?", (bid,))
    audit(db, u["id"], "Deleted bank details", "beneficiary", bid, label)
    return dict(deleted=True, archived=False, used_on=[])


def restore(db, u, bid):
    finance(u)
    b = one(db, "SELECT * FROM beneficiary WHERE id=?", (bid,))
    require(b["archived"], "These bank details are not archived.")
    db.execute("UPDATE beneficiary SET archived=NULL,modified=? WHERE id=?", (now(), bid))
    audit(db, u["id"], "Restored bank details", "beneficiary", bid, b["name"])
    return bid
