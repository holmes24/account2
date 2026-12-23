"""Weekly fooding advance and supervisor end-of-cycle sheets. Every name and number here is made up."""
import io
import os
import tempfile
import unittest
from datetime import date, timedelta

sandbox = tempfile.TemporaryDirectory(prefix="fieldledger-fooding-tests-")
os.environ["FIELDLEDGER_DATA"] = sandbox.name

from fastapi.testclient import TestClient
from openpyxl import Workbook, load_workbook

from database import connect
from server import app

PASSWORD = "fixture-only-password"
MONDAY = date.today() - timedelta(days=date.today().weekday())
LAST, THIS, NEXT = ((MONDAY + timedelta(days=7 * n)).isoformat() for n in (-1, 0, 1))


def office_list(lines, period="For the period :   {} to {}"):
    """The office's own fooding list format. lines: unit, place, name, coordinator, approve/hold, days, 3 rates, deduction, details."""
    book = Workbook()
    s = book.active
    s["B1"] = "Fooding List [ Field Supervisor & Staff ]"
    first = date.fromisoformat(NEXT)
    s["B2"] = period.format(f"{first:%d.%m.%y}", f"{first + timedelta(days=6):%d.%m.%y}")
    for c, h in enumerate(["Unit", "ULB/PLACE", "NAME", "Co-ordinator", "Approved / Hold", "No.of Days", "Rate", "Breakfast", "No.of Days", "Rate", "Lunch", "No.of Days", "Rate", "Dinner",
                           "Current  Week Total", "Deductions (Old/Other)", "Payable Total", "Details"], 2):
        s.cell(3, c, h)
    for r, (unit, place, name, pcs, hold, days, rates, cut, details) in enumerate(lines, 4):
        for c, v in zip((2, 3, 4, 5, 6, 7, 8, 11, 14, 17, 19), (unit, place, name, pcs, hold, days, *rates, cut, details)):
            s.cell(r, c, v)
        # Lunch and dinner days are left blank and worked out from the breakfast days, and the total formula is wrong on purpose.
        s.cell(r, 9, f"=+G{r}*H{r}"); s.cell(r, 12, f"=+G{r}*K{r}"); s.cell(r, 15, f"=+G{r}*N{r}"); s.cell(r, 18, f"=+I{r}-L{r}+O{r}")
    end = 4 + len(lines) + 1
    s.cell(end, 7, "Total : ")
    s.cell(end + 1, 4, "Approval As on 01.01.26")
    s.cell(end + 3, 4, "Name after the total is not staff")
    out = io.BytesIO(); book.save(out)
    return out.getvalue()


