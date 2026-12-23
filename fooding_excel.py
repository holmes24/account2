"""Excel files of the weekly fooding advance: the list to sign, the bank payment sheet, and reading the office's own list.

Amounts are always worked out from days x rate. The formulas in the office's file are sometimes wrong
(for example breakfast minus lunch), so the totals written there are never used.
"""
import re
from datetime import date
from decimal import Decimal, InvalidOperation
from difflib import SequenceMatcher
from io import BytesIO

from accounts import finance
from database import audit, clean, fmt, insert, now, one, require, rows
from weekly_fooding import (MEALS, coordinator_id, coordinators, dec, get, has_bank, inr, key, monday, new_item, people,
                            rates_text, span, touch, week, work_out)

MAX_FILE = 10 * 1024 * 1024


def _safe(v):
    return "'" + v if isinstance(v, str) and v.lstrip().startswith(("=", "+", "-", "@")) else v


def _num(v):
    v = dec(v)
    return int(v) if v == v.to_integral_value() else float(v)


def _short(d):
    return f"{d[8:10]}.{d[5:7]}.{d[2:4]}"


def _bytes(book):
    out = BytesIO()
    book.save(out)
    return out.getvalue()


LIST_HEAD = ["Unit", "ULB/PLACE", "NAME", "Co-ordinator", "Accounts", "Co-ordinator's decision", "No.of Days", "Rate", "Breakfast", "No.of Days", "Rate", "Lunch",
             "No.of Days", "Rate", "Dinner", "Current Week Total", "Less: last leave", "Less: other", "Payable Total", "Details"]


def list_xlsx(db, u, start):
    """The office's own fooding list, ready for the coordinators' and the Authorised Signatory's signatures."""
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
    from openpyxl.utils import get_column_letter
    finance(u)
    w = week(db, u, start)
    items = [x for x in w["items"] if x["status"] != "Cancelled"]
    require(items, "This week has no fooding list yet.")
    book = Workbook()
    s = book.active
    s.title = "Fooding list"
    s["A1"], s["A2"] = "Fooding List [ Field Supervisor & Staff ]", f"For the period :   {_short(w['week_start'])} to {_short(w['week_end'])}"
    s["A1"].font, s["A2"].font = Font(bold=True, size=14), Font(bold=True)
    s.append(LIST_HEAD)
    line = Border(*[Side(style="thin", color="999999")] * 4)
    tint, grey = PatternFill("solid", fgColor="DDEBF7"), PatternFill("solid", fgColor="EDEDED")
    for c in s[3]:
        c.font, c.fill, c.border = Font(bold=True), tint, line
        c.alignment = Alignment(wrap_text=True, horizontal="center", vertical="center")

    def put(x):
        notes = (x["details"], f"Leave: {x['leave_text']}" if x["leave_text"] else "", x["hold_note"] if x["hold"] else "", x["decision_note"] if x["decision"] == "Hold" else "")
        s.append([_safe(x["unit"]), _safe(x["ulb"]), _safe(x["name"]), _safe(x["pcs_name"]), "Hold" if x["hold"] else "OK", x["decision"] or "Waiting",
                  *[v for m in MEALS for v in (x[m + "_days"], _num(x[m]), _num(dec(x[m]) * x[m + "_days"]))],
                  _num(x["gross"]), _num(x["leave_cut"]), _num(x["other_cut"]), _num(x["payable"]), _safe(". ".join(t for t in notes if t))])
        for c in s[s.max_row]:
            c.border, c.alignment = line, Alignment(wrap_text=c.column == len(LIST_HEAD), vertical="center")

    held = [x for x in items if x["status"].startswith("Held")]
    good = [x for x in items if not x["status"].startswith("Held")]
    for x in good:
        put(x)
    add = lambda f: _num(sum((f(x) for x in good), Decimal(0)))
    meal = {m: add(lambda x, m=m: dec(x[m]) * x[m + "_days"]) for m in MEALS}
    s.append(["", "", f"Total : {people(len(good))}", "", "", "", "", "", meal["breakfast"], "", "", meal["lunch"], "", "", meal["dinner"],
              *[add(lambda x, k=k: dec(x[k])) for k in ("gross", "leave_cut", "other_cut", "payable")], ""])
    for c in s[s.max_row]:
        c.font, c.border = Font(bold=True), line
    if held:
        s.append([])
        s.append(["On hold (not in the total)"])
        s[s.max_row][0].font = Font(bold=True)
        for x in held:
            put(x)
            for c in s[s.max_row]:
                c.fill = grey
    s.append([])
    s.append(["", "", f"Approval as on {date.today():%d.%m.%y}"])
    s[s.max_row][2].font = Font(bold=True)
    s.append(["", "", "Name of the Co-ordinator", "Sign."])
    for c in s[s.max_row][2:4]:
        c.font, c.border = Font(bold=True), line
    for name in sorted({x["pcs_name"] for x in items if x["pcs_name"]}):
        s.append(["", "", _safe(name), ""])
        s.row_dimensions[s.max_row].height = 26
        for c in s[s.max_row][2:4]:
            c.border = line
    s.cell(s.max_row, 9, "Authorised Signature").font = Font(bold=True)
    for i, width in enumerate([9, 16, 30, 24, 10, 13, 7, 7, 10, 7, 7, 10, 7, 7, 10, 12, 10, 10, 12, 60], 1):
        s.column_dimensions[get_column_letter(i)].width = width
    s.freeze_panes = "D4"
    s.page_setup.orientation, s.page_setup.paperSize, s.page_setup.fitToWidth, s.page_setup.fitToHeight = "landscape", 9, 1, 0
    s.sheet_properties.pageSetUpPr.fitToPage = True
    audit(db, u["id"], "Downloaded fooding list to sign", "fooding_week", None, span(w["week_start"], w["week_end"]))
    return _bytes(book), f"Fooding-list-{w['week_start']}.xlsx"


