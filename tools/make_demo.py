"""Make the demo workspace: made-up people, sheets and payments dated around today.

    python tools/make_demo.py          (or double-click "Reset demo.cmd")

It writes only to outputs/Demo data and outputs/Demo files. The real data folder is never opened.
"""
import io
import os
import secrets
import shutil
import sys
from datetime import date, timedelta
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent
RED = sys.argv[1:] == ["red"]  # the optional red design has its own demo data
NAME, SITE = ("Red design demo", "http://127.0.0.1:8787") if RED else ("Demo", "http://localhost:8785")
DATA, FILES = HERE / "outputs" / f"{NAME} data", HERE / "outputs" / f"{NAME} files"
MARK = "Made by Reset demo.txt"
if DATA.exists():
    # Delete only a folder this program made.
    if not (DATA / MARK).exists():
        sys.exit(f"{DATA} was not made by this program, so it is left alone.")
    shutil.rmtree(DATA)
DATA.mkdir(parents=True)
FILES.mkdir(parents=True, exist_ok=True)
(DATA / MARK).write_text("Made-up demo records. Reset demo.cmd deletes and remakes this folder.\n", encoding="utf-8")
os.environ["FIELDLEDGER_DATA"] = str(DATA)
os.environ["FIELDLEDGER_DEMO"] = "1"
os.environ.pop("SCANIFY_TOKEN", None)
sys.path[:0] = [str(HERE), str(HERE / "tools")]

from fastapi.testclient import TestClient  # noqa: E402
from openpyxl import Workbook  # noqa: E402
from PIL import Image, ImageDraw  # noqa: E402

import sample_sheet_photo as photo  # noqa: E402
from server import app  # noqa: E402

PASSWORD = "demo-" + secrets.token_hex(3)
TODAY = date.today()
MONDAY = TODAY - timedelta(days=TODAY.weekday())
CITY, TOWN, VILLAGE = "Demo Nagar Parishad", "Sample Nagar Panchayat", "Example Mahanagar Palika"
iso = lambda d: d.isoformat()
ago = lambda n: iso(TODAY - timedelta(days=n))
week = lambda n: iso(MONDAY + timedelta(days=7 * n))


def last_period():
    """The latest finished expense period: 1-10, 11-20 or 21 to the end of the month."""
    if TODAY.day > 20:
        return TODAY.replace(day=11), TODAY.replace(day=20)
    if TODAY.day > 10:
        return TODAY.replace(day=1), TODAY.replace(day=10)
    end = TODAY.replace(day=1) - timedelta(days=1)
    return end.replace(day=21), end


def ok(r):
    if r.status_code >= 300:
        raise SystemExit(f"{r.request.method} {r.request.url} -> {r.status_code}: {r.text}")
    return r.json()


def login(name):
    c = TestClient(app)
    ok(c.post("/api/login", json=dict(login=name, password=PASSWORD)))
    return c


def bill(title, lines):
    im = Image.new("RGB", (900, 1100), "#fbfaf5")
    d = ImageDraw.Draw(im)
    big, small = photo._font(["arialbd.ttf"], 44), photo._font(["arial.ttf"], 34)
    d.rectangle((30, 30, 870, 1070), outline="#555", width=3)
    d.text((70, 80), title, font=big, fill="black")
    d.text((70, 150), "DEMO BILL - NOT A REAL SHOP", font=small, fill="#a33")
    for n, text in enumerate(lines):
        d.text((70, 260 + n * 70), text, font=small, fill="black")
    out = io.BytesIO()
    im.save(out, "JPEG", quality=85)
    return out.getvalue()


