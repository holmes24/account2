"""QR register. Company payments credit the line. Advance spending only identifies use of money already adjusted."""
import json
from decimal import Decimal

from database import amount, clean, day, fmt, insert, now, one, require, rows
import supervisor_expenses as se
import supervisor_settlement as ss

SCHEMA = """
CREATE TABLE IF NOT EXISTS fs_qr_entry(
 id INTEGER PRIMARY KEY AUTOINCREMENT, token TEXT UNIQUE NOT NULL,
 line INTEGER NOT NULL REFERENCES fs_expense_line(id), category TEXT NOT NULL,
 amount TEXT NOT NULL, advance INTEGER REFERENCES fs_advance(id),
 bank TEXT NOT NULL, beneficiary TEXT NOT NULL, author INTEGER REFERENCES person, created TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS ix_qr_line ON fs_qr_entry(line);
CREATE INDEX IF NOT EXISTS ix_qr_advance ON fs_qr_entry(advance);
"""


def entries(db, u):
    se.reader(u)
    payments, available, used, direct = [], [], {}, {}
    for row in rows(db, "SELECT * FROM fs_qr_entry ORDER BY id DESC"):
        key = (row["line"], row["category"])
        if row["advance"]:
            used[row["advance"]] = used.get(row["advance"], Decimal(0)) + Decimal(row["amount"])
        else:
            direct[key] = direct.get(key, Decimal(0)) + Decimal(row["amount"])
        payments.append(row)
    lines = {}
    for line in rows(db, """SELECT l.id,l.sheet,l.date,l.description,l.amounts,l.details,l.payment_mode,
                            s.name,s.supervisor,s.ulb,s.status,s.version FROM fs_expense_line l
                            JOIN fs_expense_sheet s ON s.id=l.sheet ORDER BY l.date DESC,l.id DESC"""):
        details = json.loads(line.pop("details") or "{}")
        amounts = json.loads(line.pop("amounts"))
        whole = se.company_paid(line.pop("payment_mode"))
        lines[line["id"]] = line
        for head, value in amounts.items():
            paid = Decimal(value if whole else details.get("category_qr", {}).get(head, "0"))
            old = paid - direct.get((line["id"], head), 0)
            if old > 0:
                payments.append(dict(line=line["id"], category=head, amount=fmt(old), advance=None))
            if line["status"] == "Draft" and not whole:
                available.append(dict(line, category=head, claimed=value, paid=fmt(paid)))
    for item in payments:
        line = lines[item["line"]]
        item.update({k:v for k,v in line.items() if k != "id"})
    for item in rows(db, """SELECT j.date,j.sheet,j.amount,j.reference description,e.supervisor,e.name,e.ulb,e.status
                           FROM fs_adjust j JOIN fs_expense_sheet e ON e.id=j.sheet WHERE j.kind='qr'"""):
        payments.append(dict(item, category="Sheet adjustment"))
    advances = rows(db, """SELECT id,supervisor,date,amount,note,paid_from FROM fs_advance
                           WHERE kind='Advance for QR payments' AND cancelled IS NULL ORDER BY date DESC""")
    for a in advances:
        returned = sum(Decimal(x[0]) for x in db.execute("SELECT amount FROM fs_advance_back WHERE advance=?", (a["id"],)))
        a["left"] = fmt(Decimal(a["amount"]) - returned - used.get(a["id"], 0))
    drafts = rows(db, "SELECT id,supervisor,ulb,period_start,period_end,version FROM fs_expense_sheet WHERE status='Draft'")
    return dict(items=sorted(payments, key=lambda x:x["date"], reverse=True), lines=available, drafts=drafts, advances=advances)


def check_line(db, line_id, line):
    allocated = {}
    for row in rows(db, "SELECT category,amount,advance FROM fs_qr_entry WHERE line=?", (line_id,)):
        key = (row["category"], bool(row["advance"]))
        allocated[key] = allocated.get(key, Decimal(0)) + Decimal(row["amount"])
    for (head, advance), total in allocated.items():
        paid = Decimal(line["details"].get("category_qr", {}).get(head, 0))
        capacity = Decimal(line["amounts"].get(head, 0)) - paid if advance else paid
        require(not se.company_paid(line["payment_mode"]) and total <= capacity,
                f"Check linked QR payments under {head} before changing this line.")


