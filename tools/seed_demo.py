"""Fill an EMPTY data folder with fictional demo records, through the normal API.

Usage (never point this at the real data folder):
    set FIELDLEDGER_DATA=C:\\path\\to\\empty-demo-folder
    .venv\\Scripts\\python.exe -B tools\\seed_demo.py

Every name, ULB, account number and reference here is made up. The script refuses to
run if FIELDLEDGER_DATA is unset, points at the app's own data folder, or already holds a database.
All dates follow today's date, so the demo always looks current. "Start demo.cmd" runs this by itself.
FIELDLEDGER_DEMO_FILES (optional) is a folder for the sample files used in the demo.
"""
import io
import os
import sys
from datetime import date, timedelta
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent
target = os.environ.get("FIELDLEDGER_DATA")
if not target:
    sys.exit("Set FIELDLEDGER_DATA to an empty demo folder first.")
if Path(target).resolve() == (HERE / "data").resolve():
    sys.exit("Refusing to seed the real data folder.")
if (Path(target) / "accounts.sqlite3").exists():
    sys.exit("That folder already has a database. Use an empty folder.")
sys.path.insert(0, str(HERE))

from fastapi.testclient import TestClient  # noqa: E402

from server import app  # noqa: E402

PASSWORD = "demo-only-password"

TODAY = date.today()
MONDAY = TODAY - timedelta(days=TODAY.weekday())
FILES = Path(os.environ.get("FIELDLEDGER_DEMO_FILES") or Path(target).parent / "Demo files")


def on(days, base=None):
    """A date near today (or near `base`), as text."""
    return ((base or TODAY) + timedelta(days=days)).isoformat()


def wk(n):
    """Monday and Sunday of the week n weeks from this one."""
    return on(7 * n, MONDAY), on(7 * n + 6, MONDAY)


def cycle(back):
    """The 1-10, 11-20 or 21-end expense period, `back` periods before this one."""
    d = TODAY
    for _ in range(back + 1):
        start = d.replace(day=1 if d.day <= 10 else 11 if d.day <= 20 else 21)
        end = (start + timedelta(days=9)) if start.day != 21 else (start.replace(day=28) + timedelta(days=4)).replace(day=1) - timedelta(days=1)
        d = start - timedelta(days=1)
    return start, end


def ok(r):
    if r.status_code >= 300:
        raise SystemExit(f"{r.request.method} {r.request.url} -> {r.status_code}: {r.text}")
    return r.json()


def login(name):
    c = TestClient(app)
    ok(c.post("/api/login", json=dict(login=name, password=PASSWORD)))
    return c