BANK_HEAD = ["Sr.No.", "Staff name", "ULB / place", "Co-ordinator", "Account holder name", "Account number", "IFSC", "Bank name", "Amount", "Narration",
             "Paid from", "UTR / reference", "Paid on"]


def bank_xlsx(db, u, start, paid_from=""):
    """Everyone approved for payment and not yet paid, with one narration line each."""
    from bank_details import merged
    from openpyxl import Workbook
    from openpyxl.styles import Border, Font, PatternFill, Side
    from openpyxl.utils import get_column_letter
    finance(u)
    w = week(db, u, start)
    items = [get(db, x["id"]) for x in w["items"] if x["status"] == "Approved for payment"]
    require(items, "Nobody on this week's list is waiting for payment. The Signatory approves the list first.")
    book = Workbook()
    s = book.active
    s.title = "Bank payment"
    s["A1"], s["A2"] = "WEEKLY FOODING ADVANCE - BANK PAYMENT SHEET", f"{span(w['week_start'], w['week_end'])} - {people(len(items))}"
    s["A3"] = "Pay these at the bank, then record the UTR in FieldLedger: Fooding, Weekly list, Record payment."
    s["A1"].font = Font(bold=True, size=14)
    s.append([])
    s.append(BANK_HEAD)
    line = Border(*[Side(style="thin", color="999999")] * 4)
    red, tint, yellow = (PatternFill("solid", fgColor=c) for c in ("F8CBAD", "DDEBF7", "FFF2CC"))
    for c in s[5]:
        c.font, c.fill, c.border = Font(bold=True), tint, line
    total = Decimal(0)
    for n, x in enumerate(items, 1):
        ok = has_bank(x)
        s.append([n, _safe(x["name"]), _safe(x["ulb"]), _safe(x["pcs_name"]), *([_safe(x["holder"]), x["account_no"], x["ifsc"], _safe(x["bank"])] if ok else ["BANK DETAILS MISSING", "", "", ""]),
                  _num(x["payable"]), _safe(merged("WEEKLY FOODING ADVANCE", x["name"], x["ulb"], f"{_short(x['week_start'])} TO {_short(x['week_end'])}")), _safe(clean(paid_from, 60)), "", ""])
        r = s.max_row
        s.cell(r, 6).number_format = "@"
        for c in s[r]:
            c.border = line
            if c.column in (12, 13):
                c.fill = yellow
            if not ok and c.column in (5, 6, 7, 8):
                c.fill = red
        total += dec(x["payable"])
    s.append(["", "", "", "", "", "", "", "TOTAL", _num(total)])
    for c in s[s.max_row]:
        c.font = Font(bold=True)
    s.append([])
    s.append(["", "Checked by: Account Dept.", "", "", "Authorised Signature"])
    for i, width in enumerate([7, 28, 18, 22, 28, 22, 14, 24, 11, 70, 16, 22, 12], 1):
        s.column_dimensions[get_column_letter(i)].width = width
    s.freeze_panes = "C6"
    audit(db, u["id"], "Downloaded fooding bank sheet", "fooding_week", None, f"{span(w['week_start'], w['week_end'])}: {people(len(items))}, {inr(total)}")
    return _bytes(book), f"Fooding-bank-payment-{w['week_start']}.xlsx"


