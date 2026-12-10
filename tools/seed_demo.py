"""Fill an EMPTY data folder with fictional demo records, through the normal API.

Usage (never point this at the real data folder):
    set FIELDLEDGER_DATA=C:\\path\\to\\empty-demo-folder
    .venv\\Scripts\\python.exe -B tools\\seed_demo.py

Every name, ULB, account number and reference here is made up. The script refuses to
run if FIELDLEDGER_DATA is unset, points at the app's own data folder, or already holds a database.
"""
import os
import sys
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
    a = sheet("Demo Nagar Parishad", "2026-11-02", "2026-11-08", [
        team("Team 1", (700, 50, 30, 4, 5), (710, 48, 31, 4, 5), [("Vikas More", w[0]), ("Sunita Jadhav", w[1])]),
        team("Team 2", (650, 60, 28, 2, 3), (650, 60, 28, 2, 3), [("Kiran Shinde", w[2]), ("Meena Pawar", w[3])], rate="7.50")])
    act(acct, a, "Submit")
    act(sig, a, "Approve", "Counts checked with the field book")
    b = sheet("Sample Nagar Panchayat", "2026-11-09", "2026-11-15", [
        team("Team 3", (520, 40, 22, 0, 4), (515, 44, 22, 0, 4), [("Vikas More", w[0])]),
        team("Team 4", (480, 35, 18, 1, 2), (480, 35, 18, 1, 2), [("Sunita Jadhav", w[1])])])
    act(acct, b, "Submit")
    c = sheet("Demo Nagar Parishad", "2026-11-16", "2026-11-22", [
        team("Team 1", (690, 52, 30, 3, 6), (688, 52, 30, 3, 6), [("Vikas More", w[0]), ("Sunita Jadhav", w[1])])], with_pc=True)
    act(acct, c, "Submit")
    act(pc, c, "Confirm", "Matches the supervisor book")
    sheet("Example Mahanagar Palika", "2026-11-23", "2026-11-29", [
        team("Team 5", (300, 20, None, 0, 0), (305, 22, 10, 0, 0), [("Kiran Shinde", w[2])])])
    sheet("Demo Nagar Parishad", "2026-11-30", "2026-12-06", [
        team("Team 2", (640, 58, 25, 2, 2), (642, 58, 25, 2, 2), [("Kiran Shinde", w[2]), ("Meena Pawar", w[3])], rate="7.50")])

    # Pay one payee of the approved sheet (bank details first).
    payees = ok(acct.get(f"/api/wage-comparisons/{a}"))["lines"][0]["payees"]
    bid = ok(acct.post("/api/bank-details", json=dict(name="Vikas More", account_no="000011112222", ifsc="DEMO0000001", bank="DEMO BANK",
                                                      employee_name="Vikas More", source="Scanify")))["id"]
    ok(acct.post(f"/api/wage-comparisons/payees/{payees[0]['id']}/bank", json=dict(beneficiary=bid)))
    ok(acct.post("/api/wage-payments", json=dict(paid_on="2026-11-12", paid_from="DEMO BANK CURRENT", items=[dict(payee=payees[0]["id"], utr="DEMOUTR0001")])))

    # Field supervisor expense sheets.
    def fs(name, ulb, start, end, lines):
        return ok(acct.post("/api/supervisor-expenses", json=dict(new_supervisor=dict(name=name, pc_name="Rohan Kale (demo PC)", ulb=ulb),
                                                                  period_start=start, period_end=end, lines=lines)))["id"]

    s1 = fs("Prakash Gaikwad", "Demo Nagar Parishad", "2026-11-01", "2026-11-15", [
        dict(date="2026-11-03", description="Xerox of field sheets", amounts={"Xerox": "340"}),
        dict(date="2026-11-05", description="Courier to head office", amounts={"Courier": "180"}),
        dict(date="2026-11-09", description="Room water cans", amounts={"Water can": "260"})])
    v = ok(acct.get(f"/api/supervisor-expenses/{s1}"))["version"]
    ok(acct.post(f"/api/supervisor-expenses/{s1}/action", json=dict(action="Submit", version=v)))
    s2 = fs("Neha Kulkarni", "Sample Nagar Panchayat", "2026-11-01", "2026-11-15", [
        dict(date="2026-11-02", description="Stationery", amounts={"Stationery": "420"}),
        dict(date="2026-11-06", description="Xerox", amounts={"Xerox": "150"})])
    v = ok(acct.get(f"/api/supervisor-expenses/{s2}"))["version"]
    ok(acct.post(f"/api/supervisor-expenses/{s2}/action", json=dict(action="Submit", version=v)))
    check("expense", s2)
    ok(acct.post(f"/api/review/expense/{s2}/step", json=dict(stage="Coordinator review", note="PC confirmed on call")))
    ok(sig.post(f"/api/supervisor-expenses/{s2}/action", json=dict(action="Approve", note="Bills seen")))
    # Sheet 1 is part-way through checking, with a remark waiting for an answer.
    check("expense", s1, upto=1)
    ok(sig.post(f"/api/review/expense/{s1}/remarks", json=dict(kind="Hold", row_ref="Auto", text="Hold the auto amount until the route is confirmed by the PC")))
    fs("Sagar Bhosale", "Example Mahanagar Palika", "2026-11-16", "2026-11-30", [
        dict(date="2026-11-18", description="Courier", amounts={"Courier": "220"}),
        dict(date="2026-11-21", description="Xerox", amounts={"Xerox": "95"})])

    # An advance to a field person (company payment, no deduction is automatic).
    ben = put("beneficiaries", name="Vikas More", bank="DEMO BANK", ifsc="DEMO0000001", account_no="000011113333")
    put("mappings", person=w[0], beneficiary=ben, note="Demo mapping")
    ok(sig.post("/api/records/payments", json=dict(type="Advance issued", person=w[0], beneficiary=ben, amount="2000", date="2026-11-20", ref="DEMOADV001",
                                                    purpose="Fuel and xerox for the week", due="2026-11-27")))
    print("Demo data ready in", target)
    print("Logins: signatory / accounts / pc, password:", PASSWORD)