def fooding_file(people, start):
    book = Workbook()
    s = book.active
    s["B1"] = "Fooding List [ Field Supervisor & Staff ]"
    s["B2"] = f"For the period :   {start:%d.%m.%y} to {start + timedelta(days=6):%d.%m.%y}"
    heads = ["Unit", "ULB/PLACE", "NAME", "Co-ordinator", "Approved / Hold", "No.of Days", "Rate", "Breakfast", "No.of Days", "Rate", "Lunch", "No.of Days", "Rate", "Dinner",
             "Current  Week Total", "Deductions (Old/Other)", "Payable Total", "Details"]
    for c, h in enumerate(heads, 2):
        s.cell(3, c, h)
    for r, (place, name, hold, days, rates, cut, details) in enumerate(people, 4):
        for c, v in zip((2, 3, 4, 5, 6, 7, 10, 13, 8, 11, 14, 17, 19), ("DEMO", place, name, PC, hold, days, days, days, *map(int, rates), cut, details)):
            s.cell(r, c, v)
        for c, f in ((9, "=G{0}*H{0}"), (12, "=J{0}*K{0}"), (15, "=M{0}*N{0}"), (16, "=I{0}+L{0}+O{0}"), (18, "=P{0}-Q{0}")):
            s.cell(r, c, f.format(r))
    s.cell(4 + len(people) + 1, 7, "Total : ")
    for c, w in {"C": 26, "D": 24, "E": 22, "F": 16, "S": 28}.items():
        s.column_dimensions[c].width = w
    book.save(FILES / "Fooding list sample.xlsx")