# ---------------------------------------------------------------- reading the office's list

def _columns(values):
    """The heading row, and where each thing is. The three day and rate columns come in the order breakfast, lunch, dinner."""
    for r in range(1, min(values.max_row, 40) + 1):
        heads = [(c, key(values.cell(r, c).value)) for c in range(1, min(values.max_column, 60) + 1)]
        days = [c for c, h in heads if h.startswith("no of days")]
        if not any(h == "name" for _, h in heads) or len(days) < 3:
            continue
        rate = [c for c, h in heads if h == "rate"]
        require(len(rate) >= 3, "This list needs a Rate column for breakfast, lunch and dinner.")
        find = lambda *words: next((c for c, h in heads if any(h.startswith(w) for w in words)), 0)
        out = {m: (days[i], rate[i], next((c for c, h in heads if h == m), rate[i] + 1)) for i, m in enumerate(MEALS)}
        return r, dict(out, name=find("name"), unit=find("unit"), ulb=find("ulb"), pcs=find("co ordinator", "coordinator"), hold=find("approved hold", "approve"),
                       cut=find("deduction"), details=find("details", "remark"))
    raise ValueError("This does not look like the fooding list. It needs the headings NAME, No.of Days, Rate, Breakfast, Lunch and Dinner.")


def _period(values, top):
    for r in range(1, top):
        for c in range(1, min(values.max_column, 30) + 1):
            m = re.search(r"(\d{1,2})[./-](\d{1,2})[./-](\d{2,4})\s*(?:to|-)\s*\d{1,2}[./-]\d{1,2}[./-]\d{2,4}", str(values.cell(r, c).value or ""), re.I)
            if m:
                try:
                    return date(int(m[3]) + (2000 if len(m[3]) == 2 else 0), int(m[2]), int(m[1])).isoformat()
                except ValueError:
                    pass
    return ""