class Base(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.sig = TestClient(app); cls.sig.__enter__()
        if cls.sig.get("/api/session").json()["setup"]:
            cls.ok(cls.sig.post("/api/setup", json=dict(name="Test Signatory", login="sig", password=PASSWORD)))
            for name, role, login in (("Test Accounts", "Accounts", "acct"), ("Coordinator One", "PCS", "pc1"), ("Coordinator Two", "PCS", "pc2"), ("Test Auditor", "Auditor", "aud")):
                cls.ok(cls.sig.post("/api/records/people", json=dict(name=name, role=role, ulb="Test Nagar", login=login, password=PASSWORD)))
        else:
            cls.ok(cls.sig.post("/api/login", json=dict(login="sig", password=PASSWORD)))
        cls.acct, cls.pc1, cls.pc2, cls.aud = (cls.login(x) for x in ("acct", "pc1", "pc2", "aud"))
        cls.pcs = {c["name"]: c["id"] for c in cls.acct.get("/api/weekly-fooding/staff").json()["coordinators"]}

    @classmethod
    def tearDownClass(cls):
        cls.sig.__exit__(None, None, None)

    @staticmethod
    def ok(r):
        assert r.status_code < 300, r.text
        return r.json()

    @classmethod
    def login(cls, name):
        c = TestClient(app)
        cls.ok(c.post("/api/login", json=dict(login=name, password=PASSWORD)))
        return c

    def refused(self, r, words):
        self.assertIn(r.status_code, (400, 403), r.text)
        self.assertIn(words, r.json()["detail"])


class WeeklyFooding(Base):
    account = 700000000

    def setUp(self):
        with connect() as db:
            for t in ("fooding_leave_use", "fooding_leave", "fooding_payment", "fooding_notice", "fooding_item", "fooding_staff"):
                db.execute(f"DELETE FROM {t}")

    def person(self, name, pcs="Coordinator One", bank=True, rates=("50", "100", "100")):
        bid = None
        if bank:
            WeeklyFooding.account += 1
            bid = self.ok(self.acct.post("/api/bank-details", json=dict(name=name, account_no=str(self.account), ifsc="DEMO0000001", bank="TEST BANK", employee_name=name)))["id"]
        return self.ok(self.acct.post("/api/weekly-fooding/staff", json=dict(name=name, ulb="Test Nagar", unit="T", pcs=self.pcs[pcs], beneficiary=bid,
                                                                          **dict(zip(("breakfast", "lunch", "dinner"), rates)))))["id"]

    def week(self, start=THIS, client=None):
        return {x["name"]: x for x in self.ok((client or self.acct).get("/api/weekly-fooding?week_start=" + start))["items"]}

    def act(self, client, action, names, start=THIS, note=""):
        w = self.week(start)
        return client.post("/api/weekly-fooding/action", json=dict(action=action, note=note, items=[dict(id=w[n]["id"], version=w[n]["version"]) for n in names]))

    def approve(self, names, start=THIS):
        self.ok(self.act(self.acct, "Send", names, start))
        self.ok(self.act(self.pc1, "Coordinator approve", names, start))
        self.ok(self.act(self.sig, "Approve", names, start))

    def pay(self, names, utr, start=THIS, **extra):
        w = self.week(start)
        return self.acct.post("/api/weekly-fooding/pay", json=dict(items=[dict(id=w[n]["id"]) for n in names], utr=utr, paid_on=date.today().isoformat(), **extra))

    def test_one_click_week_and_separate_decisions(self):
        for n in ("Aa Worker", "Bb Worker", "Cc Worker"):
            self.person(n)
        self.person("Dd Worker", "Coordinator Two")
        self.assertEqual(self.ok(self.acct.post("/api/weekly-fooding/prepare", json=dict(week_start=THIS)))["added"], 4)
        self.refused(self.acct.post("/api/weekly-fooding/prepare", json=dict(week_start=THIS)), "already on this week")
        self.refused(self.acct.post("/api/weekly-fooding/prepare", json=dict(week_start=(MONDAY + timedelta(days=1)).isoformat())), "Monday")
        self.assertEqual(self.week()["Aa Worker"]["payable"], "1750")
        # Holding one person does not stop the others.
        self.ok(self.act(self.acct, "Hold", ["Bb Worker"], note="Left the site"))
        self.refused(self.act(self.acct, "Send", ["Aa Worker", "Bb Worker"]), "on hold")
        self.assertEqual(self.week()["Aa Worker"]["status"], "Draft", "nothing is half done")
        self.ok(self.act(self.acct, "Send", ["Aa Worker", "Cc Worker", "Dd Worker"]))
        # Each coordinator sees only their own people, without bank details, and drafts stay with Accounts.
        self.assertEqual(set(self.week(client=self.pc1)), {"Aa Worker", "Cc Worker"})
        self.assertEqual(self.week(client=self.pc1)["Aa Worker"]["last_four"], "")
        self.refused(self.act(self.pc1, "Coordinator approve", ["Dd Worker"]), "another coordinator")
        self.refused(self.act(self.sig, "Approve", ["Aa Worker"]), "only after the coordinator")
        self.refused(self.act(self.acct, "Coordinator approve", ["Aa Worker"]), "how the coordinator told you")
        self.ok(self.act(self.pc1, "Coordinator approve", ["Aa Worker"]))
        self.refused(self.act(self.pc1, "Coordinator hold", ["Cc Worker"]), "reason")
        self.ok(self.act(self.pc1, "Coordinator hold", ["Cc Worker"], note="On leave from Tuesday"))
        w = self.week()
        self.assertEqual((w["Aa Worker"]["status"], w["Cc Worker"]["status"], w["Bb Worker"]["status"]), ("Coordinator approved", "Held by coordinator", "Held by Accounts"))
        # Accounts are told, and told again when the hold is released.
        self.ok(self.act(self.pc1, "Coordinator approve", ["Cc Worker"], note="Back at work"))
        notes = [x for x in self.ok(self.acct.get("/api/review/notices"))["items"] if x["type"] == "fooding"]
        self.assertEqual([x["text"] for x in notes], ["Coordinator One released from hold and approved 1 person: Cc Worker", "Coordinator One held 1 person: Cc Worker",
                                                      "Coordinator One approved 1 person: Aa Worker"])
        self.ok(self.acct.post(f"/api/weekly-fooding/notices/{notes[0]['notice']}/seen"))
        self.assertEqual(len([x for x in self.ok(self.acct.get("/api/review/notices"))["items"] if x["type"] == "fooding"]), 2)
        self.refused(self.act(self.acct, "Approve", ["Aa Worker"]), "signatory")
        self.ok(self.act(self.sig, "Approve", ["Aa Worker", "Cc Worker"]))
        self.ok(self.act(self.acct, "Cancel", ["Dd Worker"], note="Not needed this week"))
        self.assertEqual(self.week()["Dd Worker"]["status"], "Cancelled")
        self.ok(self.act(self.acct, "Uncancel", ["Dd Worker"]))
        self.assertEqual(self.week()["Dd Worker"]["status"], "Draft")

    def test_leave_comes_off_the_next_list(self):
        self.person("Leave Worker")
        self.ok(self.acct.post("/api/weekly-fooding/prepare", json=dict(week_start=LAST)))
        row = self.week(LAST)["Leave Worker"]
        self.refused(self.acct.post(f"/api/weekly-fooding/items/{row['id']}/leave", json=dict(days=[dict(date=LAST, lunch=True)])), "edit its days instead")
        self.approve(["Leave Worker"], LAST)
        self.ok(self.pay(["Leave Worker"], "TESTUTR001", LAST))
        out = self.ok(self.acct.post(f"/api/weekly-fooding/items/{row['id']}/leave", json=dict(reason="Fever", days=[dict(date=LAST, breakfast=True, lunch=True, dinner=True)])))
        self.assertEqual((out["total"], out["waiting"], out["taken_week"]), ("250", "250", ""))
        self.ok(self.acct.post("/api/weekly-fooding/prepare", json=dict(week_start=THIS)))
        this = self.week()["Leave Worker"]
        self.assertEqual((this["gross"], this["leave_cut"], this["payable"]), ("1750", "250", "1500"))
        self.assertIn("Fever", this["leave_text"])
        # Changing the leave changes the open list. After approval it is fixed.
        self.ok(self.acct.post(f"/api/weekly-fooding/items/{row['id']}/leave", json=dict(reason="Fever", days=[dict(date=LAST, dinner=True)])))
        self.assertEqual(self.week()["Leave Worker"]["payable"], "1650")
        # A cancelled week does not swallow the leave: it moves to the next list.
        self.ok(self.act(self.acct, "Cancel", ["Leave Worker"], note="Home town"))
        self.ok(self.acct.post("/api/weekly-fooding/prepare", json=dict(week_start=NEXT)))
        self.assertEqual(self.week(NEXT)["Leave Worker"]["leave_cut"], "100")
        self.approve(["Leave Worker"], NEXT)
        self.refused(self.acct.post(f"/api/weekly-fooding/items/{row['id']}/leave", json=dict(days=[dict(date=LAST)])), "already taken off")
        # More leave than one small week can carry stays due for later.
        self.ok(self.act(self.acct, "Uncancel", ["Leave Worker"]))
        self.assertEqual(self.week()["Leave Worker"]["leave_cut"], "0", "it is not taken twice")

    def test_leave_bigger_than_the_week_carries_on(self):
        self.person("Short Worker")
        self.ok(self.acct.post("/api/weekly-fooding/prepare", json=dict(week_start=LAST)))
        self.approve(["Short Worker"], LAST)
        row = self.week(LAST)["Short Worker"]
        days = [dict(date=(date.fromisoformat(LAST) + timedelta(days=n)).isoformat(), breakfast=True, lunch=True, dinner=True) for n in range(7)]
        self.ok(self.acct.post(f"/api/weekly-fooding/items/{row['id']}/leave", json=dict(days=days)))
        self.ok(self.acct.post("/api/weekly-fooding/prepare", json=dict(week_start=THIS)))
        x = self.week()["Short Worker"]
        self.ok(self.acct.post(f"/api/weekly-fooding/items/{x['id']}", json=dict(version=x["version"], breakfast_days="2", lunch_days="2", dinner_days="2")))
        x = self.week()["Short Worker"]
        self.assertEqual((x["leave_cut"], x["payable"]), ("500", "0"))
        self.approve(["Short Worker"])
        self.assertEqual(self.week()["Short Worker"]["status"], "Nothing to pay")
        self.refused(self.pay(["Short Worker"], "TESTUTR002"), "nothing to pay")
        self.ok(self.acct.post("/api/weekly-fooding/prepare", json=dict(week_start=NEXT)))
        self.assertEqual(self.week(NEXT)["Short Worker"]["leave_cut"], "1250")

    def test_payment_reference_bank_sheet_and_registers(self):
        for n in ("Paid One", "Paid Two"):
            self.person(n)
        self.person("No Bank", bank=False)
        self.ok(self.acct.post("/api/weekly-fooding/prepare", json=dict(week_start=THIS)))
        self.refused(self.acct.get("/api/weekly-fooding/bank.xlsx?week_start=" + THIS), "waiting for payment")
        self.refused(self.pay(["Paid One"], "TESTUTR010"), "approved for payment")
        self.approve(["Paid One", "Paid Two", "No Bank"])
        s = load_workbook(io.BytesIO(self.acct.get("/api/weekly-fooding/bank.xlsx?week_start=" + THIS).content)).active
        cells = {r[1]: r for r in s.iter_rows(min_row=6, values_only=True) if r[1]}
        self.assertEqual(cells["Paid One"][8], 1750)
        self.assertTrue(cells["Paid One"][9].startswith("WEEKLY FOODING ADVANCE - PAID ONE - TEST NAGAR - "))
        self.assertEqual(cells["No Bank"][4], "BANK DETAILS MISSING")
        self.refused(self.pay(["No Bank"], "TESTUTR011"), "no bank account")
        self.refused(self.pay(["Paid One"], ""), "UTR")
        self.ok(self.pay(["Paid One"], "TESTUTR012"))
        self.refused(self.pay(["Paid Two"], "testutr012"), "already recorded for Paid One")
        self.refused(self.pay(["Paid One"], "TESTUTR013"), "already marked paid")
        self.refused(self.act(self.acct, "Hold", ["Paid One"], note="Too late"), "already paid")
        self.ok(self.pay(["No Bank"], "", mode="Cash"))
        found = [r for r in self.ok(self.acct.get("/api/reports/recorded-payments?format=json"))["rows"] if "Paid One" in r]
        self.assertEqual(len(found), 1)
        report = self.ok(self.acct.get("/api/reports/fooding-roster-report?format=json&start=" + THIS))["rows"]
        self.assertEqual({r[2]: r[11] for r in report}, {"Paid One": "Paid", "Paid Two": "Approved for payment", "No Bank": "Paid"})
        w = next(x for x in self.ok(self.acct.get("/api/weekly-fooding/summary"))["weeks"] if x["week_start"] == THIS)
        self.assertEqual((w["pay"], w["pay_amount"], w["paid"], w["paid_amount"]), (1, "1750", 2, "3500"))
        # A cancelled payment stays in the history with its reason, and the reference is free again.
        one = self.week()["Paid One"]
        self.refused(self.acct.post(f"/api/weekly-fooding/payments/{one['payment']}/cancel", json={}), "reason")
        self.ok(self.acct.post(f"/api/weekly-fooding/payments/{one['payment']}/cancel", json=dict(reason="Returned by the bank")))
        self.assertEqual(self.week()["Paid One"]["status"], "Approved for payment")
        kept = self.ok(self.acct.get(f"/api/weekly-fooding/items/{one['id']}/history"))["payments"]
        self.assertEqual(kept[0]["reverse_reason"], "Returned by the bank")
        self.ok(self.pay(["Paid One", "Paid Two"], "TESTUTR012"))

    def test_upload_office_list(self):
        self.person("Known Person")
        raw = office_list([("T", "Test Nagar", "KNOWN PERSON", "coordinator one", "Approve", 7, (50, 100, 100), None, "250 Rs/- Per Day"),
                           ("T", "New Nagar", "New Person", "Coordinater One", "Approve", 6, (50, 100, 100), 500, "250 Rs/- Per Day Less 500/-"),
                           ("T", "New Nagar", "Held Person", "Brand New Coordinator", "Hold", 7, (50, 100, 100), None, "250 Rs/- Per Day"),
                           ("T", "New Nagar", "Nodays Person", "Coordinator One", "Approve", None, (50, 80, None), None, "210 Rs/- Per Day"),
                           ("T", "New Nagar", "Mismatch Person", "Coordinator One", "Approve", 5, (50, 80, None), None, "210 Rs/- Per Day"),
                           ("T", "New Nagar", "New  Person", "Coordinator One", "Approve", 6, (50, 100, 100), None, "")])
        send = lambda client, raw=raw, **data: client.post("/api/weekly-fooding/upload", files={"file": ("list.xlsx", raw)}, data=data)
        self.refused(send(self.pc1), "Accounts or Signatory")
        seen = self.ok(send(self.acct))
        rows = {x["row"]: x for x in seen["rows"]}
        self.assertEqual((seen["week_start"], seen["save"], len(rows)), (NEXT, 4, 6))
        self.assertEqual([rows[r]["result"] for r in range(4, 10)], ["Ready", "Ready", "Hold", "No days", "Ready", "Not used"])
        self.assertEqual((rows[4]["person"], rows[4]["payable"], rows[5]["payable"], rows[8]["payable"]), ("On the list", "1750", "1000", "650"))
        self.assertEqual(seen["mismatches"], 2)
        self.assertTrue(any("read as Coordinator One" in w for w in rows[5]["warnings"]))
        self.assertFalse(self.week(NEXT), "looking at a list saves nothing")
        self.ok(send(self.acct, commit="true"))
        w = self.week(NEXT)
        self.assertEqual(set(w), {"Known Person", "New Person", "Held Person", "Mismatch Person"})
        self.assertEqual((w["Held Person"]["status"], w["Held Person"]["pcs_name"], w["New Person"]["payable"]), ("Held by Accounts", "Brand New Coordinator", "1000"))
        self.ok(send(self.acct, commit="true"))
        self.assertEqual(self.week(NEXT)["New Person"]["payable"], "1000", "uploading again replaces, it does not add")
        s = load_workbook(io.BytesIO(self.acct.get("/api/weekly-fooding/list.xlsx?week_start=" + NEXT).content)).active
        text = [str(c) for r in s.iter_rows(values_only=True) for c in r if c is not None]
        for words in ("Authorised Signature", "On hold (not in the total)", "Brand New Coordinator", "Total : 3 people"):
            self.assertIn(words, text)
        self.refused(send(self.acct, raw=b"not excel"), "could not be opened")
        self.refused(send(self.acct, raw=office_list([("T", "X", "Y", "Z", "", 1, (1, 1, 1), None, "")], "no dates")), "Choose the week")

    def test_formula_days_are_never_read_as_zero(self):
        raw = office_list([("T", "Test Nagar", "Formula Person", "Coordinator One", "Approve", 7, (50, 100, 100), None, ""), ("T", "Test Nagar", "Odd Formula", "Coordinator One", "Approve", 7, (50, 100, 100), None, "")])
        book = load_workbook(io.BytesIO(raw))
        for r, f in ((4, "=G4"), (5, "=G5-1")):
            book.active.cell(r, 10, f); book.active.cell(r, 13, f)
            book.active.cell(r, 12, f"=J{r}*K{r}"); book.active.cell(r, 15, f"=M{r}*N{r}")
        out = io.BytesIO(); book.save(out)
        rows = self.ok(self.acct.post("/api/weekly-fooding/upload", files={"file": ("list.xlsx", out.getvalue())}))["rows"]
        self.assertEqual([(x["result"], x["payable"]) for x in rows][0], ("Ready", "1750"))
        self.assertEqual(rows[1]["result"], "Not used")
        self.assertIn("without a saved answer", " ".join(rows[1]["problems"]))

    def test_other_roles_and_restart(self):
        self.person("Role Worker")
        self.ok(self.acct.post("/api/weekly-fooding/prepare", json=dict(week_start=THIS)))
        self.assertIn("Role Worker", self.week(client=self.aud))
        for client in (self.pc1, self.aud):
            self.refused(client.post("/api/weekly-fooding/prepare", json=dict(week_start=NEXT)), "Accounts or Signatory")
        self.assertEqual(TestClient(app).get("/api/weekly-fooding").status_code, 401)
        import supervisor_expenses as se
        with connect() as db:
            pid = db.execute("INSERT INTO person(name,role,pcs,ulb) VALUES('Restart Worker','FS',?, 'Test Nagar')", (self.pcs["Coordinator One"],)).lastrowid
            db.execute("INSERT INTO fs_supervisor(code,name,ulb,person,created,modified) VALUES('FS-T1','Restart Worker','Test Nagar',?,'','')", (pid,))
            se.sync_all(db)
            self.assertEqual(db.execute("SELECT pcs FROM person WHERE id=?", (pid,)).fetchone()[0], self.pcs["Coordinator One"])


class EndOfCycleSheets(Base):
    """The supervisor's sheet at the end of the cycle: the link opens filled, and a hand-filled photo is compared."""
    START, END = "2026-11-01", "2026-11-10"

    def make(self, name, lines):
        sheet = self.ok(self.acct.post("/api/supervisor-expenses", json=dict(new_supervisor=dict(name=name, pc_name="Link PC", ulb="Test Nagar"), period_start=self.START, period_end=self.END,
                                                                         lines=[dict(date=d, description="", amounts={c: v}) for d, c, v in lines])))["id"]
        return sheet, self.ok(self.acct.get(f"/api/supervisor-expenses/{sheet}"))["supervisor"]

    def test_link_opens_with_what_accounts_have(self):
        sheet, sup = self.make("Filled Link", [("2026-11-02", "Xerox", "120"), ("2026-11-03", "Courier", "80")])
        api = self.ok(self.acct.post(f"/api/supervisor-links/{sup}", json=dict(action="create")))["path"] + "/api/"
        phone = TestClient(app)
        fid = self.ok(phone.post(api + "forms", json=dict(kind="expense", period_start=self.START, period_end=self.END)))["id"]
        form = lambda: self.ok(phone.get(f"{api}forms/{fid}"))
        f = form()
        self.assertEqual([(x["date"], x["category"], x["amount"]) for x in f["data"]["entries"]], [("2026-11-02", "Xerox", "120"), ("2026-11-03", "Courier", "80")])
        # One removed by the supervisor does not come back, one added stays once, and a bill Accounts add later appears.
        kept = [f["data"]["entries"][0], dict(id="mine", date="2026-11-05", category="Auto", amount="50", description="", km="", paid="me", bill="", photos=[])]
        self.ok(phone.post(f"{api}forms/{fid}", json=dict(version=f["version"], data=dict(f["data"], entries=kept))))
        self.ok(self.acct.post("/api/supervisor-expenses", json=dict(supervisor=sup, period_start=self.START, period_end=self.END, into_sheet=sheet,
                                                                    lines=[dict(date="2026-11-06", description="", amounts={"Stationery": "30"})])))
        f = form()
        self.assertEqual(sorted((x["category"], x["amount"]) for x in f["data"]["entries"]), [("Auto", "50"), ("Stationery", "30"), ("Xerox", "120")])
        self.ok(phone.post(f"{api}forms/{fid}/send", json=dict(version=f["version"])))
        before = self.ok(self.acct.get(f"/api/supervisor-expenses/{sheet}"))["total"]
        self.assertEqual(before, "230", "sending never changes the Accounts record by itself")

    def test_photo_of_a_paper_sheet_is_compared_not_trusted(self):
        from unittest import mock
        from PIL import Image
        import field_links
        sheet, sup = self.make("Paper Sheet", [("2026-11-02", "Xerox", "120")])
        raw = io.BytesIO(); Image.new("RGB", (500, 400), "white").save(raw, "PNG")
        self.ok(self.acct.post("/api/supervisor-submissions/paper-expense", data=dict(supervisor=sup, period_start=self.START, period_end=self.END), files={"file": ("sheet.png", raw.getvalue(), "image/png")}))
        with connect() as db:
            bid = db.execute("SELECT id FROM fs_bill WHERE supervisor=? ORDER BY id DESC", (sup,)).fetchone()[0]
        found = dict(rows=[dict(date="2026-11-02", category="Xerox", amount="720", agrees=False)], unread=0, notes=[])
        with mock.patch("sheet_reader.read", return_value=found):
            got = self.ok(self.acct.get(f"/api/supervisor-submissions/photo-sheet/{bid}"))
        self.assertEqual((got["rows"][0]["amount"], got["recorded"][0]["amount"]), ("720", "120"))
        self.refused(self.pc1.get(f"/api/supervisor-submissions/photo-sheet/{bid}"), "Signatory or Auditor login")
        self.ok(self.acct.post(f"/api/supervisor-submissions/photo-sheet/{bid}", json=dict(entries=[dict(date="2026-11-02", category="Xerox", amount="120", paid="me"),
                                                                                                    dict(date="2026-11-04", category="Courier", amount="60", paid="me")])))
        s = self.ok(self.acct.get(f"/api/supervisor-expenses/{sheet}"))
        self.assertEqual(s["total"], "120", "nothing is added until Accounts save the comparison")


if __name__ == "__main__":
    unittest.main()