def save(db, u, p):
    se.writer(u)
    token = clean(p.get("token"), 80)
    require(token, "Reload the QR form.")
    prior = db.execute("SELECT line FROM fs_qr_entry WHERE token=?", (token,)).fetchone()
    if prior:
        return dict(id=one(db, "SELECT sheet FROM fs_expense_line WHERE id=?", (prior[0],))["sheet"])
    sup = se._supervisor(db, int(p.get("supervisor") or 0))
    require(not sup["archived"], "Choose an active supervisor.")
    when, head = day(p.get("date")), clean(p.get("category"), 100)
    value = amount(p.get("amount"), positive=True)
    require(head in se.CATEGORIES, "Select an expense head.")
    aid = int(p.get("advance") or 0) or None
    require(bool(aid) == (p.get("funding") == "advance"), "Select a QR advance.")
    sid = int(p.get("sheet") or 0)
    lid = int(p.get("line") or 0)
    ulb = clean(p.get("ulb"), 200)
    require(ulb, "Choose a ULB.")
    if sid:
        sheet = se._sheet_row(db, sid)
        se.unlocked(sheet)
        require(sheet["supervisor"] == sup["id"] and sheet["ulb"] == ulb and sheet["period_start"] <= when <= sheet["period_end"], "Check the supervisor, ULB and sheet dates.")
        require(sheet["version"] == p.get("version"), "The sheet changed. Refresh the QR register.")
    else:
        require(not lid, "Select the matching sheet.")
        start, end = se._period(p)
        require(not se.find_sheet(db, u, sup["id"], start, end), "This period already has a sheet. Refresh and choose its draft.")
    if not lid:
        expense = dict(date=when, description=clean(p.get("description"), 500) or head, amounts={head:fmt(value)})
        result = se.add_bill(db, u, dict(supervisor=sup["id"], into_sheet=sid, period_start=when if sid else p["period_start"],
                                         period_end=when if sid else p["period_end"], lines=[expense]))
        if not sid:
            db.execute("UPDATE fs_expense_sheet SET ulb=? WHERE id=?", (ulb, result["id"]))
        sid = result["id"]
        lid = db.execute("SELECT max(id) FROM fs_expense_line WHERE sheet=?", (sid,)).fetchone()[0]
    line = one(db, "SELECT * FROM fs_expense_line WHERE id=? AND sheet=? AND date=?", (lid,sid,when))
    details = line["details"] = json.loads(line["details"])
    line["amounts"] = json.loads(line["amounts"])
    require(head in line["amounts"] and not se.company_paid(line["payment_mode"]), "Choose a matching unpaid expense head.")
    if aid:
        advance = one(db, "SELECT * FROM fs_advance WHERE id=?", (aid,))
        require(advance["supervisor"] == sup["id"] and advance["kind"] == "Advance for QR payments" and not advance["cancelled"] and advance["date"] <= when, "Choose a QR advance issued to this supervisor by the payment date.")
        spent_total = sum(Decimal(x[0]) for x in db.execute("SELECT amount FROM fs_qr_entry WHERE advance=?", (aid,)))
        returned = sum(Decimal(x[0]) for x in db.execute("SELECT amount FROM fs_advance_back WHERE advance=?", (aid,)))
        require(spent_total + returned + value <= Decimal(advance["amount"]), "This payment exceeds the unspent QR advance.")
        matched = sum(Decimal(x[0]) for x in db.execute("SELECT amount FROM fs_adjust WHERE sheet=? AND advance=?", (sid,aid)))
        spent = sum(Decimal(x[0]) for x in db.execute("SELECT q.amount FROM fs_qr_entry q JOIN fs_expense_line l ON l.id=q.line WHERE l.sheet=? AND q.advance=?", (sid,aid)))
        require(matched >= spent + value, f"Only ₹{fmt(matched-spent)} of this advance is available on this sheet. Match the advance under Supervisor expenses first.")
    else:
        qr = details.setdefault("category_qr", {})
        qr[head] = fmt(Decimal(qr.get(head, 0)) + value)
        se._line(line, (when, when))
        db.execute("UPDATE fs_expense_line SET details=? WHERE id=?", (json.dumps(details),lid))
    insert(db, "fs_qr_entry", token=token, line=lid, category=head, amount=fmt(value), advance=aid,
           bank=clean(p.get("bank"),200), beneficiary=clean(p.get("beneficiary"),200), author=u["id"], created=now())
    check_line(db, lid, line)
    return ss._bump_history(db,u,sid,"QR advance spent" if aid else "Company QR paid",f"{when} · {head} ₹{fmt(value)} · line {lid}")


def undo(db, u, qid):
    se.writer(u)
    row = one(db, "SELECT q.*,l.sheet,l.details FROM fs_qr_entry q JOIN fs_expense_line l ON l.id=q.line WHERE q.id=?", (qid,))
    se.unlocked(se._sheet_row(db,row["sheet"]))
    if not row["advance"]:
        details = json.loads(row["details"])
        qr = details["category_qr"]
        head = row["category"]
        qr[head] = fmt(Decimal(qr[head]) - Decimal(row["amount"]))
        if not Decimal(qr[head]):
            del qr[head]
        db.execute("UPDATE fs_expense_line SET details=? WHERE id=?", (json.dumps(details),row["line"]))
    db.execute("DELETE FROM fs_qr_entry WHERE id=?", (qid,))
    return ss._bump_history(db,u,row["sheet"],"QR link removed",f"Entry {qid} · {row['category']} ₹{row['amount']} · line {row['line']}")