def read_list(raw):
    from openpyxl import load_workbook
    from openpyxl.utils import get_column_letter
    require(0 < len(raw) <= MAX_FILE, "Choose an Excel file under 10 MB.")
    try:
        formulas, values = load_workbook(BytesIO(raw)).active, load_workbook(BytesIO(raw), data_only=True).active
    except Exception as e:
        raise ValueError("This file could not be opened. Upload the fooding list as an Excel .xlsx file.") from e
    top, col = _columns(values)
    text = lambda r, c: clean(str(values.cell(r, c).value if values.cell(r, c).value is not None else ""), 500) if c else ""
    out = []
    for r in range(top + 1, min(values.max_row, top + 1000) + 1):
        label = key(" ".join(text(r, c) for c in range(1, 8)))
        if label.startswith("total") or "approval as on" in label or "name of the co ordinator" in label:
            break
        name = " ".join(text(r, col["name"]).split())
        if not name:
            continue
        x = dict(row=r, name=name, unit=text(r, col["unit"]), ulb=text(r, col["ulb"]), pcs_name=" ".join(text(r, col["pcs"]).split()),
                 hold="hold" in text(r, col["hold"]).casefold(), details=text(r, col["details"]), problems=[], warnings=[])
        first = col["breakfast"][0]
        for m in MEALS:
            day_col, rate_col, amount_col = col[m]
            days, formula = values.cell(r, day_col).value, formulas.cell(r, amount_col).value
            # Some rows work out lunch and dinner from the breakfast days and leave their own days blank.
            if days in (None, "") and isinstance(formula, str) and re.search(rf"\b{get_column_letter(first)}{r}\b", formula):
                days = values.cell(r, first).value
            own = formulas.cell(r, day_col).value
            if days in (None, "") and isinstance(own, str) and own.startswith("="):
                # A formula whose answer was never saved in the file: never read it as 0 days.
                if re.fullmatch(rf"=\+?\$?{get_column_letter(first)}\$?{r}", own.replace(" ", ""), re.I):
                    days = values.cell(r, first).value
                else:
                    x["problems"].append(f"{m.capitalize()} days is a formula without a saved answer. Open the file in Excel, save it and upload it again")
            for field, value, limit in ((m + "_days", days, 7), (m, values.cell(r, rate_col).value, 2000)):
                try:
                    n = dec(value)
                    if not n.is_finite() or not 0 <= n <= limit or (limit == 7 and n != n.to_integral_value()):
                        raise InvalidOperation
                except InvalidOperation:
                    x["problems"].append(f"{m.capitalize()} {'days' if limit == 7 else 'rate'} “{value}” cannot be used")
                    n = Decimal(0)
                x[field] = int(n) if limit == 7 else fmt(n)
        try:
            cut = dec(values.cell(r, col["cut"]).value) if col["cut"] else Decimal(0)
            require(cut.is_finite() and cut >= 0, "")
        except (InvalidOperation, ValueError):
            x["problems"].append("The deduction cannot be read")
            cut = Decimal(0)
        x["cut"] = fmt(cut)
        out.append(x)
    require(out, "No names were found under the headings of this list.")
    return _period(values, top), out


def _alike(a, b):
    return SequenceMatcher(None, key(a), key(b)).ratio()