with TestClient(app) as sig:
    ok(sig.post("/api/setup", json=dict(name="Demo Signatory", login="signatory", password=PASSWORD)))
    put = lambda res, **p: ok(sig.post("/api/records/" + res, json=p))["id"]
    pcs = put("people", name="Rohan Kale (demo PC)", role="PCS", ulb="Demo Nagar Parishad", login="pc", password=PASSWORD)
    put("people", name="Asha Patil (demo Accounts)", role="Accounts", ulb="", login="accounts", password=PASSWORD)
    w = [put("people", name=n, role="FS", pcs=pcs, ulb="Demo Nagar Parishad") for n in ("Vikas More", "Sunita Jadhav", "Kiran Shinde", "Meena Pawar")]
    acct = login("accounts")
    pc = login("pc")
    doc = ok(acct.post("/api/upload", files={"file": ("demo-field-sheet.txt", b"Fictional field sheet used for the demo.")}))["files"][0]["id"]

    keys = ("h", "s", "l", "d", "m")

    def team(label, field, accounts, payees, rate="8"):
        return dict(label=label, role="Team" if len(payees) > 1 else "Worker", basis="Per plate", field=dict(zip(keys, field)),
                    accounts=dict(zip(keys, accounts)), rate_source="Demo rate card 2026",
                    payees=[dict(name=n, rate=rate, person=p) for n, p in payees])

    def sheet(ulb, start, end, lines, with_pc=False):
        body = dict(ulb=ulb, period_from=start, period_to=end, wage_type="Regular wages", accounts_doc=doc, lines=lines)
        if with_pc:
            body["pcs"] = pcs
        return ok(acct.post("/api/wage-comparisons", json=body))["id"]

    def version(cid):
        return ok(acct.get(f"/api/wage-comparisons/{cid}"))["version"]

    def check(kind, eid, upto=2):
        """First check by Accounts, second check by the Signatory (the office's two checks)."""
        for stage, client in (("First check", acct), ("Second check", sig))[:upto]:
            ok(client.post(f"/api/review/{kind}/{eid}/step", json=dict(stage=stage, note="Checked with the bills and field data")))

    def act(client, cid, action, note=""):
        if action in ("Approve", "Confirm"):
            check("wage", cid)
        ok(client.post(f"/api/wage-comparisons/{cid}/action", json=dict(action=action, version=version(cid), note=note)))

    # Wage sheets in every state.
    a = sheet("Demo Nagar Parishad", *wk(-6), [
        team("Team 1", (700, 50, 30, 4, 5), (710, 48, 31, 4, 5), [("Vikas More", w[0]), ("Sunita Jadhav", w[1])]),
        team("Team 2", (650, 60, 28, 2, 3), (650, 60, 28, 2, 3), [("Kiran Shinde", w[2]), ("Meena Pawar", w[3])], rate="7.50")])
    act(acct, a, "Submit")
    act(sig, a, "Approve", "Counts checked with the field book")
    b = sheet("Sample Nagar Panchayat", *wk(-4), [
        team("Team 3", (520, 40, 22, 0, 4), (515, 44, 22, 0, 4), [("Vikas More", w[0])]),
        team("Team 4", (480, 35, 18, 1, 2), (480, 35, 18, 1, 2), [("Sunita Jadhav", w[1])])])
    act(acct, b, "Submit")
    c = sheet("Demo Nagar Parishad", *wk(-3), [
        team("Team 1", (690, 52, 30, 3, 6), (688, 52, 30, 3, 6), [("Vikas More", w[0]), ("Sunita Jadhav", w[1])])], with_pc=True)
    act(acct, c, "Submit")
    act(pc, c, "Confirm", "Matches the supervisor book")
    sheet("Example Mahanagar Palika", *wk(-2), [
        team("Team 5", (300, 20, None, 0, 0), (305, 22, 10, 0, 0), [("Kiran Shinde", w[2])])])
    sheet("Demo Nagar Parishad", *wk(-1), [
        team("Team 2", (640, 58, 25, 2, 2), (642, 58, 25, 2, 2), [("Kiran Shinde", w[2]), ("Meena Pawar", w[3])], rate="7.50")])

    # Pay one payee of the approved sheet (bank details first).
    payees = ok(acct.get(f"/api/wage-comparisons/{a}"))["lines"][0]["payees"]
    bid = ok(acct.post("/api/bank-details", json=dict(name="Vikas More", account_no="000011112222", ifsc="DEMO0000001", bank="DEMO BANK",
                                                      employee_name="Vikas More", source="Scanify")))["id"]
    ok(acct.post(f"/api/wage-comparisons/payees/{payees[0]['id']}/bank", json=dict(beneficiary=bid)))
    ok(acct.post("/api/wage-payments", json=dict(paid_on=on(3, MONDAY - timedelta(days=35)), paid_from="DEMO BANK CURRENT", items=[dict(payee=payees[0]["id"], utr="DEMOUTR900001")])))

    # Expense limits, approved by the Signatory (these flag amounts; they never change them).
    for pid in ok(acct.post("/api/policies", json=dict(load_reference=True)))["ids"]:
        ok(sig.post(f"/api/policies/{pid}", json=dict(decision="Confirm", effective_from="2026-01-01", note="Demo approval")))

    # Field supervisor expense sheets.
    def fs(name, ulb, period, lines):
        """`lines`: (days after the period start, description, amounts, other details)."""
        start, end = period
        last = min(end, TODAY)
        rows = [dict(date=min(start + timedelta(days=n), last).isoformat(), description=text, amounts=amounts,
                     payment_mode=more.pop("mode", "Cash"), details=more) for n, text, amounts, more in lines]
        return ok(acct.post("/api/supervisor-expenses", json=dict(new_supervisor=dict(name=name, pc_name="Rohan Kale (demo PC)", ulb=ulb),
                                                                  period_start=start.isoformat(), period_end=end.isoformat(), lines=rows)))["id"]

    def send(sid):
        v = ok(acct.get(f"/api/supervisor-expenses/{sid}"))["version"]
        ok(acct.post(f"/api/supervisor-expenses/{sid}/action", json=dict(action="Submit", version=v)))

    def approve(sid):
        check("expense", sid)
        ok(acct.post(f"/api/review/expense/{sid}/step", json=dict(stage="Coordinator review", note="PC confirmed on call")))
        ok(sig.post(f"/api/supervisor-expenses/{sid}/action", json=dict(action="Approve", note="Bills seen")))

    s1 = fs("Prakash Gaikwad", "Demo Nagar Parishad", cycle(1), [
        (0, "Site visit, 40 km", {"Petrol": "84.80"}, dict(km="40", tracko_km="40")),
        (1, "Xerox of field sheets", {"Xerox": "340"}, {}),
        (2, "Bus stand to ward office", {"Auto": "120"}, dict(km="3", separate_auto=True)),
        (4, "Courier to head office", {"Courier": "180"}, {}),
        (6, "Lodge, one night", {"Hotel / Lodge": "900"}, {})])
    send(s1)
    s2 = fs("Neha Kulkarni", "Sample Nagar Panchayat", cycle(1), [
        (1, "Stationery for the team", {"Stationery": "420"}, {}),
        (3, "Xerox", {"Xerox": "150"}, {}),
        (5, "Petrol for ward visits", {"Petrol": "127.20"}, dict(km="60", tracko_km="60"))])
    send(s2)
    approve(s2)
    s4 = fs("Amol Deshmukh", "Example Mahanagar Palika", cycle(2), [
        (1, "Xerox of forms", {"Xerox": "260"}, {}),
        (2, "Room water can", {"Water can rent": "80"}, dict(qty="2")),
        (5, "Courier", {"Courier": "160"}, {})])
    # Company advances: one is waiting to be adjusted on the open sheet.
    who = {x["name"]: x for x in ok(acct.get("/api/supervisor-expenses/supervisors"))["items"]}
    sup = lambda name: who[name]["id"]
    ok(acct.post("/api/supervisor-expenses/advances", json=dict(supervisor=sup("Prakash Gaikwad"), date=on(-14), amount="1000", reference="DEMOADV900001")))
    ok(acct.post("/api/supervisor-expenses/advances", json=dict(supervisor=sup("Amol Deshmukh"), date=on(-20), amount="1500", reference="DEMOADV900002")))
    send(s4)
    approve(s4)
    # Sheet 1 is part-way through checking, with a remark waiting for an answer.
    check("expense", s1, upto=1)
    ok(sig.post(f"/api/review/expense/{s1}/remarks", json=dict(kind="Hold", row_ref="Auto", text="Hold the auto amount until the route is confirmed by the PC")))
    # This period: a sheet still being typed, with amounts above the limits so the checks can be shown.
    fs("Sagar Bhosale", "Example Mahanagar Palika", cycle(0), [
        (0, "Field visit, 50 km written, Tracko shows 42", {"Petrol": "106"}, dict(km="50", tracko_km="42")),
        (0, "Station to ward office", {"Auto": "150"}, dict(km="3", separate_auto=True)),
        (1, "Courier", {"Courier": "220"}, {}),
        (1, "Lodge, bill to come", {"Hotel / Lodge": "850"}, dict(bill_pending=True, bill_note="Lodge will send the bill"))])

    # Phone link: one supervisor has sent this period's expenses from the phone.
    path = ok(acct.post(f"/api/supervisor-links/{sup('Prakash Gaikwad')}", json=dict(action="create")))["path"] + "/api/"
    phone = TestClient(app)
    start, end = (x.isoformat() for x in cycle(0))
    fid = ok(phone.post(path + "forms", json=dict(kind="expense", period_start=start, period_end=end)))["id"]
    entry = lambda n, category, value, **more: dict(dict(id=f"e{n}", date=start, category=category, amount=value, description="", km="", paid="me", bill="none", photos=[]), **more)
    f = ok(phone.get(path + f"forms/{fid}"))
    f = ok(phone.post(path + f"forms/{fid}", json=dict(version=f["version"], data=dict(note="Please check", entries=[
        entry(1, "Xerox", "210"), entry(2, "Auto", "60", km="2"), entry(3, "Lunch", "100")]))))
    ok(phone.post(path + f"forms/{fid}/send", json=dict(version=f["version"])))

    # Weekly fooding: last week paid (with leave found later), this week at every step of the approval.
    def staff(name, ulb, b, l, d, n):
        account = put("beneficiaries", name=name, bank="DEMO BANK", ifsc="DEMO0000001", account_no=f"00005555{n:04d}")
        return ok(acct.post("/api/fooding-weeks/staff", json=dict(name=name, ulb=ulb, pcs=pcs, unit="DEMO", breakfast=b, lunch=l, dinner=d, beneficiary=account)))["id"]

    team_ = [staff(*x, n) for n, x in enumerate((
        ("Ganesh Pawar", "Demo Nagar Parishad", "50", "100", "100"), ("Kavita Salunkhe", "Demo Nagar Parishad", "50", "100", "100"),
        ("Imran Shaikh", "Sample Nagar Panchayat", "50", "80", "80"), ("Pooja Chavan", "Sample Nagar Panchayat", "50", "80", "80"),
        ("Rahul Thorat", "Example Mahanagar Palika", "50", "100", "100"), ("Anil Gavit", "Example Mahanagar Palika", "50", "100", "100"),
        ("Swati Mane", "Demo Nagar Parishad", "50", "80", "80"), ("Deepak Rane", "Sample Nagar Panchayat", "50", "100", "100")), 1)]

    def fooding(client, action, people, week, **more):
        items = [dict(id=x["id"], version=x["version"]) for x in ok(acct.get("/api/fooding-weeks", params=dict(start=week)))["items"] if x["person"] in people]
        ok(client.post("/api/fooding-weeks/action", json=dict(items=items, action=action, **more)))

    last, this = wk(-1)[0], wk(0)[0]
    ok(acct.post("/api/fooding-weeks/prepare", json=dict(week_start=last)))
    fooding(acct, "Submit", team_, last)
    fooding(pc, "Confirm", team_, last)
    fooding(sig, "Approve", team_, last)
    items = ok(acct.get("/api/fooding-weeks", params=dict(start=last)))["items"]
    ok(acct.post("/api/fooding-weeks/pay", json=dict(paid_on=last, paid_from="DEMO BANK CURRENT",
                                                     items=[dict(id=x["id"], version=x["version"], utr="DEMOUTR800001") for x in items])))
    of = {x["person"]: x["id"] for x in items}
    leave = lambda person, days, reason: ok(acct.post(f"/api/fooding-weeks/{of[person]}/leave", json=dict(reason=reason, days=days)))
    leave(team_[1], [dict(date=on(5, date.fromisoformat(last)), lunch=1, dinner=1)], "Half day leave, told by the PC")
    leave(team_[4], [dict(date=on(n, date.fromisoformat(last)), breakfast=1, lunch=1, dinner=1) for n in (3, 4)], "Went home for two days, told by the PC")
    ok(acct.post("/api/fooding-weeks/prepare", json=dict(week_start=this)))
    fooding(acct, "Submit", team_[:7], this)
    fooding(pc, "Confirm", team_[:5], this, note="Leave last week is correct")
    fooding(pc, "Coordinator hold", team_[5:6], this, note="On leave from Monday, will confirm the joining date")
    fooding(sig, "Approve", team_[:3], this)

    # Entry books, back-dated plates and holidays.
    for n in range(101, 107):
        ok(acct.post("/api/wage-registers/books", json=dict(ulb="Demo Nagar Parishad", staff="Vikas More", book_no=str(n), issued_on=on(-28))))
    books = ok(acct.get("/api/wage-registers/books?ulb=Demo Nagar Parishad"))["items"]
    for x, n in zip(books[:2], (-4, -3)):
        ok(acct.post(f"/api/wage-registers/books/{x['id']}", json=dict(action="received", received_on=on(8, date.fromisoformat(wk(n)[0])), period_from=wk(n)[0], period_to=wk(n)[1])))
    late = [ok(acct.post("/api/wage-registers/backdated", json=dict(ulb="Demo Nagar Parishad", worker=name, work_from=wk(-5)[0], work_to=on(2, date.fromisoformat(wk(-5)[0])),
                                                                    added_on=on(-7), plates=plates, rate="7.50", reason="Entry book came late")))["id"]
            for name, plates in (("Vikas More", "42"), ("Meena Pawar", "18"))]
    ok(sig.post(f"/api/wage-registers/backdated/{late[0]}", json=dict(action="approve")))
    ok(acct.post("/api/review/holidays", json=dict(day=f"{TODAY.year}-12-25", name="Christmas")))
    ok(acct.post("/api/review/holidays", json=dict(day=f"{TODAY.year + 1}-01-26", name="Republic Day")))
    ok(acct.post("/api/review/holidays", json=dict(person=team_[7], day=wk(1)[0], to=on(1, date.fromisoformat(wk(1)[0])))))

    # Scanify counts for one ULB, read from an Excel export (the demo never connects to Scanify).
    from openpyxl import Workbook  # noqa: E402

    from database import insert, now, transaction  # noqa: E402

    with transaction() as db:
        for app_id, name in (("9001", "Demo Nagar Parishad"), ("9002", "Sample Nagar Panchayat"), ("9003", "Example Mahanagar Palika")):
            insert(db, "scanify_ulb", app_id=app_id, name=name, local_ulb=name, relevant=1, first_seen=now(), last_seen=now(), created=now(), modified=now())
    FILES.mkdir(parents=True, exist_ok=True)

    def save(book, name):
        out = io.BytesIO()
        book.save(out)
        try:
            (FILES / name).write_bytes(out.getvalue())
        except PermissionError:
            print("Close", name, "in Excel, then start again to refresh it.")
        return out.getvalue()

    book = Workbook()
    ws = book.active
    ws.append(["Employee ID", "Employee Name", "House Count", "Street Count", "Liquid Count", "Dump Count", "Point Count",
               "Master Plate Count", "Street Master Plate Count", "Liquid Master Plate Count"])
    for row in ((501, "Vikas More", 355, 24, 16, 2, 3, 0, 0, 0), (502, "Sunita Jadhav", 355, 24, 15, 2, 2, 0, 0, 0),
                (503, "Kiran Shinde", 321, 29, 13, 1, 1, 0, 0, 0), (504, "Meena Pawar", 321, 29, 12, 1, 1, 0, 0, 0)):
        ws.append(row)
    raw = save(book, "Scanify counts sample.xlsx")
    counts = ok(acct.post("/api/upload", files={"file": ("Scanify counts sample.xlsx", raw)}))["files"][0]["id"]
    ok(acct.post("/api/scanify/import", json=dict(kind="property_counts", doc=counts, app_id="9001", from_date=wk(-1)[0], to_date=wk(-1)[1])))

    # The office fooding format for next week, to upload during the demo.
    a_, b_ = (date.fromisoformat(x).strftime("%d.%m.%y") for x in wk(1))
    book = Workbook()
    ws = book.active
    ws["B1"], ws["B2"] = "Fooding List [ Field Supervisor & Staff ]", f"For the period :   {a_} to {b_}"
    for i, h in enumerate(("Unit", "ULB/PLACE", "NAME", "Co-ordinator", "Approved / Hold", "No.of Days", "Rate", "Breakfast", "No.of Days", "Rate", "Lunch",
                           "No.of Days", "Rate", "Dinner", "Current  Week Total", "Deductions (Old/Other)", "Payable Total", "Details"), 2):
        ws.cell(3, i, h)
    pc_name = "Rohan Kale (demo PC)"
    for n, (place, name, decision, days, b, l, d, note) in enumerate((
            ("Demo Nagar Parishad", "Ganesh Pawar", "Approve", 7, 50, 100, 100, "250 Rs/- Per Day"),
            ("Demo Nagar Parishad", "Kavita Salunkhe", "Approve", 7, 50, 100, 100, "250 Rs/- Per Day"),
            ("Sample Nagar Panchayat", "Imran Shaikh", "Approve", 6, 50, 80, 80, "210 Rs/- Per Day"),
            ("Sample Nagar Panchayat", "Pooja Chavan", "Hold", 7, 50, 80, 80, "Joining date to be confirmed"),
            ("Example Mahanagar Palika", "Nilesh Wagh", "Approve", 7, 50, 80, 80, "250 Rs/- Per Day"),
            ("Example Mahanagar Palika", "Anil Gavit", "Approve", None, 50, 100, 100, "On leave")), 4):
        for i, v in enumerate(("DEMO", place, name, pc_name, decision, days, b, f"=G{n}*H{n}", days, l, f"=J{n}*K{n}", days, d, f"=M{n}*N{n}",
                               f"=I{n}+L{n}+O{n}", None, f"=P{n}-Q{n}", note), 2):
            ws.cell(n, i, v)
    save(book, "Fooding list sample.xlsx")

    # An advance to a field person (company payment, no deduction is automatic).
    ben = put("beneficiaries", name="Vikas More", bank="DEMO BANK", ifsc="DEMO0000001", account_no="000011113333")
    put("mappings", person=w[0], beneficiary=ben, note="Demo mapping")
    ok(sig.post("/api/records/payments", json=dict(type="Advance issued", person=w[0], beneficiary=ben, amount="2000", date=on(-12), ref="DEMOADV001",
                                                    purpose="Fuel and xerox for the week", due=on(-5))))
    try:
        (FILES / "Demo logins.txt").write_text(
            "FieldLedger demo (made-up names only)\nAddress: http://localhost:8785\n\nLogins: signatory, accounts, pc\nPassword for all three: " + PASSWORD + "\n", encoding="utf-8")
    except PermissionError:
        pass
    print("Demo data ready in", target)
    print("Logins: signatory / accounts / pc. The password is in", FILES / "Demo logins.txt")