PC = "Rohan Kale"
FULL = ("50", "100", "100")
with TestClient(app) as sig:
    ok(sig.post("/api/setup", json=dict(name="Meera Joshi", login="signatory", password=PASSWORD)))
    person = lambda **p: ok(sig.post("/api/records/people", json=p))["id"]
    pcs = person(name=PC, role="PCS", ulb=CITY, login="pc", password=PASSWORD)
    person(name="Asha Patil", role="Accounts", ulb="", login="accounts", password=PASSWORD)
    crew = {n: person(name=n, role="FS", pcs=pcs, ulb=CITY) for n in ("Vikas More", "Sunita Jadhav", "Kiran Shinde", "Meena Pawar")}
    acct, pc = login("accounts"), login("pc")
    for pid in ok(sig.post("/api/policies", json=dict(load_reference=True)))["ids"]:
        ok(sig.post(f"/api/policies/{pid}", json=dict(decision="Confirm", effective_from="2026-01-01", note="Demo: limits from the office charts")))
    account = iter(range(900000000101, 900000000200))

    def bank(name):
        return ok(acct.post("/api/bank-details", json=dict(name=name, account_no=str(next(account)), ifsc="DEMO0000001", bank="DEMO BANK", employee_name=name)))["id"]

    # Weekly fooding: two paid weeks, last week's leave, and this week part-way through.
    staff = {}
    for name, place, rates in (("Ganesh Pawar", CITY, FULL), ("Kavita Salunkhe", CITY, FULL), ("Rahul Thorat", TOWN, FULL), ("Swati Mane", TOWN, FULL), ("Nitin Bhoir", CITY, ("50", "80", "80")),
                               ("Deepa Ghule", VILLAGE, FULL)):
        staff[name] = ok(acct.post("/api/weekly-fooding/staff", json=dict(name=name, ulb=place, unit="DEMO", pcs=pcs, beneficiary=bank(name), breakfast=rates[0], lunch=rates[1], dinner=rates[2])))["id"]
    fooding = lambda start: {x["name"]: x for x in ok(acct.get("/api/weekly-fooding?week_start=" + start))["items"]}

    def food(client, action, start, names, note=""):
        w = fooding(start)
        ok(client.post("/api/weekly-fooding/action", json=dict(action=action, note=note, items=[dict(id=w[n]["id"], version=w[n]["version"]) for n in names])))

    def paid_week(start, utr, paid_on):
        ok(acct.post("/api/weekly-fooding/prepare", json=dict(week_start=start)))
        for client, action in ((acct, "Send"), (pc, "Coordinator approve"), (sig, "Approve")):
            food(client, action, start, staff)
        ok(acct.post("/api/weekly-fooding/pay", json=dict(items=[dict(id=x["id"]) for x in fooding(start).values()], utr=utr, paid_on=paid_on, paid_from="DEMO BANK CURRENT")))

    for n in (-6, -5, -2, -1):
        paid_week(week(n), f"DEMOFOOD{n + 7:02d}", week(n))
    leave = lambda name, reason, days: ok(acct.post(f"/api/weekly-fooding/items/{fooding(week(-1))[name]['id']}/leave", json=dict(reason=reason, days=[
        dict(date=iso(MONDAY + timedelta(days=n - 7)), **{m: True for m in meals}) for n, meals in days])))
    leave("Kavita Salunkhe", "Half day off", [(3, ("lunch", "dinner"))])
    leave("Rahul Thorat", "Family function", [(4, ("breakfast", "lunch", "dinner")), (5, ("breakfast", "lunch", "dinner"))])
    this = week(0)
    ok(acct.post("/api/weekly-fooding/prepare", json=dict(week_start=this)))
    food(acct, "Hold", this, ["Nitin Bhoir"], "Site closed this week, waiting for the new place")
    food(acct, "Send", this, [n for n in staff if n != "Nitin Bhoir"])
    food(pc, "Coordinator approve", this, ["Ganesh Pawar", "Kavita Salunkhe", "Rahul Thorat"])
    food(sig, "Approve", this, ["Ganesh Pawar"])
    fooding_file([(CITY, "Ganesh Pawar", "Approve", 7, FULL, None, "250 Rs/- Per Day"), (CITY, "Kavita Salunkhe", "Approve", 6, FULL, None, "250 Rs/- Per Day"),
                  (TOWN, "Rahul Thorat", "Approve", 7, FULL, None, "250 Rs/- Per Day"), (CITY, "Nitin Bhoir", "Hold", 7, (50, 80, 80), None, "250 Rs/- Per Day"),
                  (VILLAGE, "Pooja Kadam", "Approve", 5, FULL, None, "250 Rs/- Per Day"), (TOWN, "Swati Mane", "Approve", None, FULL, None, "250 Rs/- Per Day")], MONDAY + timedelta(days=7))

    # Wage sheets in every state.
    doc = ok(acct.post("/api/upload", files={"file": ("demo-field-sheet.txt", b"Made-up field sheet used for the demo.")}))["files"][0]["id"]
    keys = ("h", "s", "l", "d", "m")

    def team(label, field, accounts, names, rate="8"):
        return dict(label=label, role="Team" if len(names) > 1 else "Worker", basis="Per plate", field=dict(zip(keys, field)), accounts=dict(zip(keys, accounts)), rate_source="Demo rate card",
                    payees=[dict(name=n, rate=rate, person=crew[n]) for n in names])

    def wages(place, n, lines, with_pc=False):
        return ok(acct.post("/api/wage-comparisons", json=dict(ulb=place, period_from=week(n), period_to=iso(MONDAY + timedelta(days=7 * n + 6)), wage_type="Regular wages", accounts_doc=doc,
                                                               lines=lines, **(dict(pcs=pcs) if with_pc else {}))))["id"]

    def checked(kind, eid, upto=2):
        for stage, client in (("First check", acct), ("Second check", sig))[:upto]:
            ok(client.post(f"/api/review/{kind}/{eid}/step", json=dict(stage=stage, note="Checked with the bills and field data")))

    def wage_step(client, cid, action, note=""):
        version = ok(acct.get(f"/api/wage-comparisons/{cid}"))["version"]
        ok(client.post(f"/api/wage-comparisons/{cid}/action", json=dict(action=action, version=version, note=note)))

    paid = wages(CITY, -5, [team("Team 1", (700, 50, 30, 4, 5), (710, 48, 31, 4, 5), ["Vikas More", "Sunita Jadhav"])])
    wage_step(acct, paid, "Submit"); checked("wage", paid); wage_step(sig, paid, "Approve", "Counts checked with the field book")
    for n, payee in enumerate(ok(acct.get(f"/api/wage-comparisons/{paid}"))["lines"][0]["payees"]):
        ok(acct.post(f"/api/wage-comparisons/payees/{payee['id']}/bank", json=dict(beneficiary=bank(payee["name"]))))
        ok(acct.post("/api/wage-payments", json=dict(paid_on=ago(24), paid_from="DEMO BANK CURRENT", items=[dict(payee=payee["id"], utr=f"DEMOWAGE{n + 1:02d}")])))
    waiting = wages(TOWN, -3, [team("Team 3", (520, 40, 22, 0, 4), (515, 44, 22, 0, 4), ["Vikas More"]), team("Team 4", (480, 35, 18, 1, 2), (480, 35, 18, 1, 2), ["Sunita Jadhav"])], True)
    wage_step(acct, waiting, "Submit")
    confirmed = wages(CITY, -2, [team("Team 1", (690, 52, 30, 3, 6), (688, 52, 30, 3, 6), ["Vikas More", "Sunita Jadhav"])], True)
    wage_step(acct, confirmed, "Submit"); checked("wage", confirmed); wage_step(pc, confirmed, "Confirm", "Matches the supervisor book")
    wages(CITY, -1, [team("Team 2", (640, 58, 25, 2, 2), (642, 58, 25, 2, 2), ["Kiran Shinde", "Meena Pawar"], "7.50")])

    # Supervisor expense sheets.
    start, end = last_period()
    on = lambda n: iso(start + timedelta(days=n))
    # Two supervisors are in the period running now, so they show as soon as Expenses opens.
    now_start = end + timedelta(days=1)
    now_end = (now_start + timedelta(days=9)) if now_start.day < 21 else (now_start + timedelta(days=15)).replace(day=1) - timedelta(days=1)
    current = lambda n, category, amount, text, **details: dict(date=iso(min(now_start + timedelta(days=n), TODAY)), description=text, amounts={category: str(amount)}, details=details)
    line = lambda n, category, amount, text, **details: dict(date=on(n), description=text, amounts={category: str(amount)}, details=details)

    def expense(name, place, lines, first=None, last=None):
        return ok(acct.post("/api/supervisor-expenses", json=dict(new_supervisor=dict(name=name, pc_name=PC, ulb=place), period_start=iso(first or start), period_end=iso(last or end), lines=lines)))["id"]

    sheet = lambda sid: ok(acct.get(f"/api/supervisor-expenses/{sid}"))

    def expense_step(client, sid, action, note=""):
        ok(client.post(f"/api/supervisor-expenses/{sid}/action", json=dict(action=action, version=sheet(sid)["version"], note=note)))

    expense("Sagar Bhosale", CITY, [current(0, "Petrol", 106, "Office to ward 4 and back", km="50", tracko_km="42"), current(1, "Auto", 150, "Bus stand to site office", km="3"),
                                    current(1, "Xerox", 95, "Copies of field sheets"), current(2, "Courier", 220, "Books sent to head office")], now_start, now_end)
    prakash = expense("Prakash Gaikwad", CITY, [current(0, "Xerox", 340, "Xerox of field sheets"), current(1, "Courier", 180, "Courier to head office"), current(2, "Stationery", 260, "Registers and pens")], now_start, now_end)
    owner = sheet(prakash)["supervisor"]
    ok(acct.post(f"/api/supervisor-links/{owner}", json=dict(action="create")))
    neha = expense("Neha Kulkarni", TOWN, [line(1, "Stationery", 420, "Registers"), line(6, "Xerox", 150, "Copies")])
    expense_step(acct, neha, "Submit"); checked("expense", neha)
    ok(acct.post(f"/api/review/expense/{neha}/step", json=dict(stage="Coordinator review", note="Coordinator confirmed on call")))
    expense_step(sig, neha, "Approve", "Bills seen")
    anil = expense("Anil Deshmukh", VILLAGE, [line(2, "Courier", 190, "Courier"), line(6, "Xerox", 60, "Copies")])
    expense_step(acct, anil, "Submit"); checked("expense", anil, 1)

    # The hand-filled sheet for this supervisor has one bill we do not have and one amount that differs.
    known = {k: v for k, v in photo.SAMPLE.items() if k != (4, "Courier")}
    known[(6, "Petrol")] = 280
    expense("Mahesh Sawant", TOWN, [line(n, category, amount, "", **(dict(km="100", tracko_km="100") if category == "Petrol" else dict(km="3") if category == "Auto" else {}))
                                    for (n, category), amount in known.items()])
    photo.draw(photo.SAMPLE, iso(start), name="Mahesh Sawant", place=TOWN).save(FILES / "Hand-filled expense sheet (Mahesh Sawant).jpg", quality=88)
    (FILES / "Xerox bill sample.jpg").write_bytes(bill("Demo Xerox Centre", [f"Date: {TODAY:%d/%m/%Y}", "Bill no: D-118", "Xerox copies 48 x 2.50", "Total: Rs. 120.00"]))

(FILES / "Demo logins.txt").write_text(f"""FieldLedger demo (made-up names and figures)

Open:  {SITE}   (double-click "{'Start red design demo.cmd' if RED else 'Start demo.cmd'}" first)

Accounts:              accounts
Signatory:             signatory
Project coordinator:   pc
Password for all three: {PASSWORD}

A new password is made each time "Reset demo.cmd" is run.
""", encoding="utf-8")
print("Demo ready. Logins are in", FILES / "Demo logins.txt")