def upload(db, u, raw, week_start="", commit=False):
    """Read the list, say what will happen to each row, and save the good rows as draft when asked."""
    finance(u)
    in_file, found = read_list(raw)
    require(week_start or in_file, "The dates are not written on this list. Choose the week first.")
    start, end = monday(week_start or in_file)
    staff, known = rows(db, "SELECT * FROM fooding_staff"), coordinators(db)
    used, saved, total = set(), 0, Decimal(0)
    for x in found:
        gross = sum((dec(x[m]) * x[m + "_days"] for m in MEALS), Decimal(0))
        per_day = sum((dec(x[m]) for m in MEALS), Decimal(0))
        said = re.search(r"(\d{2,4})\s*Rs?\b", x["details"], re.I)
        x["mismatch"] = bool(said and Decimal(said[1]) != per_day)
        if x["mismatch"]:
            x["warnings"].append(f"Rates add up to {inr(per_day)} a day, but the remark says {inr(said[1])}")
        same = [s for s in staff if key(s["name"]) == key(x["name"])]
        s = same[0] if len(same) == 1 else next((s for s in same if key(s["ulb"]) == key(x["ulb"])), None)
        if s and s["archived"]:
            x["warnings"].append("Was taken off the staff list earlier and will be put back")
        if s and gross and any(dec(s[m]) != dec(x[m]) for m in MEALS if x[m + "_days"]):
            x["warnings"].append(f"Staff list has {rates_text(s)}. This week uses the rates in the file")
        if not s:
            near = next((o["name"] for o in staff if _alike(o["name"], x["name"]) >= .88), "")
            if near:
                x["warnings"].append(f"Similar to {near}, who is already on the list. Check it is not the same person")
        pcs = next((c for c in known if key(c["name"]) == key(x["pcs_name"])), None)
        if not pcs and x["pcs_name"]:
            pcs = max(known, key=lambda c: _alike(c["name"], x["pcs_name"]), default=None)
            if pcs and _alike(pcs["name"], x["pcs_name"]) >= .85:
                x["warnings"].append(f"Coordinator “{x['pcs_name']}” read as {pcs['name']}")
            else:
                pcs = None
                x["warnings"].append(f"Coordinator {x['pcs_name']} is new and will be added")
        ident = s["id"] if s else (key(x["name"]), key(x["ulb"]))
        if ident in used:
            x["problems"].append("This name is on the list twice. Only the first row is used")
        used.add(ident)
        item = db.execute("SELECT * FROM fooding_item WHERE staff=? AND week_start=?", (s["id"], start)).fetchone() if s else None
        if item and item["cancelled"]:
            x["problems"].append("Cancelled for this week in FieldLedger")
        elif item and item["stage"] != "Draft":
            x["problems"].append("Already sent to the coordinator for this week, so the file does not change it")
        elif item:
            x["warnings"].append("Already on this week's draft. The file replaces the days and rates")
        if not (x["pcs_name"] or s and s["pcs"]):
            x["problems"].append("No coordinator is written")
        if not (x["ulb"] or s):
            x["problems"].append("No ULB is written")
        if gross and dec(x["cut"]) > gross:
            x["problems"].append("The deduction is more than the week's fooding")
        if any(x[m + "_days"] and not dec(x[m]) for m in MEALS):
            x["warnings"].append("A meal has days but no rate, so it counts as ₹0")
        x.update(person="On the list" if s else "New", coordinator=pcs["name"] if pcs else x["pcs_name"], gross=fmt(gross), per_day=fmt(per_day),
                 payable=fmt(max(gross - dec(x["cut"]), Decimal(0))), result="Not used" if x["problems"] else "No days" if not gross else "Hold" if x["hold"] else "Ready")
        if x["result"] in {"Ready", "Hold"}:
            saved += 1
            total += dec(x["payable"]) if x["result"] == "Ready" else 0
            if commit:
                _save_row(db, u, x, s, pcs, item, start, end)
    if commit:
        require(saved, "No row on this list can be saved.")
        audit(db, u["id"], "Uploaded fooding list", "fooding_week", None, f"{span(start, end)}: {people(saved)} saved as draft")
    counts = {k: sum(x["result"] == k for x in found) for k in ("Ready", "Hold", "No days", "Not used")}
    return dict(week_start=start, week_end=end, date_in_file=in_file, rows=found, save=saved, total=fmt(total), counts=counts, mismatches=sum(x["mismatch"] for x in found))


def _save_row(db, u, x, s, pcs, item, start, end):
    pid = pcs["id"] if pcs else coordinator_id(db, dict(pcs_name=x["pcs_name"])) or s["pcs"]
    if not s:
        sid = insert(db, "fooding_staff", name=x["name"], unit=x["unit"], ulb=x["ulb"], pcs=pid, created=now(), modified=now(), **{m: x[m] for m in MEALS})
        audit(db, u["id"], "Added to the fooding staff list", "fooding_staff", sid, f"{x['name']} · {x['ulb']} · {rates_text(x)} (from the uploaded list)")
        s = one(db, "SELECT * FROM fooding_staff WHERE id=?", (sid,))
    elif s["archived"]:
        db.execute("UPDATE fooding_staff SET archived=NULL,modified=? WHERE id=?", (now(), s["id"]))
    fields = dict(unit=x["unit"] or s["unit"], ulb=x["ulb"] or s["ulb"], pcs=pid, details=x["details"], hold=int(x["hold"]), other_cut="0",
                  hold_note="Marked Hold on the uploaded list" if x["hold"] else "", **{m: x[m] for m in MEALS}, **{m + "_days": x[m + "_days"] if dec(x[m]) else 0 for m in MEALS})
    if item:
        iid = item["id"]
        touch(db, iid, **fields)
        work_out(db, iid)
    else:
        iid = new_item(db, u, s, start, end, **fields)
    if dec(x["cut"]):
        # The deduction written on the file is the whole deduction: leave already taken off here is part of it, never extra.
        leave = dec(one(db, "SELECT leave_cut FROM fooding_item WHERE id=?", (iid,))["leave_cut"])
        touch(db, iid, other_cut=fmt(max(dec(x["cut"]) - leave, Decimal(0))))
        work_out(db, iid)
