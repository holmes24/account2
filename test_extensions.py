"""Scanify integration, wage comparison, expense policy, register and permission tests.

All tests use an isolated temporary database and a mocked Scanify server. Passing
these tests does not show that the live Scanify API works.
"""
import io
import json
import os
import tempfile
import threading
import time
import unittest
from datetime import date
from decimal import Decimal

sandbox = tempfile.TemporaryDirectory(prefix="fieldledger-ext-tests-")
os.environ["FIELDLEDGER_DATA"] = sandbox.name
os.environ["FIELDLEDGER_SHEET_READER"] = "off"  # Tests hand over the words of a photo themselves.
os.environ["SCANIFY_BACKOFF"] = "0"
os.environ.pop("SCANIFY_TOKEN", None)

import httpx
from fastapi.testclient import TestClient
from openpyxl import Workbook, load_workbook

import scanify
from server import app
from database import connect

TOKEN = "fixture-token-value-123"
XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


class FakeScanify:
    """A mock provider. Each handler returns synthetic, anonymized data."""

    def __init__(self):
        self.calls = []
        self.lock = threading.Lock()
        self.ulbs = [{"Value": "3076", "Text": "Fixture Nagar Parishad"}, {"Value": "3098", "Text": "Sample Nagar Panchayat"},
                     {"Value": "3196", "Text": "Demo Mahanagar Palika"}]
        self.employees = {"3098": [{"qrEmpId": 13, "qrEmpName": "- Emp One"}, {"qrEmpId": 132, "qrEmpName": "Duplicate Name"},
                                   {"qrEmpId": 113, "qrEmpName": "Duplicate Name"}, {"qrEmpId": 152, "qrEmpName": "Worker P"}],
                          "3076": [{"qrEmpId": 11, "qrEmpName": "Example Worker"}]}
        self.fail_apps = set()
        self.fe = [{"date": "06/01/2026", "EmpCode": "SD1235", "EmpName": "HS Test", "EmpType": "Day", "ULB_Name": "IT Department", "Total": 4},
                   {"date": "07/01/2026", "EmpCode": "SD1235", "EmpName": "HS Test", "EmpType": "Day", "ULB_Name": "IT Department", "Total": 4},
                   {"date": "07/01/2026", "EmpCode": "SD1235", "EmpName": "HS Test", "EmpType": "Day", "ULB_Name": "IT Department", "Total": 4},
                   {"date": "31/02/2026", "EmpCode": "SD1236", "EmpName": "FE Two", "EmpType": "Day", "ULB_Name": "IT Department", "Total": 1}]
        self.house = [
            {"qrEmpId": 152, "qrEmpName": "Worker P", "isActive": True, "isPartner": False, "HouseCount": 700, "PointCount": 0,
             "DumpCount": 2, "LiquidCount": 30, "StreetCount": 57, "EMPCode": None, "MasterPlateCount": 5,
             "StreetMasterPlateCount": 0, "LiquidMasterPlateCount": 0, "BloodGroup": "O+", "Address": "should not be stored", "LoginId": "x"},
            {"qrEmpId": 132, "qrEmpName": "Duplicate Name", "isActive": True, "isPartner": False, "HouseCount": 650, "PointCount": 0,
             "DumpCount": 0, "LiquidCount": 60, "StreetCount": 87, "EMPCode": None, "MasterPlateCount": 0,
             "StreetMasterPlateCount": 0, "LiquidMasterPlateCount": 0},
            {"qrEmpId": 113, "qrEmpName": "Duplicate Name", "isActive": True, "isPartner": False, "HouseCount": None, "PointCount": 0,
             "DumpCount": 0, "LiquidCount": "x", "StreetCount": 3, "EMPCode": None, "MasterPlateCount": 0,
             "StreetMasterPlateCount": 0},
        ]
        self.status = None
        self.delay = 0
        self.timeout = False

    def __call__(self, request):
        with self.lock:
            self.calls.append(request)
        if self.delay:
            time.sleep(self.delay)
        if self.timeout:
            raise httpx.ReadTimeout("timed out", request=request)
        if request.headers.get("authorization") != "Bearer " + TOKEN:
            return httpx.Response(401, json={"Message": "Authorization has been denied"})
        if self.status:
            return httpx.Response(self.status, text="error")
        path = request.url.path
        if path.endswith("ListAllApp"):
            return httpx.Response(200, json=self.ulbs)
        if path.endswith("UserListByAppId"):
            app_id = request.headers.get("appid")
            if app_id in self.fail_apps:
                return httpx.Response(500, text="server error")
            return httpx.Response(200, json=self.employees.get(app_id, []))
        if path.endswith("GetFEWorkDetailsData"):
            return httpx.Response(200, json=self.fe)
        if path.endswith("GetHouseScanifyDetailsData"):
            return httpx.Response(200, json=self.house)
        return httpx.Response(404)


_FIXTURE = {}


def tearDownModule():
    if _FIXTURE:
        _FIXTURE["context"].__exit__(None, None, None)
    scanify.TRANSPORT = None


class Base(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if _FIXTURE:
            for key, value in _FIXTURE.items():
                setattr(cls, key, value)
            return
        cls.fake = FakeScanify()
        scanify.TRANSPORT = httpx.MockTransport(cls.fake)
        cls.context = TestClient(app)
        cls.sig = cls.context.__enter__()
        cls.sig.post("/api/setup", json=dict(name="Fixture Signatory", login="owner", password="test-only-secret")).raise_for_status()
        cls.pcs = cls.put("people", name="Fixture Coordinator", role="PCS", ulb="Sample Nagar Panchayat", login="pcs", password="pcs-only-secret")
        cls.acct_id = cls.put("people", name="Fixture Accounts", role="Accounts", ulb="", login="accounts", password="accounts-only-secret")
        cls.w1 = cls.put("people", name="Worker A", role="FS", pcs=cls.pcs, ulb="Sample Nagar Panchayat", login="worker", password="worker-only-secret")
        cls.w2 = cls.put("people", name="Worker B", role="FS", pcs=cls.pcs, ulb="Sample Nagar Panchayat")
        cls.b1 = cls.put("beneficiaries", name="Worker A", bank="Fixture Bank", ifsc="TEST0000001", account_no="000000011")
        cls.put("mappings", person=cls.w1, beneficiary=cls.b1, note="Fixture mapping")
        cls.acct = cls.login("accounts", "accounts-only-secret")
        cls.field = cls.login("worker", "worker-only-secret")
        cls.coord = cls.login("pcs", "pcs-only-secret")
        cls.doc = cls.upload("evidence.txt", b"Fixture evidence only")
        for key in ("fake", "context", "sig", "pcs", "acct_id", "w1", "w2", "b1", "acct", "field", "coord", "doc"):
            _FIXTURE[key] = getattr(cls, key)

    @classmethod
    def login(cls, name, password):
        client = TestClient(app)
        client.post("/api/login", json=dict(login=name, password=password)).raise_for_status()
        return client

    @classmethod
    def put(cls, resource, client=None, **p):
        r = (client or cls.sig).post("/api/records/" + resource, json=p)
        r.raise_for_status()
        return r.json()["id"]

    @classmethod
    def upload(cls, name, raw, client=None):
        r = (client or cls.sig).post("/api/upload", files={"file": (name, raw)})
        r.raise_for_status()
        return r.json()["files"][0]["id"]

    def ok(self, response):
        self.assertLess(response.status_code, 300, response.text)
        return response.json()

    def checks(self, kind, eid, coordinator=True):
        """Do the first and second check (and the coordinator review, recorded on the coordinator's behalf)."""
        for _ in range(4):
            st = self.ok(self.sig.get(f"/api/review/{kind}/{eid}"))
            if st["stage"] in (None, "Signatory approval") or (st["stage"] == "Coordinator review" and not coordinator):
                return st
            client = self.acct if st["stage"] == "First check" else self.sig
            self.ok(client.post(f"/api/review/{kind}/{eid}/step", json=dict(stage=st["stage"], note="Checked in test")))
        return st

    def wait(self, jid, client=None):
        client = client or self.acct
        for _ in range(200):
            job = client.get(f"/api/scanify/jobs/{jid}").json()
            if job["status"] not in {"Queued", "Running"}:
                return job
            time.sleep(0.05)
        self.fail("Job did not finish")

    def job(self, **p):
        return self.wait(self.ok(self.acct.post("/api/scanify/jobs", json=p))["id"])

    def configure(self):
        if not scanify.token()[0]:
            self.ok(self.sig.post("/api/integrations/scanify/token", json={"token": TOKEN}))

    def sync_basics(self):
        self.configure()
        self.job(kind="ulbs")
        self.job(kind="employees", app_id="3098")


class ScanifyIntegration(Base):
    def test_a_not_configured_and_token_is_never_exposed(self):
        state = self.ok(self.acct.get("/api/integrations/scanify"))
        if not state["token_configured"]:
            self.assertEqual(state["state"], "Not configured")
        self.assertNotEqual(self.acct.post("/api/integrations/scanify/token", json={"token": TOKEN}).status_code, 200,
                            "Only a signatory may set the token")
        self.configure()
        body = self.acct.get("/api/integrations/scanify").text
        self.assertNotIn(TOKEN, body)
        self.assertTrue(json.loads(body)["token_configured"])
        self.assertEqual(json.loads(body)["state"] in {"Not tested", "Cached data available", "Connected", "Last synchronization failed"}, True)

    def test_authentication_failure_keeps_previous_data(self):
        self.sync_basics()
        before = self.acct.get("/api/scanify/ulbs").json()
        self.ok(self.sig.post("/api/integrations/scanify/token", json={"token": "wrong-token-value"}))
        job = self.job(kind="ulbs")
        self.assertEqual(job["status"], "Failed")
        self.assertIn("401", job["error"])
        self.assertNotIn("wrong-token-value", json.dumps(job))
        result = self.ok(self.acct.post("/api/integrations/scanify/test"))
        self.assertFalse(result["ok"])
        self.assertEqual(self.acct.get("/api/integrations/scanify").json()["state"] in {"Last synchronization failed", "Cached data available"}, True)
        self.assertEqual(self.acct.get("/api/scanify/ulbs").json(), before)
        self.ok(self.sig.post("/api/integrations/scanify/token", json={"token": TOKEN}))
        self.assertTrue(self.ok(self.acct.post("/api/integrations/scanify/test"))["ok"])
        self.job(kind="ulbs")
        self.assertEqual(self.acct.get("/api/integrations/scanify").json()["state"], "Connected")
        with connect() as db:
            dump = "\n".join(str(tuple(r)) for t in ("audit", "scanify_job", "integration_test", "integration_setting") for r in db.execute(f"SELECT * FROM {t}"))
        self.assertNotIn(TOKEN, dump)
        self.assertNotIn("Bearer", dump)

    def test_ulb_import_duplicate_sync_rename_and_disappearance(self):
        self.sync_basics()
        ulbs = self.acct.get("/api/scanify/ulbs").json()
        self.assertEqual({u["app_id"] for u in ulbs} >= {"3076", "3098", "3196"}, True)
        self.ok(self.acct.post("/api/scanify/ulbs/3098", json={"relevant": True, "local_ulb": "Sample Nagar Panchayat"}))
        count = len(self.acct.get("/api/scanify/snapshots?kind=ulbs").json())
        self.job(kind="ulbs")
        self.assertEqual(len(self.acct.get("/api/scanify/snapshots?kind=ulbs").json()), count, "Identical content creates no new snapshot")
        self.assertEqual(len(self.acct.get("/api/scanify/ulbs").json()), len(ulbs), "No duplicate ULBs")
        original = list(self.fake.ulbs)
        self.fake.ulbs = [{"Value": "3098", "Text": "Sample Nagar Panchayat (renamed)"}, {"Value": "3076", "Text": "Fixture Nagar Parishad"}]
        try:
            self.job(kind="ulbs")
        finally:
            self.fake.ulbs = original
        data = {u["app_id"]: u for u in self.acct.get("/api/scanify/ulbs").json()}
        self.assertEqual(data["3098"]["name"], "Sample Nagar Panchayat (renamed)")
        self.assertEqual(data["3098"]["relevant"], 1, "Local relevance survives a rename")
        self.assertEqual(data["3098"]["local_ulb"], "Sample Nagar Panchayat")
        self.assertIsNotNone(data["3196"]["missing_since"], "A ULB missing from the API is kept and marked")
        self.assertEqual(self.acct.get("/api/scanify/ulbs?search=Mahanagar").json()[0]["app_id"], "3196")
        self.job(kind="ulbs")
        self.assertIsNone({u["app_id"]: u for u in self.acct.get("/api/scanify/ulbs").json()}["3196"]["missing_since"])

    def test_employees_custom_header_and_duplicate_names(self):
        self.sync_basics()
        calls = [c for c in self.fake.calls if c.url.path.endswith("UserListByAppId")]
        self.assertEqual(calls[-1].headers["AppId"], "3098")
        self.assertEqual(calls[-1].headers["Authorization"], "Bearer " + TOKEN)
        employees = self.acct.get("/api/scanify/employees?app_id=3098").json()
        dup = [e for e in employees if e["name"] == "Duplicate Name"]
        self.assertEqual(sorted(e["qr_emp_id"] for e in dup), [113, 132])
        self.assertTrue(all(e["duplicate_name"] for e in dup))
        self.job(kind="employees", app_id="3098")
        self.assertEqual(len(self.acct.get("/api/scanify/employees?app_id=3098").json()), len(employees))

    def test_partial_failure_across_relevant_ulbs(self):
        self.sync_basics()
        self.ok(self.acct.post("/api/scanify/ulbs/3098", json={"relevant": True}))
        self.ok(self.acct.post("/api/scanify/ulbs/3076", json={"relevant": True}))
        before = self.acct.get("/api/scanify/employees?app_id=3098").json()
        self.fake.fail_apps = {"3098"}
        try:
            job = self.job(kind="employees")
        finally:
            self.fake.fail_apps = set()
        self.assertEqual(job["status"], "Partially failed")
        self.assertIn("3098", job["error"])
        self.assertEqual(self.acct.get("/api/scanify/employees?app_id=3098").json(), before)
        self.assertTrue(any(e["qr_emp_id"] == 11 for e in self.acct.get("/api/scanify/employees?app_id=3076").json()))
        retry = self.wait(self.ok(self.acct.post(f"/api/scanify/jobs/{job['id']}/retry"))["id"])
        self.assertEqual(retry["status"], "Succeeded")
        self.assertEqual(retry["retry_of"], job["id"])

    def test_identity_mapping_requires_confirmation_and_keeps_history(self):
        self.sync_basics()
        first = self.ok(self.acct.post("/api/scanify/identities", json=dict(app_id="3098", qr_emp_id=152, relation="Works under this ID", actual_name="Worker A",
                                                                       person=self.w1, effective_from="2026-01-01", note="Supervisor confirmed by phone")))["id"]
        self.assertNotEqual(self.field.post("/api/scanify/identities", json=dict(app_id="3098", qr_emp_id=152, relation="Self", actual_name="x", effective_from="2026-01-01", note="x")).status_code, 200)
        listed = self.acct.get("/api/scanify/identities?app_id=3098&qr_emp_id=152").json()
        self.assertEqual(listed[0]["status"], "Proposed")
        self.assertEqual(listed[0]["scanify_name"], "Worker P", "The original Scanify name is preserved")
        self.ok(self.acct.post(f"/api/scanify/identities/{first}", json=dict(decision="Confirm", note="Coordinator message ref 12")))
        second = self.ok(self.acct.post("/api/scanify/identities", json=dict(app_id="3098", qr_emp_id=152, relation="Works under this ID", actual_name="Worker B",
                                                                        person=self.w2, effective_from="2026-03-01", note="Change confirmed")))["id"]
        self.ok(self.acct.post(f"/api/scanify/identities/{second}", json=dict(decision="Confirm", note="Coordinator message ref 19")))
        rows = {r["id"]: r for r in self.acct.get("/api/scanify/identities?app_id=3098&qr_emp_id=152").json()}
        self.assertEqual(rows[first]["effective_to"], "2026-02-28")
        self.assertIsNone(rows[second]["effective_to"])
        with connect() as db:
            self.assertEqual([m["actual_name"] for m in scanify.identity_on(db, "3098", 152, "2026-02-01")], ["Worker A"])
            self.assertEqual([m["actual_name"] for m in scanify.identity_on(db, "3098", 152, "2026-03-05")], ["Worker B"])
            self.assertEqual(db.execute("SELECT name FROM scanify_employee WHERE app_id='3098' AND qr_emp_id=152").fetchone()[0], "Worker P")

    def test_selected_then_remaining(self):
        self.sync_basics()
        ids = {str(x["Value"]) for x in self.fake.ulbs}
        first = sorted(ids)[0]
        for selection, expected in [({"app_ids": [first]}, {first}), ({"remaining": True}, ids - {first})]:
            start = len(self.fake.calls)
            job = self.job(kind="property_counts", all_ulbs=True, from_date="2026-07-06", to_date="2026-07-12", **selection)
            self.assertEqual(job["status"], "Succeeded", job)
            self.assertEqual({r.headers["AppId"] for r in self.fake.calls[start:] if r.url.path.endswith("GetHouseScanifyDetailsData")}, expected)

    def test_fetch_all_ulbs_for_period(self):
        self.sync_basics()
        for kind, endpoint in [("fe_work","GetFEWorkDetailsData"), ("property_counts","GetHouseScanifyDetailsData")]:
            start = len(self.fake.calls)
            job = self.job(kind=kind, all_ulbs=True, from_date="2026-06-08", to_date="2026-06-14")
            self.assertEqual(job["status"], "Succeeded", job)
            calls = [r for r in self.fake.calls[start:] if r.url.path.endswith(endpoint)]
            self.assertEqual({r.headers["AppId"] for r in calls}, {str(x["Value"]) for x in self.fake.ulbs})
            self.assertTrue(all(r.headers["FromDate"]=="2026-06-08" and r.headers["ToDate"]=="2026-06-14" for r in calls))

    def test_fe_import_dates_duplicates_and_headers(self):
        self.sync_basics()
        job = self.job(kind="fe_work", app_id="3098", from_date="2026-01-01", to_date="2026-11-23", search="")
        self.assertEqual(job["status"], "Succeeded")
        call = [c for c in self.fake.calls if c.url.path.endswith("GetFEWorkDetailsData")][-1]
        self.assertEqual((call.headers["AppId"], call.headers["FromDate"], call.headers["ToDate"], call.headers["SearchString"]), ("3098", "2026-01-01", "2026-11-23", ""))
        snap = self.acct.get(f"/api/scanify/snapshots/{job['snapshot']}").json()
        dates = [r["work_date"] for r in snap["records"]]
        self.assertIn("2026-01-06", dates)
        self.assertIn(None, dates, "An impossible date is kept unparsed and flagged")
        duplicates = [r for r in snap["records"] if any("Duplicate" in i for i in r["issues"])]
        self.assertEqual(len(duplicates), 2, "Both duplicate rows are flagged, none discarded")
        summary = {s["emp_code"]: s for s in snap["summary"]}
        self.assertEqual(summary["SD1235"]["days"], 2)
        self.assertEqual(summary["SD1235"]["total"], "4", "Flagged rows are excluded from the period total until reviewed")
        raw = self.acct.get(f"/api/scanify/snapshots/{job['snapshot']}/xlsx")
        self.assertEqual(raw.status_code, 200)
        book = load_workbook(io.BytesIO(raw.content))
        self.assertIn("Period summary", book.sheetnames)

    def test_fe_sheet_direct_from_scanify_without_supervisor(self):
        self.sync_basics()
        self.addCleanup(setattr, self.fake, "fe", self.fake.fe)
        self.fake.fe = [{"date":"06/01/2026", "EmpCode":"FE1", "EmpName":"FE Worker", "EmpType":"Day", "ULB_Name":"Fixture", "Total":4}]
        job = self.job(kind="fe_work", app_id="3098", from_date="2026-01-01", to_date="2026-01-31")
        body = dict(ulb="Fixture", app_id="3098", wage_type="FE wages", snapshot=job["snapshot"],
                    period_from="2026-01-01", period_to="2026-01-31",
                    lines=[dict(label="FE Worker", role="FE", book_ref='["FE1","Day"]', basis="Per FE unit",
                                payees=[dict(name="FE Worker", rate="8")])])
        cid = self.ok(self.acct.post("/api/wage-comparisons", json=body))["id"]
        saved = self.ok(self.acct.get(f"/api/wage-comparisons/{cid}"))
        self.assertEqual(saved["total"], "32")
        self.assertIsNone(saved["field_doc"])
        for client, action in [(self.acct,"Submit"), (self.sig,"Approve")]:
            if action == "Approve":
                self.checks("wage", cid)
            saved = self.ok(self.acct.get(f"/api/wage-comparisons/{cid}"))
            self.ok(client.post(f"/api/wage-comparisons/{cid}/action", json=dict(action=action, version=saved["version"], note="Fixture")))
        self.assertEqual(self.acct.get(f"/api/wage-comparisons/{cid}/xlsx").status_code, 200)

    def test_property_counts_validation_privacy_and_mapping(self):
        self.sync_basics()
        self.ok(self.sig.post("/api/integrations/scanify/settings", json={"house_url": ""}))
        self.assertNotEqual(self.acct.post("/api/scanify/jobs", json=dict(kind="property_counts", app_id="3098", from_date="2026-01-01", to_date="2026-01-31")).status_code, 200,
                            "The House Scanify URL must be configured first")
        self.assertNotEqual(self.sig.post("/api/integrations/scanify/settings", json={"house_url": "http://scanify.example.com/api/Get/GetHouseScanifyDetailsData"}).status_code, 200)
        self.assertNotEqual(self.acct.post("/api/integrations/scanify/settings", json={"house_url": "https://scanify.example.com/api/Get/GetHouseScanifyDetailsData"}).status_code, 200)
        self.ok(self.sig.post("/api/integrations/scanify/settings", json={"house_url": "http://localhost:36926/api/Get/GetHouseScanifyDetailsData"}))
        job = self.job(kind="property_counts", app_id="3098", from_date="2026-01-01", to_date="2026-01-31", user_id="-1")
        self.assertEqual(job["status"], "Succeeded")
        call = [c for c in self.fake.calls if c.url.path.endswith("GetHouseScanifyDetailsData")][-1]
        self.assertEqual((call.headers["UserId"], call.headers["AppId"]), ("-1", "3098"))
        with connect() as db:
            payload = db.execute("SELECT payload FROM scanify_snapshot WHERE id=?", (job["snapshot"],)).fetchone()[0]
        self.assertNotIn("BloodGroup", payload)
        self.assertNotIn("should not be stored", payload)
        snap = self.acct.get(f"/api/scanify/snapshots/{job['snapshot']}").json()
        bad = next(r for r in snap["records"] if r["qr_emp_id"] == 113)
        self.assertIsNone(bad["house"], "Missing counts stay empty, not zero")
        self.assertIsNone(bad["liquid"])
        self.assertTrue(any("LiquidMasterPlateCount is missing" in i for i in bad["issues"]))
        good = next(r for r in snap["records"] if r["qr_emp_id"] == 152)
        self.assertEqual(good["categories"]["H"]["value"], 705)
        self.assertEqual(good["categories"]["S"]["value"], 57)
        self.assertEqual(good["categories"]["M"]["value"], 0)
        record = dict(good, street_master_plate=3, liquid_master_plate=2)
        mapped = scanify.map_counts(record, scanify.SPEC_MAPPING)
        self.assertEqual([mapped[k]["value"] for k in "HSLDM"], [705, 60, 32, 2, 0])

    def test_slow_response_timeout_and_overlapping_snapshots(self):
        self.sync_basics()
        self.ok(self.sig.post("/api/integrations/scanify/settings", json={"house_url": "http://localhost:36926/api/Get/GetHouseScanifyDetailsData", "retries": "1"}))
        first = self.job(kind="property_counts", app_id="3098", from_date="2026-02-01", to_date="2026-02-28")
        self.fake.delay = 0.6
        try:
            started = time.time()
            jid = self.ok(self.acct.post("/api/scanify/jobs", json=dict(kind="property_counts", app_id="3098", from_date="2026-02-01", to_date="2026-02-28")))["id"]
            self.assertLess(time.time() - started, 0.5, "Starting a sync does not wait for the provider")
            time.sleep(0.2)
            self.assertIn(self.acct.get(f"/api/scanify/jobs/{jid}").json()["status"], {"Queued", "Running"})
            self.assertEqual(self.acct.get("/api/integrations/scanify").json()["state"], "Synchronizing")
            self.wait(jid)
        finally:
            self.fake.delay = 0
        before = len(self.fake.calls)
        self.fake.timeout = True
        try:
            job = self.job(kind="property_counts", app_id="3098", from_date="2026-02-01", to_date="2026-02-28")
        finally:
            self.fake.timeout = False
        self.assertEqual(job["status"], "Failed")
        self.assertEqual(len(self.fake.calls) - before, 2, "One retry after a timeout")
        current = [s for s in self.acct.get("/api/scanify/snapshots?kind=property_counts&app_id=3098").json() if s["from_date"] == "2026-02-01" and s["status"] == "Current"]
        self.assertEqual([s["id"] for s in current], [first["snapshot"]], "A failed sync leaves the last good snapshot current")
        overlap = self.job(kind="property_counts", app_id="3098", from_date="2026-02-15", to_date="2026-03-15")
        detail = self.acct.get(f"/api/scanify/snapshots/{overlap['snapshot']}").json()
        self.assertIn(first["snapshot"], [o["id"] for o in detail["overlaps"]], "Overlapping ranges are reported, not added together")
        self.ok(self.sig.post("/api/integrations/scanify/settings", json={"retries": "2"}))

    def test_excel_fallback_and_permissions(self):
        self.sync_basics()
        book = Workbook()
        sheet = book.active
        sheet.append(["Employee ID", "Employee Name", "House Count", "Street Count", "Liquid Count", "Dump Count", "Point Count",
                      "Master Plate Count", "Street Master Plate Count", "Liquid Master Plate Count"])
        sheet.append([501, "Import Worker", 100, 10, 5, 0, 0, 0, 0, 0])
        sheet.append([502, "Import Worker", 90, "", 4, 0, 0, 0, 0, 0])
        out = io.BytesIO()
        book.save(out)
        doc = self.upload("scanify-export.xlsx", out.getvalue(), self.acct)
        result = self.ok(self.acct.post("/api/scanify/import", json=dict(kind="property_counts", doc=doc, app_id="3098", from_date="2026-04-01", to_date="2026-04-07")))
        self.assertTrue(result["new"])
        self.assertTrue(any("StreetCount is missing" in i for i in result["issues"]))
        again = self.ok(self.acct.post("/api/scanify/import", json=dict(kind="property_counts", doc=doc, app_id="3098", from_date="2026-04-01", to_date="2026-04-07")))
        self.assertEqual((again["id"], again["new"]), (result["id"], False), "Duplicate import protection")
        snap = self.acct.get(f"/api/scanify/snapshots/{result['id']}").json()
        self.assertEqual(snap["source"], "Excel import")
        for client in (self.field, self.coord):
            self.assertNotEqual(client.post("/api/scanify/jobs", json=dict(kind="ulbs")).status_code, 200)
            self.assertNotEqual(client.get("/api/scanify/ulbs").status_code, 200)
            self.assertNotEqual(client.get("/api/integrations/scanify").status_code, 200)

    def test_request_validation(self):
        self.configure()
        for body in (dict(kind="fe_work", app_id="abc", from_date="2026-01-01", to_date="2026-01-02"),
                     dict(kind="fe_work", app_id="3098", from_date="2026-02-01", to_date="2026-01-01"),
                     dict(kind="property_counts", app_id="3098", from_date="2026-01-01", to_date="2026-01-02", user_id="all"),
                     dict(kind="unknown")):
            self.assertEqual(self.acct.post("/api/scanify/jobs", json=body).status_code, 400, body)
        self.assertEqual(scanify.iso_from_provider("27/02/2026"), "2026-02-27")
        self.assertIsNone(scanify.iso_from_provider("2026-02-27"))
        with self.assertRaises(ValueError):
            scanify.validate_ulbs({"not": "a list"})


class WageComparisons(Base):
    def team(self, label, counts, payees, accounts=None, **extra):
        keys = ("h", "s", "l", "d", "m")
        return dict(label=label, role="Team" if len(payees) > 1 else "Worker", basis="Per plate", field=dict(zip(keys, counts)),
                    accounts=dict(zip(keys, accounts or counts)), rate_source="Accounts rate card 2026", payees=payees, **extra)

    def manual(self, lines, **extra):
        return {**dict(ulb="Sample Nagar Panchayat", period_from="2026-07-01", period_to="2026-07-07", wage_type="Regular wages",
                       accounts_doc=self.doc, lines=lines), **extra}

    def test_real_example_shared_teams_rounding_and_unique_plates(self):
        body = self.manual([
            self.team("Team 1", (700, 50, 30, 4, 5), [dict(name="Worker A", rate="8", person=self.w1), dict(name="Worker C", rate="8")], accounts=(710, 50, 31, 4, 5)),
            self.team("Team 2", (700, 60, 30, 2, 5), [dict(name="Worker B", rate="7.50", person=self.w2), dict(name="Worker D", rate="7.50")]),
        ])
        result = self.ok(self.acct.post("/api/wage-comparisons/preview", json=body))
        self.assertEqual([l["accepted_total"] for l in result["lines"]], [789, 797])
        self.assertEqual([[p["amount"] for p in l["payees"]] for l in result["lines"]], [["6312", "6312"], ["5978", "5978"]])
        self.assertEqual([p["unrounded"] for p in result["lines"][1]["payees"]], ["5977.50", "5977.50"])
        self.assertEqual([l["proposed"] for l in result["lines"]], ["12624", "11956"])
        self.assertEqual((result["unique_plates"], result["workers"], result["total"], result["blocking"]), ("1586", 4, "24580", 0))

    def test_lower_count_per_category_and_accounts_rate(self):
        body = self.manual([self.team("Worker X", (400, 50, 0, 0, 0), [dict(name="Worker X", rate="8")], accounts=(380, 70, 0, 0, 0),
                                      field_rate="9", field_amount="3600")])
        line = self.ok(self.acct.post("/api/wage-comparisons/preview", json=body))["lines"][0]
        self.assertEqual((line["accepted"]["h"], line["accepted"]["s"], line["accepted_total"]), (380, 50, 430),
                         "Grand totals are equal (450) but each category uses its lower count")
        self.assertEqual(line["payees"][0]["amount"], "3440")
        self.assertEqual(line["difference"], "-160")
        self.assertTrue(any("Supervisor rate Rs.9 differs" in e for e in line["explanation"]))

    def test_missing_counts_block_and_are_not_zero(self):
        body = self.manual([dict(label="Worker Y", field=dict(h=10, s=None, l=0, d=0, m=0), accounts=dict(h=10, s=5, l=0, d=0, m=0),
                                 rate_source="Rate card", payees=[dict(name="Worker Y", rate="8")])])
        result = self.ok(self.acct.post("/api/wage-comparisons/preview", json=body))
        self.assertIsNone(result["lines"][0]["accepted"]["s"])
        self.assertGreater(result["blocking"], 0)
        cid = self.ok(self.acct.post("/api/wage-comparisons", json=body))["id"]
        c = self.acct.get(f"/api/wage-comparisons/{cid}").json()
        self.assertEqual(self.acct.post(f"/api/wage-comparisons/{cid}/action", json=dict(action="Submit", version=c["version"])).status_code, 400)

    def test_snapshot_comparison_requires_mapping_and_identity(self):
        self.configure()
        self.job(kind="ulbs")
        self.job(kind="employees", app_id="3098")
        self.ok(self.sig.post("/api/integrations/scanify/settings", json={"house_url": "http://localhost:36926/api/Get/GetHouseScanifyDetailsData"}))
        job = self.job(kind="property_counts", app_id="3098", from_date="2026-08-03", to_date="2026-08-09")
        line = dict(label="Team Aniket", qr_emp_id=132, actual_staff="Worker B", field=dict(h=640, s=90, l=60, d=0, m=0),
                    payees=[dict(name="Worker B", rate="8", person=self.w2)])
        body = dict(ulb="Sample Nagar Panchayat", app_id="3098", period_from="2026-08-03", period_to="2026-08-09", snapshot=job["snapshot"], lines=[line])
        wrong = dict(body, period_to="2026-08-10")
        self.assertEqual(self.acct.post("/api/wage-comparisons/preview", json=wrong).status_code, 400, "Snapshot period must match")
        result = self.ok(self.acct.post("/api/wage-comparisons/preview", json=body))
        issues = " ".join(result["issues"])
        self.assertIn("Identity not confirmed", issues)
        self.assertEqual((result["lines"][0]["accepted"]["h"], result["lines"][0]["accepted"]["s"]), (640, 87))
        iid = self.ok(self.acct.post("/api/scanify/identities", json=dict(app_id="3098", qr_emp_id=132, relation="Works under this ID", actual_name="Worker B",
                                                                     person=self.w2, effective_from="2026-08-01", note="Coordinator confirmed")))["id"]
        self.ok(self.acct.post(f"/api/scanify/identities/{iid}", json=dict(decision="Confirm", note="Call ref 7")))
        result = self.ok(self.acct.post("/api/wage-comparisons/preview", json=body))
        self.assertEqual(result["blocking"], 0, result["issues"])
        cid = self.ok(self.acct.post("/api/wage-comparisons", json=body))["id"]
        c = self.acct.get(f"/api/wage-comparisons/{cid}").json()
        self.ok(self.acct.post(f"/api/wage-comparisons/{cid}/action", json=dict(action="Submit", version=c["version"])))
        self.checks("wage", cid)
        self.assertEqual(self.acct.post("/api/wage-comparisons", json=body).status_code, 400)
        rates = "/api/wage-comparisons/rates?app_id=3098&wage_type=Regular%20wages&start=2026-08-10"
        self.assertEqual(self.ok(self.acct.get(rates)), [])
        self.assertEqual(self.field.get(rates).status_code, 400)
        version = self.ok(self.acct.get(f"/api/wage-comparisons/{cid}"))["version"]
        self.ok(self.sig.post(f"/api/wage-comparisons/{cid}/action",json=dict(action="Approve",version=version)))
        prior = self.ok(self.acct.get(rates))
        self.assertEqual([(r["name"],r["rate"]) for r in prior],[("Worker B","8")])
        self.assertEqual(self.ok(self.acct.get(rates.replace("08-10","08-09"))),[])
        snap = [s for s in self.acct.get("/api/scanify/snapshots?kind=property_counts").json() if s["id"] == job["snapshot"]][0]
        self.assertEqual(snap["locked"], 1, "A snapshot used for approval is locked")

    def test_approval_is_separate_from_claims_and_payments(self):
        body = self.manual([self.team("Team 9", (100, 0, 0, 0, 0), [dict(name="Worker A", rate="8", person=self.w1, beneficiary=self.b1), dict(name="Unlinked Helper", rate="8")])],
                           pcs=self.pcs, period_from="2026-09-01", period_to="2026-09-07")
        cid = self.ok(self.acct.post("/api/wage-comparisons", json=body))["id"]
        v = lambda: self.acct.get(f"/api/wage-comparisons/{cid}").json()["version"]
        self.ok(self.acct.post(f"/api/wage-comparisons/{cid}/action", json=dict(action="Submit", version=v())))
        self.ok(self.acct.post(f"/api/wage-comparisons/{cid}", json=dict(body, version=v(), note="Reviewed rates")))
        self.checks("wage", cid, coordinator=False)
        self.assertEqual(self.sig.post(f"/api/wage-comparisons/{cid}/action", json=dict(action="Approve", version=v())).status_code, 400, "Coordinator confirmation first")
        self.assertNotEqual(self.acct.post(f"/api/wage-comparisons/{cid}/action", json=dict(action="Confirm", version=v(), note="ok")).status_code, 200)
        self.ok(self.coord.post(f"/api/wage-comparisons/{cid}/action", json=dict(action="Confirm", version=v(), note="Counts match the field book")))
        self.assertNotEqual(self.acct.post(f"/api/wage-comparisons/{cid}/action", json=dict(action="Approve", version=v())).status_code, 200, "Signatory only")
        with connect() as db:
            claims_before = db.execute("SELECT count(*) FROM claim").fetchone()[0]
            payments_before = db.execute("SELECT count(*) FROM payment").fetchone()[0]
        self.ok(self.sig.post(f"/api/wage-comparisons/{cid}/action", json=dict(action="Approve", version=v(), note="Approved")))
        with connect() as db:
            self.assertEqual(db.execute("SELECT count(*) FROM claim").fetchone()[0], claims_before, "Approval creates no claim")
            self.assertEqual(db.execute("SELECT count(*) FROM payment").fetchone()[0], payments_before, "Approval records no payment")
        self.assertEqual(self.acct.post(f"/api/wage-comparisons/{cid}", json=dict(body, version=v())).status_code, 400, "Approved sheets are not edited silently")
        result = self.ok(self.acct.post(f"/api/wage-comparisons/{cid}/claims", json=dict(version=v())))
        self.assertEqual(len(result["created"]), 1)
        self.assertIn("Unlinked Helper", result["skipped"][0])
        linked = next(y for y in self.ok(self.acct.get(f"/api/wage-comparisons/{cid}/payees")) if y["claim"])
        blocked = self.acct.post("/api/wage-payments", json=dict(paid_on="2026-05-12", items=[dict(payee=linked["id"])]))
        self.assertEqual(blocked.status_code, 400)
        self.assertIn("Use wage claim", blocked.json()["detail"])
        payable = next(x for x in self.ok(self.acct.get("/api/v1/payables")) if x["key"] == f"wage-{cid}")
        self.assertEqual(Decimal(payable["left"]), Decimal(800))
        with connect() as db:
            from bank_details import _sheet_rows
            _, direct = _sheet_rows(db, dict(role="Accounts", id=self.acct_id), cid)
            self.assertEqual([r["staff"] for r in direct], ["Unlinked Helper"])
        claim = self.sig.get(f"/api/claims/{result['created'][0]}").json()
        self.assertEqual((claim["stage"], claim["gross"]), ("Submitted", "800"))
        self.assertEqual(self.acct.post(f"/api/wage-comparisons/{cid}/action", json=dict(action="Revise", version=v(), note="change")).status_code, 400)
        with connect() as db:
            self.assertEqual(db.execute("SELECT count(*) FROM payment").fetchone()[0], payments_before)
        self.assertNotEqual(self.field.get(f"/api/wage-comparisons/{cid}").status_code, 200)

    def test_revision_and_exports(self):
        body = self.manual([self.team("Team R", (50, 5, 0, 0, 0), [dict(name="Worker R", rate="7.50")], accounts=(48, 5, 0, 0, 0))],
                           period_from="2026-10-01", period_to="2026-10-07")
        cid = self.ok(self.acct.post("/api/wage-comparisons", json=body))["id"]
        v = lambda i: self.acct.get(f"/api/wage-comparisons/{i}").json()["version"]
        self.ok(self.acct.post(f"/api/wage-comparisons/{cid}/action", json=dict(action="Submit", version=v(cid))))
        self.checks("wage", cid)
        self.ok(self.sig.post(f"/api/wage-comparisons/{cid}/action", json=dict(action="Approve", version=v(cid))))
        raw = self.acct.get(f"/api/wage-comparisons/{cid}/xlsx")
        self.assertEqual(raw.status_code, 200)
        sheet = load_workbook(io.BytesIO(raw.content))["Comparison"]
        values = [c.value for row in sheet.iter_rows() for c in row]
        self.assertIn("Total Accepted Plates", values)
        self.assertIn("Payment is recorded separately in Payments; this sheet is not a payment record.", values)
        self.assertIn("398", values, "53 x 7.50 = 397.50 rounds half-up to 398")
        document = self.acct.get(f"/api/wage-comparisons/{cid}/pdf")
        self.assertTrue(document.content.startswith(b"%PDF"))
        new = self.ok(self.acct.post(f"/api/wage-comparisons/{cid}/action", json=dict(action="Revise", version=v(cid), note="Field book page 4 corrected")))["id"]
        self.assertNotEqual(new, cid)
        revised = dict(body, version=v(new))
        revised["lines"][0]["field"]["h"] = 47
        self.ok(self.acct.post(f"/api/wage-comparisons/{new}", json=revised))
        self.assertEqual(self.acct.get(f"/api/wage-comparisons/{cid}").json()["status"], "Approved", "The original stays approved until the revision is approved")
        self.ok(self.acct.post(f"/api/wage-comparisons/{new}/action", json=dict(action="Submit", version=v(new))))
        self.checks("wage", new)
        self.ok(self.sig.post(f"/api/wage-comparisons/{new}/action", json=dict(action="Approve", version=v(new))))
        self.assertEqual(self.acct.get(f"/api/wage-comparisons/{cid}").json()["status"], "Revised")
        self.assertEqual(self.acct.get(f"/api/wage-comparisons/{new}").json()["total"], "390")


class BankDetails(WageComparisons):
    """Reusable bank details for wage payees; the account holder may differ from the employee."""
    test_revision_and_exports = test_approval_is_separate_from_claims_and_payments = None
    test_real_example_shared_teams_rounding_and_unique_plates = test_lower_count_per_category_and_accounts_rate = None
    test_missing_counts_block_and_are_not_zero = test_snapshot_comparison_requires_mapping_and_identity = None

    def test_saved_once_reused_and_assigned_after_approval(self):
        bad = dict(bank="Fixture Bank", name="Sunita Pathan", account_no="12ab", ifsc="SBIN0001234")
        self.assertEqual(self.acct.post("/api/bank-details", json=bad).status_code, 400, "Account number is checked")
        self.assertEqual(self.acct.post("/api/bank-details", json=dict(bad, account_no="123456789", ifsc="SBIN123")).status_code, 400, "IFSC is checked")
        self.assertNotEqual(self.field.post("/api/bank-details", json=dict(bad, account_no="123456789")).status_code, 200, "Finance only")
        bid = self.ok(self.acct.post("/api/bank-details", json=dict(name="Sunita Pathan", account_no="1234 5678 9012", ifsc="sbin0001234",
                                                                     bank="SBI", employee_name="Farhan Pathan", relation="Family", source="FE", emp_code="FE-77")))["id"]
        self.assertEqual(self.acct.post("/api/bank-details", json=dict(bank="Fixture Bank", name="Someone", account_no="123456789012", ifsc="SBIN0001234")).status_code, 400, "Same account is selected, not saved twice")
        saved = next(x for x in self.acct.get("/api/bank-details").json()["items"] if x["id"] == bid)
        self.assertEqual((saved["name"], saved["employee_name"], saved["ifsc"], saved["account_no"]), ("Sunita Pathan", "Farhan Pathan", "SBIN0001234", "123456789012"))
        self.ok(self.acct.post(f"/api/bank-details/{bid}", json=dict(pc_name="Later Coordinator")))
        self.assertEqual(self.acct.post(f"/api/bank-details/{bid}", json=dict(ifsc="BAD")).status_code, 400, "IFSC is checked on edit")
        self.assertEqual([x["id"] for x in self.acct.get("/api/bank-details/suggest?code=FE-77").json()], [bid])

        body = self.manual([self.team("Team B", (10, 0, 0, 0, 0), [dict(name="Farhan Pathan", rate="5"), dict(name="Bhushan Raut", rate="5")])],
                           period_from="2026-11-01", period_to="2026-11-07")
        cid = self.ok(self.acct.post("/api/wage-comparisons", json=body))["id"]
        v = lambda: self.acct.get(f"/api/wage-comparisons/{cid}").json()["version"]
        self.ok(self.acct.post(f"/api/wage-comparisons/{cid}/action", json=dict(action="Submit", version=v())))
        self.checks("wage", cid)
        self.ok(self.sig.post(f"/api/wage-comparisons/{cid}/action", json=dict(action="Approve", version=v())))
        self.assertEqual(self.acct.get(f"/api/wage-comparisons/{cid}/bank-sheet").status_code, 400, "Every payee needs bank details first")
        payees = self.acct.get(f"/api/wage-comparisons/{cid}/payees").json()
        farhan = next(x for x in payees if x["name"] == "Farhan Pathan")
        bhushan = next(x for x in payees if x["name"] == "Bhushan Raut")
        before = self.acct.get(f"/api/wage-comparisons/{cid}").json()
        self.ok(self.acct.post(f"/api/wage-comparisons/payees/{farhan['id']}/bank", json=dict(beneficiary=bid)))
        own = self.ok(self.acct.post("/api/bank-details", json=dict(bank="Fixture Bank", name="Bhushan Raut", account_no="555566667777", ifsc="HDFC0000123")))["id"]
        self.ok(self.acct.post(f"/api/wage-comparisons/payees/{bhushan['id']}/bank", json=dict(beneficiary=own)))
        after = self.acct.get(f"/api/wage-comparisons/{cid}").json()
        self.assertEqual((after["status"], after["total"]), (before["status"], before["total"]), "Bank details never change the approved sheet")
        self.assertEqual([x["id"] for x in self.acct.get("/api/bank-details/suggest?name=farhan pathan").json()], [bid], "Used before, so it is suggested next time")
        raw = self.acct.get(f"/api/wage-comparisons/{cid}/bank-sheet")
        self.assertEqual(raw.status_code, 200, raw.text)
        values = [c.value for row in load_workbook(io.BytesIO(raw.content)).active.iter_rows() for c in row]
        for expected in ("Sunita Pathan", "Farhan Pathan", "123456789012", "SBIN0001234", "Later Coordinator", "Family", 50.0, 100.0):
            self.assertIn(expected, values)
        with connect() as db:
            self.assertEqual(db.execute("SELECT count(*) FROM payment WHERE beneficiary=?", (bid,)).fetchone()[0], 0, "The sheet records no payment")


    def test_delete_unused_and_archive_used_bank_details(self):
        spare = self.ok(self.acct.post("/api/bank-details", json=dict(bank="Fixture Bank", name="Spare Account", account_no="80808080", ifsc="UTIB0000001")))["id"]
        self.assertNotEqual(self.field.post(f"/api/bank-details/{spare}/delete", json={}).status_code, 200, "Finance only")
        self.assertTrue(self.ok(self.acct.post(f"/api/bank-details/{spare}/delete", json={}))["deleted"])
        self.assertNotIn(spare, [x["id"] for x in self.acct.get("/api/bank-details").json()["items"]])
        used = self.ok(self.acct.post("/api/bank-details", json=dict(bank="Fixture Bank", name="Used Account", account_no="90909090", ifsc="UTIB0000002")))["id"]
        body = self.manual([self.team("Team Del", (4, 0, 0, 0, 0), [dict(name="Del Worker", rate="5")])], period_from="2026-11-10", period_to="2026-11-11")
        cid = self.ok(self.acct.post("/api/wage-comparisons", json=body))["id"]
        pid = self.acct.get(f"/api/wage-comparisons/{cid}/payees").json()[0]["id"]
        self.ok(self.acct.post(f"/api/wage-comparisons/payees/{pid}/bank", json=dict(beneficiary=used)))
        result = self.ok(self.acct.post(f"/api/bank-details/{used}/delete", json={}))
        self.assertEqual((result["deleted"], result["archived"]), (False, True), "Used details are archived, not deleted")
        self.assertEqual(self.acct.get(f"/api/wage-comparisons/{cid}/payees").json()[0]["holder"], "Used Account", "The sheet keeps its account")
        self.assertEqual(self.acct.get("/api/bank-details/suggest?name=Used Account").json(), [], "Archived details are not suggested")
        self.assertIn("archived", self.acct.post("/api/bank-details", json=dict(bank="Fixture Bank", name="X", account_no="90909090", ifsc="UTIB0000002")).json()["detail"])
        self.ok(self.acct.post(f"/api/bank-details/{used}/restore", json={}))
        self.assertEqual([x["id"] for x in self.acct.get("/api/bank-details/suggest?name=Used Account").json()], [used])

    def test_edit_account_number_in_place_or_as_new_version(self):
        bid = self.ok(self.acct.post("/api/bank-details", json=dict(bank="Fixture Bank", name="Typo Holder", account_no="70707070", ifsc="UTIB0000003")))["id"]
        same = self.ok(self.acct.post(f"/api/bank-details/{bid}", json=dict(name="Right Holder", account_no="70707071", ifsc="UTIB0000004")))["id"]
        self.assertEqual(same, bid, "Unused details are corrected in place")
        row = next(x for x in self.acct.get("/api/bank-details").json()["items"] if x["id"] == bid)
        self.assertEqual((row["name"], row["account_no"], row["ifsc"]), ("Right Holder", "70707071", "UTIB0000004"))
        body = self.manual([self.team("Team Edit", (2, 0, 0, 0, 0), [dict(name="Edit Worker", rate="5")])], period_from="2026-11-12", period_to="2026-11-13")
        cid = self.ok(self.acct.post("/api/wage-comparisons", json=body))["id"]
        pid = self.acct.get(f"/api/wage-comparisons/{cid}/payees").json()[0]["id"]
        self.ok(self.acct.post(f"/api/wage-comparisons/payees/{pid}/bank", json=dict(beneficiary=bid)))
        self.assertEqual(self.ok(self.acct.post(f"/api/bank-details/{bid}", json=dict(account_no="70707072")))["id"], bid, "Wage sheet use alone still edits in place")
        with connect() as db:
            db.execute("INSERT INTO payment(type,person,beneficiary,amount,date,ref,purpose) VALUES('Bank payment',?,?,'10','2026-11-14','EDIT-REF-1','fixture')", (self.w1, bid))
            db.commit()
        new = self.ok(self.acct.post(f"/api/bank-details/{bid}", json=dict(account_no="70707073")))["id"]
        self.assertNotEqual(new, bid, "Paid account is kept; the correction is a new record")
        items = {x["id"]: x for x in self.acct.get("/api/bank-details").json()["items"]}
        self.assertTrue(items[bid]["archived"])
        self.assertEqual((items[bid]["account_no"], items[new]["account_no"]), ("70707072", "70707073"))
        self.assertEqual(self.acct.get(f"/api/wage-comparisons/{cid}/payees").json()[0]["beneficiary"], new, "Sheet payees move to the corrected account")
        with connect() as db:
            self.assertEqual(db.execute("SELECT beneficiary FROM payment WHERE ref='EDIT-REF-1'").fetchone()[0], bid, "Payment keeps the account it was paid to")

    def test_bank_sheet_side_by_side_period_sheet_and_pc_name(self):
        self.assertEqual(self.acct.post("/api/bank-details", json=dict(name="No Bank", account_no="61616161", ifsc="UTIB0000009")).status_code, 400, "Bank name is required")
        own = self.ok(self.acct.post("/api/bank-details", json=dict(bank="SARASWAT CO-OPERATIVE BANK", name="Santosh Kadam", account_no="510000000530990", ifsc="SRCB0000345")))["id"]
        body = self.manual([self.team("Santosh & Shalini", (400, 19, 0, 0, 0), [dict(name="Santosh Kadam", rate="8"), dict(name="Shalini Kadam", rate="8")])],
                           period_from="2026-06-08", period_to="2026-06-14")
        cid = self.ok(self.acct.post("/api/wage-comparisons", json=body))["id"]
        v = lambda: self.acct.get(f"/api/wage-comparisons/{cid}").json()["version"]
        self.ok(self.acct.post(f"/api/wage-comparisons/{cid}/action", json=dict(action="Submit", version=v())))
        self.checks("wage", cid)
        self.ok(self.sig.post(f"/api/wage-comparisons/{cid}/action", json=dict(action="Approve", version=v())))
        self.ok(self.acct.post(f"/api/wage-comparisons/{cid}/pc-name", json=dict(pc_name="Vaibhav Sir")))
        for y in self.acct.get(f"/api/wage-comparisons/{cid}/payees").json():
            self.ok(self.acct.post(f"/api/wage-comparisons/payees/{y['id']}/bank", json=dict(beneficiary=own)))
        raw = self.acct.get(f"/api/wage-comparisons/{cid}/bank-sheet?paid_from=YES BANK&remark=FE WAGES")
        self.assertEqual(raw.status_code, 200, raw.text)
        grid = [[c.value for c in row] for row in load_workbook(io.BytesIO(raw.content)).active.iter_rows()]
        head = next(r for r in grid if r and r[0] == "Sr. No")
        rows_ = [dict(zip(head, r)) for r in grid if r and isinstance(r[0], int)]
        self.assertEqual(len(rows_), 2, "One row per worker")
        first, second = rows_
        self.assertEqual((first["PC NAME"], first["H&M"], first["S&L"], first["RATE"], first["IN A/C"], first["PERIOD"]), ("Vaibhav Sir", 400, 19, 8, 3352, "8.6.26 to 14.6.26"))
        self.assertIsNone(second["H&M"], "Team plates are shown once")
        self.assertEqual((second["WORKING STAFF NAME"], second["BANK HOLDER NAME"], second["ACCOUNT NUMBER"], second["BANK"]),
                         ("Shalini Kadam", "Santosh Kadam", "510000000530990", "SARASWAT CO-OPERATIVE BANK"))
        self.assertEqual(second["PARTICULARS"], "FE WAGES FROM 8.6.26 to 14.6.26 (419@8) FOR SHALINI KADAM")
        self.assertEqual((second["PAID FROM (BANK/GPAY)"], second["REMARK"]), ("YES BANK", "FE WAGES"))
        flat = [c for r in grid for c in r]
        self.assertIn("Total plates: 419", flat)
        week = self.acct.get("/api/bank-sheets?start=2026-06-08&end=2026-06-14")
        self.assertEqual(week.status_code, 200, week.text)
        self.assertIn("Shalini Kadam", [c.value for row in load_workbook(io.BytesIO(week.content)).active.iter_rows() for c in row])
        self.assertEqual(self.acct.get("/api/bank-sheets?start=2030-01-01&end=2030-01-07").status_code, 400)
        self.assertNotEqual(self.field.get("/api/bank-sheets?start=2026-06-08&end=2026-06-14").status_code, 200, "Finance only")

    def _approved_with_bank(self, label, payees, start, end):
        body = self.manual([self.team(label, (10, 0, 0, 0, 0), [dict(name=n, rate="5") for n in payees])], period_from=start, period_to=end)
        cid = self.ok(self.acct.post("/api/wage-comparisons", json=body))["id"]
        v = lambda: self.acct.get(f"/api/wage-comparisons/{cid}").json()["version"]
        self.ok(self.acct.post(f"/api/wage-comparisons/{cid}/action", json=dict(action="Submit", version=v())))
        self.checks("wage", cid)
        self.ok(self.sig.post(f"/api/wage-comparisons/{cid}/action", json=dict(action="Approve", version=v())))
        ys = self.acct.get(f"/api/wage-comparisons/{cid}/payees").json()
        for n, y in enumerate(ys):
            bid = self.ok(self.acct.post("/api/bank-details", json=dict(bank="Pay Bank", name=y["name"], account_no=f"4{cid:04d}{n:04d}", ifsc="UTIB0000100")))["id"]
            self.ok(self.acct.post(f"/api/wage-comparisons/payees/{y['id']}/bank", json=dict(beneficiary=bid)))
        return cid, self.acct.get(f"/api/wage-comparisons/{cid}/payees").json()

    def test_revision_rechecks_original_and_shared_payment_references(self):
        cid, workers = self._approved_with_bank("Revision check", ["One", "Two"], "2026-03-08", "2026-03-14")
        def action(sid, step):
            url = f"/api/wage-comparisons/{sid}"
            version = self.ok(self.acct.get(url))["version"]
            client = self.sig if step == "Approve" else self.acct
            return client.post(url+"/action", json=dict(action=step, version=version, note="Review source"))
        revised = self.ok(action(cid, "Revise"))["id"]
        self.ok(action(revised, "Submit"))
        self.checks("wage", revised)
        batch = self.ok(self.acct.post("/api/wage-payments", json=dict(paid_on="2026-03-15",
            items=[dict(payee=w["id"], utr="SHARED8871") for w in workers])))
        blocked = action(revised, "Approve")
        self.assertEqual(blocked.status_code, 400)
        self.assertIn("recorded payments", blocked.text)
        self.assertIn("recorded payments", action(cid, "Revise").text)
        self.assertEqual(self.ok(self.acct.get(f"/api/wage-comparisons/{cid}"))["status"], "Approved")
        def shared():
            return [r for r in self.ok(self.acct.get("/api/reports/payment-checks"))["rows"] if r[1]=="SHARED8871"]
        self.assertEqual(shared(), [], "One bulk reference within wages is valid")
        self.put("payments", type="Company QR", person=self.w1, date="2026-03-15", amount="100",
                 ref="shared 8871", purpose="Cross-register example")
        self.assertEqual(len(shared()), 3)
        for wid in batch["ids"]:
            self.ok(self.acct.post(f"/api/wage-payments/{wid}/reverse", json=dict(reason="Bank returned the transfer")))
        self.assertEqual(shared(), [])
        self.ok(action(revised, "Approve"))
        self.assertEqual(self.ok(self.acct.get(f"/api/wage-comparisons/{cid}"))["status"], "Revised")
        self.assertEqual(self.field.get("/api/reports/payment-checks").status_code, 400)
        self.assertEqual(self.field.get("/api/reports/open-balances").status_code, 400)

    def test_mark_paid_bulk_reverse_and_list(self):
        cid, ys = self._approved_with_bank("Pay Team", ["Pay One", "Pay Two"], "2026-05-04", "2026-05-10")
        a, b = ys
        self.assertNotEqual(self.field.post("/api/wage-payments", json=dict(paid_on="2026-05-12", items=[dict(payee=a["id"], utr="UTR0001")])).status_code, 200, "Finance only")
        self.assertEqual(self.acct.post("/api/wage-payments", json=dict(paid_on="2099-01-01", items=[dict(payee=a["id"], utr="UTR0001")])).status_code, 400, "No future dates")
        paid_before = Decimal({m["key"]: m for m in self.acct.get("/api/dashboard").json()["metrics"]}["paid"]["value"])
        r = self.ok(self.acct.post("/api/wage-payments", json=dict(paid_on="2026-05-12", paid_from="YES BANK", items=[dict(payee=a["id"], utr="BULK123"), dict(payee=b["id"], utr="BULK123")])))
        self.assertEqual((r["count"], r["total"]), (2, "100"), "One bulk transfer may cover several payees")
        self.assertEqual(self.acct.post("/api/wage-payments", json=dict(paid_on="2026-05-12", items=[dict(payee=a["id"], utr="NEW999")])).status_code, 400, "Paid once")
        status = self.acct.get("/api/wage-payments/status").json()[str(cid)]
        self.assertEqual((status["state"], status["paid"]), ("Paid", 2))
        dash = {m["key"]: m for m in self.acct.get("/api/dashboard").json()["metrics"]}
        self.assertEqual(Decimal(dash["paid"]["value"]) - paid_before, Decimal("100"), "Overview counts wage payments as paid")
        paid = self.acct.get(f"/api/wage-comparisons/{cid}/payees").json()
        self.assertEqual({x["utr"] for x in paid}, {"BULK123"})
        listed = self.acct.get("/api/wage-payments?search=BULK123").json()
        self.assertEqual((listed["count"], listed["total"]), (2, "100"))
        wid = listed["items"][0]["id"]
        self.assertEqual(self.acct.post(f"/api/wage-payments/{wid}/reverse", json=dict(reason="")).status_code, 400, "Reason required")
        self.ok(self.acct.post(f"/api/wage-payments/{wid}/reverse", json=dict(reason="Returned by bank")))
        self.assertEqual(self.acct.get("/api/wage-payments/status").json()[str(cid)]["state"], "Part paid")
        self.assertEqual(self.acct.get("/api/wage-payments?search=BULK123").json()["count"], 1)
        self.assertEqual(self.acct.get("/api/wage-payments?search=BULK123&reversed=1").json()["items"][0]["reverse_reason"] in ("Returned by bank", ""), True)
        query = "?start=2026-05-12&end=2026-05-12&ulb=Sample%20Nagar%20Panchayat"
        ledger = self.ok(self.acct.get("/api/reports/recorded-payments"+query))["rows"]
        self.assertEqual(len([r for r in ledger if r[6] == "BULK123"]), 1)
        dash = self.ok(self.acct.get("/api/dashboard"+query))
        self.assertEqual(sum(Decimal(r[-1]) for r in ledger), Decimal(next(m["value"] for m in dash["metrics"] if m["key"]=="paid")))
        version = self.ok(self.acct.get(f"/api/wage-comparisons/{cid}"))["version"]
        skipped = self.ok(self.acct.post(f"/api/wage-comparisons/{cid}/claims", json=dict(version=version)))["skipped"]
        self.assertEqual(sum("already paid" in reason for reason in skipped), 1)
        cid2, ys2 = self._approved_with_bank("Other Team", ["Other One"], "2026-05-04", "2026-05-10")
        self.assertEqual(self.acct.post("/api/wage-payments", json=dict(paid_on="2026-05-13", items=[dict(payee=ys2[0]["id"], utr="BULK123")])).status_code, 400, "UTR from another transfer is refused")
        raw = self.acct.get("/api/wage-payments/xlsx?search=Pay")
        self.assertEqual(raw.status_code, 200)

    def test_upload_filled_sheet_marks_rows_paid(self):
        cid, ys = self._approved_with_bank("Upload Team", ["Up One", "Up Two"], "2026-04-06", "2026-04-12")
        raw = self.acct.get("/api/bank-sheets?start=2026-04-06&end=2026-04-12")
        self.assertEqual(raw.status_code, 200, raw.text)
        book = load_workbook(io.BytesIO(raw.content))
        sheet = book.active
        head = None
        for row in sheet.iter_rows():
            values = [c.value for c in row]
            if values and values[0] == "Sr. No":
                head = values
                continue
            if head and isinstance(values[0], int):
                rec = dict(zip(head, row))
                if rec["WORKING STAFF NAME"].value == "Up One":
                    rec["PAID ON"].value = "14.4.26"
        out = io.BytesIO(); book.save(out)
        doc = self.upload("filled.xlsx", out.getvalue(), self.acct)
        preview = self.ok(self.acct.post("/api/wage-payments/import", json=dict(document=doc)))
        self.assertEqual([x["name"] for x in preview["ready"]], ["Up One"])
        self.assertEqual(preview["ready"][0]["paid_on"], "2026-04-14")
        done = self.ok(self.acct.post("/api/wage-payments/import", json=dict(document=doc, commit=True)))
        self.assertEqual(done["count"], 1)
        again = self.ok(self.acct.post("/api/wage-payments/import", json=dict(document=doc)))
        self.assertEqual((again["ready"], again["skipped"][0]["reason"]), ([], "Already marked paid."))
        unpaid = load_workbook(io.BytesIO(self.acct.get("/api/bank-sheets?start=2026-04-06&end=2026-04-12").content)).active
        names = [c.value for row in unpaid.iter_rows() for c in row]
        self.assertIn("Up Two", names)
        self.assertNotIn("Up One", names, "The weekly sheet lists unpaid rows by default")

    def test_employee_picker_lists_known_employees(self):
        with connect() as db:
            db.execute("INSERT OR IGNORE INTO scanify_ulb(app_id,name,first_seen,last_seen,created,modified) VALUES('9901','Picker Nagar Parishad','x','x','x','x')")
            db.execute("INSERT OR IGNORE INTO scanify_employee(app_id,qr_emp_id,name,first_seen,last_seen,created,modified) VALUES('9901',4411,'Picker Employee','x','x','x','x')")
            db.commit()
        found = self.ok(self.acct.get("/api/bank-details/employees?source=Scanify&search=picker"))
        self.assertIn(dict(name="Picker Employee", code="4411", ulb="Picker Nagar Parishad", source="Scanify", has_bank=False), found["employees"])
        self.assertEqual(self.ok(self.acct.get("/api/bank-details/employees?source=FE&search=picker"))["employees"], [], "Filtered by source")
        self.assertEqual(self.ok(self.acct.get("/api/bank-details/employees?ulb=Other ULB&search=picker"))["employees"], [], "Filtered by ULB")
        self.assertNotEqual(self.field.get("/api/bank-details/employees").status_code, 200, "Finance only")

class ExpensePolicies(Base):
    def test_expense_sheet_audit_and_budget(self):
        self.confirm("auto_band_chart")
        self.put("people", name="Sheet reviewer", role="Auditor", login="sheet-audit", password="review-only-secret")
        reviewer = self.login("sheet-audit", "review-only-secret")
        doc = self.upload("fixture-trip.txt", b"Fixture trip only", self.field)
        cid = self.put("claims", client=self.field, kind="Expenses", person=self.w1, ulb="Sample Nagar Panchayat",
                       title="Trip expenses", start="2026-08-01", end="2026-08-01", stated_total="90",
                       lines=[dict(category="Auto", date="2026-08-01", gross="90", source=doc)])
        path = f"/api/expense-audit/{cid}"
        self.assertNotEqual(self.field.get(path).status_code, 200)
        record = self.ok(reviewer.get(path))
        self.assertEqual(record["stated_total"], "90")
        self.ok(reviewer.post(path+"/budget", json=dict(version=record["version"], allocated="60", reference="Fixture allocation")))
        record = self.ok(reviewer.get(path))
        self.assertEqual(record["budget"]["remaining"], "-30")
        url = path+"/lines/"+str(record["lines"][0]["id"])
        body = dict(version=record["version"], decision="Accepted", passing="50", verified_km="3", source=doc, note="Verified trip distance")
        self.assertEqual(self.ok(reviewer.post(url+"?preview=true", json=body))["eligible"], "50")
        self.ok(reviewer.post(url, json=body))
        self.assertNotEqual(reviewer.post(url, json=body).status_code, 200)
        record = self.ok(reviewer.get(path))
        self.assertEqual((record["pending"],record["projected_balance"],record["balance"]), ("40","50","90"))
        self.assertEqual(record["budget"]["after_review"], "10")
        self.assertEqual(reviewer.get(path+f"/evidence/{doc}").content, b"Fixture trip only")
        self.ok(reviewer.post(url, json={**body,"version":record["version"],"decision":"Clarification requested"}))
        record = self.ok(reviewer.get(path))
        self.assertEqual((record["pending"],record["hold_amount"]), ("0","90"))
        self.ok(reviewer.post(url, json={**body, "version": record["version"]}))
        record = self.ok(reviewer.get(path))
        did = next(d["id"] for d in record["lines"][0]["deductions"] if d["status"] == "Proposed")
        self.ok(self.sig.post(f"/api/claims/{cid}/action", json=dict(action="Approve deduction",
                         version=record["version"], deduction=did)))
        record = self.ok(reviewer.get(path))
        self.assertEqual((record["pending"],record["balance"],record["deductions"]), ("0","50","40"))

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        r = cls.acct.post("/api/policies", json={"load_reference": True})
        r.raise_for_status()
        cls.policies = {p["code"]: p for p in cls.acct.get("/api/policies").json()["policies"] if p["status"] == "Pending confirmation"}

    def confirm(self, code, start="2026-01-01"):
        current = [p for p in self.acct.get("/api/policies").json()["policies"] if p["code"] == code]
        if any(p["status"] == "Confirmed" for p in current):
            return
        pid = next(p["id"] for p in current if p["status"] == "Pending confirmation")
        self.assertNotEqual(self.acct.post(f"/api/policies/{pid}", json=dict(decision="Confirm", effective_from=start, note="x")).status_code, 200, "Signatory only")
        self.ok(self.sig.post(f"/api/policies/{pid}", json=dict(decision="Confirm", effective_from=start, note="Approved by management, ref FIX-1")))

    def evaluate(self, **line):
        return self.ok(self.acct.post("/api/expenses/evaluate", json={"date": "2026-08-10", **line}))

    def expense(self, lines, when=("2026-08-01", "2026-08-10"), person=None):
        body = dict(kind="Expenses", person=person or self.w1, ulb="Sample Nagar Panchayat", beneficiary=self.b1, title="Fixture expense sheet",
                    start=when[0], end=when[1], lines=lines)
        return self.put("claims", client=self.acct, **body)

    def test_a_pending_policies_are_not_applied(self):
        self.assertIn("petrol_per_km", self.policies)
        result = self.evaluate(category="Petrol", claimed="200", verified_km="80", has_evidence=True, date="2025-12-31")
        self.assertIsNone(result["eligible"])
        self.assertTrue(any("No confirmed" in i for i in result["issues"]))

    def test_reference_example_petrol_deduction_is_proposed_until_approved(self):
        self.confirm("petrol_per_km")
        self.confirm("water_bottle")
        self.confirm("auto_band_chart")
        lines = [dict(date="2026-08-02", category="Petrol", gross="200", source=self.doc, description="Four local journeys of 20 km",
                      fields=dict(tracko_km="80", distance_km="80", bill_number="PB-1001", vendor="Fixture Fuel", bill_date="2026-08-02")),
                 dict(date="2026-08-03", category="Xerox", gross="180", source=self.doc, description="Copies"),
                 dict(date="2026-08-04", category="Travelling", gross="2298", source=self.doc, description="Train and bus"),
                 dict(date="2026-08-05", category="Water bottle", gross="120", description="Six days", fields=dict(days="6")),
                 dict(date="2026-08-06", category="Auto", gross="240", description="Station to office", fields=dict(distance_km="22")),
                 dict(date="2026-08-07", category="Other expenses", gross="290", source=self.doc, description="Courier")]
        cid = self.expense(lines)
        check = self.ok(self.acct.get(f"/api/claims/{cid}/policy-check"))
        self.assertEqual(check["summary"]["claimed"], "3328")
        petrol = next(l for l in check["lines"] if l["category"] == "Petrol")
        self.assertEqual((petrol["eligible"], petrol["proposed_deduction"]), ("169.60", "30.40"))
        other = next(l for l in check["lines"] if l["category"] == "Other expenses")
        self.assertTrue(other["manual_review"], "Other expenses still need their own verification")
        self.assertEqual(next(l for l in check["lines"] if l["category"] == "Auto")["eligible"], "240")
        self.ok(self.acct.post(f"/api/claims/{cid}/policy-deductions", json=dict(version=check["version"], source=self.doc)))
        claim = self.sig.get(f"/api/claims/{cid}").json()
        proposed = [d for d in claim["deduction_rows"] if d["status"] == "Proposed"]
        self.assertEqual([d["amount"] for d in proposed], ["30.40"])
        url = "/api/reports/deduction-report?start=2026-08-02&end=2026-08-02&status="
        ref = f"FL-{cid:05d}"
        self.assertEqual([r[5] for r in self.ok(self.acct.get(url+"proposed"))["rows"] if r[0]==ref], ["30.40"])
        self.assertFalse([r for r in self.ok(self.acct.get(url+"Approved"))["rows"] if r[0]==ref])
        lines = self.ok(self.acct.get("/api/reports/expense-register?start=2026-08-03&end=2026-08-03"))["rows"]
        self.assertEqual([r[5] for r in lines if r[0]==ref], ["Xerox"])
        self.assertEqual(claim["balance"], "3328", "A proposed deduction does not reduce the balance")
        again = self.acct.get(f"/api/claims/{cid}/policy-check").json()
        self.assertEqual(self.acct.post(f"/api/claims/{cid}/policy-deductions", json=dict(version=again["version"], source=self.doc)).status_code, 400, "No duplicate proposals")
        self.assertNotEqual(self.acct.post(f"/api/claims/{cid}/action", json=dict(action="Approve deduction", deduction=proposed[0]["id"], version=claim["version"])).status_code, 200)
        self.ok(self.sig.post(f"/api/claims/{cid}/action", json=dict(action="Approve deduction", deduction=proposed[0]["id"], version=claim["version"])))
        self.assertEqual(self.sig.get(f"/api/claims/{cid}").json()["balance"], "3297.60")

    def test_auto_band_boundaries(self):
        self.confirm("auto_band_chart")
        cases = {"1.50": "30", "1.51": "40", "2.50": "40", "2.51": "50", "10.50": "120", "23.50": "250", "0": "30"}
        for km, expected in cases.items():
            self.assertEqual(self.evaluate(category="Auto", claimed="500", claimed_km=km)["eligible"], expected, km)
        self.assertEqual(self.evaluate(category="Auto", claimed="25", claimed_km="1.2")["eligible"], "25", "The lower of claim and band")
        for km in ("23.51", "30", "2.505"):
            result = self.evaluate(category="Auto", claimed="300", claimed_km=km)
            self.assertIsNone(result["eligible"], km)
            self.assertTrue(result["manual_review"])
        self.assertTrue(self.evaluate(category="Auto", claimed="40", claimed_km="2", separate_auto=True)["manual_review"])

    def test_policy_dates_and_car_authorization(self):
        self.confirm("petrol_per_km")
        pid = self.ok(self.acct.post("/api/policies", json=dict(code="petrol_per_km", params={"rate": "2.50"}, source_note="Revised petrol rate memo (fixture)")))["id"]
        self.ok(self.sig.post(f"/api/policies/{pid}", json=dict(decision="Confirm", effective_from="2026-12-01", note="Memo FIX-2")))
        self.assertEqual(self.evaluate(category="Petrol", claimed="500", verified_km="100", has_evidence=True, date="2026-11-30")["eligible"], "212.00")
        self.assertEqual(self.evaluate(category="Petrol", claimed="500", verified_km="100", has_evidence=True, date="2026-12-02")["eligible"], "250.00")
        self.confirm("car_per_km")
        car = self.evaluate(category="Car travel", claimed="700", verified_km="100", has_evidence=True)
        self.assertEqual(car["eligible"], "600")
        self.assertTrue(car["manual_review"])
        self.assertFalse(self.evaluate(category="Car travel", claimed="700", verified_km="100", has_evidence=True, authorization_ref="Director approval 4")["manual_review"])

    def test_duplicate_bills_company_payments_and_accessories(self):
        self.confirm("room_accessory")
        line = dict(date="2026-08-03", category="Stationery", gross="450", source=self.doc, description="Registers",
                    fields=dict(bill_number="INV-77", vendor="Fixture Stores", bill_date="2026-08-03"))
        first = self.expense([line])
        second = self.expense([dict(line, fields=dict(bill_number="inv 77", vendor="Fixture Stores", bill_date="2026-08-03"))], person=self.w2)
        check = self.acct.get(f"/api/claims/{second}/policy-check").json()
        self.assertTrue(any(f"FL-{first:05d}" in i for i in check["lines"][0]["issues"]), check["lines"][0]["issues"])
        preview = self.evaluate(category="Stationery", claimed="450", bill_number="INV-77", vendor="Other vendor", bill_date="2026-08-03", has_evidence=True)
        self.assertTrue(any("also appears" in i for i in preview["issues"]))
        paid = self.evaluate(category="Transportation", claimed="10000", payer="Company QR", has_evidence=True)
        self.assertEqual((paid["eligible"], paid["proposed_deduction"]), ("0", "10000"))
        fan = self.evaluate(category="Room accessories", item="Fan", qty="3", claimed="3900", unit_price="1300", has_evidence=True)
        self.assertEqual(fan["eligible"], "2500")
        self.assertTrue(self.evaluate(category="Room accessories", item="Cooler", claimed="4000", has_evidence=True)["manual_review"])

    def test_water_and_fooding_overlap(self):
        self.confirm("water_bottle")
        self.confirm("fooding_daily_rate")
        self.expense([dict(date="2026-08-20", category="Fooding", basis="Claimed amount", gross="210", description="Travel day meals", fields=dict(days="1"))],
                     when=("2026-08-20", "2026-08-20"))
        water = self.expense([dict(date="2026-08-20", category="Water bottle", gross="20", description="One bottle", fields=dict(days="1"))],
                             when=("2026-08-20", "2026-08-21"))
        check = self.acct.get(f"/api/claims/{water}/policy-check").json()
        self.assertTrue(any("Fooding also claimed" in i for i in check["lines"][0]["issues"]))
        native = self.evaluate(category="Water bottle", claimed="20", days="1", native_place="yes")
        self.assertEqual(native["eligible"], "0")
        food = self.evaluate(category="Fooding", claimed="300", days="1", unit_rate="250")
        self.assertIsNone(food["eligible"], "Rs.250 is not one of the confirmed SOP rates")
        self.assertEqual(self.evaluate(category="Fooding", claimed="700", days="2", unit_rate="310")["eligible"], "620")


class IntakeReview(Base):
    def test_document_metadata_corrections_and_verification(self):
        did = self.upload("expense whatsapp.txt", b"Expense sheet fixture: total 3328", self.acct)
        dup = self.upload("copy of sheet.txt", b"Expense sheet fixture: total 3328", self.field)
        review = self.ok(self.acct.get(f"/api/documents/{did}/review"))
        self.assertEqual(review["meta"]["status"], "Unverified")
        self.assertIn(dup, [d["id"] for d in review["duplicates"]], "Same file from another sender is flagged")
        self.assertIn("sender", review["missing"])
        self.assertEqual(self.acct.post(f"/api/documents/{did}/review", json=dict(action="Verify")).status_code, 400)
        self.ok(self.acct.post(f"/api/documents/{did}/review", json=dict(sender="Field employee (fixture)", received_at="2026-11-12T16:01",
                                                                        source_channel="WhatsApp (downloaded manually)", doc_type="Expense sheet",
                                                                        ulb="Sample Nagar Panchayat", person=self.w1, period_from="2026-08-11", period_to="2026-08-20",
                                                                        values={"total": "3328"})))
        self.ok(self.acct.post(f"/api/documents/{did}/review", json=dict(values={"total": "3330"}, action="Verify")))
        review = self.ok(self.acct.get(f"/api/documents/{did}/review"))
        self.assertEqual(review["meta"]["status"], "Verified")
        self.assertTrue(any(h["field"] == "value:total" and h["old"] == "3328" and h["new"] == "3330" for h in review["history"]))
        self.assertEqual(self.acct.post(f"/api/documents/{did}/review", json=dict(sender="changed")).status_code, 400, "Verified details are not silently edited")
        self.assertNotEqual(self.field.post(f"/api/documents/{dup}/review", json=dict(sender="x")).status_code, 200)
        with connect() as db:
            self.assertEqual(db.execute("SELECT count(*) FROM claim WHERE title LIKE '%whatsapp%'").fetchone()[0], 0)


class RegistersAndPayments(Base):
    def approve(self, cid):
        v = lambda: self.sig.get(f"/api/claims/{cid}").json()["version"]
        self.ok(self.acct.post(f"/api/claims/{cid}/action", json=dict(action="Verify", version=v())))
        self.ok(self.sig.post(f"/api/claims/{cid}/action", json=dict(action="Approve", version=v(), note="Fixture approval")))

    def expense(self, gross, when="2026-06-10"):
        return self.put("claims", client=self.acct, kind="Expenses", person=self.w1, ulb="Sample Nagar Panchayat", beneficiary=self.b1, title="Fixture claim",
                        start=when, end=when, lines=[dict(date=when, category="Stationery", gross=gross, source=self.doc, description="Fixture")])

    def payment(self, typ, amount, ref, when="2026-06-12", client=None, **extra):
        extra = {"person": self.w1, "beneficiary": self.b1, **extra}
        return self.put("payments", client=client or self.acct, type=typ, date=when, amount=amount, purpose="Fixture", ref=ref, **extra)

    def test_management_comparison_boundaries_permissions_and_export(self):
        for i, (when, amount) in enumerate([("2024-02-26", "500"), ("2024-02-27", "10.05"),
                                           ("2024-02-28", "0.08"), ("2024-02-29", "1.11"),
                                           ("2024-03-01", "3.02"), ("2024-03-02", "400")]):
            self.payment("Company QR", amount, f"LEAP-TEST-{i}", when=when)
        qs = "?start=2024-02-29&end=2024-03-01&ulb=Sample%20Nagar%20Panchayat"
        route = "/api/management/payments"
        data = self.ok(self.acct.get(route+qs))
        self.assertEqual((data["previous_start"], data["previous_end"], data["counts"]),
                         ("2024-02-27", "2024-02-28", [2, 2]))
        self.assertEqual(data["total"], dict(label="Recorded payments", previous="10.13", current="4.13", change="-6.00"))
        self.assertEqual(data["sources"][0]["change"], "-6.00")
        self.assertEqual(self.ok(self.acct.get(route+qs.replace("Sample", "Other")))["locations"], [])
        self.assertEqual(self.field.get(route+qs).status_code, 400)
        for start in ("2024-03-02", "2022-01-01", "2024-02-30", "0001-01-01"):
            self.assertEqual(self.acct.get(route+qs.replace("2024-02-29", start)).status_code, 400)
        report = "/api/reports/payment-comparison"+qs
        self.assertEqual(self.ok(self.acct.get(report))["rows"][0][-3:], ["10.13", "4.13", "-6.00"])
        book = load_workbook(io.BytesIO(self.acct.get(report+"&format=xlsx").content))
        self.assertEqual(list(book.active.values)[-1][-3:], (10.13, 4.13, -6))

    def test_advance_deadline_overdue_and_settlement(self):
        person = self.put("people", name="Advance Holder", role="FS", pcs=self.pcs, ulb="Sample Nagar Panchayat")
        bank = self.put("beneficiaries", name="Advance Holder", bank="Fixture Bank", ifsc="TEST0000002", account_no="000000022")
        self.put("mappings", person=person, beneficiary=bank, note="Fixture mapping")
        old = self.payment("Advance issued", "2000", "ADV-OLD-1", when="2026-01-05", person=person, beneficiary=bank)
        fresh = self.payment("Advance issued", "1000", "ADV-NEW-1", when=date.today().isoformat(), person=person, beneficiary=bank)
        reg = self.ok(self.acct.get("/api/registers/advances")).get("advances")
        rows = {a["ref"]: a for a in reg}
        self.assertEqual(rows["ADV-OLD-1"]["due"], "2026-01-12", "Seven days from actual issuance")
        self.assertTrue(rows["ADV-OLD-1"]["overdue"])
        self.assertFalse(rows["ADV-NEW-1"]["overdue"])
        claim = self.put("claims", client=self.acct, kind="Expenses", person=person, ulb="Sample Nagar Panchayat", beneficiary=bank, title="Settlement",
                         start="2026-01-10", end="2026-01-10", lines=[dict(date="2026-01-10", category="Stationery", gross="1500", source=self.doc, description="Fixture")])
        self.approve(claim)
        self.put("allocations", client=self.acct, payment=old, claim=claim, amount="1500")
        rows = {a["ref"]: a for a in self.acct.get("/api/registers/advances").json()["advances"]}
        self.assertEqual((rows["ADV-OLD-1"]["settled"], rows["ADV-OLD-1"]["outstanding"]), ("1500", "500"))
        self.assertIn("Expenses submitted", rows["ADV-OLD-1"]["status"])
        with connect() as db:
            self.assertEqual(db.execute("SELECT count(*) FROM claim WHERE title LIKE '%salary%'").fetchone()[0], 0, "No automatic salary deduction")

    def test_duplicate_references_partial_payments_and_allocation_limits(self):
        claim = self.expense("1000")
        self.approve(claim)
        pay = self.payment("Bank payment", "600", "UTR-FIX-0001")
        self.assertEqual(self.acct.post("/api/records/payments", json=dict(type="Bank payment", person=self.w1, beneficiary=self.b1, date="2026-06-12", amount="5", purpose="x", ref=" utr-fix-0001 ")).status_code, 409)
        self.put("allocations", client=self.acct, payment=pay, claim=claim, amount="400")
        self.assertEqual(self.acct.post("/api/records/allocations", json=dict(payment=pay, claim=claim, amount="300")).status_code, 400, "Cannot exceed what remains of the payment")
        status = {p["ref"]: p for p in self.acct.get("/api/registers/payments").json()}
        self.assertEqual((status["UTR-FIX-0001"]["status"], status["UTR-FIX-0001"]["unallocated"]), ("Partially allocated", "200"))
        payable = {p["claim"]: p for p in self.acct.get("/api/registers/payables").json()}
        self.assertEqual(payable[claim]["remaining"], "600")
        employee = self.payment("Employee paid", "300", "QR-EMP-77")
        self.assertNotEqual(self.acct.post("/api/records/allocations", json=dict(payment=employee, claim=claim, amount="300")).status_code, 200, "Employee QR never settles")
        company = self.payment("Company QR", "600", "QR-CO-77")
        self.put("allocations", client=self.acct, payment=company, claim=claim, amount="600")
        self.assertEqual(self.sig.get(f"/api/claims/{claim}").json()["stage"], "Paid")
        self.assertNotEqual(self.acct.post("/api/records/allocations", json=dict(payment=pay, claim=claim, amount="1")).status_code, 200, "No duplicate settlement")
        status = {p["ref"]: p for p in self.acct.get("/api/registers/payments").json()}
        self.assertTrue(status["QR-EMP-77"]["status"].startswith("Employee-paid"))

    def test_private_server_and_report_boundaries(self):
        from private_server import hostname, create_owner
        self.assertEqual(hostname("Ledger.Example.TS.net"), "ledger.example.ts.net")
        for invalid in ("", "*", "public.*.com", "https://example.com", "example.com:443"):
            with self.assertRaises(ValueError):
                hostname(invalid)
        with self.assertRaisesRegex(ValueError, "already exists"):
            create_owner("Second", "other", "not-a-real-login")
        self.assertEqual(self.field.get("/api/reports/recorded-payments").status_code, 400)
        self.assertEqual(self.acct.get("/api/reports/recorded-payments?start=2026-07-01&end=2026-06-01").status_code, 400)

    def test_dashboard_keeps_amounts_separate_and_reports_export(self):
        claim = self.expense("750", when="2026-05-02")
        self.approve(claim)
        dash = self.ok(self.acct.get("/api/dashboard"))
        metrics = {m["key"]: m for m in dash["metrics"]}
        self.assertIn("approved_payable", metrics)
        self.assertIn("paid", metrics)
        self.assertNotEqual(metrics["approved_payable"]["value"], metrics["paid"]["value"])
        for name in self.acct.get("/api/reports").json():
            for fmt_ in ("json", "xlsx", "pdf"):
                response = self.acct.get(f"/api/reports/{name}?format={fmt_}")
                self.assertEqual(response.status_code, 200, f"{name} {fmt_}: {response.text[:200]}")
            if fmt_ == "pdf":
                self.assertTrue(response.content.startswith(b"%PDF"))
        audit = self.ok(self.acct.get("/api/audit?search=Allocated"))
        self.assertIsInstance(audit, list)

    def test_unauthorized_financial_actions_and_auditor(self):
        auditor = self.put("people", name="Fixture Auditor", role="Auditor", ulb="", login="auditor", password="auditor-only-secret")
        self.assertNotEqual(self.acct.post("/api/records/people", json=dict(name="x", role="Auditor", login="aud2", password="auditor-only-secret")).status_code, 200,
                            "Only a signatory creates an auditor")
        aud = self.login("auditor", "auditor-only-secret")
        self.assertEqual(aud.get("/api/reports/payment-register").status_code, 200)
        self.assertEqual(aud.get("/api/audit").status_code, 200)
        self.assertEqual(aud.get("/api/dashboard").status_code, 200)
        for path, body in (("/api/records/payments", dict(type="Bank payment", person=self.w1, beneficiary=self.b1, date="2026-06-01", amount="1", purpose="x", ref="AUD-1")),
                           ("/api/scanify/jobs", dict(kind="ulbs")), ("/api/policies", dict(load_reference=True)),
                           ("/api/wage-comparisons", dict()), ("/api/payment-batches", dict(name="x", claims=[]))):
            self.assertIn(aud.post(path, json=body).status_code, {400, 401, 403}, path)
            self.assertIn(self.field.post(path, json=body).status_code, {400, 401, 403}, path)
        for path in ("/api/dashboard", "/api/registers/payments", "/api/audit", "/api/reports/expense-register"):
            self.assertNotEqual(self.field.get(path).status_code, 200, path)
            self.assertNotEqual(self.coord.get(path).status_code, 200, path)
        claim = self.expense("10")
        self.assertNotEqual(self.field.post(f"/api/claims/{claim}/action", json=dict(action="Verify", version=self.sig.get(f"/api/claims/{claim}").json()["version"])).status_code, 200)
        v = self.sig.get(f"/api/claims/{claim}").json()["version"]
        self.ok(self.acct.post(f"/api/claims/{claim}/action", json=dict(action="Verify", version=v)))
        v = self.sig.get(f"/api/claims/{claim}").json()["version"]
        self.assertEqual(self.acct.post(f"/api/claims/{claim}/action", json=dict(action="Approve", version=v, note="x")).status_code, 400, "Accounts cannot authorize")


class FoodingWeeks(Base):
    def roster(self, week="2026-08-03", adjustment="0"):
        from datetime import date as d, timedelta
        begin = d.fromisoformat(week)
        days = [dict(date=(begin + timedelta(days=i)).isoformat(), breakfast=True, lunch=True, dinner=i < 5, reason="") for i in range(7)]
        body = dict(person=self.w1, ulb="Sample Nagar Panchayat", week_start=week, days=days, rates=dict(breakfast="50", lunch="80", dinner="80"),
                    note="Rates per coordinator message (fixture)", previous_adjustment=adjustment)
        if adjustment != "0":
            body.update(previous_week="2026-07-27", adjustment_reason="Absent on 30 July")
        return self.ok(self.acct.post("/api/fooding-rosters", json=body))["id"]

    def act(self, client, rid, action, **extra):
        v = self.acct.get(f"/api/fooding-rosters/{rid}").json()["version"]
        return client.post(f"/api/fooding-rosters/{rid}/action", json=dict(action=action, version=v, **extra))

    def test_next_week_requires_review_and_approvals_record_no_payment(self):
        rid = self.roster(adjustment="80")
        roster = self.acct.get(f"/api/fooding-rosters/{rid}").json()
        self.assertEqual((roster["gross"], roster["payable"]), ("1310", "1230"))
        self.ok(self.act(self.acct, rid, "Submit"))
        self.assertEqual(self.act(self.coord, rid, "Confirm").status_code, 400, "An adjustment needs the coordinator's note")
        self.ok(self.act(self.coord, rid, "Confirm", note="Absence confirmed"))
        self.assertNotEqual(self.act(self.acct, rid, "Approve").status_code, 200)
        with connect() as db:
            before = db.execute("SELECT count(*) FROM payment").fetchone()[0]
        self.ok(self.act(self.sig, rid, "Approve", note="Approved"))
        with connect() as db:
            self.assertEqual(db.execute("SELECT count(*) FROM payment").fetchone()[0], before)
        nxt = self.ok(self.acct.post(f"/api/fooding-rosters/{rid}/next-week"))["id"]
        copy = self.acct.get(f"/api/fooding-rosters/{nxt}").json()
        self.assertEqual((copy["week_start"], copy["status"], copy["adjustment"]), ("2026-08-10", "Draft", "0"))
        self.assertTrue(copy["payload"]["review_required"])
        self.assertEqual(self.act(self.acct, nxt, "Submit").status_code, 400, "Copied eligibility must be reviewed")
        days = copy["payload"]["days"]
        days[2].update(breakfast=0, lunch=0, dinner=0, reason="Leave")
        self.ok(self.acct.post(f"/api/fooding-rosters/{nxt}/edit", json=dict(version=copy["version"], days=days, rates=copy["payload"]["rates"],
                                                                         note="Copied; Wednesday leave")))
        self.assertEqual(self.acct.get(f"/api/fooding-rosters/{nxt}").json()["gross"], "1100")
        self.ok(self.act(self.acct, nxt, "Submit", eligibility_reviewed=True, note="Checked leave with coordinator"))
        self.assertEqual(self.acct.post(f"/api/fooding-rosters/{nxt}/edit", json=dict(version=99, days=days)).status_code, 400)
        raw = self.acct.get(f"/api/fooding-rosters/{rid}/xlsx")
        self.assertEqual(raw.status_code, 200)


class FoodingList(Base):
    """The weekly fooding list from the "Process-Fooding dt.12.12.26" sheet."""
    WEEK, NEXT = "2026-08-03", "2026-08-10"

    def person(self, name, ulb="Sample Nagar Panchayat", bank=False, **rates):
        body = dict(name=name, ulb=ulb, pcs=self.pcs, unit="KSA", **(rates or dict(breakfast="50", lunch="100", dinner="100")))
        if bank:
            body["beneficiary"] = self.put("beneficiaries", name=name, bank="Fixture Bank", ifsc="TEST0000009", account_no="0009" + str(abs(hash(name)) % 10**8))
        return self.ok(self.acct.post("/api/fooding-weeks/staff", json=body))["id"]

    def week(self, start=None, client=None):
        return self.ok((client or self.acct).get("/api/fooding-weeks", params=dict(start=start or self.WEEK)))

    def row(self, pid, start=None, client=None):
        return next(x for x in self.week(start, client)["items"] if x["person"] == pid)

    def act(self, client, action, *pids, start=None, **extra):
        items = [dict(id=x["id"], version=x["version"]) for x in self.week(start)["items"] if x["person"] in pids]
        return client.post("/api/fooding-weeks/action", json=dict(items=items, action=action, **extra))

    def pay(self, *pids, start=None, utr="", **extra):
        items = [dict(id=x["id"], version=x["version"], utr=utr) for x in self.week(start)["items"] if x["person"] in pids]
        return self.acct.post("/api/fooding-weeks/pay", json=dict(items=items, paid_on="2026-08-03", **extra))

    def notices(self, client):
        return [x["text"] for x in self.ok(client.get("/api/review/notices"))["items"] if x["type"] == "fooding"]

    def test_week_from_list_to_payment_and_leave_next_week(self):
        a, b, c = self.person("Food A", bank=True), self.person("Food B", bank=True), self.person("Food C", lunch="80")
        self.assertEqual(self.acct.post("/api/fooding-weeks/staff", json=dict(name="No rate", ulb="X", pcs=self.pcs)).status_code, 400)
        self.assertEqual(self.coord.post("/api/fooding-weeks/prepare", json=dict(week_start=self.WEEK)).status_code, 400)
        self.assertEqual(self.acct.post("/api/fooding-weeks/prepare", json=dict(week_start="2026-08-04")).status_code, 400, "Weeks start on Monday")
        self.ok(self.acct.post("/api/fooding-weeks/prepare", json=dict(week_start=self.WEEK, people=[a, b, c])))
        self.assertEqual((self.row(a)["gross"], self.row(c)["gross"], self.row(c)["days"]), ("1750", "560", dict(breakfast=0, lunch=7, dinner=0)))
        # Coordinator approves one, holds one, asks a change on one. Accounts is told and sees it in its own column.
        self.ok(self.act(self.acct, "Submit", a, b, c))
        self.assertTrue(any("waiting for you" in t for t in self.notices(self.coord)))
        self.ok(self.act(self.coord, "Confirm", a))
        self.assertEqual(self.act(self.coord, "Coordinator hold", b).status_code, 400, "A hold needs a reason")
        self.ok(self.act(self.coord, "Coordinator hold", b, note="On leave from Tuesday"))
        self.ok(self.act(self.coord, "Ask change", c, note="Five days only"))
        self.assertEqual([(x["status"], x["coord_decision"], x["accounts_decision"]) for x in (self.row(a), self.row(b), self.row(c))],
                         [("Coordinator confirmed", "Approved", "Include"), ("On hold", "Hold", "Include"), ("Draft", "Change asked", "Draft")])
        self.assertTrue(any("1 approved, 1 change asked, 1 hold" in t for t in self.notices(self.acct)))
        self.ok(self.acct.post("/api/fooding-weeks/seen", json=dict(week_start=self.WEEK)))
        self.assertFalse(any("answered" in t for t in self.notices(self.acct)))
        # Release from hold tells Accounts again. Accounts cannot approve; a held person cannot be approved or paid.
        self.assertEqual(self.act(self.sig, "Approve", a, b).status_code, 400, "All or none")
        self.assertEqual(self.row(a)["status"], "Coordinator confirmed")
        self.ok(self.act(self.coord, "Release", b, note="Joined back"))
        self.assertTrue(any("1 released" in t for t in self.notices(self.acct)))
        self.assertNotEqual(self.act(self.acct, "Approve", a).status_code, 200)
        self.assertEqual(self.pay(a, utr="FOODUTR1").status_code, 400, "Not approved yet")
        self.ok(self.act(self.sig, "Approve", a, b))
        # One transfer for two people; the reference cannot be used again; the total reaches the payments report.
        self.ok(self.pay(a, b, utr="FOODUTR1", paid_from="Yes Bank"))
        self.assertEqual((self.row(a)["status"], self.row(a)["payment"]["utr"]), ("Paid", "FOODUTR1"))
        self.assertNotIn("payment", self.row(a, client=self.coord), "Bank and payment details stay with Accounts")
        from registers import recorded_payments
        with connect() as db:
            got = [r["amount"] for r in recorded_payments(db, "", "", "") if r["source"] == "Weekly fooding" and r["reference"] == "FOODUTR1"]
        self.assertEqual(got, ["1750", "1750"])
        # Coordinator without a login: Accounts records what was said, never without a note.
        days = [dict(d, breakfast=0, lunch=1 if i < 5 else 0) for i, d in enumerate(self.row(c)["meal_days"])]
        x = self.row(c)
        self.ok(self.acct.post(f"/api/fooding-rosters/{x['id']}/edit", json=dict(version=x["version"], days=days, rates=x["rates"], note="Five days")))
        self.ok(self.act(self.acct, "Submit", c))
        self.assertEqual(self.act(self.acct, "Confirm", c, on_behalf=True).status_code, 400)
        self.assertEqual(self.act(self.acct, "Confirm", c, note="Approved").status_code, 400, "Must be marked as on behalf")
        self.ok(self.act(self.acct, "Confirm", c, on_behalf=True, note="WhatsApp 3 Aug"))
        self.ok(self.act(self.sig, "Approve", c))
        self.assertEqual(self.pay(c, utr="FOODUTR1", mode="UPI").status_code, 400, "Reference already used")
        self.assertEqual(self.pay(c, utr="FOODUTR2").status_code, 400, "No bank account for a bank transfer")
        # Cancel (not to pay) and undo it.
        self.ok(self.act(self.acct, "Cancel", c, note="Left the work"))
        self.assertEqual(self.week()["totals"]["to_pay"], "0")
        self.ok(self.act(self.acct, "Uncancel", c))
        self.assertEqual((self.row(c)["status"], self.row(c)["coord_decision"]), ("Draft", ""))
        # Last week's leave comes off the next list by itself, also when that list is already drafted.
        self.ok(self.acct.post("/api/fooding-weeks/prepare", json=dict(week_start=self.NEXT, people=[a, b])))
        rid = self.row(a)["id"]
        leave = lambda days, i=rid: self.acct.post(f"/api/fooding-weeks/{i}/leave", json=dict(days=days, reason="Attendance from office"))
        self.assertEqual(leave([dict(date="2026-08-12", lunch=1)]).status_code, 400, "Not a day of that week")
        self.ok(leave([dict(date="2026-08-04", breakfast=1, lunch=1, dinner=1), dict(date="2026-08-05", lunch=1)]))
        n = self.row(a, self.NEXT)
        self.assertEqual((n["leave_deduction"], n["adjustment"], n["payable"]), ("350", "350", "1400"))
        self.assertEqual(self.row(b, self.NEXT)["adjustment"], "0")
        self.ok(leave([dict(date="2026-08-05", lunch=1)]))
        self.assertEqual(self.row(a, self.NEXT)["adjustment"], "100", "Correcting the leave corrects the draft")
        self.assertEqual(self.acct.post(f"/api/fooding-weeks/{rid}/unpay", json=dict(note="Returned by bank")).status_code, 400, "Leave is recorded on it")
        # Once the list has left draft the leave behind it cannot be removed; cancelling the list gives it back.
        self.ok(self.act(self.acct, "Submit", a, start=self.NEXT))
        self.assertEqual(leave([]).status_code, 400)
        self.assertEqual(self.act(self.coord, "Confirm", a, start=self.NEXT).status_code, 400, "A deduction needs the coordinator's note")
        self.ok(self.act(self.acct, "Cancel", a, start=self.NEXT, note="On long leave"))
        self.ok(self.acct.post("/api/fooding-weeks/prepare", json=dict(week_start="2026-08-17", people=[a])))
        self.assertEqual(self.row(a, "2026-08-17")["adjustment"], "100")
        self.assertEqual(self.act(self.acct, "Uncancel", a, start=self.NEXT).status_code, 200)
        self.assertEqual(self.row(a, self.NEXT)["adjustment"], "0", "The same leave is never taken twice")

    def test_leave_register_leaves_days_out_and_cancel_moves_the_deduction(self):
        a, b = self.person("Food Leave", bank=True), self.person("Food Away")
        self.ok(self.acct.post("/api/review/holidays", json=dict(person=a, day="2026-07-07", to="2026-07-08")))
        self.ok(self.acct.post("/api/review/holidays", json=dict(person=b, day="2026-07-06", to="2026-07-12")))
        made = self.ok(self.acct.post("/api/fooding-weeks/prepare", json=dict(week_start="2026-07-06", people=[a, b])))
        self.assertEqual((made["count"], made["away"]), (1, ["Food Away"]))
        self.assertEqual((self.row(a, "2026-07-06")["gross"], self.row(a, "2026-07-06")["on_leave"]), ("1250", ["2026-07-07", "2026-07-08"]))
        for client, action in ((self.acct, "Submit"), (self.coord, "Confirm"), (self.sig, "Approve")):
            self.ok(self.act(client, action, a, start="2026-07-06"))
        self.ok(self.pay(a, start="2026-07-06", utr="LEAVEUTR1"))
        for start in ("2026-07-13", "2026-07-20"):
            self.ok(self.acct.post("/api/fooding-weeks/prepare", json=dict(week_start=start, people=[a])))
        rid = self.row(a, "2026-07-06")["id"]
        self.ok(self.acct.post(f"/api/fooding-weeks/{rid}/leave", json=dict(days=[dict(date="2026-07-06", lunch=1)], reason="Coordinator said")))
        self.assertEqual([self.row(a, s)["adjustment"] for s in ("2026-07-13", "2026-07-20")], ["100", "0"])
        self.ok(self.act(self.acct, "Cancel", a, start="2026-07-13", note="Not needed"))
        self.assertEqual(self.row(a, "2026-07-20")["adjustment"], "100", "The deduction moves to the next draft")
        self.assertEqual(self.act(self.acct, "Uncancel", a, start="2026-07-13").status_code, 200)
        self.assertEqual([self.row(a, s)["adjustment"] for s in ("2026-07-13", "2026-07-20")], ["0", "100"])

    def test_leave_larger_than_a_week_is_carried_on_and_unpay(self):
        a = self.person("Food Carry", bank=True)
        self.ok(self.acct.post("/api/fooding-weeks/prepare", json=dict(week_start="2026-06-01", people=[a])))
        self.ok(self.act(self.acct, "Submit", a, start="2026-06-01"))
        self.ok(self.act(self.coord, "Confirm", a, start="2026-06-01"))
        self.ok(self.act(self.sig, "Approve", a, start="2026-06-01"))
        self.ok(self.pay(a, start="2026-06-01", utr="CARRYUTR1"))
        rid = self.row(a, "2026-06-01")["id"]
        self.ok(self.acct.post(f"/api/fooding-weeks/{rid}/unpay", json=dict(note="Returned by bank")))
        self.ok(self.pay(a, start="2026-06-01", utr="CARRYUTR1"))
        every = [dict(date=f"2026-06-0{i}", breakfast=1, lunch=1, dinner=1) for i in range(1, 8)]
        self.ok(self.acct.post(f"/api/fooding-weeks/{rid}/leave", json=dict(days=every, reason="Absent all week")))
        self.ok(self.acct.post("/api/fooding-weeks/staff", json=dict(person=a, breakfast="0", lunch="100", dinner="0")))
        for start, cut in (("2026-06-08", "700"), ("2026-06-15", "700"), ("2026-06-22", "350"), ("2026-06-29", "0")):
            self.ok(self.acct.post("/api/fooding-weeks/prepare", json=dict(week_start=start, people=[a])))
            self.assertEqual(self.row(a, start)["adjustment"], cut)

    def fooding_file(self, rows):
        from openpyxl import Workbook
        book = Workbook()
        ws = book.active
        ws["B1"], ws["B2"] = "Fooding List [ Field Supervisor & Staff ]", "For the period :   04.05.26 to 10.05.26"
        head = ["Unit", "ULB/PLACE", "NAME", "Co-ordinator", "Approved / Hold", "No.of Days", "Rate", "Breakfast", "No.of Days", "Rate", "Lunch",
                "No.of Days", "Rate", "Dinner", "Current  Week Total", "Deductions (Old/Other)", "Payable Total", "Details"]
        for i, h in enumerate(head):
            ws.cell(3, 2 + i, h)
        for n, r in enumerate(rows, 4):
            for i, v in enumerate(r):
                ws.cell(n, 2 + i, v)
        ws["D30"], ws["D31"] = "Approval As on 04.05.26", "Fixture Coordinator"
        out = io.BytesIO()
        book.save(out)
        return self.upload("fooding.xlsx", out.getvalue(), self.acct)

    def test_coordinator_stays_after_restart_and_changes_reach_expenses(self):
        """The app keeps field supervisors and team members in step at every start. A coordinator must never be lost by it."""
        import supervisor_expenses as se
        from database import connect, transaction
        coord = self.put("people", name="Restart Coordinator", role="PCS", ulb="Place A")
        who = self.ok(self.acct.post("/api/fooding-weeks/staff", json=dict(name="Restart Person", ulb="Place A", pcs=coord, lunch="80")))["id"]
        # The same coordinator typed on an expense bill is the same person, not a second one.
        sup = self.ok(self.acct.post("/api/supervisor-expenses/supervisors", json=dict(name="Restart Supervisor", pc_name="Restart Coordinator", ulb="Place A")))
        with connect() as db:
            self.assertEqual(db.execute("SELECT count(*) FROM person WHERE name='Restart Coordinator'").fetchone()[0], 1)
            self.assertEqual(db.execute("SELECT pcs FROM person WHERE id=?", (sup["person"],)).fetchone()[0], coord)
        now_ = lambda: next(x for x in self.ok(self.acct.get("/api/fooding-weeks/staff")) if x["person"] == who)
        with transaction() as db:
            se.sync_all(db)
        self.assertEqual((now_()["pcs"], now_()["ulb"]), (coord, "Place A"))
        # A new coordinator and place chosen on Fooding staff are still there after the next start.
        self.ok(self.acct.post("/api/fooding-weeks/staff", json=dict(person=who, ulb="Place B", pcs=self.pcs)))
        with transaction() as db:
            se.sync_all(db)
        self.assertEqual((now_()["pcs"], now_()["ulb"]), (self.pcs, "Place B"))
        with connect() as db:
            self.assertEqual(db.execute("SELECT p.person FROM fs_supervisor s JOIN fs_pc p ON p.id=s.pc WHERE s.person=?", (who,)).fetchone()[0], self.pcs)

    def test_week_totals_for_home_approvals_and_payments(self):
        start = "2026-02-02"
        a, b, c = (self.person(f"Totals Person {n}", bank=True) for n in "ABC")
        line = lambda client=None: next(x for x in self.ok((client or self.acct).get("/api/fooding-weeks/summary")) if x["week_start"] == start)
        self.ok(self.acct.post("/api/fooding-weeks/prepare", json=dict(week_start=start, people=[a, b, c])))
        self.assertEqual(line()["draft"], 3)
        self.ok(self.act(self.acct, "Submit", a, b, start=start))
        self.assertEqual(line(self.coord)["coordinator"], 2, "The coordinator sees their own team")
        self.ok(self.act(self.coord, "Confirm", a, b, start=start))
        self.assertEqual((line()["draft"], line()["sign"], line()["sign_amount"]), (1, 2, "3500"))
        self.ok(self.act(self.sig, "Approve", a, start=start))
        self.assertEqual((line()["sign"], line()["to_pay"], line()["approved"], line()["paid"]), (1, 1, "1750", "0"))
        self.ok(self.pay(a, start=start, utr="TOTALSUTR01"))
        self.assertEqual((line()["to_pay"], line()["approved"], line()["paid"]), (0, "1750", "1750"))
        self.assertEqual(self.field.get("/api/fooding-weeks/summary").status_code, 400)

    def test_audit_days_are_indian_days(self):
        from database import transaction
        with transaction() as db:
            db.execute("INSERT INTO audit(actor,event,entity,entity_id,detail,time) VALUES(NULL,'Returned: late night fixture','claim',NULL,'','2026-01-04T19:30:00+00:00')")
        found = lambda **q: [x for x in self.ok(self.acct.get("/api/audit", params=q)) if "late night fixture" in x["event"]]
        self.assertEqual(len(found(start="2026-01-05", end="2026-01-05")), 1, "01:00 in India on 5 January")
        self.assertEqual(found(start="2026-01-04", end="2026-01-04"), [])
        report = self.ok(self.acct.get("/api/reports/audit-exceptions", params=dict(format="json", start="2026-01-05", end="2026-01-05")))
        self.assertEqual([r[0] for r in report["rows"] if "late night fixture" in r[2]], ["2026-01-05 01:00"])

    def test_office_fooding_format_upload_and_download(self):
        known = self.person("Ravi Kumar Sample")
        doc = self.fooding_file([
            ["KSA", "PLACE A", "NEW PERSON ONE", "Fixture Coordinator", "Approve", 5, 50, "=G4*H4", 5, 80, "=J4*K4", 4, 80, "=M4*N4", None, 80, "=R", "210/- 05.05.26 To 09.05.26"],
            ["KSA", "PLACE B", "RAVI KUMAR SAMPEL", "NEW COORD", "Hold", 7, 50, "=x", 7, 100, "=x", 7, 100, "=x", None, None, None, "250"],
            ["KSA", "PLACE B", "NO DAYS PERSON", "NEW COORD", "Approve", None, 50, "=+G6*H6", None, 80, "=+G6*K6", None, None, "=+G6*N6", None, None, None, "210 Rs/- Per Day"],
            ["KSA", "PLACE B", "TOO MANY", "NEW COORD", "Approve", 9, 50, None, 0, 80, None, 0, 80, None, None, None, None, ""]])
        send = lambda **p: self.acct.post("/api/fooding-weeks/import", json=dict(document=doc, **p))
        seen = self.ok(send())
        self.assertEqual((seen["week_start"], seen["ready"], seen["total"], seen["held"]), ("2026-05-04", 2, "890", "1750"))
        self.assertEqual([bool(r["problem"]) for r in seen["rows"]], [False, False, True, True])
        near = next(x for x in seen["ask"] if x["name"] == "RAVI KUMAR SAMPEL")
        self.assertEqual(near["near"], known)
        self.assertEqual(send(commit=True).status_code, 400, "A close name is asked, never guessed")
        done = self.ok(send(commit=True, matches={near["key"]: known}))
        self.assertEqual((done["count"], done["skipped"]), (2, 2))
        items = {x["worker_name"]: x for x in self.week("2026-05-04")["items"]}
        one = items["NEW PERSON ONE"]
        self.assertEqual((one["status"], one["gross"], one["adjustment"], one["payable"]), ("Draft", "970", "80", "890"))
        self.assertEqual([d["lunch"] for d in one["meal_days"]], [0, 1, 1, 1, 1, 1, 0], "Dates written in Details place the days")
        self.assertEqual([bool(r["warn"]) for r in seen["rows"]], [False, False, True, False])
        self.assertEqual((items["Ravi Kumar Sample"]["status"], items["Ravi Kumar Sample"]["coordinator_name"]), ("On hold", "NEW COORD"))
        self.assertIn("NO DAYS PERSON", {s["name"] for s in self.ok(self.acct.get("/api/fooding-weeks/staff"))}, "Rates are kept for next week")
        # Rates that do not add up to the daily amount in Details are saved but flagged until corrected.
        s = next(x for x in self.ok(self.acct.get("/api/fooding-weeks/staff")) if x["name"] == "NO DAYS PERSON")
        self.assertTrue(s["note"].startswith("Check the rates"))
        made = self.ok(self.acct.post("/api/fooding-weeks/prepare", json=dict(week_start="2026-05-11", people=[s["person"]])))
        self.assertEqual(made["check"], ["NO DAYS PERSON"])
        self.ok(self.acct.post("/api/fooding-weeks/staff", json=dict(person=s["person"], dinner="80", note=s["note"])))
        self.assertEqual(next(x for x in self.ok(self.acct.get("/api/fooding-weeks/staff")) if x["person"] == s["person"])["note"], "")
        again = self.ok(send(matches={near["key"]: known}))
        self.assertEqual(again["ready"], 0, "The same list cannot be saved twice")
        raw = self.acct.get("/api/fooding-weeks/list.xlsx", params=dict(start="2026-05-04"))
        self.assertEqual(raw.status_code, 200, raw.text[:200])
        from openpyxl import load_workbook
        ws = load_workbook(io.BytesIO(raw.content)).active
        self.assertEqual((ws["C4"].value, ws["R4"].value, ws["R5"].value), ("NEW PERSON ONE", "=P4-Q4", "=SUM(R4:R4)"))
        self.assertEqual(self.acct.get("/api/fooding-weeks/bank.xlsx", params=dict(start="2026-05-04")).status_code, 400, "Nothing approved yet")


class SupervisorExpenses(Base):
    def test_renamed_draft_confirmation(self):
        url = "/api/supervisor-expenses"
        def make(name,amount,details):
            body = dict(new_supervisor=dict(name=name,pc_name="Merge PC",ulb="Test"),
                        period_start="2026-12-09",period_end="2026-12-16",
                        lines=[dict(date="2026-12-10",amounts={"Xerox":amount},details=details)])
            return self.ok(self.acct.post(url,json=body))["id"]
        dst = make("Merge A","50",{})
        src = make("Merge B","80",dict(cuts={"Xerox":"20"},category_qr={"Xerox":"30"}))
        get = lambda i:self.ok(self.acct.get(f"{url}/{i}"))
        self.assertFalse(get(dst)["renamed_pairs"])
        self.ok(self.acct.post(f"{url}/{src}",json=dict(version=get(src)["version"],name="Merge A")))
        pair = get(dst)["renamed_pairs"][0]
        self.assertEqual(get(src)["renamed_pairs"],[pair])
        body = dict(into=dst,version=pair["version"],into_version=pair["into_version"])
        merge = lambda **extra:self.acct.post(f"{url}/{src}/merge",json={**body,**extra})
        self.assertEqual(merge().status_code,400)
        self.assertEqual(merge(confirm_move=pair,version=0).status_code,400)
        self.ok(merge(confirm_move=pair))
        s=get(dst)
        self.assertEqual((len(s["lines"]),s["total"],s["settlement"]["payable"]),(2,"130","80"))
        self.assertFalse(s["renamed_pairs"])

    def test_overlapping_sheets_merge_delete_and_large_amounts(self):
        new = dict(name="Overlap Sup", pc_name="Overlap PC", ulb="Panvel")
        a = self.ok(self.acct.post("/api/supervisor-expenses", json=dict(new_supervisor=new, period_start="2026-10-11", period_end="2026-10-20",
                                                                         lines=[dict(date="2026-10-20", description="test", amounts={"Other": "100000", "Xerox": "10"})])))
        sup = self.ok(self.acct.get(f"/api/supervisor-expenses/{a['id']}"))["supervisor"]
        flags = self.ok(self.acct.get(f"/api/supervisor-expenses/{a['id']}"))["checks"]["lines"]
        self.assertTrue(any("1,00,000" in i and "typing slip" in i for r in next(iter(flags.values())) for i in r["issues"]), "Large single amount is flagged")
        bill = dict(supervisor=sup, period_start="2026-10-11", period_end="2026-10-18", lines=[dict(date="2026-10-18", amounts={"Stationery": "5"})])
        r = self.acct.post("/api/supervisor-expenses", json=bill)
        self.assertEqual(r.status_code, 400, "Overlapping period needs a choice")
        self.assertIn("overlaps", r.json()["detail"])
        found = self.ok(self.acct.get(f"/api/supervisor-expenses/find?supervisor={sup}&start=2026-10-11&end=2026-10-18"))
        self.assertEqual([o["id"] for o in found["overlaps"]], [a["id"]])
        added = self.ok(self.acct.post("/api/supervisor-expenses", json=dict(bill, into_sheet=a["id"])))
        self.assertEqual(added["id"], a["id"])
        wider = self.ok(self.acct.post("/api/supervisor-expenses", json=dict(supervisor=sup, period_start="2026-10-05", period_end="2026-10-12", into_sheet=a["id"],
                                                                             lines=[dict(date="2026-10-05", amounts={"Auto": "30"})])))
        s = self.ok(self.acct.get(f"/api/supervisor-expenses/{wider['id']}"))
        self.assertEqual((s["period_start"], s["period_end"], s["total"]), ("2026-10-05", "2026-10-20", "100045"), "Adding stretches the period")
        b = self.ok(self.acct.post("/api/supervisor-expenses", json=dict(bill, overlap="separate")))
        self.assertNotEqual(b["id"], a["id"])
        self.assertEqual([o["id"] for o in self.ok(self.acct.get(f"/api/supervisor-expenses/{b['id']}"))["overlaps"]], [a["id"]])
        m = self.ok(self.acct.post(f"/api/supervisor-expenses/{b['id']}/merge", json=dict(into=a["id"])))
        merged = self.ok(self.acct.get(f"/api/supervisor-expenses/{m['id']}"))
        self.assertEqual(merged["total"], "100050")
        self.assertIn(self.acct.get(f"/api/supervisor-expenses/{b['id']}").status_code, (400, 404))
        self.assertIn("Merged", merged["history"][0]["event"])
        wb = Workbook(); ws = wb.active; ws.append(["Date", "Description", "Xerox"]); ws.append(["20/10/2026", "test", 10])
        buf = io.BytesIO(); wb.save(buf)
        self.ok(self.acct.post("/api/supervisor-expenses/uploads", data=dict(supervisor=str(sup), period_start="2026-10-05", period_end="2026-10-20"),
                               files={"file": ("s.xlsx", buf.getvalue(), XLSX)}))
        self.ok(self.acct.post(f"/api/supervisor-expenses/{a['id']}/delete", json=dict(reason="test entry")))
        self.assertIn(self.acct.get(f"/api/supervisor-expenses/{a['id']}").status_code, (400, 404), "A sheet with an upload can still be deleted")

    def test_supervisor_sheet_is_approved_and_paid_like_wages(self):
        from openpyxl import load_workbook
        new = dict(name="Pay Sup", pc_name="Pay PC", ulb="Panvel")
        a = self.ok(self.acct.post("/api/supervisor-expenses", json=dict(new_supervisor=new, period_start="2026-09-01", period_end="2026-09-07",
                                                                         lines=[dict(date="2026-09-02", description="copies", amounts={"Xerox": "300", "Courier": "200"})])))
        sid = a["id"]
        s = self.ok(self.acct.get(f"/api/supervisor-expenses/{sid}"))
        self.assertEqual((s["pay"]["state"], s["pay"]["blockers"]), ("Draft", []))
        self.assertEqual(self.acct.post(f"/api/supervisor-expenses/{sid}/action", json=dict(action="Approve")).status_code, 400, "Draft cannot be approved")
        self.ok(self.acct.post(f"/api/supervisor-expenses/{sid}/action", json=dict(action="Submit", version=s["version"])))
        locked = self.acct.post(f"/api/supervisor-expenses/{sid}", json=dict(version=s["version"] + 1, note="x"))
        self.assertEqual(locked.status_code, 400)
        self.assertIn("sent for approval", locked.json()["detail"])
        r = self.acct.post("/api/supervisor-expenses", json=dict(supervisor=s["supervisor"], period_start="2026-09-01", period_end="2026-09-07",
                                                                lines=[dict(date="2026-09-03", amounts={"Xerox": "5"})]))
        self.assertEqual(r.status_code, 400, "No bill can be added to a sheet waiting for approval")
        self.assertEqual(self.sig.post(f"/api/supervisor-expenses/{sid}/action", json=dict(action="Approve")).status_code, 400, "Checks come first")
        self.checks("expense", sid)
        self.assertEqual(self.acct.post(f"/api/supervisor-expenses/{sid}/action", json=dict(action="Approve")).status_code, 400, "Accounts cannot approve")
        self.ok(self.sig.post(f"/api/supervisor-expenses/{sid}/action", json=dict(action="Approve", note="checked bills")))
        s = self.ok(self.acct.get(f"/api/supervisor-expenses/{sid}"))
        self.assertEqual((s["pay"]["state"], s["pay"]["approved_amount"], s["pay"]["balance"]), ("Unpaid", "500", "500"))
        pay = dict(signed_sheet=True, paid_on="2026-09-10", paid_from="YES BANK", items=[dict(sheet=sid, utr="FSUTR0001", amount="200")])
        self.assertEqual(self.acct.post("/api/supervisor-payments", json=pay).status_code, 400, "Bank account needed first")
        self.assertEqual(self.acct.get(f"/api/supervisor-expenses/{sid}/bank-sheet").status_code, 400)
        bid = self.ok(self.acct.post("/api/bank-details", json=dict(name="Pay Sup", account_no="12345678901", ifsc="SBIN0001234", bank="STATE BANK OF INDIA",
                                                                    source="Field supervisor")))["id"]
        self.ok(self.acct.post(f"/api/supervisor-expenses/{sid}/bank", json=dict(beneficiary=bid)))
        self.assertEqual(self.acct.get(f"/api/supervisor-expenses/{sid}/bank-sheet").status_code, 200)
        self.assertEqual(self.acct.post("/api/supervisor-payments", json=dict(pay, signed_sheet=False)).status_code, 400)
        self.ok(self.acct.post("/api/supervisor-payments", json=pay))
        s = self.ok(self.acct.get(f"/api/supervisor-expenses/{sid}"))
        self.assertEqual((s["pay"]["state"], s["pay"]["paid"], s["pay"]["balance"]), ("Part paid", "200", "300"))
        open_rows = self.ok(self.acct.get("/api/reports/open-balances"))["rows"]
        self.assertEqual(next(r[6:] for r in open_rows if r[0]==f"FS-{sid:05d}"), ["500", "200", "300", "0"])
        # The same approved amount, transfer and balance must reach the read API.
        key = f"expense-{sid}"
        outstanding = self.ok(self.acct.get("/api/v1/payables"))
        item = next(x for x in outstanding if x["key"] == key)
        self.assertEqual((item["state"], item["approved"], item["paid"], item["left"]),
                         ("Part paid", "500", "200", "300"))
        query = dict(type="expense", status="Part paid", q=s["name"])
        work = self.ok(self.acct.get("/api/v1/work", params=query))
        self.assertIn(key, {x["key"] for x in work["items"]})
        self.assertEqual(self.ok(self.field.get("/api/v1/work", params=query))["items"], [])
        ledger = self.ok(self.acct.get("/api/v1/ledger", params={"q": "FSUTR0001"}))
        self.assertEqual(ledger["total"], 1)
        self.assertEqual(ledger["items"][0]["record_id"], sid)
        totals = self.ok(self.acct.get("/api/v1/ledger/total", params={"q": "FSUTR0001"}))
        self.assertEqual((totals["total"], totals["count"]), ("200", 1))
        for route in ("payables", "ledger", "ledger/total"):
            self.assertIn(self.field.get("/api/v1/" + route).status_code, (400, 403))
        over = self.acct.post("/api/supervisor-payments", json=dict(pay, items=[dict(sheet=sid, utr="FSUTR0002", amount="301")]))
        self.assertIn("more than", over.json()["detail"])
        self.assertEqual(self.acct.post("/api/supervisor-payments", json=dict(pay, items=[dict(sheet=sid, utr="FSUTR0001")])).status_code, 400, "UTR reuse")
        self.assertIn("Cancel those payments", self.acct.post(f"/api/supervisor-expenses/{sid}/action", json=dict(action="Return", note="redo")).json()["detail"])
        # The rest is paid by uploading the filled bank payment sheet (weekly sheet).
        raw = self.acct.get("/api/supervisor-payments/bank-sheet?start=2026-09-01&end=2026-09-30")
        self.assertEqual(raw.status_code, 200)
        book = load_workbook(io.BytesIO(raw.content)); ws = book.active
        head = next(i for i, row in enumerate(ws.iter_rows(values_only=True), 1) if row and "SHEET ID" in row)
        names = [c.value for c in ws[head]]
        row = next(r for r in ws.iter_rows(min_row=head + 1) if r[names.index("SHEET ID")].value == sid)
        self.assertEqual(row[names.index("AMOUNT")].value, 300)
        row[names.index("PAID ON")].value = "12.9.26"
        out = io.BytesIO(); book.save(out)
        doc = self.upload("fs-filled.xlsx", out.getvalue(), self.acct)
        self.assertIn("Expenses > Pay supervisors", self.acct.post("/api/wage-payments/import", json=dict(document=doc)).json()["detail"])
        preview = self.ok(self.acct.post("/api/supervisor-payments/import", json=dict(document=doc)))
        self.assertEqual([(x["sheet"], x["amount"], x["paid_on"]) for x in preview["ready"]], [(sid, "300", "2026-09-12")])
        self.assertEqual(self.acct.post("/api/supervisor-payments/import", json=dict(document=doc, commit=True)).status_code, 400)
        self.ok(self.acct.post("/api/supervisor-payments/import", json=dict(document=doc, commit=True, signed_sheet=True)))
        s = self.ok(self.acct.get(f"/api/supervisor-expenses/{sid}"))
        self.assertEqual((s["pay"]["state"], s["pay"]["balance"]), ("Paid", "0"))
        listed = self.ok(self.acct.get("/api/supervisor-payments?search=Pay%20Sup"))
        self.assertEqual((listed["count"], listed["total"]), (2, "500"))
        self.assertEqual(self.acct.get("/api/supervisor-payments/xlsx").status_code, 200)
        row = next(x for x in self.ok(self.acct.get("/api/supervisor-expenses?pc=Pay%20PC"))["items"] if x["id"] == sid)
        self.assertEqual(row["state"], "Paid")
        first = next(x for x in listed["items"] if x["utr"] == "FSUTR0001")
        self.assertEqual(self.acct.post(f"/api/supervisor-payments/{first['id']}/reverse", json=dict(reason="no")).status_code, 400, "Reason needed")
        self.ok(self.acct.post(f"/api/supervisor-payments/{first['id']}/reverse", json=dict(reason="returned by bank")))
        s = self.ok(self.acct.get(f"/api/supervisor-expenses/{sid}"))
        self.assertEqual((s["pay"]["state"], s["pay"]["balance"]), ("Part paid", "200"))
        self.assertEqual(self.acct.post(f"/api/supervisor-expenses/{sid}/delete", json=dict(reason="x")).status_code, 400, "Approved sheet cannot be deleted")
        self.assertIn("Waiting for approval", self.ok(self.acct.get("/api/supervisor-payments/counts")))

    def test_real_settlement_nilesh_wavare_aug_2026(self):
        """The paper settlement of 18-22 Aug 2026: 5872.31 less 418 cuts, less 2000 advance, less 3000 QR = 454.31 (kept exact: rounding is off)."""
        from openpyxl import load_workbook
        L = lambda d, desc, amounts, cuts=None, km=None, mode="": dict(date=f"2026-08-{d}", description=desc, amounts=amounts, payment_mode=mode,
                                                                    details=dict(**({"cuts": cuts} if cuts else {}), **({"km": km} if km else {})))
        lines = [L(18, "Wanadongri (DMART) to Railway station", {"Water bottle": "20", "Auto": "292.31", "Fooding": "150"}, {"Fooding": "10"}),
                 L(19, "CSMT to Panvel station", {"Travelling": "20", "Water bottle": "60", "Hotel / Lodge": "1000", "Fooding": "310"}),
                 L(19, "Panvel station to Shiva Complex", {"Auto": "60"}, {"Auto": "24"}, "1.4"),
                 L(19, "Shiva Complex to PMC", {"Auto": "90"}, {"Auto": "30"}, "3"),
                 L(19, "PMC to Shiva complex", {"Auto": "90"}, {"Auto": "30"}, "3"),
                 L(20, "Shiva Complex to PMC", {"Water bottle": "60", "Auto": "80", "Hotel / Lodge": "1000", "Fooding": "310"}, {"Auto": "20"}, "3"),
                 L(20, "PMC to Office Kharghar, Taloja", {"Auto": "200"}, {"Auto": "68"}, "9.3"),
                 L(20, "Office Kharghar, Taloja to Shiva Complex", {"Auto": "200"}, {"Auto": "68"}, "9.3"),
                 L(21, "Shiva Complex to PMC", {"Water bottle": "60", "Auto": "90", "Hotel / Lodge": "1000", "Fooding": "310"}, {"Auto": "30"}, "3"),
                 L(21, "PMC to Shiva complex", {"Auto": "90"}, {"Auto": "30"}, "3"),
                 L(21, "Shiva complex to Panvel station", {"Auto": "60"}, {"Auto": "24"}, "1.4"),
                 L(22, "Panvel station to CSMT", {"Travelling": "20"}),
                 L(22, "Nagpur Railway station to DMART Hingna", {"Auto": "300"}, {"Auto": "84"}, "16.8")]
        bad = self.acct.post("/api/supervisor-expenses", json=dict(new_supervisor=dict(name="Nileshkumar Wavare", pc_name="Nilesh PC"), period_start="2026-08-18",
                             period_end="2026-08-22", lines=[dict(lines[1], date="2026-07-19")]))
        self.assertIn("outside the expense period", bad.json()["detail"], "19-07 typed for 19-08 is caught")
        over = self.acct.post("/api/supervisor-expenses", json=dict(new_supervisor=dict(name="Nileshkumar Wavare", pc_name="Nilesh PC"), period_start="2026-08-18",
                              period_end="2026-08-22", lines=[L(19, "x", {"Auto": "60"}, {"Auto": "61"})]))
        self.assertIn("more than", over.json()["detail"])
        sid = self.ok(self.acct.post("/api/supervisor-expenses", json=dict(new_supervisor=dict(name="Nileshkumar Wavare", phone="9112194711", ulb="Panvel", pc_name="Nilesh PC"),
                                                                           period_start="2026-08-18", period_end="2026-08-22", submitted_on="2026-09-04", lines=lines)))["id"]
        s = self.ok(self.acct.get(f"/api/supervisor-expenses/{sid}"))
        st = s["settlement"]
        self.assertEqual((s["total"], st["deductions"], st["passed"]), ("5872.31", "418", "5454.31"))
        self.assertEqual(s["category_totals"]["Auto"], "1552.31")
        self.assertIsNone(st["last_paid"])
        self.ok(self.acct.post(f"/api/supervisor-expenses/{sid}/last-paid", json=dict(date="2026-08-18", amount="3201", period_start="2026-07-29", period_end="2026-08-02")))
        adv = self.ok(self.acct.post("/api/supervisor-expenses/advances", json=dict(supervisor=s["supervisor"], date="2026-08-17", amount="2,000", reference="Prior-period advance")))["id"]
        by_pc = self.ok(self.acct.get("/api/reports/supervisor-advances-by-pc?format=json"))["rows"]
        self.assertEqual(by_pc[-1][0], "Total")
        self.assertIn("2000", [str(r[4]).replace(",", "").split(".")[0] for r in by_pc[:-1]])
        self.assertTrue(self.ok(self.acct.get("/api/reports/supervisor-advances?format=json"))["rows"])
        self.ok(self.acct.post(f"/api/supervisor-expenses/{sid}/adjust", json=dict(kind="advance", advance=adv)))
        too_much = self.acct.post(f"/api/supervisor-expenses/{sid}/adjust", json=dict(kind="qr", date="2026-08-21", amount="5000"))
        self.assertIn("more than", too_much.json()["detail"])
        self.ok(self.acct.post(f"/api/supervisor-expenses/{sid}/adjust", json=dict(kind="qr", date="2026-08-21", amount="3000", reference="Hotel bill QR")))
        s = self.ok(self.acct.get(f"/api/supervisor-expenses/{sid}"))
        st = s["settlement"]
        self.assertEqual((st["advance"], st["company_qr"], st["net"], st["round_off"], st["payable"]), ("2000", "3000", "454.31", "0", "454.31"))
        self.assertEqual(s["checks"]["payable_total"], "454.31")
        self.assertEqual((st["last_paid"]["amount"], st["last_paid"]["period_end"], st["last_notes"]), ("3201", "2026-08-02", []))
        self.assertEqual([a["outstanding"] for a in self.ok(self.acct.get(f"/api/supervisor-expenses/advances?supervisor={s['supervisor']}"))["items"]], ["0"])
        self.assertIn("reason", self.acct.post(f"/api/supervisor-expenses/advances/{adv}/cancel", json=dict(reason="")).json()["detail"])
        row = next(x for x in self.ok(self.acct.get("/api/supervisor-expenses?pc=Nilesh%20PC"))["items"] if x["id"] == sid)
        self.assertEqual((row["payable"], row["deductions"], row["advance"]), ("454.31", "418", "2000"))
        ws = load_workbook(io.BytesIO(self.acct.get(f"/api/supervisor-expenses/{sid}/xlsx").content)).active
        foot = {r[1]: r[2] for r in ws.iter_rows(values_only=True) if r[1]}
        self.assertEqual((foot["Less deductions"], foot["Net payable"], foot["PAYABLE"]), (-418, 454.31, 454.31))
        self.assertNotIn("Rounded off", foot)
        self.assertEqual(foot["Account holder"], "Bank account not chosen yet")
        bank = self.ok(self.acct.post("/api/bank-details", json=dict(name="Expense Payee", bank="Test Bank", account_no="001234567890123456", ifsc="SBIN0001234", employee_name="Expense Payee")))
        self.ok(self.acct.post(f"/api/supervisor-expenses/{sid}/bank", json=dict(beneficiary=bank["id"])))
        raw = self.acct.get(f"/api/supervisor-expenses/{sid}/xlsx").content
        foot = {r[1]: r[2] for r in load_workbook(io.BytesIO(raw)).active.iter_rows(values_only=True) if r[1]}
        self.assertEqual([foot[k] for k in ("Account holder", "Bank name", "Account number", "IFSC")],
                         ["Expense Payee", "Test Bank", "001234567890123456", "SBIN0001234"])
        import supervisor_expenses
        self.assertEqual(sum(float(x["amount"]) for x in supervisor_expenses.parse_sheet(raw)), float(s["total"]))
        self.assertIn("001234567890123456", self.acct.get(f"/api/supervisor-expenses/{sid}/print").text)
        page = self.acct.get(f"/api/supervisor-expenses/{sid}/print")
        self.assertEqual(page.status_code, 200)
        self.assertIn("PAYABLE TO SUPERVISOR", page.text)
        self.assertIn("₹454.31", page.text)
        self.assertIn("Authorised signatory", page.text)
        self.ok(self.acct.post(f"/api/supervisor-expenses/{sid}/action", json=dict(action="Submit")))
        self.checks("expense", sid)
        self.assertEqual(self.acct.post(f"/api/supervisor-expenses/{sid}/adjust", json=dict(kind="qr", date="2026-08-21", amount="1")).status_code, 400, "Locked once sent")
        self.ok(self.sig.post(f"/api/supervisor-expenses/{sid}/action", json=dict(action="Approve")))
        self.assertEqual(self.ok(self.acct.get(f"/api/supervisor-expenses/{sid}"))["pay"]["approved_amount"], "454.31")
        # The next sheet shows this payment as the last paid expense, and warns when its dates go back into the paid period.
        bid = self.ok(self.acct.post("/api/bank-details", json=dict(name="Nileshkumar Wavare", account_no="99887766554", ifsc="SBIN0001234", bank="STATE BANK OF INDIA",
                                                                    source="Field supervisor")))["id"]
        self.ok(self.acct.post(f"/api/supervisor-expenses/{sid}/bank", json=dict(beneficiary=bid)))
        bank = load_workbook(io.BytesIO(self.acct.get(f"/api/supervisor-expenses/{sid}/bank-sheet").content)).active
        head = next(i for i, r in enumerate(bank.iter_rows(values_only=True), 1) if r and "SHEET ID" in r)
        names = [c.value for c in bank[head]]
        vals = [c.value for c in bank[head + 1]]
        self.assertEqual((vals[names.index("DEDUCTIONS")], vals[names.index("ADVANCE ADJUSTED")], vals[names.index("AMOUNT")]), (418, 2000, 454.31))
        self.ok(self.acct.post("/api/supervisor-payments", json=dict(signed_sheet=True, paid_on="2026-09-12", items=[dict(sheet=sid, utr="NWUTR454")])))
        conflict = self.acct.post("/api/supervisor-expenses", json=dict(supervisor=s["supervisor"], period_start="2026-08-22",
            period_end="2026-08-30", overlap="separate", lines=[L(25, "Copies", {"Xerox":"40"})]))
        self.assertEqual(conflict.status_code,400)
        self.assertIn("overlap approved",conflict.text)
        nxt = self.ok(self.acct.post("/api/supervisor-expenses", json=dict(supervisor=s["supervisor"], period_start="2026-08-23", period_end="2026-08-30",
                                                                           overlap="separate", lines=[L(25, "Copies", {"Xerox": "40"})])))["id"]
        n = self.ok(self.acct.get(f"/api/supervisor-expenses/{nxt}"))["settlement"]
        self.assertEqual((n["last_paid"]["source"], n["last_paid"]["date"], n["last_paid"]["amount"]), ("app", "2026-09-12", "454.31"))
        self.assertFalse(n["last_notes"], "Starts after the last paid period")

    def test_hold_release_and_advance_return(self):
        mk = lambda sup, a, b, d, amt: self.ok(self.acct.post("/api/supervisor-expenses", json=dict(
            **(dict(supervisor=sup) if sup else dict(new_supervisor=dict(name="Hold Sup", pc_name="Hold PC"))), period_start=a, period_end=b,
            lines=[dict(date=d, description="Hotel", amounts={"Hotel / Lodge": amt})])))["id"]
        first = mk(None, "2026-09-01", "2026-09-05", "2026-09-02", "1000.40")
        sup = self.ok(self.acct.get(f"/api/supervisor-expenses/{first}"))["supervisor"]
        self.assertIn("reason", self.acct.post(f"/api/supervisor-expenses/{first}/adjust", json=dict(kind="hold", amount="300")).json()["detail"])
        self.assertIn("more than", self.acct.post(f"/api/supervisor-expenses/{first}/adjust", json=dict(kind="hold", amount="2000", note="Bill to verify")).json()["detail"])
        hold = self.ok(self.acct.post(f"/api/supervisor-expenses/{first}/adjust", json=dict(kind="hold", amount="300", note="Hotel bill to verify")))
        st = self.ok(self.acct.get(f"/api/supervisor-expenses/{first}"))["settlement"]
        self.assertEqual((st["hold"], st["net"], st["payable"]), ("300", "700.40", "700.40"))
        second = mk(sup, "2026-09-06", "2026-09-10", "2026-09-07", "500")
        self.assertEqual(self.ok(self.acct.get(f"/api/supervisor-expenses/{second}"))["settlement"]["open_holds"], [], "A draft's hold is not offered yet")
        self.ok(self.acct.post(f"/api/supervisor-expenses/{first}/action", json=dict(action="Submit")))
        self.checks("expense", first)
        self.ok(self.sig.post(f"/api/supervisor-expenses/{first}/action", json=dict(action="Approve")))
        self.assertEqual(self.ok(self.acct.get(f"/api/supervisor-expenses/{first}"))["pay"]["approved_amount"], "700.40")
        holds = self.ok(self.acct.get(f"/api/supervisor-expenses/{second}"))["settlement"]["open_holds"]
        self.assertEqual([(h["sheet"], h["left"]) for h in holds], [(first, "300")])
        self.assertIn("Only", self.acct.post(f"/api/supervisor-expenses/{second}/adjust", json=dict(kind="release", hold=holds[0]["id"], amount="400")).json()["detail"])
        self.ok(self.acct.post(f"/api/supervisor-expenses/{second}/adjust", json=dict(kind="release", hold=holds[0]["id"])))
        st = self.ok(self.acct.get(f"/api/supervisor-expenses/{second}"))["settlement"]
        self.assertEqual((st["release"], st["payable"], st["open_holds"]), ("300", "800", []))
        # Advance: part taken off a sheet, part returned in cash; the rest cannot be returned twice.
        adv = self.ok(self.acct.post("/api/supervisor-expenses/advances", json=dict(supervisor=sup, date="2026-08-31", amount="1000")))["id"]
        self.ok(self.acct.post(f"/api/supervisor-expenses/{second}/adjust", json=dict(kind="advance", advance=adv, amount="600")))
        self.assertEqual(self.ok(self.acct.get(f"/api/supervisor-expenses/{second}"))["settlement"]["payable"], "200")
        self.assertIn("before", self.acct.post(f"/api/supervisor-expenses/advances/{adv}/return", json=dict(date="2026-08-30", amount="100")).json()["detail"])
        self.assertIn("Only", self.acct.post(f"/api/supervisor-expenses/advances/{adv}/return", json=dict(date="2026-09-12", amount="500")).json()["detail"])
        self.assertEqual(self.ok(self.acct.post(f"/api/supervisor-expenses/advances/{adv}/return", json=dict(date="2026-09-12", amount="400", mode="Cash")))["outstanding"], "0")
        a = next(x for x in self.ok(self.acct.get(f"/api/supervisor-expenses/advances?supervisor={sup}"))["items"] if x["id"] == adv)
        self.assertEqual((a["adjusted"], a["recovered"], a["outstanding"]), ("600", "400", "0"))
        ledger = self.ok(self.acct.get("/api/reports/advance-reconciliation"))["rows"]
        row = next(r for r in ledger if r[0] == f"FA-{adv}")
        self.assertEqual(row[7:], ["1000", "0", "600", "400", "0", "600"], "Draft is reserved but still outstanding")
        self.assertEqual(self.ok(self.acct.get(f"/api/supervisor-expenses/advances?supervisor={sup}&open=1"))["items"], [])
        self.assertEqual(self.acct.post(f"/api/supervisor-expenses/adjustments/{hold['adjustment']}/remove", json={}).status_code, 400, "An approved sheet's hold stays")

    def test_cash_upi_cheque_payments_pay_now_statement_and_late_bills(self):
        mk = lambda sup, a, b, lines: self.ok(self.acct.post("/api/supervisor-expenses", json=dict(
            **(dict(supervisor=sup) if sup else dict(new_supervisor=dict(name="Mode Sup", pc_name="Mode PC"))), period_start=a, period_end=b, lines=lines)))["id"]
        line = lambda d, amt, **x: dict(date=d, description="Hotel", amounts={"Hotel / Lodge": amt}, **x)
        first = mk(None, "2026-10-01", "2026-10-05", [line("2026-10-02", "1000", details=dict(bill_pending=True, bill_note="hotel to send bill")),
                                                       dict(date="2026-10-03", description="Copies", amounts={"Xerox": "40"})])
        s = self.ok(self.acct.get(f"/api/supervisor-expenses/{first}"))
        sup = s["supervisor"]
        self.assertEqual((s["lines"][0]["details"]["bill_pending"], s["bills_awaited"]), (True, 1))
        # Pay now, settle later: money given before the sheet is an advance of kind "Paid before bill".
        self.assertIn("what was paid for", self.acct.post("/api/supervisor-expenses/advances", json=dict(supervisor=sup, date="2026-10-02", amount="600", kind="Paid before bill")).json()["detail"])
        paid_now = self.ok(self.acct.post("/api/supervisor-expenses/advances", json=dict(supervisor=sup, date="2026-10-02", amount="600", kind="Paid before bill",
                                                                                       mode="UPI", note="Hotel at Panvel, paid on the spot")))["id"]
        cash_adv = self.ok(self.acct.post("/api/supervisor-expenses/advances", json=dict(supervisor=sup, date="2026-09-01", amount="300", mode="Cash")))["id"]
        items = {a["id"]: a for a in self.ok(self.acct.get(f"/api/supervisor-expenses/advances?supervisor={sup}"))["items"]}
        self.assertEqual((items[paid_now]["kind"], items[paid_now]["mode"], items[cash_adv]["mode"]), ("Paid before bill", "UPI", "Cash"))
        self.assertTrue(items[cash_adv]["overdue"], "An advance older than 7 days with nothing settled is overdue")
        matched = self.ok(self.acct.get(f"/api/supervisor-expenses/{first}"))["settlement"]["adjustments"]
        self.assertEqual([row["advance"] for row in matched], [paid_now])
        adj = self.ok(self.acct.get(f"/api/supervisor-expenses/{first}"))["settlement"]["adjustments"]
        self.assertEqual((adj[0]["advance_kind"], self.ok(self.acct.get(f"/api/supervisor-expenses/{first}"))["settlement"]["payable"]), ("Paid before bill", "440"))
        self.ok(self.acct.post(f"/api/supervisor-expenses/advances/{cash_adv}/return", json=dict(date="2026-10-04", amount="100", mode="cash")))
        self.assertEqual(self.acct.post(f"/api/supervisor-expenses/advances/{cash_adv}/return", json=dict(date="2026-10-04", amount="1", mode="Gold")).status_code, 400)
        self.ok(self.acct.post(f"/api/supervisor-expenses/{first}/action", json=dict(action="Submit")))
        self.checks("expense", first)
        self.ok(self.sig.post(f"/api/supervisor-expenses/{first}/action", json=dict(action="Approve")))
        # Part paid in cash with no voucher and no bank account, the rest by UPI; a bank transfer still needs the bank account.
        self.assertIn("bank account", self.acct.post("/api/supervisor-payments", json=dict(signed_sheet=True, paid_on="2026-10-06", items=[dict(sheet=first, utr="UTR12345")])).json()["detail"])
        self.assertEqual(self.acct.post("/api/supervisor-payments", json=dict(signed_sheet=True, paid_on="2026-10-06", mode="Barter", items=[dict(sheet=first)])).status_code, 400)
        self.ok(self.acct.post("/api/supervisor-payments", json=dict(signed_sheet=True, paid_on="2026-10-06", mode="Cash", paid_to="Mode Sup", items=[dict(sheet=first, amount="200")])))
        self.ok(self.acct.post("/api/supervisor-payments", json=dict(signed_sheet=True, paid_on="2026-10-07", mode="UPI", paid_from="GPay", items=[dict(sheet=first)])))
        s = self.ok(self.acct.get(f"/api/supervisor-expenses/{first}"))
        self.assertEqual((s["pay"]["state"], s["pay"]["paid"]), ("Paid", "440"))
        self.assertEqual([(x["mode"], x["utr"], x["holder"]) for x in s["pay"]["payments"]], [("Cash", "", "Mode Sup"), ("UPI", "", "Mode Sup")])
        self.assertIn("by Cash", " ".join(str(h["detail"]) for h in s["history"]))
        listed = self.ok(self.acct.get("/api/supervisor-payments?mode=UPI"))["items"]
        self.assertEqual([x["sheet"] for x in listed if x["sheet"] == first], [first])
        ws = load_workbook(io.BytesIO(self.acct.get("/api/supervisor-payments/xlsx").content)).active
        self.assertEqual([c.value for c in ws[1]][:3], ["Paid on", "How paid", "UTR / reference"])
        # The bill comes after payment: the photo is filed against the paid line; amounts and payment stay as they were.
        awaited = self.ok(self.acct.get(f"/api/supervisor-expenses/bills-awaited?supervisor={sup}"))["items"]
        self.assertEqual([(x["description"], x["total"], x["state"], x["note"]) for x in awaited], [("Hotel", "1000", "Paid", "hotel to send bill")])
        from PIL import Image
        png = io.BytesIO(); Image.new("RGB", (63, 40), "white").save(png, "PNG")
        photo = self.ok(self.acct.post("/api/supervisor-expenses/bills", data=dict(supervisor=str(sup)), files=dict(file=("hotel-bill.png", png.getvalue(), "image/png"))))["id"]
        self.ok(self.acct.post(f"/api/supervisor-expenses/bills/{photo}/attach", json=dict(line=awaited[0]["id"])))
        s = self.ok(self.acct.get(f"/api/supervisor-expenses/{first}"))
        d = s["lines"][0]["details"]
        self.assertEqual((d.get("bill_pending"), d["bill_received"]["photo"], s["bills_awaited"], s["pay"]["state"], s["total"]), (None, photo, 0, "Paid", "1040"))
        self.assertEqual(self.ok(self.acct.get(f"/api/supervisor-expenses/bills-awaited?supervisor={sup}"))["items"], [])
        self.assertEqual(self.acct.post(f"/api/supervisor-expenses/bills/{photo}/attach", json=dict(line=awaited[0]["id"])).status_code, 400, "Filed once")
        xerox = s["lines"][1]["id"]
        self.ok(self.acct.post(f"/api/supervisor-expenses/lines/{xerox}/bill", json=dict(action="pending", note="xerox shop slip")))
        self.assertIn("why", self.acct.post(f"/api/supervisor-expenses/lines/{xerox}/bill", json=dict(action="clear")).json()["detail"])
        self.ok(self.acct.post(f"/api/supervisor-expenses/lines/{xerox}/bill", json=dict(action="clear", note="shop gives no slip, PC confirmed")))
        # One statement: advances and how they were settled, and every sheet with what is paid.
        st = self.ok(self.acct.get(f"/api/supervisor-expenses/statement/{sup}"))
        t = st["totals"]
        self.assertEqual((t["given"], t["adjusted"], t["returned"], t["outstanding"], t["overdue"], t["paid"], t["to_pay"]), ("900", "600", "100", "200", "200", "440", "0"))
        self.assertEqual((t["net_side"], t["net"]), ("supervisor holds", "200"))
        self.assertEqual([e["what"] for e in st["entries"]], ["Advance given", "Paid before bill", "Money returned by supervisor", "Taken off expense sheet"])
        self.assertEqual(st["entries"][-1]["balance"], "200")
        self.assertEqual([(x["id"], [p["mode"] for p in x["pays"]]) for x in st["sheets"]], [(first, ["Cash", "UPI"])])
        # A line still waiting for its bill keeps that mark through a later correction; a received bill is kept too.
        second = mk(sup, "2026-10-10", "2026-10-12", [line("2026-10-11", "500", details=dict(bill_pending=True))])
        s2 = self.ok(self.acct.get(f"/api/supervisor-expenses/{second}"))
        self.ok(self.acct.post(f"/api/supervisor-expenses/{second}", json=dict(version=s2["version"], reason="amount", lines=[dict(s2["lines"][0], amounts={"Hotel / Lodge": "450"})])))
        self.assertTrue(self.ok(self.acct.get(f"/api/supervisor-expenses/{second}"))["lines"][0]["details"]["bill_pending"])

    def test_cancel_pay_now_line_photo_and_paid_excel_by_mode(self):
        mk = lambda sup, a, b, lines: self.ok(self.acct.post("/api/supervisor-expenses", json=dict(
            **(dict(supervisor=sup) if sup else dict(new_supervisor=dict(name="Extras Sup", pc_name="Extras PC"))), period_start=a, period_end=b, lines=lines)))["id"]
        hotel = lambda d, amt, **x: dict(date=d, description="Hotel", amounts={"Hotel / Lodge": amt}, **x)
        sheet = mk(None, "2026-11-01", "2026-11-05", [hotel("2026-11-02", "1000"), hotel("2026-11-03", "500", details=dict(bill_pending=True))])
        s = self.ok(self.acct.get(f"/api/supervisor-expenses/{sheet}"))
        sup = s["supervisor"]
        # A pay-now entered twice by mistake: cancelling it puts the money back on the draft sheet, with the reason in its history.
        twice = self.ok(self.acct.post("/api/supervisor-expenses/advances", json=dict(supervisor=sup, date="2026-11-02", amount="400", kind="Paid before bill",
                                                                                    mode="Cash", note="Hotel paid on the spot")))["id"]
        matched = self.ok(self.acct.get(f"/api/supervisor-expenses/{sheet}"))["settlement"]["adjustments"]
        self.assertEqual([row["advance"] for row in matched], [twice])
        self.assertEqual(self.ok(self.acct.get(f"/api/supervisor-expenses/{sheet}"))["settlement"]["payable"], "1100")
        self.assertIn("reason", self.acct.post(f"/api/supervisor-expenses/advances/{twice}/cancel", json=dict(reason="")).json()["detail"])
        self.assertEqual(self.ok(self.acct.post(f"/api/supervisor-expenses/advances/{twice}/cancel", json=dict(reason="entered twice")))["sheets"], [sheet])
        s = self.ok(self.acct.get(f"/api/supervisor-expenses/{sheet}"))
        self.assertEqual((s["settlement"]["payable"], s["settlement"]["adjustments"]), ("1500", []))
        self.assertIn("entered twice", " ".join(str(h["detail"]) for h in s["history"]))
        # Once the sheet is approved, a pay-now taken off it cannot be cancelled until the sheet goes back to draft.
        kept = self.ok(self.acct.post("/api/supervisor-expenses/advances", json=dict(supervisor=sup, date="2026-11-02", amount="300", kind="Paid before bill",
                                                                                   mode="Cash", note="Hotel advance on the spot")))["id"]
        matched = self.ok(self.acct.get(f"/api/supervisor-expenses/{sheet}"))["settlement"]["adjustments"]
        self.assertEqual([row["advance"] for row in matched], [kept])
        self.ok(self.acct.post(f"/api/supervisor-expenses/{sheet}/action", json=dict(action="Submit")))
        self.checks("expense", sheet)
        self.ok(self.sig.post(f"/api/supervisor-expenses/{sheet}/action", json=dict(action="Approve")))
        self.assertIn("approved", self.acct.post(f"/api/supervisor-expenses/advances/{kept}/cancel", json=dict(reason="wrong")).json()["detail"])
        # A bill photo uploaded straight on a line: a waiting line becomes received; another line keeps its photo. Amounts never change.
        from PIL import Image
        def png(colour):
            b = io.BytesIO(); Image.new("RGB", (40, 30), colour).save(b, "PNG"); return b.getvalue()
        s = self.ok(self.acct.get(f"/api/supervisor-expenses/{sheet}"))
        first, waiting = s["lines"][0]["id"], s["lines"][1]["id"]
        self.assertIn("photo", self.acct.post(f"/api/supervisor-expenses/lines/{first}/photo", files=dict(file=("bill.txt", b"x", "text/plain"))).json()["detail"])
        a = self.ok(self.acct.post(f"/api/supervisor-expenses/lines/{waiting}/photo", files=dict(file=("late.png", png("white"), "image/png"))))["bill"]
        b = self.ok(self.acct.post(f"/api/supervisor-expenses/lines/{first}/photo", files=dict(file=("room.png", png("blue"), "image/png"))))["bill"]
        self.assertEqual(self.acct.post(f"/api/supervisor-expenses/lines/{first}/photo", files=dict(file=("again.png", png("blue"), "image/png"))).status_code, 400)
        s = self.ok(self.acct.get(f"/api/supervisor-expenses/{sheet}"))
        d0, d1 = s["lines"][0]["details"], s["lines"][1]["details"]
        self.assertEqual((d0["bill_photos"], d1["bill_photos"], d1["bill_received"]["photo"], d1.get("bill_pending")), ([b], [a], a, None))
        self.assertEqual((s["status"], s["total"], s["bills_awaited"]), ("Approved", "1500", 0))
        self.assertEqual(self.acct.get(f"/api/supervisor-expenses/bills/{b}/file").status_code, 200)
        # Paid Excel follows the "How paid" filter.
        self.ok(self.acct.post("/api/supervisor-payments", json=dict(signed_sheet=True, paid_on="2026-11-06", mode="Cash", items=[dict(sheet=sheet, amount="200")])))
        self.ok(self.acct.post("/api/supervisor-payments", json=dict(signed_sheet=True, paid_on="2026-11-07", mode="UPI", items=[dict(sheet=sheet, utr="UPI55443322")])))
        def modes(q):
            ws = load_workbook(io.BytesIO(self.acct.get("/api/supervisor-payments/xlsx" + q).content)).active
            return sorted({r[1] for r in ws.iter_rows(min_row=2, values_only=True) if r[0] != "Total"})
        self.assertEqual(modes("?mode=Cash"), ["Cash"])
        self.assertEqual(modes("?mode=UPI"), ["UPI"])
        self.assertEqual(modes(""), ["Cash", "UPI"])

    def test_settling_a_later_upload_replaces_the_undecided_one(self):
        a = self.ok(self.acct.post("/api/supervisor-expenses", json=dict(new_supervisor=dict(name="Re Upload Sup", pc_name="Re PC"), period_start="2026-08-01",
                                                                         period_end="2026-08-05", lines=[dict(date="2026-08-02", description="test", amounts={"Xerox": "10"})])))
        sup = self.ok(self.acct.get(f"/api/supervisor-expenses/{a['id']}"))["supervisor"]
        def up():
            wb = Workbook(); ws = wb.active; ws.append(["Date", "Description", "Xerox"]); ws.append(["02/08/2026", "test", 10])
            buf = io.BytesIO(); wb.save(buf)
            return self.ok(self.acct.post("/api/supervisor-expenses/uploads", data=dict(supervisor=str(sup), period_start="2026-08-01", period_end="2026-08-05"),
                                          files={"file": ("1.xlsx", buf.getvalue(), XLSX)}))["id"]
        first = up()
        self.assertIn("compared", " ".join(self.ok(self.acct.get(f"/api/supervisor-expenses/{a['id']}"))["pay"]["blockers"]))
        second = up()
        self.ok(self.acct.post(f"/api/supervisor-expenses/uploads/{second}/settle", json={}))
        s = self.ok(self.acct.get(f"/api/supervisor-expenses/{a['id']}"))
        self.assertEqual(s["pay"]["blockers"], [])
        self.assertEqual(s["pay"]["compared"]["id"], second)
        self.assertEqual(self.ok(self.acct.get(f"/api/supervisor-expenses/uploads/{first}"))["status"], "Replaced")
        self.ok(self.acct.post(f"/api/supervisor-expenses/{a['id']}/action", json=dict(action="Submit")))
        self.checks("expense", a['id'])

    def test_bill_photos_are_checked_before_they_reach_a_sheet(self):
        import supervisor_bills as sb
        noisy = "Date 15/12/2026\n& 30.00\nXEROX CENTRE\nDate 15/12/2026\n% 30.00 OO"
        pending = sb._row(dict(status="To check", text=noisy, uploaded_at="2026-12-16", guess="{}"))
        self.assertEqual(pending["guess"]["amount"], "30.00")
        self.assertTrue(pending["guess"]["review_amount"])
        self.assertFalse(sb.guess(noisy + "\n40.00")["amount"])
        self.assertEqual(sb.guess("TICKET TYPE: SJT\nDATE : 29-10-2026\nFARE : INR 30"), dict(date="2026-10-29", category="Travelling", amount="30"))
        self.assertEqual(sb.guess("Trip details\nTrip Fare = 1068.07")["amount"], "1068.07")
        # Printed receipts laid out as tables: the total line wins, "Amount (₹)" read as "(2)" is ignored, words are a fallback.
        self.assertEqual(sb.guess("Date : 07-12-2026\n| S. No. | Description | Amount (2) |\n| 1 | Xerox Charges 20.00\nTotal Amount | 20.00 |"),
                         dict(date="2026-12-07", category="Xerox", amount="20.00"))
        self.assertEqual(sb.guess("Total Amount\nAmount in Words : Twenty Rupees Only.")["amount"], "20")
        self.assertEqual(sb.guess("Amount in words: One Hundred Thirty Five Rupees Only")["amount"], "135")
        self.assertEqual(sb.guess("Sub total 100\nGST 18\nGrand Total : 1,180.00")["amount"], "1180.00")
        self.assertEqual(sb.guess("Total Amount\n₹ 450")["amount"], "450")
        self.assertTrue(sb.guess("EXPENSES Name & Contact: X  Expenses Period: 26-10-26 to 31-10-26")["whole_sheet"])
        sup = self.ok(self.acct.post("/api/supervisor-expenses/resolve", json=dict(fs_name="Photo Supervisor", pc_name="Photo PC", ulb="Panvel")))["supervisor"]
        from PIL import Image
        png = io.BytesIO(); Image.new("RGB", (60, 40), "white").save(png, "PNG")
        up = lambda name: self.ok(self.acct.post("/api/supervisor-expenses/bills", data=dict(supervisor=str(sup)), files=dict(file=(name, png.getvalue(), "image/png"))))
        first = up("ticket.png")
        monthly = self.ok(self.acct.post("/api/supervisor-expenses", json=dict(supervisor=sup,
            period_start="2026-10-01", period_end="2026-10-28",
            lines=[dict(date="2026-10-01",description="Copies",amounts={"Xerox":"10"})])))["id"]
        self.ok(self.acct.post(f"/api/supervisor-expenses/{monthly}/action",json=dict(action="Submit")))
        self.checks("expense", monthly)
        self.ok(self.sig.post(f"/api/supervisor-expenses/{monthly}/action",json=dict(action="Approve")))
        self.assertTrue(up("ticket-again.png")["duplicate"], "The same photo twice is not added twice")
        self.assertEqual(self.acct.post("/api/supervisor-expenses/bills", data=dict(supervisor=str(sup)), files=dict(file=("notes.txt", b"x", "text/plain"))).status_code, 400)
        items = self.ok(self.acct.get(f"/api/supervisor-expenses/bills?supervisor={sup}"))["items"]
        self.assertEqual([x["status"] for x in items], ["To check"])
        self.assertEqual(self.acct.get(f"/api/supervisor-expenses/bills/{first['id']}/file").status_code, 200)
        self.assertEqual(self.acct.post(f"/api/supervisor-expenses/bills/{first['id']}/add", json=dict(date="2026-10-29", category="", amount="30")).status_code, 400, "Category needed")
        blocked = self.acct.post(f"/api/supervisor-expenses/bills/{first['id']}/add",
            json=dict(date="2026-10-28", category="Travelling", amount="30"))
        self.assertEqual(blocked.status_code,400)
        self.assertIn("overlap approved",blocked.text)
        out = self.ok(self.acct.post(f"/api/supervisor-expenses/bills/{first['id']}/add", json=dict(date="2026-10-29", category="Travelling", amount="30", description="Pendhar to Belapur")))
        s = self.ok(self.acct.get(f"/api/supervisor-expenses/{out['id']}"))
        self.assertNotEqual(out["id"], monthly)
        self.assertEqual(self.ok(self.acct.get(f"/api/supervisor-expenses/{monthly}"))["pay"]["approved_amount"], "10")
        self.assertEqual((s["total"], s["lines"][0]["amounts"], s["lines"][0]["note"]), ("30", {"Travelling": "30"}, "Bill photo: ticket.png"))
        self.assertEqual(self.acct.post(f"/api/supervisor-expenses/bills/{first['id']}/add", json=dict(date="2026-10-29", category="Travelling", amount="30")).status_code, 400, "Added only once")
        self.assertEqual(self.ok(self.acct.get(f"/api/supervisor-expenses/bills/drafts?supervisor={sup}"))["items"][0]["id"], out["id"])
        png2 = io.BytesIO(); Image.new("RGB", (61, 40), "white").save(png2, "PNG")
        second = self.ok(self.acct.post("/api/supervisor-expenses/bills", data=dict(supervisor=str(sup)), files=dict(file=("slip.png", png2.getvalue(), "image/png"))))
        self.ok(self.acct.post(f"/api/supervisor-expenses/bills/{second['id']}/add", json=dict(date="2026-10-31", category="Xerox", amount="24", into_sheet=out["id"])))
        s = self.ok(self.acct.get(f"/api/supervisor-expenses/{out['id']}"))
        self.assertEqual((s["total"], s["period_start"], s["period_end"]), ("54", "2026-10-29", "2026-10-31"), "Added to the same draft sheet, period widened")
        png3 = io.BytesIO(); Image.new("RGB", (62, 40), "white").save(png3, "PNG")
        third = self.ok(self.acct.post("/api/supervisor-expenses/bills", data=dict(supervisor=str(sup)), files=dict(file=("dup.png", png3.getvalue(), "image/png"))))
        self.assertEqual(self.acct.post(f"/api/supervisor-expenses/bills/{third['id']}/skip", json=dict(note="")).status_code, 400, "Reason needed")
        self.ok(self.acct.post(f"/api/supervisor-expenses/bills/{third['id']}/skip", json=dict(note="duplicate")))
        self.ok(self.acct.post(f"/api/supervisor-expenses/bills/{third['id']}/reopen", json={}))

    def test_typed_names_match_or_create_people(self):
        a = self.ok(self.acct.post("/api/supervisor-expenses/resolve", json=dict(fs_name="Typed Supervisor", pc_name="Typed PC", ulb="Panvel", phone="98200 33333")))
        self.assertRegex(a["code"], r"^FS-\d{4}$")
        self.assertEqual((a["pc_name"], a["ulb"]), ("Typed PC", "Panvel"))
        again = self.ok(self.acct.post("/api/supervisor-expenses/resolve", json=dict(fs_name="typed supervisor")))
        self.assertEqual(again["supervisor"], a["supervisor"], "Same name is matched, not duplicated")
        other = self.ok(self.acct.post("/api/supervisor-expenses/resolve", json=dict(fs_name="Typed Supervisor", pc_name="Another PC")))
        self.assertNotEqual(other["supervisor"], a["supervisor"], "Same name under another PC is a different person")
        self.assertEqual(self.acct.post("/api/supervisor-expenses/resolve", json=dict(fs_name="Brand New Person")).status_code, 400, "A new supervisor needs a PC")
        pc = self.ok(self.acct.post("/api/supervisor-expenses/resolve", json=dict(pc_name="typed pc")))
        self.assertIsNone(pc["supervisor"])
        people = {p["id"]: p for p in self.ok(self.acct.get("/api/state"))["people"]}
        self.assertEqual(people[pc["person"]]["role"], "PCS")
        self.assertEqual(people[a["person"]]["pcs"], pc["person"])
        self.ok(self.acct.post("/api/records/claims", json=dict(person=pc["person"], kind="Expenses", start="2026-10-11", end="2026-10-20", ulb="Panvel",
                                                                title="PC's own claim", lines=[dict(category="Auto", date="2026-10-12", basis="Claimed amount", qty="1", gross="40")])))

    def test_manual_pcs_and_supervisors_feed_the_expense_register(self):
        pc = self.ok(self.acct.post("/api/supervisor-expenses/pcs", json=dict(name="Nilesh Sir", phone="98200 11111", ulb="Panvel")))
        self.assertRegex(pc["code"], r"^PC-\d{4}$")
        self.assertEqual(self.acct.post("/api/supervisor-expenses/pcs", json=dict(name="nilesh sir")).status_code, 400, "No duplicate PCs")
        fs = self.ok(self.acct.post("/api/supervisor-expenses/supervisors", json=dict(name="Prakash Eronkar", phone="98200 22222", ulb="Panvel", pc_name="Nilesh Sir")))
        self.assertRegex(fs["code"], r"^FS-\d{4}$")
        people = {p["id"]: p for p in self.ok(self.acct.get("/api/state"))["people"]}
        self.assertEqual((people[pc["person"]]["role"], people[pc["person"]]["name"]), ("PCS", "Nilesh Sir"))
        self.assertEqual((people[fs["person"]]["role"], people[fs["person"]]["pcs"], people[fs["person"]]["ulb"]), ("FS", pc["person"], "Panvel"))
        claim = self.ok(self.acct.post("/api/records/claims", json=dict(person=fs["person"], kind="Expenses", start="2026-10-11", end="2026-10-20",
                                                                        title="Expenses 11-20 Oct", lines=[dict(category="Water can", date="2026-10-12", basis="Claimed amount", qty="1", gross="50")])))
        self.assertTrue(claim["id"])
        self.ok(self.acct.post(f"/api/supervisor-expenses/supervisors/{fs['id']}", json=dict(name="Prakash Balasaheb Eronkar")))
        self.ok(self.acct.post(f"/api/supervisor-expenses/pcs/{pc['id']}", json=dict(ulb="Panvel Municipal Corporation")))
        people = {p["id"]: p for p in self.ok(self.acct.get("/api/state"))["people"]}
        self.assertEqual(people[fs["person"]]["name"], "Prakash Balasaheb Eronkar", "Edits reach the expense register")
        self.assertEqual(people[pc["person"]]["ulb"], "Panvel Municipal Corporation")
        listed = self.ok(self.acct.get("/api/supervisor-expenses/pcs"))["items"]
        self.assertEqual(next(x for x in listed if x["id"] == pc["id"])["supervisors"], 1)
        self.ok(self.acct.post(f"/api/supervisor-expenses/pcs/{pc['id']}", json=dict(archived=True)))
        self.assertNotIn(pc["id"], [x["id"] for x in self.ok(self.acct.get("/api/supervisor-expenses/pcs"))["items"]])

    def test_bill_creates_then_updates_same_period_with_history(self):
        opts = self.ok(self.acct.get("/api/supervisor-expenses/options"))
        self.assertIn("Room accessories", opts["categories"])
        self.assertIn("Company QR (paid by company)", opts["payment_modes"])
        self.assertIn("Fixture Coordinator", opts["pcs"], "PCS logins are offered as PCs")
        bill = dict(new_supervisor=dict(name="Ravi Supervisor", phone="98765 43210", ulb="Sample Nagar Panchayat", pc_name="PC Meena"),
                    period_start="2026-11-01", period_end="2026-11-30", submitted_on="2026-12-01", bill="Bill 1",
                    lines=[dict(date="2026-11-03", description="Petrol to ward 4", amounts={"Petrol": "200", "Xerox": "35.50"}, payment_mode="Paid by QR code", note="QR to pump"),
                           dict(date="2026-11-05", description="Water can", amounts={"Water can": "40"}, payment_mode="Cash")])
        first = self.ok(self.acct.post("/api/supervisor-expenses", json=bill))
        self.assertFalse(first["updated"])
        sup = self.ok(self.acct.get("/api/supervisor-expenses/options"))["supervisors"]
        ravi = next(x for x in sup if x["name"] == "Ravi Supervisor")
        self.assertRegex(ravi["code"], r"^FS-\d{4}$")
        self.assertEqual(ravi["pc_name"], "PC Meena")
        self.assertIn("PC Meena", self.ok(self.acct.get("/api/supervisor-expenses/options"))["pcs"])
        second = self.ok(self.acct.post("/api/supervisor-expenses", json=dict(supervisor=ravi["id"], period_start="2026-11-01", period_end="2026-11-30", bill="Bill 2",
                                                                              lines=[dict(date="2026-11-20", description="Mattress", amounts={"Mattress": "650"}, payment_mode="Paid by QR code")])))
        self.assertTrue(second["updated"])
        self.assertEqual(second["id"], first["id"], "Same supervisor and period updates the existing sheet")
        other = self.ok(self.acct.post("/api/supervisor-expenses", json=dict(supervisor=ravi["id"], period_start="2026-12-01", period_end="2026-12-31",
                                                                             lines=[dict(date="2026-12-02", amounts={"Auto": "60"})])))
        self.assertNotEqual(other["id"], first["id"], "A different period gets its own sheet")
        sheet = self.ok(self.acct.get(f"/api/supervisor-expenses/{first['id']}"))
        self.assertEqual(sheet["total"], "925.50")
        self.assertEqual(sheet["category_totals"]["Petrol"], "200")
        self.assertEqual(sheet["category_totals"]["Mattress"], "650")
        self.assertEqual(len(sheet["lines"]), 3)
        self.assertEqual(sheet["version"], 2)
        self.assertEqual([h["event"] for h in sheet["history"]], ["Added bill to supervisor expense sheet", "Created supervisor expense sheet"])
        # Edit one line, remove another, with a reason; history records before and after.
        lines = [dict(x) for x in sheet["lines"] if x["description"] != "Water can"]
        lines[0]["amounts"] = {"Petrol": "250", "Xerox": "35.50"}
        stale = self.acct.post(f"/api/supervisor-expenses/{first['id']}", json=dict(version=1, lines=lines))
        self.assertEqual(stale.status_code, 400, "Stale edits are refused")
        self.ok(self.acct.post(f"/api/supervisor-expenses/{first['id']}", json=dict(version=2, lines=lines, reason="Bill corrected")))
        sheet = self.ok(self.acct.get(f"/api/supervisor-expenses/{first['id']}"))
        self.assertEqual(sheet["total"], "935.50")
        h = sheet["history"][0]["detail"]
        self.assertEqual((h["total_before"], h["total_after"], h["reason"]), ("925.50", "935.50", "Bill corrected"))
        self.assertEqual(len(h["changed"]), 1); self.assertEqual(len(h["removed"]), 1)
        listed = self.ok(self.acct.get("/api/supervisor-expenses?pc=PC Meena"))["items"]
        self.assertEqual({x["total"] for x in listed}, {"935.50", "60"})
        raw = self.acct.get(f"/api/supervisor-expenses/{first['id']}/xlsx")
        self.assertEqual(raw.status_code, 200)
        ws = load_workbook(io.BytesIO(raw.content)).active
        self.assertIn("TOTAL", [r[1] for r in ws.iter_rows(values_only=True)])
        labels = [r[1] for r in ws.iter_rows(values_only=True) if r[1]]
        self.assertEqual(labels[labels.index("PAYABLE") + 1], "BANK DETAILS (PAY TO)")

    def test_validation_and_permissions(self):
        base = dict(new_supervisor=dict(name="Check Sup", pc_name="PC Check"), period_start="2026-10-01", period_end="2026-10-31")
        self.assertEqual(self.acct.post("/api/supervisor-expenses", json=dict(base, lines=[dict(date="2026-11-02", amounts={"Petrol": "10"})])).status_code, 400, "Date outside period")
        self.assertEqual(self.acct.post("/api/supervisor-expenses", json=dict(base, lines=[dict(date="2026-10-02", amounts={"Petrol": ""})])).status_code, 400, "Needs an amount")
        self.assertEqual(self.acct.post("/api/supervisor-expenses", json=dict(base, lines=[dict(date="2026-10-02", amounts={"Biryani": "10"})])).status_code, 400, "Unknown category")
        self.assertEqual(self.acct.post("/api/supervisor-expenses", json=dict(base, new_supervisor=dict(name="No PC"), lines=[dict(date="2026-10-02", amounts={"Petrol": "1"})])).status_code, 400, "PC required")
        self.assertNotIn("Check Sup", [x["name"] for x in self.acct.get("/api/supervisor-expenses/supervisors").json()["items"]], "Failed bills do not leave a supervisor behind")
        self.assertNotEqual(self.field.get("/api/supervisor-expenses").status_code, 200, "Field logins cannot read")
        self.assertNotEqual(self.coord.post("/api/supervisor-expenses", json=dict(base, lines=[dict(date="2026-10-02", amounts={"Petrol": "1"})])).status_code, 200, "PCS logins cannot write")
        sid = self.ok(self.acct.post("/api/supervisor-expenses/supervisors", json=dict(name="Stable Sup", pc_name="PC Check")))["id"]
        code = next(x["code"] for x in self.ok(self.acct.get("/api/supervisor-expenses/supervisors"))["items"] if x["id"] == sid)
        self.ok(self.acct.post(f"/api/supervisor-expenses/supervisors/{sid}", json=dict(name="Stable Supervisor", pc_name="PC Other")))
        renamed = next(x for x in self.ok(self.acct.get("/api/supervisor-expenses/supervisors"))["items"] if x["id"] == sid)
        self.assertEqual((renamed["code"], renamed["name"], renamed["pc_name"]), (code, "Stable Supervisor", "PC Other"), "Code stays stable")
        self.assertEqual(self.acct.post("/api/supervisor-expenses/supervisors", json=dict(name="stable supervisor", pc_name="pc other")).status_code, 400, "No duplicate under the same PC")

    def test_lines_are_checked_against_expense_rules(self):
        self.acct.post("/api/policies", json={"load_reference": True})
        sheet = self.ok(self.acct.post("/api/supervisor-expenses", json=dict(new_supervisor=dict(name="Rule Sup", pc_name="PC Rules"),
            period_start="2026-07-01", period_end="2026-07-31", lines=[
                dict(date="2026-07-02", description="Auto to ward", amounts={"Auto": "120"}, payment_mode="Cash", details=dict(km="3", separate_auto=True)),
                dict(date="2026-07-03", description="Fan", amounts={"Room accessories": "3750"}, payment_mode="Paid by QR code", details=dict(qty="3")),
                dict(date="2026-07-04", description="Petrol", amounts={"Petrol": "100"}, details=dict(km="20")),
                dict(date="2026-07-05", description="Copies", amounts={"Xerox": "30"})])))["id"]
        s = self.ok(self.acct.get(f"/api/supervisor-expenses/{sheet}"))
        c = s["checks"]
        by_desc = {l["description"]: c["lines"][str(l["id"])] for l in s["lines"]}
        auto = by_desc["Auto to ward"][0]
        self.assertEqual((auto["eligible"], auto["over"]), ("50", "70"))
        self.assertTrue(any("QR" in i for i in auto["issues"]) and any("senior" in i for i in auto["issues"]))
        fan = by_desc["Fan"][0]
        self.assertEqual(fan["eligible"], "2500")
        self.assertTrue(any("allows 2" in i for i in fan["issues"]))
        self.assertEqual(by_desc["Copies"], [], "No rule, no flag")
        self.assertGreater(Decimal(c["over_limit"]), Decimal("1300"))
        self.assertEqual(s["lines"][0]["details"], {"km": "3", "separate_auto": True})

    def test_company_qr_and_shared_trips(self):
        opts = self.ok(self.acct.get("/api/supervisor-expenses/options"))
        company = next(m for m in opts["payment_modes"] if m.startswith("Company QR"))
        own = next(m for m in opts["payment_modes"] if m.startswith("Own QR"))
        a = self.ok(self.acct.post("/api/supervisor-expenses", json=dict(new_supervisor=dict(name="Trip One", pc_name="PC Trips"),
            period_start="2026-10-11", period_end="2026-10-20", lines=[
                dict(date="2026-10-15", description="Pendhur to Belapur", amounts={"Travelling": "60"}, payment_mode="Cash", note="Shreyesh was with me"),
                dict(date="2026-10-16", description="34 boxes sent to Nagpur office", amounts={"Courier": "10000"}, payment_mode=company),
                dict(date="2026-10-16", description="Porter charges", amounts={"Other": "800"}, payment_mode=own)])))["id"]
        b = self.ok(self.acct.post("/api/supervisor-expenses", json=dict(new_supervisor=dict(name="Trip Two", pc_name="PC Trips"),
            period_start="2026-10-11", period_end="2026-10-20", lines=[
                dict(date="2026-10-15", description="Pendhur - Belapur", amounts={"Travelling": "60"}),
                dict(date="2026-10-15", description="Panvel to Kharghar", amounts={"Travelling": "40"})])))["id"]
        s = self.ok(self.acct.get(f"/api/supervisor-expenses/{a}"))
        c = s["checks"]
        self.assertEqual((c["company_paid"], c["payable_total"], c["shared_trips"]), ("10000", "860", 1))
        by_desc = {l["description"]: c["lines"][str(l["id"])] for l in s["lines"]}
        self.assertIn("Trip Two", by_desc["Pendhur to Belapur"][0]["issues"][0])
        self.assertIn("not payable", by_desc["34 boxes sent to Nagpur office"][0]["issues"][0])
        self.assertEqual(by_desc["Porter charges"], [])
        other = self.ok(self.acct.get(f"/api/supervisor-expenses/{b}"))
        self.assertEqual(other["checks"]["shared_trips"], 1, "Only the matching route is flagged")

    def _xlsx(self, rows):
        wb = Workbook(); ws = wb.active
        ws.append(["Field supervisor expense form"]); ws.append(["Name", "Upload Sup"]); ws.append([])
        for r in rows:
            ws.append(r)
        buf = io.BytesIO(); wb.save(buf); return buf.getvalue()

    def test_irregular_receipts_across_drafts(self):
        sid = self.ok(self.acct.post("/api/supervisor-expenses/supervisors", json=dict(name="Late sender", pc_name="PC")))["id"]
        def receipt(date, value):
            return self.ok(self.acct.post("/api/supervisor-expenses", json=dict(supervisor=sid, period_start=date,
                period_end=date, lines=[dict(date=date, description="Auto", amounts={"Auto":value})])))["id"]
        first = receipt("2026-12-03", "80")
        raw = self._xlsx([["Date","Particulars","Auto"],["03/12/2026","Auto",80],["05/12/2026","Auto",30]])
        url = "/api/supervisor-expenses/uploads"
        uid = self.ok(self.acct.post(url, data=dict(supervisor=sid, period_start="2026-12-01",period_end="2026-12-15"),
            files={"file":("sheet.xlsx",raw,XLSX)}))["id"]
        url += f"/{uid}"
        second = receipt("2026-12-05","30")
        self.assertTrue(self.ok(self.acct.get(url))["stale"])
        self.assertEqual(self.ok(self.acct.post(url+"/recompare",json={}))["counts"]["Match"],2)
        result = self.ok(self.acct.post(url+"/settle",json={}))
        self.assertEqual(result["total"],"110")
        for source in (first, second):
            self.assertEqual(self.ok(self.acct.get(f"/api/supervisor-expenses/{source}"))["total"],"0")
        uid = self.ok(self.acct.post("/api/supervisor-expenses/uploads", data=dict(supervisor=sid, period_start="2026-12-01",period_end="2026-12-20"),
            files={"file":("again.xlsx",raw,XLSX)}))["id"]
        later = self.ok(self.acct.get(f"/api/supervisor-expenses/uploads/{uid}"))
        self.assertEqual(later["final_total"], "0")
        self.assertTrue(all(row["recorded"]["protected"] for row in later["rows"]))

    def test_uploaded_sheet_is_compared_and_settled(self):
        sid = self.ok(self.acct.post("/api/supervisor-expenses/supervisors", json=dict(name="Upload Sup", pc_name="PC Upload")))["id"]
        sheet = self.ok(self.acct.post("/api/supervisor-expenses", json=dict(supervisor=sid, period_start="2026-09-01", period_end="2026-09-30", lines=[
            dict(date="2026-09-02", description="Petrol", amounts={"Petrol": "300", "Xerox": "20"}, payment_mode="Paid by QR code"),
            dict(date="2026-09-04", description="Courier docs", amounts={"Courier": "80"}),
            dict(date="2026-09-06", description="Auto to office", amounts={"Auto": "50"})])))["id"]
        raw = self._xlsx([["Date", "Particulars", "Petrol", "Xerox", "Courier", "Auto", "Stationary", "Total", "Mode of payment"],
                          ["02/09/2026", "Petrol", 300, 20, None, None, None, 320, "QR"],
                          ["04/09/2026", "Courier docs", None, None, 90, None, None, 90, "Cash"],
                          ["10/09/2026", "Pens", None, None, None, None, "45", 45, "Cash"],
                          ["03/10/2026", "Late", 10, None, None, None, None, 10, ""],
                          [None, "TOTAL", 310, 20, 90, None, 45, 465, None]])
        bad = self.acct.post("/api/supervisor-expenses/uploads", data=dict(supervisor=sid, period_start="2026-09-01", period_end="2026-09-30"),
                             files={"file": ("x.xlsx", b"not excel", "application/octet-stream")})
        self.assertEqual(bad.status_code, 400)
        uid = self.ok(self.acct.post("/api/supervisor-expenses/uploads", data=dict(supervisor=sid, period_start="2026-09-01", period_end="2026-09-30"),
                                     files={"file": ("sup.xlsx", raw, XLSX)}))["id"]
        d = self.ok(self.acct.get(f"/api/supervisor-expenses/uploads/{uid}"))
        self.assertEqual(d["counts"], {"Match": 2, "Amount differs": 1, "Only in upload": 1, "Only in records": 1, "Outside period": 1})
        self.assertEqual((d["recorded_total"], d["uploaded_total"]), ("450", "465"))
        self.assertEqual(d["undecided"], 3)
        self.assertEqual(self.acct.post(f"/api/supervisor-expenses/uploads/{uid}/settle", json={}).status_code, 400, "Every row needs a decision")
        rid = {r["kind"]: r["id"] for r in d["rows"]}
        self.assertEqual(self.acct.post(f"/api/supervisor-expenses/uploads/{uid}/decide", json=dict(decisions={rid["Outside period"]: dict(choice="include")})).status_code, 400)
        d = self.ok(self.acct.post(f"/api/supervisor-expenses/uploads/{uid}/decide", json=dict(decisions={
            rid["Amount differs"]: dict(choice="custom", amount="85", note="Receipt shows 85"), rid["Only in upload"]: dict(choice="include"),
            rid["Only in records"]: dict(choice="exclude")})))
        self.assertEqual((d["undecided"], d["final_total"]), (0, "450"))
        r = self.ok(self.acct.post(f"/api/supervisor-expenses/uploads/{uid}/settle", json={}))
        self.assertEqual((r["sheet"], r["total"]), (sheet, "450"))
        final = self.ok(self.acct.get(f"/api/supervisor-expenses/{sheet}"))
        self.assertEqual(final["total"], "450")
        self.assertEqual((final["category_totals"]["Courier"], final["category_totals"]["Stationery"], final["category_totals"]["Auto"]), ("85", "45", "0"))
        self.assertEqual(final["history"][0]["event"], "Settled with uploaded supervisor sheet")
        self.assertEqual(self.acct.get(f"/api/supervisor-expenses/uploads/{uid}/file").content, raw, "Upload kept as received")
        self.assertEqual(self.acct.post(f"/api/supervisor-expenses/uploads/{uid}/settle", json={}).status_code, 400, "Settles once")
        # A later edit makes an open comparison stale until compared again.
        uid2 = self.ok(self.acct.post("/api/supervisor-expenses/uploads", data=dict(supervisor=sid, period_start="2026-09-01", period_end="2026-09-30"),
                                      files={"file": ("sup2.xlsx", raw, XLSX)}))["id"]
        self.ok(self.acct.post("/api/supervisor-expenses", json=dict(supervisor=sid, period_start="2026-09-01", period_end="2026-09-30",
                                                                    lines=[dict(date="2026-09-20", amounts={"Other": "5"})])))
        self.assertTrue(self.ok(self.acct.get(f"/api/supervisor-expenses/uploads/{uid2}"))["stale"])
        self.assertFalse(self.ok(self.acct.post(f"/api/supervisor-expenses/uploads/{uid2}/recompare"))["stale"])
        # Category + Amount layout, for a period with no recorded sheet yet.
        raw2 = self._xlsx([["Date", "Description", "Category", "Amount"], ["2026-08-03", "Water", "Water can", "40"], ["2026-08-04", "Room", "Room accessories", "120"]])
        uid3 = self.ok(self.acct.post("/api/supervisor-expenses/uploads", data=dict(supervisor=sid, period_start="2026-08-01", period_end="2026-08-31"),
                                      files={"file": ("long.xlsx", raw2, XLSX)}))["id"]
        d3 = self.ok(self.acct.get(f"/api/supervisor-expenses/uploads/{uid3}"))
        self.assertEqual(d3["counts"]["Only in upload"], 2)
        self.ok(self.acct.post(f"/api/supervisor-expenses/uploads/{uid3}/decide", json=dict(decisions={r["id"]: dict(choice="include") for r in d3["rows"]})))
        new_sheet = self.ok(self.acct.post(f"/api/supervisor-expenses/uploads/{uid3}/settle", json={}))["sheet"]
        self.assertEqual(self.ok(self.acct.get(f"/api/supervisor-expenses/{new_sheet}"))["total"], "160")
        self.assertNotEqual(self.coord.post(f"/api/supervisor-expenses/uploads/{uid3}/settle", json={}).status_code, 200)


class Migration(Base):
    def test_upgrade_preserves_existing_records(self):
        import sqlite3
        import database
        from pathlib import Path
        legacy = tempfile.TemporaryDirectory(prefix="fieldledger-legacy-", ignore_cleanup_errors=True)
        path = Path(legacy.name) / "accounts.sqlite3"
        con = sqlite3.connect(path)
        con.executescript(database.SCHEMA)
        con.execute("INSERT INTO person(id,name,role,pcs,ulb) VALUES(1,'Legacy signatory','Signatory',NULL,'')")
        con.execute("INSERT INTO claim(id,kind,person,pcs,ulb,beneficiary,start,end,title,stage,creator,created) VALUES(1,'Expenses',1,NULL,'Old ULB',NULL,'2025-01-01','2025-01-02','Legacy claim','Approved',1,'2025-01-03')")
        con.execute("INSERT INTO line(id,claim,date,category,description,qty,unit_rate,basis,gross) VALUES(1,1,'2025-01-01','Travel','Old','1','0','Claimed amount','123.45')")
        con.execute("INSERT INTO payment(id,type,person,amount,date,ref,purpose) VALUES(1,'Bank payment',1,'123.45','2025-01-05','LEGACY-1','Old')")
        con.execute("INSERT INTO allocation VALUES(1,1,'123.45')")
        con.commit()
        con.close()
        original = database.DATA
        try:
            database.DATA = Path(legacy.name)
            database.init()
            database.init()
            with database.connect() as db:
                self.assertEqual(db.execute("SELECT title,stage FROM claim").fetchall()[0][:], ("Legacy claim", "Approved"))
                self.assertEqual(db.execute("SELECT gross FROM line").fetchone()[0], "123.45")
                self.assertEqual(db.execute("SELECT ref FROM payment").fetchone()[0], "LEGACY-1")
                self.assertEqual(db.execute("SELECT amount FROM allocation").fetchone()[0], "123.45")
                tables = {r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
                self.assertTrue({"scanify_snapshot", "wage_comparison", "policy", "document_meta", "fooding_roster"} <= tables)
                self.assertEqual(db.execute("PRAGMA user_version").fetchone()[0], 8)
                self.assertEqual(db.execute("PRAGMA foreign_key_check").fetchall(), [])
        finally:
            database.DATA = original
            legacy.cleanup()


class ProcessSheetDec2026(Base):
    """charan's "Process New implements" sheet: checking stages, remarks, time limit, expense and wage additions."""

    def _sheet(self, name, start="2026-11-02", end="2026-11-07", **line):
        a = self.ok(self.acct.post("/api/supervisor-expenses", json=dict(new_supervisor=dict(name=name, pc_name=name + " PC", ulb="Panvel"),
                                                                       period_start=start, period_end=end,
                                                                       lines=[dict(date=start, description="copies", amounts={"Xerox": "300"}, **line)])))
        return a["id"]

    def test_rejected_qr_never_reduces_another_bill(self):
        url = "/api/supervisor-expenses"
        sid = self.ok(self.acct.post(url,json=dict(new_supervisor=dict(name="QR cut test",pc_name="Test PC",ulb="Test"),
            period_start="2026-11-01",period_end="2026-11-10",lines=[
            dict(date="2026-11-01",amounts={"Xerox":"30"},details={"category_qr":{"Xerox":"5"}}),
            dict(date="2026-11-02",amounts={"Auto":"100"})])))["id"]
        get = lambda: self.ok(self.acct.get(f"{url}/{sid}"))
        self.assertEqual(get()["settlement"]["payable"],"125")
        line = next(x["id"] for x in get()["lines"] if x["date"]=="2026-11-01")
        for body in [dict(reason="Duplicate receipt"),dict(action="cut")]:
            self.ok(self.acct.post(f"/api/review/expense-line/{line}/faulty",json=body))
            self.assertEqual(get()["settlement"]["payable"],"100")
        self.assertEqual(get()["settlement"]["qr_lines"],"5")

    def test_local_expense_checks(self):
        from database import DATA
        flag = DATA / ".single-checker-test"
        sid = self._sheet("Local checks")
        url = f"/api/review/expense/{sid}"
        self.ok(self.acct.post(f"/api/supervisor-expenses/{sid}/action",json=dict(action="Submit")))
        self.ok(self.sig.post(url+"/step",json=dict(stage="First check")))
        self.assertFalse(self.ok(self.sig.get(url))["can"]["check"])
        flag.touch()
        self.addCleanup(flag.unlink)
        self.assertTrue(self.ok(self.sig.get(url))["can"]["check"])
        self.ok(self.sig.post(url+"/step",json=dict(stage="Second check")))
        self.assertEqual(self.ok(self.sig.get(url))["stage"],"Coordinator review")

    def test_xerox_manual_then_auto_same_draft(self):
        from unittest.mock import patch
        url = "/api/supervisor-expenses"
        sid = self._sheet("Receipt modes","2025-11-03","2025-11-09")
        get = lambda:self.ok(self.acct.get(f"{url}/{sid}"))
        sup = get()["supervisor"]
        text = "XEROX CENTRE\nDate 05/11/2025\nDate 05/11/2025\n50.00, 0.00"
        def send(auto):
            with patch("supervisor_bills._ocr",return_value=text), patch("supervisor_bills._xerox_total",return_value="50.00"):
                return self.ok(self.acct.post(url+"/bills",data=dict(supervisor=sup,auto=auto),
                    files={"file":("receipt.png",b"sample receipt modes","image/png")}))
        pending = send(False)
        self.assertIn("Manual",pending["review_reason"])
        self.assertEqual(float(get()["total"]),300)
        added = send(True)
        self.assertEqual(added["id"],pending["id"])
        self.assertEqual(added["added"]["sheet"],sid)
        self.assertEqual(added["added"]["start"],"2025-11-03")
        self.assertTrue(send(True)["duplicate"])
        self.assertEqual(float(get()["total"]),350)

    def test_historical_review_beyond_first_500(self):
        import review_flow as rf
        from database import transaction
        sid = self._sheet("Timeline archive test","2020-01-01","2020-01-10")
        with transaction() as db:
            db.execute("SAVEPOINT history_test")
            db.execute("""WITH RECURSIVE days(n) AS (VALUES(1) UNION ALL SELECT n+1 FROM days WHERE n<501)
                INSERT INTO fs_expense_sheet(supervisor,period_start,period_end,name,created,modified)
                SELECT e.supervisor,date('2021-01-01','+'||n||' days'),date('2021-01-01','+'||n||' days'),
                    e.name,e.created,e.modified FROM days,fs_expense_sheet e WHERE e.id=?""",(sid,))
            records = rf.timeline(db, {"role":"Accounts"}, "Expenses", "2020-01-05", "2020-01-05")
            self.assertIn(sid, [r["id"] for r in records])
            import supervisor_expenses as se
            page = se.listing(db, {"role":"Accounts"}, search="Timeline archive test",page=10)
            self.assertEqual((page["count"],len(page["items"])),(502,2))
            db.execute("ROLLBACK TO history_test")
            db.execute("RELEASE history_test")

    def test_active_approved_period_and_receipt_review(self):
        from supervisor_bills import guess
        from database import transaction
        g = guess("Xerox\nDate 12/12/2025\nRs 3O/-", "2025-12-13")
        self.assertEqual((g["amount"],g["review_amount"]), ("30",True))
        self.assertEqual(guess("Xerox\n12/12/2025\nRs 3O/-\nINR 40", "2025-12-13")["amount"], "")
        self.assertEqual(guess("Xerox\n12/12/2025\n₹ I5O.OO", "2025-12-13")["amount"], "150.00")
        sid = self._sheet("Approval boundary", "2025-12-01", "2025-12-10")
        url = "/api/supervisor-expenses"
        page = self.ok(self.acct.get(url+"?page=0&search=Approval%20boundary"))
        self.assertEqual((page["count"],page["items"][0]["id"]), (1,sid))
        sup = page["items"][0]["supervisor"]
        with transaction() as db:
            db.execute("UPDATE fs_expense_sheet SET status='Approved' WHERE id=?", (sid,))
        result = self.acct.post(url,json=dict(supervisor=sup,period_start="2025-12-10",
            period_end="2025-12-20",overlap="separate",lines=[dict(date="2025-12-10",amounts={"Xerox":"40"})]))
        self.assertEqual(result.status_code,400)
        self.assertIn("overlap approved",result.text)

    def test_archived_month_does_not_lock_new_receipt_cycle(self):
        from database import transaction, now
        from unittest.mock import patch
        url = "/api/supervisor-expenses"
        sid = self._sheet("Archived month", "2025-12-01", "2025-12-31")
        original = self.ok(self.acct.get(f"{url}/{sid}"))
        sup = original["supervisor"]
        with transaction() as db:
            db.execute("UPDATE fs_expense_sheet SET status='Approved' WHERE id=?", (sid,))
            db.execute("INSERT INTO fs_sheet_archive VALUES(?,?,?)", (sid, original["version"], now()))
            db.execute("INSERT INTO fs_cycle VALUES(?,?,?)",(f"sup:{sup}", "2025-12-09", "2025-12-16"))
        self.ok(self.acct.post(url,json=dict(supervisor=sup,period_start="2025-12-01",period_end="2025-12-10",
            lines=[dict(date="2025-12-05",amounts={"Xerox":"40"})])))
        with patch("supervisor_bills._ocr",return_value="Xerox\nDate 15/12/2025\nTotal INR 30"):
            result=self.ok(self.acct.post(url+"/bills",data=dict(supervisor=sup,auto=True),
                files={"file":("new.png",b"new period receipt","image/png")}))
        self.assertEqual((result["added"]["start"],result["added"]["end"]),("2025-12-11","2025-12-20"))
        self.assertEqual(self.ok(self.acct.get(f"{url}/{sid}"))["version"],original["version"])

    def test_receipt_routing(self):
        from unittest.mock import patch
        url = "/api/supervisor-expenses"
        sup = self.ok(self.acct.post(url+"/resolve",json=dict(fs_name="Auto check",pc_name="Test PC",ulb="Receipt test")))["supervisor"]
        def send(text, client=self.acct, owner=sup):
            with patch("supervisor_bills._ocr",return_value=text):
                return client.post(url+"/bills",data=dict(supervisor=owner,auto="true"),files={"file":("test.png",text.encode(),"image/png")})
        clear = "Xerox\r\nDate 05-11-2025\r\nTotal INR 30\r\n"
        self.assertEqual(send(clear,self.field).status_code,400)
        self.assertEqual(self.ok(send(clear))["added"]["end"],"2025-11-10")
        self.assertTrue(self.ok(send(clear))["duplicate"])
        for text in [clear+" ",clear+"\nTotal INR 40",clear+"\nUPI",clear.replace("Total","Estimate"),"unreadable"]:
            self.assertNotIn("added",self.ok(send(text)))
        sid=self._sheet("Already checking","2025-10-01","2025-10-10")
        owner=self.ok(self.acct.get(f"{url}/{sid}"))["supervisor"]
        self.ok(self.acct.post(f"{url}/{sid}/action",json=dict(action="Submit")))
        self.assertNotIn("added",self.ok(send(clear.replace("11-2025","10-2025"),owner=owner)))

    def test_qr_inbox_confirm_and_reconcile(self):
        import zxingcpp
        from PIL import Image
        import supervisor_expenses as se
        from database import transaction
        with transaction() as db:
            se.sync_all(db)
        url = "/api/qr-inbox"
        sheets = "/api/supervisor-expenses"
        sid = self._sheet("Inbox matching fixture", details=dict(category_qr=dict(Xerox="40")))
        sheet = lambda: self.ok(self.acct.get(f"{sheets}/{sid}"))
        sup = sheet()["supervisor"]
        def upload(token, date="2026-11-02", client=self.acct, supervisor=sup):
            image = Image.fromarray(zxingcpp.write_barcode(zxingcpp.BarcodeFormat.QRCode,
                "upi://pay?pa=fixture@upi&pn=Demo%20Shop&am=300&ifsc=TEST0001000"))
            buf = io.BytesIO()
            image.save(buf,format="PNG")
            return client.post(url,data=dict(token=token,supervisor=supervisor,date=date),
                               files={"file":("qr.png",buf.getvalue(),"image/png")})
        self.assertEqual(upload("spoof",client=self.field).status_code,400)
        own = self.ok(upload("own",client=self.field,supervisor=0))
        q = self.ok(upload("inbox-1"))
        self.assertEqual(q["merchant"],"Demo Shop")
        self.assertEqual(q["id"],self.ok(upload("inbox-1"))["id"])
        self.assertEqual(upload("again").status_code,400)
        self.assertEqual(sheet()["qr_inbox"]["pending"],1)
        self.assertEqual(self.ok(self.field.get(url))["items"][0]["id"],own["id"])
        self.assertEqual(self.field.get(f"{url}/{q['id']}/image").status_code,400)
        confirm = lambda *items:self.acct.post(url+"/confirm",json=dict(items=items))
        payment = dict(id=q["id"],amount="300",reference="demoRef01")
        self.assertEqual(self.field.post(url+"/confirm",json=dict(items=[payment])).status_code,400)
        self.assertEqual(self.ok(confirm(payment))["linked"],0)
        self.assertGreaterEqual(self.ok(self.acct.get("/api/expense-exceptions"))["unmatched"],1)
        self.assertEqual(self.field.get("/api/expense-exceptions").status_code,400)
        self.assertEqual(confirm(payment).status_code,400)
        self.assertEqual(Decimal(sheet()["settlement"]["payable"]),260)
        self.assertFalse(sheet()["lines"][0].get("qr_links"))
        second = self.ok(upload("second",date="2026-11-03"))["id"]
        third = self.ok(upload("third",date="2026-11-04"))["id"]
        two = dict(id=second,amount="75")
        three = dict(id=third,amount="125")
        self.assertEqual(confirm(two,dict(three,reference="demoref01")).status_code,400)
        self.assertEqual(sheet()["qr_inbox"]["pending"],2)
        self.assertEqual(self.ok(confirm(two,three))["linked"],0)
        def add(date,value,**kwargs):
            return self.acct.post(sheets,json=dict(supervisor=sup,period_start="2026-11-02",period_end="2026-11-07",
                lines=[dict(date=date,amounts=dict(Xerox=value),**kwargs)]))
        self.ok(add("2026-11-03","75"))
        self.assertEqual(sheet()["qr_inbox"]["unallocated"],50000)
        selection = dict(details=dict(category_qr=dict(Xerox="125")),qr_picks=dict(Xerox={str(third):"125"}))
        self.ok(add("2026-11-05","175",**selection))
        self.assertEqual(add("2026-11-05","175",**selection).status_code,400)
        self.assertEqual(Decimal(sheet()["settlement"]["payable"]),385)
        self.assertEqual(sheet()["qr_inbox"]["unallocated"],37500)
        self.assertEqual(len(sheet()["lines"]),3)
        # Compare a consolidated sheet. Confirmed payments remain unlinked until Finance picks the lines.
        wb = Workbook()
        ws = wb.active
        ws.append(["Date","Particulars","Xerox","Metro"])
        ws.append(["02/11/2026","copies",300,None])
        ws.append(["03/11/2026","copies",75,None])
        ws.append(["05/11/2026","copies",175,None])
        ws.append(["07/11/2026","trip",None,75])
        buf = io.BytesIO()
        wb.save(buf)
        uid = self.ok(self.acct.post(sheets+"/uploads",data=dict(supervisor=sup,period_start="2026-11-02",period_end="2026-11-07"),
            files={"file":("report.xlsx",buf.getvalue(),XLSX)}))["id"]
        path = sheets+f"/uploads/{uid}"
        comparison = self.ok(self.acct.get(path))
        # ₹40 manually entered can be linked, while the registered ₹125 stays reserved.
        self.assertEqual(comparison["rows"][0]["qr_manual"], "40")
        self.assertEqual(comparison["rows"][0]["qr_capacity"], "300")
        self.assertEqual(comparison["rows"][2]["qr_capacity"], "50")
        metro = next(row["id"] for row in comparison["rows"] if row["category"]=="Metro")
        self.ok(self.acct.post(path+"/decide",json=dict(decisions={str(metro):dict(choice="include")})))
        assign = lambda *parts:self.acct.post(path+"/settle",json=dict(qr_allocations=parts))
        def part(qid,row,value):
            return dict(id=qid,row=row,amount=value)
        self.assertEqual(assign(part(own["id"],metro,"10")).status_code,400)
        self.assertEqual(assign(part(q["id"],metro,"80")).status_code,400)
        self.assertEqual(sheet()["qr_inbox"]["unallocated"],37500)
        self.ok(assign(part(q["id"],1,"260"),part(q["id"],metro,"40"),part(second,metro,"35")))
        self.assertEqual(sheet()["lines"][0]["qr_recorded"], {"Xerox":"260"})
        self.assertEqual(sheet()["lines"][0]["details"]["category_qr"], {"Xerox":"260"})
        self.assertEqual(sheet()["qr_inbox"]["unallocated"],4000)
        self.assertEqual(Decimal(sheet()["settlement"]["payable"]),165)
        self.assertEqual(len(sheet()["lines"][-1]["qr_links"]["Metro"]),2)
        # Only pending or partly used QRs appear. A failed save must not confirm a payment.
        fourth = self.ok(upload("fourth",date="2026-11-06"))["id"]
        def remaining():
            return self.ok(self.acct.get(url,params=dict(status="remaining",supervisor=sup,search="TEST0001000")))["items"]
        self.assertEqual({r["id"] for r in remaining()}, {second,fourth})
        info = dict(amount="50",verified=False)
        def inline(qid,value):
            return dict(details=dict(category_qr=dict(Xerox=value)),
                        qr_picks=dict(Xerox={str(qid):dict(amount=value,confirmation=info)}))
        self.assertEqual(add("2026-11-06","50",**inline(fourth,"50")).status_code,400)
        info["verified"] = True
        self.assertEqual(add("2026-11-06","50",**inline(own["id"],"50")).status_code,400)
        self.assertEqual(add("2026-11-06","60",**inline(fourth,"60")).status_code,400)
        self.assertEqual(sheet()["qr_inbox"]["pending"],1)
        split = [dict(date="2026-11-06",amounts=dict(Xerox=v),**inline(fourth,v)) for v in ("20","25")]
        self.ok(self.acct.post(sheets,json=dict(supervisor=sup,period_start="2026-11-02",period_end="2026-11-07",lines=split)))
        entry = next(r for r in remaining() if r["id"]==fourth)
        self.assertEqual((entry["paid"],entry["available"],entry["vpa"]),(5000,500,"fixture@upi"))
        self.assertEqual(add("2026-11-06","5",**inline(fourth,"5")).status_code,400)
        self.assertEqual(Decimal(sheet()["settlement"]["payable"]),165)

    def test_qr_register(self):
        url = "/api/supervisor-expenses"
        sid = self._sheet("QR Register")
        sheet = lambda: self.ok(self.acct.get(f"{url}/{sid}"))
        s = sheet()
        sup = s["supervisor"]
        body = dict(token="company", supervisor=sup, ulb="Panvel", date="2026-11-02", category="Xerox",
                    amount="70", bank="Bank", beneficiary="Print shop", sheet=sid, version=s["version"], line=s["lines"][0]["id"])
        post = lambda **kw: self.acct.post(url+"/qr", json={**body, **kw})
        self.ok(post())
        self.ok(post())
        self.assertEqual(sheet()["lines"][0]["details"]["category_qr"]["Xerox"], "70")
        advance = self.ok(self.acct.post(url+"/advances", json=dict(supervisor=sup, date=body["date"], amount="100",
                            kind="Advance for QR payments", note="Copies")))["id"]
        before = sheet()
        self.ok(post(token="adv", advance=advance, funding="advance", amount="90", version=before["version"]))
        self.assertEqual(before["settlement"]["net"], sheet()["settlement"]["net"])
        self.assertEqual(post(token="extra", advance=advance, funding="advance", amount="20", version=sheet()["version"]).status_code,400)
        self.ok(post(token="travel", line=None, category="Travelling", version=sheet()["version"]))
        self.assertEqual(len(sheet()["lines"]),2)
        register = self.ok(self.acct.get(url+"/qr"))
        items = [x for x in register["items"] if x["sheet"]==sid]
        self.assertEqual(len(items),3)
        self.assertEqual(next(x for x in register["advances"] if x["id"]==advance)["left"], "10")
        direct = next(x for x in items if not x["advance"] and x["category"]=="Xerox")
        self.ok(self.acct.post(f"{url}/qr/{direct['id']}/undo", json={}))
        self.assertFalse(sheet()["lines"][0]["details"].get("category_qr"))
        self.ok(post(token="fresh", sheet=None, line=None, date="2026-12-04", period_start="2026-12-01", period_end="2026-12-10"))

    def test_pc_deduction_recheck(self):
        sid = self._sheet("PC deduction")
        url = f"/api/review/expense/{sid}"
        action = f"/api/supervisor-expenses/{sid}/action"
        self.ok(self.acct.post(action, json=dict(action="Submit")))
        def check(client, stage, **data):
            st = self.ok(client.get(url))
            self.assertEqual(st["stage"], stage)
            return self.ok(client.post(url+"/step", json=dict(stage=stage, version=st["sheet"]["version"], **data)))["stage"]
        key = str(self.ok(self.acct.get(url))["editable"][0]["id"])
        check(self.acct, "First check", edits={key:dict(cuts={"Xerox":"10"})})
        check(self.sig, "Second check", edits={key:dict(description="Copies verified")})
        self.assertEqual(check(self.acct, "Coordinator review", note="PC verified copies", edits={key:dict(cuts={"Xerox":"40"})}), "First check")
        self.assertEqual(self.sig.post(action, json=dict(action="Approve")).status_code, 400)
        check(self.acct, "First check", decision="accounts")
        self.assertEqual(check(self.sig, "Second check", decision="pc"), "Signatory approval")
        self.ok(self.sig.post(action, json=dict(action="Approve")))
        self.assertEqual(self.ok(self.acct.get(url+"/summary"))["deductions"], "40")

    def test_checking_stages_remarks_and_approval(self):
        sid = self._sheet("Stage Sup")
        self.ok(self.acct.post(f"/api/supervisor-expenses/{sid}/action", json=dict(action="Submit")))
        st = self.ok(self.acct.get(f"/api/review/expense/{sid}"))
        self.assertEqual(st["stage"], "First check")
        self.assertEqual([x["stage"] for x in st["stages"]], ["First check", "Second check", "Coordinator review", "Signatory approval"])
        self.assertEqual(self.sig.post(f"/api/supervisor-expenses/{sid}/action", json=dict(action="Approve")).status_code, 400)
        self.assertEqual(self.acct.post(f"/api/review/expense/{sid}/step", json=dict(stage="Second check")).status_code, 400, "Stages go in order")
        # A "checked" note is saved against the stage, sends no notice and never holds approval.
        nid = self.ok(self.acct.post(f"/api/review/expense/{sid}/remarks", json=dict(kind="Checked, OK (note only)", text="Bills matched with Tracko")))["id"]
        st = self.ok(self.acct.get(f"/api/review/expense/{sid}"))
        note = next(x for x in st["remarks"] if x["id"] == nid)
        self.assertEqual((note["status"], note["stage"], st["open_remarks"]), ("Note", "First check", 0))
        self.assertFalse(any(i["type"] == "remark" and i["remark"] == nid for i in self.ok(self.sig.get("/api/review/notices"))["items"]))
        self.assertEqual(self.acct.post(f"/api/review/remarks/{nid}/close", json={}).status_code, 400)
        self.ok(self.acct.post(f"/api/review/expense/{sid}/step", json=dict(stage="First check", note="bills seen")))
        r = self.acct.post(f"/api/review/expense/{sid}/step", json=dict(stage="Second check"))
        self.assertIn("someone other", r.json()["detail"], "The first checker cannot do the second check")
        self.ok(self.sig.post(f"/api/review/expense/{sid}/step", json=dict(stage="Second check")))
        self.assertEqual(self.acct.post(f"/api/review/expense/{sid}/step", json=dict(stage="Coordinator review")).status_code, 400, "On behalf needs what they said")
        self.ok(self.acct.post(f"/api/review/expense/{sid}/step", json=dict(stage="Coordinator review", note="PC confirmed on call")))
        # A remark from the Signatory holds approval until it is answered and closed.
        rid = self.ok(self.sig.post(f"/api/review/expense/{sid}/remarks", json=dict(kind="Hold", text="Hold xerox until the bill is checked", row_ref="02/11/2026 copies")))["id"]
        n = self.ok(self.acct.get("/api/review/notices"))
        self.assertTrue(any(i["type"] == "remark" and i["remark"] == rid and i["action"] == "Answer it" for i in n["items"]))
        self.assertIn("still open", self.sig.post(f"/api/supervisor-expenses/{sid}/action", json=dict(action="Approve")).json()["detail"])
        self.ok(self.acct.post(f"/api/review/remarks/{rid}/reply", json=dict(text="Bill checked, original seen")))
        self.assertEqual(self.acct.post(f"/api/review/remarks/{rid}/close", json={}).status_code, 400, "Only the writer or a Signatory closes")
        self.ok(self.sig.post(f"/api/review/remarks/{rid}/close", json={}))
        self.ok(self.sig.post(f"/api/supervisor-expenses/{sid}/action", json=dict(action="Approve")))
        st = self.ok(self.acct.get(f"/api/review/expense/{sid}"))
        self.assertIsNone(st["stage"])
        self.assertTrue(all(x["done"] for x in st["stages"]))
        rows_ = self.ok(self.acct.get("/api/review/timeline?kind=Expenses"))["items"]
        row = next(x for x in rows_ if x["id"] == sid)
        self.assertTrue(row["First check"] and row["Second check"] and row["Coordinator review"] and row["approved"])
        self.assertIn("for Stage Sup PC", row["Coordinator review"]["by"])
        self.assertEqual(self.acct.get("/api/review/timeline.xlsx").status_code, 200)
        page = self.acct.get(f"/api/supervisor-expenses/{sid}/print").text
        self.assertIn("Second check (Accounts)", page)

    def test_return_to_draft_starts_checks_again(self):
        sid = self._sheet("Return Sup")
        self.ok(self.acct.post(f"/api/supervisor-expenses/{sid}/action", json=dict(action="Submit")))
        self.ok(self.acct.post(f"/api/review/expense/{sid}/step", json=dict(stage="First check")))
        # An advance given inside the period while the sheet was waiting is taken off when the sheet comes back to draft.
        sup = self.ok(self.acct.get(f"/api/supervisor-expenses/{sid}"))["supervisor"]
        self.ok(self.acct.post("/api/supervisor-expenses/advances", json=dict(supervisor=sup, date="2026-11-04", amount="500")))
        self.assertEqual(self.ok(self.acct.get(f"/api/supervisor-expenses/{sid}"))["settlement"]["advance"], "0")
        self.ok(self.acct.post(f"/api/supervisor-expenses/{sid}/action", json=dict(action="Return", note="bill missing")))
        st = self.ok(self.acct.get(f"/api/supervisor-expenses/{sid}"))["settlement"]
        # The whole ₹500 comes off a ₹300 sheet: it goes ₹200 into minus, and that ₹200 stays owed on the advance.
        self.assertEqual((st["advance"], st["payable"], st["excess"]), ("500", "0", "200"))
        row = next(x for x in self.ok(self.acct.get("/api/supervisor-expenses"))["items"] if x["id"] == sid)
        self.assertEqual((row["total"], row["less"], row["net_payable"], row["payable"]), ("300", "500", "-200", "0"))
        adv = next(a for a in self.ok(self.acct.get("/api/supervisor-expenses/advances"))["items"] if a["supervisor"] == sup)
        self.assertEqual((adv["adjusted"], adv["outstanding"]), ("300", "200"))
        stmt = self.ok(self.acct.get(f"/api/supervisor-expenses/statement/{sup}"))
        self.assertEqual(stmt["totals"]["outstanding"], "200")
        self.assertEqual(stmt["entries"][-1]["balance"], "200")
        # It can be sent for checking in minus; a second take-off of the same advance on this sheet is refused.
        self.assertIn("in minus", self.acct.post(f"/api/supervisor-expenses/{sid}/adjust", json=dict(kind="advance", advance=adv["id"])).json()["detail"])
        # Taken off by hand: opening, sending for checking or returning to draft does not put it back.
        jid = next(j["id"] for j in st["adjustments"] if j["kind"] == "advance")
        self.ok(self.acct.post(f"/api/supervisor-expenses/adjustments/{jid}/remove", json={}))
        self.ok(self.acct.post(f"/api/supervisor-expenses/{sid}/action", json=dict(action="Submit")))
        self.assertEqual(self.ok(self.acct.get(f"/api/supervisor-expenses/{sid}"))["settlement"]["advance"], "0")
        self.ok(self.acct.post(f"/api/supervisor-expenses/{sid}/action", json=dict(action="Return", note="advance check")))
        self.assertEqual(self.ok(self.acct.get(f"/api/supervisor-expenses/{sid}"))["settlement"]["advance"], "0")
        self.ok(self.acct.post(f"/api/supervisor-expenses/{sid}/action", json=dict(action="Submit")))
        self.assertEqual(self.ok(self.acct.get(f"/api/review/expense/{sid}"))["stage"], "First check")

    def test_working_days_skip_sundays_and_holidays(self):
        import review_flow as rf
        from datetime import date
        # Fri 4 Dec 2026 -> Wed 9 Dec 2026: Sat, Mon, Tue, Wed = 4 (Sunday skipped); a holiday on Monday makes it 3.
        self.assertEqual(rf.working_days(date(2026, 12, 4), date(2026, 12, 9), set()), 4)
        self.assertEqual(rf.working_days(date(2026, 12, 4), date(2026, 12, 9), {"2026-12-07"}), 3)
        self.ok(self.acct.post("/api/review/holidays", json=dict(day="2026-12-25", name="Christmas")))
        self.assertTrue(any(h["day"] == "2026-12-25" for h in self.ok(self.acct.get("/api/review/holidays"))["items"]))

    def test_expense_additions(self):
        sid = self._sheet("Extra Sup", start="2026-11-09", end="2026-11-14")
        self.ok(self.acct.post(f"/api/review/expense/{sid}/received", json=dict(received_at="2026-11-16T10:30")))
        s = self.ok(self.acct.get(f"/api/supervisor-expenses/{sid}"))
        self.assertTrue(s["received_at"].startswith("2026-11-16T05:00"), "Stored in UTC")
        line = s["lines"][0]["id"]
        self.assertEqual(self.acct.post(f"/api/review/expense-line/{line}/faulty", json=dict(reason="")).status_code, 400)
        self.ok(self.acct.post(f"/api/review/expense-line/{line}/faulty", json=dict(reason="Date overwritten on the bill")))
        self.ok(self.acct.post(f"/api/review/expense-line/{line}/narration", json=dict(text="Xerox of survey forms, 600 pages")))
        self.ok(self.acct.post(f"/api/review/expense/{sid}/final-remark", json=dict(text="₹50 cut on instruction of Nilesh sir")))
        s = self.ok(self.acct.get(f"/api/supervisor-expenses/{sid}"))
        d = s["lines"][0]["details"]
        self.assertEqual((d["bill_faulty"]["reason"], d["narration"]), ("Date overwritten on the bill", "Xerox of survey forms, 600 pages"))
        self.assertTrue(any("faulty" in i for r in s["checks"]["lines"][str(line)] for i in r["issues"]))
        self.assertEqual(s["final_remark"], "₹50 cut on instruction of Nilesh sir")
        page = self.acct.get(f"/api/supervisor-expenses/{sid}/print").text
        self.assertIn("16/11/2026 10:30 AM", page)
        self.assertIn("FAULTY BILL", page)
        self.assertIn("Narration / remark", page)
        st = s["settlement"]
        self.assertEqual((st["faulty_hold"], st["payable"]), ("300", "0"), "A faulty bill's amount is held automatically")
        self.ok(self.acct.post(f"/api/review/expense-line/{line}/faulty", json=dict(faulty=False)))
        self.assertEqual(self.ok(self.acct.get(f"/api/supervisor-expenses/{sid}"))["settlement"]["payable"], "300", "Bill is fine now releases it")
        # Old balance: Signatory only, with a reason, and it comes off the payable.
        self.assertEqual(self.acct.post(f"/api/supervisor-expenses/{sid}/adjust", json=dict(kind="oldbal", amount="100", note="old advance")).status_code, 400)
        self.assertEqual(self.sig.post(f"/api/supervisor-expenses/{sid}/adjust", json=dict(kind="oldbal", amount="100")).status_code, 400)
        self.ok(self.sig.post(f"/api/supervisor-expenses/{sid}/adjust", json=dict(kind="oldbal", amount="100", note="Advance of 02/10 not settled")))
        st = self.ok(self.acct.get(f"/api/supervisor-expenses/{sid}"))["settlement"]
        self.assertEqual((st["old_balance"], st["payable"]), ("100", "200"))
        # Advance for QR payments is its own kind and needs what it is for.
        sup = self.ok(self.acct.get(f"/api/supervisor-expenses/{sid}"))["supervisor"]
        self.assertEqual(self.acct.post("/api/supervisor-expenses/advances", json=dict(supervisor=sup, date="2026-11-20", amount="500", kind="Advance for QR payments")).status_code, 400)
        self.ok(self.acct.post("/api/supervisor-expenses/advances", json=dict(supervisor=sup, date="2026-11-20", amount="500", kind="Advance for QR payments",
                                                                            note="Daily auto and xerox by QR, 20 to 26 Nov", mode="Cash")))

    def test_faulty_bill_blocks_approval_until_decided(self):
        sid = self._sheet("Faulty Sup", start="2026-11-23", end="2026-11-28")
        line = self.ok(self.acct.get(f"/api/supervisor-expenses/{sid}"))["lines"][0]["id"]
        self.ok(self.acct.post(f"/api/review/expense-line/{line}/faulty", json=dict(reason="Repeated bill")))
        self.ok(self.acct.post(f"/api/supervisor-expenses/{sid}/action", json=dict(action="Submit")))
        self.checks("expense", sid)
        r = self.sig.post(f"/api/supervisor-expenses/{sid}/action", json=dict(action="Approve"))
        self.assertIn("faulty", r.json()["detail"])
        self.ok(self.acct.post(f"/api/review/expense-line/{line}/faulty", json=dict(action="cut")))
        s = self.ok(self.acct.get(f"/api/supervisor-expenses/{sid}"))
        self.assertEqual((s["settlement"]["deductions"], s["settlement"]["faulty_hold"]), ("300", "0"), "Don't pay cuts the line")
        self.assertNotIn("faulty", self.sig.post(f"/api/supervisor-expenses/{sid}/action", json=dict(action="Approve")).json()["detail"], "Decided, so no longer blocking")

    def test_petrol_on_tracko_km(self):
        sid = self._sheet("Petrol Sup", start="2026-11-16", end="2026-11-21")
        body = self.ok(self.acct.get(f"/api/supervisor-expenses/{sid}"))
        r = self.acct.post("/api/supervisor-expenses", json=dict(supervisor=body["supervisor"], period_start="2026-11-16", period_end="2026-11-21", into_sheet=sid,
                                                                lines=[dict(date="2026-11-17", description="Panvel to Uran", amounts={"Petrol": "300"},
                                                                            details=dict(km="120", tracko_km="100", pay_km="110"))]))
        self.assertIn("Say who told you", r.json()["detail"])
        self.ok(self.acct.post("/api/supervisor-expenses", json=dict(supervisor=body["supervisor"], period_start="2026-11-16", period_end="2026-11-21", into_sheet=sid,
                                                                    lines=[dict(date="2026-11-17", description="Panvel to Uran", amounts={"Petrol": "300"},
                                                                                details=dict(km="120", tracko_km="100"))])))
        s = self.ok(self.acct.get(f"/api/supervisor-expenses/{sid}"))
        petrol = next(x for x in s["lines"] if "Petrol" in x["amounts"])
        issues = [i for r in s["checks"]["lines"][str(petrol["id"])] for i in r["issues"]]
        self.assertTrue(any("Tracko shows 100 km (difference 20 km)" in i for i in issues), issues)

    def test_bank_sheet_has_merged_narration(self):
        import supervisor_payments as sp
        self.assertIn("MERGED NARRATION", sp.HEAD)
        import bank_details as bd
        self.assertEqual(bd.HEAD[-2:], ["PAYEE ID", "MERGED NARRATION"])
        self.assertEqual(bd.merged("FE WAGES FROM 1.1.26 to 7.1.26 (99@5)", "Aarmori", "WC-00001", ""), "FE WAGES FROM 1.1.26 TO 7.1.26 (99@5) - AARMORI - WC-00001")

    def test_entry_books_and_backdated_plates(self):
        for n in ("101", "102", "105"):
            self.ok(self.acct.post("/api/wage-registers/books", json=dict(ulb="Uran", staff="Rajesh", book_no=n, issued_on="2026-11-01")))
        self.assertEqual(self.acct.post("/api/wage-registers/books", json=dict(ulb="Uran", staff="Rajesh", book_no="101")).status_code, 400)
        data = self.ok(self.acct.get("/api/wage-registers/books?ulb=Uran"))
        self.assertEqual([g["book_no"] for g in data["gaps"] if g["ulb"] == "Uran"], ["103", "104"])
        first = data["items"][0]["id"]
        self.ok(self.acct.post(f"/api/wage-registers/books/{first}", json=dict(action="received", received_on="2026-11-09", period_from="2026-11-02", period_to="2026-11-08")))
        self.assertEqual(len(self.ok(self.acct.get("/api/wage-registers/books?ulb=Uran&status=Given out"))["items"]), 2)
        self.assertEqual(self.acct.post("/api/wage-registers/backdated", json=dict(ulb="Uran", worker="Rahul", work_from="2026-11-03", plates="20", rate="5", reason="")).status_code, 400)
        bid = self.ok(self.acct.post("/api/wage-registers/backdated", json=dict(ulb="Uran", worker="Rahul", work_from="2026-11-03", work_to="2026-11-04",
                                                                               added_on="2026-11-20", plates="21", rate="7.5", reason="Book came late")))["id"]
        row = self.ok(self.acct.get("/api/wage-registers/backdated"))["items"][0]
        self.assertEqual((row["amount"], row["days_late"]), ("158", 16))
        self.assertEqual(self.acct.post(f"/api/wage-registers/backdated/{bid}", json=dict(action="approve")).status_code, 400, "Signatory approves")
        self.assertEqual(self.acct.post(f"/api/wage-registers/backdated/{bid}", json=dict(action="paid", reference="UTR1")).status_code, 400, "Approve first")
        self.ok(self.sig.post(f"/api/wage-registers/backdated/{bid}", json=dict(action="approve")))
        self.assertIn("bank account", self.acct.post(f"/api/wage-registers/backdated/{bid}", json=dict(action="paid", reference="UTR1")).json()["detail"])
        self.assertEqual(self.acct.get("/api/wage-registers/backdated.xlsx").status_code, 200)

    def test_backdated_plates_paid_through_bank_sheet(self):
        from io import BytesIO
        from openpyxl import load_workbook
        kid = self.ok(self.acct.post("/api/bank-details", json=dict(name="Sita Pawar", account_no="5566778899", ifsc="SBIN0005566", bank="SBI",
                                                                     employee_name="Ravi Pawar", relation="Family", ulb="Karjat")))["id"]
        new = lambda w, n: self.ok(self.acct.post("/api/wage-registers/backdated", json=dict(ulb="Karjat", worker=w, work_from="2026-11-03", work_to="2026-11-05",
                                                                                            added_on="2026-11-20", plates=n, rate="8", reason="Book came late")))["id"]
        a, b = new("Ravi Pawar", "5"), new("Mohan Kale", "10")
        self.ok(self.acct.post(f"/api/wage-registers/backdated/{a}", json=dict(action="bank", beneficiary=kid)))
        for x in (a, b):
            self.ok(self.sig.post(f"/api/wage-registers/backdated/{x}", json=dict(action="approve")))
        r = self.acct.get("/api/wage-registers/backdated/bank-sheet.xlsx?paid_from=YES BANK")
        self.assertEqual(r.status_code, 200, r.text)
        book = load_workbook(BytesIO(r.content))
        ws = book.active
        head = next(i for i, row in enumerate(ws.iter_rows(values_only=True), 1) if row and "ENTRY ID" in row)
        names = [c.value for c in ws[head]]
        rows = {ws.cell(i, names.index("ENTRY ID") + 1).value: i for i in range(head + 1, ws.max_row + 1) if ws.cell(i, names.index("ENTRY ID") + 1).value}
        ra, rb = rows[f"BP-{a:05d}"], rows[f"BP-{b:05d}"]
        cell = lambda row, name: ws.cell(row, names.index(name) + 1).value
        self.assertEqual((cell(ra, "BANK HOLDER NAME"), cell(ra, "ACCOUNT NUMBER"), cell(ra, "AMOUNT")), ("Sita Pawar", "5566778899", 40))
        self.assertEqual(cell(ra, "PARTICULARS"), "BACK-DATED PLATES FROM 3.11.26 to 5.11.26 (5@8) FOR RAVI PAWAR")
        self.assertEqual(cell(ra, "MERGED NARRATION"), f"BACK-DATED PLATES FROM 3.11.26 TO 5.11.26 (5@8) FOR RAVI PAWAR - KARJAT - BP-{a:05d} - BACK-DATED PLATES")
        self.assertEqual(cell(rb, "BANK HOLDER NAME"), "BANK DETAILS MISSING")
        # Fill both UTRs and upload: the entry without a bank account is skipped, the other is paid with the account copied.
        ws.cell(ra, names.index("PAID ON") + 1).value = "21.11.26"
        self.assertNotIn("UTR / REFERENCE", names)
        ws.cell(rb, names.index("PAID ON") + 1).value = "21.11.26"
        out = BytesIO(); book.save(out)
        doc = self.upload("bp.xlsx", out.getvalue(), client=self.acct)
        self.assertIn("back-dated", self.acct.post("/api/wage-payments/import", json=dict(document=doc)).json()["detail"], "Wrong upload place is named")
        pre = self.ok(self.acct.post("/api/wage-registers/backdated/import", json=dict(document=doc)))
        self.assertEqual([x["id"] for x in pre["ready"]], [a])
        self.assertIn("bank account", pre["skipped"][0]["reason"])
        self.ok(self.acct.post("/api/wage-registers/backdated/import", json=dict(document=doc, commit=True)))
        row = next(x for x in self.ok(self.acct.get("/api/wage-registers/backdated"))["items"] if x["id"] == a)
        self.assertEqual((row["status"], row["reference"], row["paid_on"], row["paid_account"], row["holder"]), ("Paid", "", "2026-11-21", "5566778899", "Sita Pawar"))
        self.assertEqual(self.acct.post(f"/api/wage-registers/backdated/{a}", json=dict(action="bank", beneficiary=None)).status_code, 400, "Paid entry keeps its account")
        records = self.ok(self.acct.get("/api/reports/recorded-payments?ulb=Karjat&start=2026-11-21&end=2026-11-21"))["rows"]
        self.assertEqual([r[-1] for r in records if r[2]==f"BP-{a}"], ["40"])
        # By hand, once the bank account is picked; cancel puts it back to approved.
        self.ok(self.acct.post(f"/api/wage-registers/backdated/{b}", json=dict(action="bank", beneficiary=kid)))
        self.ok(self.acct.post(f"/api/wage-registers/backdated/{b}", json=dict(action="paid", reference="YESB0003", paid_on="2026-11-22", paid_from="YES BANK")))
        self.ok(self.acct.post(f"/api/wage-registers/backdated/{b}", json=dict(action="unpay", note="returned by bank")))
        self.assertEqual(next(x for x in self.ok(self.acct.get("/api/wage-registers/backdated"))["items"] if x["id"] == b)["status"], "Approved")
        self.assertEqual(self.acct.post(f"/api/bank-details/{kid}/delete", json={}).json().get("deleted"), False, "Used account is archived, not deleted")

    def test_backdated_plates_on_weekly_wage_sheet_and_paid_wages(self):
        from io import BytesIO
        from openpyxl import load_workbook
        kid = self.ok(self.acct.post("/api/bank-details", json=dict(name="Kiran More", account_no="7788990011", ifsc="SBIN0007788", bank="SBI",
                                                                     employee_name="Kiran More", relation="Self", ulb="Alibag")))["id"]
        bid = self.ok(self.acct.post("/api/wage-registers/backdated", json=dict(ulb="Alibag", worker="Kiran More", work_from="2026-10-05", work_to="2026-10-05",
                                                                               added_on="2026-10-20", plates="9", rate="6", reason="Book came late")))["id"]
        self.ok(self.acct.post(f"/api/wage-registers/backdated/{bid}", json=dict(action="bank", beneficiary=kid)))
        self.ok(self.sig.post(f"/api/wage-registers/backdated/{bid}", json=dict(action="approve")))
        r = self.acct.get("/api/bank-sheets?start=2026-10-19&end=2026-10-25&rows=unpaid")
        self.assertEqual(r.status_code, 200, r.text)
        book = load_workbook(BytesIO(r.content))
        ws = book.active
        head = next(i for i, row in enumerate(ws.iter_rows(values_only=True), 1) if row and "PAYEE ID" in row)
        names = [c.value for c in ws[head]]
        at = next(i for i in range(head + 1, ws.max_row + 1) if ws.cell(i, names.index("PAYEE ID") + 1).value == f"BP-{bid:05d}")
        cell = lambda name: ws.cell(at, names.index(name) + 1).value
        self.assertEqual((cell("BANK HOLDER NAME"), cell("AMOUNT"), cell("PARTICULARS")), ("Kiran More", 54, "BACK-DATED PLATES FROM 5.10.26 (9@6)"))
        self.assertIn(f"BP-{bid:05d}", cell("MERGED NARRATION"))
        ws.cell(at, names.index("PAID ON") + 1).value = "21.10.26"
        out = BytesIO(); book.save(out)
        doc = self.upload("weekly.xlsx", out.getvalue(), client=self.acct)
        pre = self.ok(self.acct.post("/api/wage-payments/import", json=dict(document=doc)))
        self.assertIn(f"BP-{bid:05d}", [x["payee"] for x in pre["ready"]])
        self.ok(self.acct.post("/api/wage-payments/import", json=dict(document=doc, commit=True)))
        paid = self.ok(self.acct.get("/api/wage-payments?wage_type=Back-dated plates"))["items"]
        self.assertEqual([(x["backdated"], x["utr"], x["holder"]) for x in paid if x["backdated"] == bid], [(bid, "", "Kiran More")])
        self.assertTrue(any(x.get("backdated") == bid for x in self.ok(self.acct.get("/api/wage-payments"))["items"]), "Shows with the other wages")
        self.assertEqual(self.acct.get("/api/wage-payments/xlsx").status_code, 200)
        row = next(x for x in self.ok(self.acct.get("/api/wage-registers/backdated"))["items"] if x["id"] == bid)
        self.assertEqual((row["status"], row["reference"]), ("Paid", ""), "And on the Back-dated plates tab")

    def test_coordinator_login_sees_only_own_sheets(self):
        r = self.coord.get("/api/review/notices")
        self.assertEqual(r.status_code, 200)
        sid = self._sheet("Other Coord Sup", start="2026-11-23", end="2026-11-28")
        self.assertEqual(self.coord.get(f"/api/review/expense/{sid}/summary").status_code, 400, "Not this coordinator's sheet")
        self.assertEqual(self.field.get("/api/review/notices").status_code, 400)


class SupervisorLinks(Base):
    """The private phone link: what a supervisor sends arrives in the flow Accounts already use."""

    def make(self, name, **extra):
        sid = self.ok(self.acct.post("/api/supervisor-expenses/supervisors", json=dict(dict(name=name, pc_name="Link PC", ulb="Sample Nagar Panchayat"), **extra)))["id"]
        path = self.ok(self.acct.post(f"/api/supervisor-links/{sid}", json=dict(action="create")))["path"]
        return sid, TestClient(app), path + "/api/"

    @staticmethod
    def picture(shade, size=(400, 300)):
        from PIL import Image
        buf = io.BytesIO(); Image.new("RGB", size, (shade, 120, 90)).save(buf, "PNG")
        return buf.getvalue()

    def shoot(self, phone, api, fid, shade):
        return self.ok(phone.post(api + "photos", data=dict(form=fid), files={"file": ("bill.png", self.picture(shade), "image/png")}))["id"]

    @staticmethod
    def entry(n, date, category, amount, **extra):
        return dict(dict(id=f"e{n}", date=date, category=category, amount=amount, description="", km="", paid="me", bill="", photos=[]), **extra)

    def fill(self, phone, api, fid, data, send=True):
        f = self.ok(phone.get(f"{api}forms/{fid}"))
        version = self.ok(phone.post(f"{api}forms/{fid}", json=dict(version=f["version"], data=data)))["version"]
        if send:
            self.ok(phone.post(f"{api}forms/{fid}/send", json=dict(version=version)))
        return self.ok(phone.get(f"{api}forms/{fid}"))

    def test_link_is_private_and_can_be_changed(self):
        sid, phone, api = self.make("Link Owner")
        self.assertEqual(phone.get(api[:-5]).status_code, 200)
        home = self.ok(phone.get(api + "home"))
        self.assertEqual((home["name"], home["forms"], len(home["periods"]), len(home["weeks"])), ("Link Owner", [], 3, 3))
        self.assertTrue(all(a <= b for a, b in home["periods"] + home["weeks"]))
        self.assertTrue(self.ok(phone.get(api + "ulbs"))["items"] is not None)
        self.assertEqual(phone.get("/api/supervisor-links").status_code, 401, "The link is not a login")
        for client in (self.field, self.coord):
            self.assertGreaterEqual(client.get("/api/supervisor-links").status_code, 400)
            self.assertGreaterEqual(client.post(f"/api/supervisor-links/{sid}", json=dict(action="renew")).status_code, 400)
        bad = phone.get("/f/" + "x" * 24 + "/api/home")
        self.assertEqual((bad.status_code, bad.json()["link"]), (403, "off"))
        new = self.ok(self.acct.post(f"/api/supervisor-links/{sid}", json=dict(action="renew")))["path"]
        self.assertEqual(phone.get(api + "home").status_code, 403, "The old link stops")
        self.ok(phone.get(new + "/api/home"))
        self.ok(self.acct.post(f"/api/supervisor-links/{sid}", json=dict(action="off")))
        self.assertEqual(phone.get(new + "/api/home").status_code, 403)
        row = next(x for x in self.ok(self.acct.get("/api/supervisor-links"))["items"] if x["supervisor"] == sid)
        self.assertEqual((row["state"], row["path"]), ("Off", ""))
        self.assertEqual(self.ok(self.acct.post(f"/api/supervisor-links/{sid}", json=dict(action="on")))["path"], new)
        self.assertEqual(self.acct.post("/api/supervisor-links/address", json=dict(address="javascript:alert(1)")).status_code, 400)
        self.assertEqual(self.ok(self.acct.post("/api/supervisor-links/address", json=dict(address="https://sheets.example.com/")))["address"], "https://sheets.example.com")
        self.ok(self.acct.post("/api/supervisor-links/address", json=dict(address="")))

    def test_outside_server_shows_only_the_links(self):
        import field_server
        _, _, api = self.make("Outside Sup")
        out = TestClient(field_server.app)
        self.ok(out.get(api + "home"))
        for path in ("/", "/api/session", "/api/supervisor-links", "/static/app.js", "/docs", "/openapi.json", "/api/supervisor-expenses"):
            self.assertEqual(out.get(path).status_code, 404, path)
        self.assertEqual(out.get(api + "home").headers["cache-control"], "no-store")

    def test_expense_sheet_from_phone_to_final_sheet(self):
        sid, phone, api = self.make("Phone Sup")
        _, other, other_api = self.make("Other Phone")
        fid = self.ok(phone.post(api + "forms", json=dict(kind="expense", period_start="2026-03-11", period_end="2026-03-20")))["id"]
        self.assertTrue(self.ok(phone.post(api + "forms", json=dict(kind="expense", period_start="2026-03-11", period_end="2026-03-20")))["existing"])
        self.assertEqual(phone.post(api + "forms", json=dict(kind="expense", period_start="2026-03-15", period_end="2026-03-25")).status_code, 400, "Overlapping dates")
        one_, two = self.shoot(phone, api, fid, 10), self.shoot(phone, api, fid, 200)
        self.assertEqual(other.get(f"{other_api}forms/{fid}").status_code, 400, "Not another supervisor's sheet")
        self.assertEqual(other.get(f"{other_api}photos/{one_}").status_code, 400)
        self.assertEqual(phone.get(f"{api}photos/{one_}").headers["content-type"], "image/jpeg")
        e = self.entry
        bad = self.fill(phone, api, fid, dict(entries=[e(1, "2026-03-25", "Auto", "50")]), send=False)
        self.assertEqual(phone.post(f"{api}forms/{fid}/send", json=dict(version=bad["version"])).status_code, 400, "Outside the dates")
        self.assertEqual(phone.post(f"{api}forms/{fid}", json=dict(version=1, data=dict(entries=[]))).status_code, 400, "Changed on another phone")
        data = dict(note="Please pay soon", entries=[e(1, "2026-03-12", "Auto", "50", km="7", photos=[one_], bill="photo"), e(2, "2026-03-11", "Lunch", "120.50", bill="none"),
                                                     e(3, "2026-03-13", "Hotel / Lodge", "900", bill="later"), e(4, "2026-03-13", "Xerox", "30", paid="company", photos=[two])])
        f = self.fill(phone, api, fid, data)
        self.assertEqual((f["state"]["key"], f["total"], f["count"], f["can_change"], f["editing"]), ("received", "1100.50", 4, True, False))
        # Changed before Accounts started: the new one replaces it.
        self.ok(phone.post(f"{api}forms/{fid}/reopen"))
        data["entries"][1]["amount"] = "110"
        self.assertEqual(self.ok(phone.get(f"{api}forms/{fid}"))["state"]["key"], "changing")
        self.fill(phone, api, fid, data)
        with connect() as db:
            states = [tuple(r) for r in db.execute("SELECT id,status FROM fs_upload WHERE supervisor=? ORDER BY id", (sid,))]
        self.assertEqual([s for _, s in states], ["Replaced", "Open"])
        uid = states[-1][0]
        d = self.ok(self.acct.get(f"/api/supervisor-expenses/uploads/{uid}"))
        self.assertEqual((d["counts"]["Only in upload"], d["from_link"], len(d["photos"])), (4, True, 2))
        # Sent back with a reason, corrected and sent again.
        back = f"/api/supervisor-submissions/expenses/{uid}/return"
        self.assertEqual(self.acct.post(back, json=dict(reason="")).status_code, 400)
        self.assertGreaterEqual(self.field.post(back, json=dict(reason="Not allowed")).status_code, 400)
        self.ok(self.acct.post(back, json=dict(reason="Hotel bill says 850")))
        f = self.ok(phone.get(f"{api}forms/{fid}"))
        self.assertEqual((f["state"]["key"], f["note"]), ("returned", "Hotel bill says 850"))
        self.ok(phone.post(f"{api}forms/{fid}/reopen"))
        data["entries"][2]["amount"] = "850"
        self.fill(phone, api, fid, data)
        with connect() as db:
            uid = db.execute("SELECT id FROM fs_upload WHERE supervisor=? AND status='Open'", (sid,)).fetchone()[0]
        d = self.ok(self.acct.get(f"/api/supervisor-expenses/uploads/{uid}"))
        rid = {r["uploaded"]["category"]: r["id"] for r in d["rows"]}
        pick = {i: dict(choice="include") for i in rid.values()}
        pick[rid["Xerox"]] = dict(choice="exclude")
        self.ok(self.acct.post(f"/api/supervisor-expenses/uploads/{uid}/decide", json=dict(decisions=pick)))
        self.assertFalse(self.ok(phone.get(f"{api}forms/{fid}"))["can_change"])
        self.assertEqual(phone.post(f"{api}forms/{fid}/reopen").status_code, 400, "Accounts have started")
        sheet = self.ok(self.acct.post(f"/api/supervisor-expenses/uploads/{uid}/settle", json={}))["sheet"]
        s = self.ok(self.acct.get(f"/api/supervisor-expenses/{sheet}"))
        self.assertEqual(s["total"], "1010")
        with connect() as db:
            bills = {r["digest"]: dict(r) for r in db.execute("SELECT b.*,l.amounts FROM fs_bill b LEFT JOIN fs_expense_line l ON l.id=b.line WHERE b.supervisor=?", (sid,))}
            mine = {r["id"]: r["digest"] for r in db.execute("SELECT id,digest FROM fs_form_photo WHERE form=?", (fid,))}
        self.assertEqual((bills[mine[one_]]["status"], json.loads(bills[mine[one_]]["amounts"])), ("Added", {"Auto": "50"}))
        self.assertEqual(bills[mine[two]]["status"], "Not added")
        self.assertEqual(self.ok(phone.get(f"{api}forms/{fid}"))["state"]["key"], "checking")
        # The bill that was to come later.
        late = self.ok(phone.get(api + "home"))["late"]
        self.assertEqual([(x["category"], x["amount"]) for x in late], [("Hotel / Lodge", "850")])
        self.assertEqual(other.post(other_api + "bills", data=dict(line=late[0]["id"]), files={"file": ("h.png", self.picture(77), "image/png")}).status_code, 400)
        self.ok(phone.post(api + "bills", data=dict(line=late[0]["id"]), files={"file": ("h.png", self.picture(77), "image/png")}))
        self.assertEqual(self.ok(phone.get(api + "home"))["late"], [])
        # Excel of the same dates cannot sneak in a second sheet.
        self.assertEqual(phone.post(api + "paper", data=dict(kind="expense", period_start="2026-03-11", period_end="2026-03-20"),
                                    files={"file": ("x.xlsx", b"bad", XLSX)}).status_code, 400)

    def test_interakt_signed_delivery(self):
        import hashlib
        import hmac
        import field_interakt as wa
        from field_server import app as field_app
        from unittest.mock import patch
        sid, phone, path = self.make("Interakt QA")
        number = "919999000071"
        self.ok(self.acct.post(f"/api/supervisor-links/interakt/{sid}", json={"phone":number}))
        payload = dict(type="message_received",timestamp="2026-03-24T21:10:00",data=dict(
            customer=dict(channel_phone_number=number),
            message=dict(id="fixture-signed-qr", message_content_type="Image", message="QR",
                         media_url="https://example.org/fixture.jpg")))
        body = json.dumps(payload).encode()
        headers = {"Interakt-Signature":"sha256="+hmac.new(b"fixture",body,hashlib.sha256).hexdigest()}
        provider = TestClient(field_app)
        with patch.dict(os.environ, FIELD_INTERAKT_SECRET="fixture"), patch.object(wa,"fetch",return_value=self.picture(99)):
            self.assertEqual(provider.post("/interakt",content=body).status_code,403)
            for _ in range(2):
                self.ok(provider.post("/interakt",content=body,headers=headers))
            for _ in range(50):
                home = self.ok(phone.get(path+"home"))
                if home["qrs"]:
                    break
                time.sleep(.1)
        self.assertEqual(len(home["qrs"]),1)
        self.assertEqual(home["qrs"][0]["date"],"2026-03-25")
        self.assertEqual(home["qrs"][0]["status"],"pending")
        self.assertEqual(provider.get("/api/session").status_code,404)
        self.ok(self.acct.post(f"/api/supervisor-links/{sid}",json=dict(action="off")))
        with connect() as db:
            self.assertIsNone(wa.sender(db,number))

    def test_whatsapp_manual_case(self):
        from unittest.mock import patch
        sid, phone, path = self.make("Import QA")
        other, other_phone, opath = self.make("Another QA")
        def send(name, raw, caption=""):
            return self.acct.post(f"/api/supervisor-links/import/{sid}",data={"caption":caption},files={"file":(name,raw)})
        with patch("supervisor_bills.read_text",return_value="Xerox\n24/03/2026\nTotal 45"):
            self.assertIn("added to draft",self.ok(send("receipt.png",self.picture(124),"Bill"))["result"])
            self.assertIn("Duplicate",self.ok(send("receipt.png",self.picture(124),"Bill"))["result"])
        self.assertEqual(self.ok(other_phone.get(opath+"home"))["bills"],[])
        with patch("supervisor_bills.read_text",return_value=""):
            self.assertIn("check in Bill photos",self.ok(send("blur.png",self.picture(125),"Bill"))["result"])
        self.assertEqual(self.ok(phone.get(path+"home"))["bills"][0]["tab"],"unclear")
        def sheet(head,row):
            w=Workbook()
            w.active.append(head)
            w.active.append(row)
            buf=io.BytesIO()
            w.save(buf)
            return buf.getvalue()
        raw=sheet(["Date","Category","Amount"],[date(2026,3,24),"Xerox",45])
        self.assertIn("ready for comparison",self.ok(send("expense.xlsx",raw))["result"])
        self.assertEqual(send("expense.xlsx",raw).status_code,400)
        wages=sheet(["Worker","ULB","Work period","Date","H","S","L","D","M"],
            ["Employee","Sample Nagar Panchayat","23/03/2026 to 29/03/2026",date(2026,3,24),5,2,0,0,0])
        self.assertIn("Wage sheet", self.ok(send("wages.xlsx",wages))["result"])
        self.assertEqual(send("wages.xlsx",wages,"Wages 01/03/2026 to 07/03/2026").status_code,400)
        self.assertEqual(len(self.ok(phone.get(path+"home"))["forms"]),2)

    def test_interakt_photo_comparison(self):
        from unittest.mock import patch
        sid, phone, path = self.make("Photo Sheet QA")
        with patch("supervisor_bills.read_text",return_value="Expense sheet\n24/03/2026 Xerox 45\n25/03/2026 Auto 40"):
            self.ok(self.acct.post(f"/api/supervisor-links/import/{sid}",
                    data=dict(caption="Expenses 21/03/2026 to 31/03/2026"),files={"file":("photo.png",self.picture(87))}))
        with connect() as db:
            b=db.execute("select id,guess from fs_bill where supervisor=?",(sid,)).fetchone()
        entries=json.loads(b["guess"])["rows"]
        self.assertEqual([x["amount"] for x in entries],["45","40"])
        url=f"/api/supervisor-submissions/photo-sheet/{b['id']}"
        self.assertEqual(self.field.post(url,json={"entries":entries}).status_code,400)
        self.ok(self.acct.post(url,json={"entries":entries}))
        self.assertEqual(self.acct.post(url,json={"entries":entries}).status_code,400)
        with connect() as db:
            self.assertEqual(db.execute("select status from fs_upload where supervisor=?",(sid,)).fetchone()[0],"Open")

    PERIOD = dict(period_start="2026-03-11", period_end="2026-03-20")

    def bill(self, sid, *lines, period=None):
        return self.ok(self.acct.post("/api/supervisor-expenses", json=dict(supervisor=sid, **(period or self.PERIOD), bill="Bills", overlap="separate", lines=list(lines))))["id"]

    def test_link_sheet_starts_with_recorded_expenses(self):
        sid, phone, api = self.make("Prefill QA")
        sheet = self.bill(sid, dict(date="2026-03-12", description="Bus to site", amounts={"Auto": "50", "Xerox": "30"}),
                          dict(date="2026-03-13", description="Copies", amounts={"Xerox": "180"}),
                          dict(date="2026-03-14", description="Paid by QR", amounts={"Courier": "60"}, payment_mode="Company QR (paid by company)"),
                          dict(date="2026-03-15", description="Tea", amounts={"Other": "15"}))
        fid = self.ok(phone.post(api + "forms", json=dict(kind="expense", **self.PERIOD)))["id"]
        f = self.ok(phone.get(f"{api}forms/{fid}"))
        have = {(x["date"][-2:], x["category"]): x for x in f["data"]["entries"]}
        self.assertEqual({k: v["amount"] for k, v in have.items()}, {("12", "Auto"): "50", ("12", "Xerox"): "30", ("13", "Xerox"): "180", ("14", "Courier"): "60", ("15", "Other"): "15"})
        self.assertEqual((have["14", "Courier"]["paid"], have["13", "Xerox"]["paid"]), ("company", "me"))
        self.assertEqual(set(f["recorded"]), {x["ref"] for x in have.values()})
        # Opening it again adds nothing twice and does not look like a change made elsewhere.
        again = self.ok(phone.get(f"{api}forms/{fid}"))
        self.assertEqual((again["data"], again["version"]), (f["data"], f["version"]))
        # The supervisor corrects an amount, moves one to another day, removes one and adds one.
        data = f["data"]
        for x in data["entries"]:
            if x["amount"] == "180":
                x["amount"] = "160"
            if x["category"] == "Auto":
                x["date"] = "2026-03-16"
        gone = have["15", "Other"]["ref"]
        data.update(entries=[x for x in data["entries"] if x["ref"] != gone] + [dict(id="new", date="2026-03-17", category="Petrol", amount="100", paid="me")], removed=[gone])
        v = self.ok(phone.post(f"{api}forms/{fid}", json=dict(version=f["version"], data=data)))["version"]
        # A bill that reaches Accounts meanwhile: the same petrol joins the typed line; a new one is added; the removed one stays away.
        s = self.ok(self.acct.get(f"/api/supervisor-expenses/{sheet}"))
        lines = [dict(id=x["id"], date=x["date"], description=x["description"], amounts=x["amounts"], payment_mode=x["payment_mode"], note=x["note"], details=x["details"]) for x in s["lines"]]
        lines += [dict(date="2026-03-17", description="Pump", amounts={"Petrol": "100"}), dict(date="2026-03-18", description="Stamp", amounts={"Courier": "40"})]
        self.ok(self.acct.post(f"/api/supervisor-expenses/{sheet}", json=dict(version=s["version"], lines=lines, reason="More bills")))
        f = self.ok(phone.get(f"{api}forms/{fid}"))
        self.assertEqual(sorted((x["date"][-2:], x["category"], x["amount"]) for x in f["data"]["entries"]),
                         [("12", "Xerox", "30"), ("13", "Xerox", "160"), ("14", "Courier", "60"), ("16", "Auto", "50"), ("17", "Petrol", "100"), ("18", "Courier", "40")])
        self.assertTrue(next(x for x in f["data"]["entries"] if x["category"] == "Petrol")["ref"])
        self.ok(phone.post(f"{api}forms/{fid}/send", json=dict(version=v)))
        with connect() as db:
            uid = db.execute("SELECT id FROM fs_upload WHERE supervisor=? AND status='Open'", (sid,)).fetchone()[0]
        d = self.ok(self.acct.get(f"/api/supervisor-expenses/uploads/{uid}"))
        self.assertEqual((d["counts"]["Match"], d["counts"]["Amount differs"], d["counts"]["Only in upload"], d["counts"]["Only in records"]), (4, 2, 0, 1))
        rid = {(r["recorded"]["date"][-2:], r["category"]): r for r in d["rows"]}
        self.ok(self.acct.post(f"/api/supervisor-expenses/uploads/{uid}/decide", json=dict(decisions={
            rid["13", "Xerox"]["id"]: dict(choice="uploaded"), rid["12", "Auto"]["id"]: dict(choice="uploaded"), rid["15", "Other"]["id"]: dict(choice="exclude")})))
        self.assertEqual(self.ok(self.acct.post(f"/api/supervisor-expenses/uploads/{uid}/settle", json={}))["sheet"], sheet)
        s = self.ok(self.acct.get(f"/api/supervisor-expenses/{sheet}"))
        self.assertEqual(sorted((x["date"][-2:], json.dumps(x["amounts"])) for x in s["lines"]),
                         [("12", '{"Xerox": "30"}'), ("13", '{"Xerox": "160"}'), ("14", '{"Courier": "60"}'), ("16", '{"Auto": "50"}'), ("17", '{"Petrol": "100"}'), ("18", '{"Courier": "40"}')])

    def test_accounts_change_after_link_opened(self):
        sid, phone, api = self.make("Refresh QA")
        sheet = self.bill(sid, dict(date="2026-03-12", description="A", amounts={"Auto": "50"}), dict(date="2026-03-13", description="B", amounts={"Xerox": "20"}))
        fid = self.ok(phone.post(api + "forms", json=dict(kind="expense", **self.PERIOD)))["id"]
        self.ok(phone.get(f"{api}forms/{fid}"))
        s = self.ok(self.acct.get(f"/api/supervisor-expenses/{sheet}"))
        self.ok(self.acct.post(f"/api/supervisor-expenses/{sheet}", json=dict(version=s["version"], reason="Fix", lines=[dict(id=s["lines"][0]["id"], date="2026-03-12", description="A", amounts={"Auto": "55"})])))
        self.assertEqual([x["amount"] for x in self.ok(phone.get(f"{api}forms/{fid}"))["data"]["entries"]], ["55"], "Untouched lines follow Accounts")
        # Another supervisor's line cannot be claimed through a made-up reference.
        other, _, _ = self.make("Refresh other")
        theirs = self.bill(other, dict(date="2026-03-12", description="Z", amounts={"Auto": "999"}))
        line = self.ok(self.acct.get(f"/api/supervisor-expenses/{theirs}"))["lines"][0]["id"]
        f = self.ok(phone.get(f"{api}forms/{fid}"))
        entries = [*f["data"]["entries"], dict(id="x", date="2026-03-12", category="Auto", amount="1", ref=f"{line}:Auto", rec="2026-03-12|999")]
        self.ok(phone.post(f"{api}forms/{fid}", json=dict(version=f["version"], data=dict(entries=entries))))
        self.assertNotIn("999", json.dumps(self.ok(phone.get(f"{api}forms/{fid}"))))

    # Words as the photo reader gives them for a made-up sheet of the older print, 1000 wide.
    def page(self, rows, totals, dash=""):
        import paper_sheet as ps
        heads = dict(zip(["Petrol", "Xerox", "Travelling", "Water bottle", "Water can", "Training", "Courier", "Auto", "Mattress", "Stationery", "Room accessories", "Other"],
                         ["Petrol", "Xerox", "Travelling", "Bottle", "Can", "Traning", "Courier", "Auto", "Mattress", "Stationery", "Accessories", "Other Exp."]))
        edges = [0, *(int(1000 * share) for _, share in ps.OLD)]
        at = {name: (edges[i], edges[i + 1]) for i, (name, _) in enumerate(ps.OLD)}
        words = []
        def put(col, y, text):
            a, b = at[col]
            words.append(dict(text=text, confidence=.99, box=[a + 4, y + 8, b - 4, y + 32]))
        for name, text in heads.items():
            put(name, 0, text)
        lines = [0, 60]
        for when, about, amounts in rows:
            y = lines[-1]
            put("Date", y, when); put("Description", y, about)
            for name, value in amounts.items():
                put(name, y, value + dash)
            lines.append(y + 50)
        y = lines[-1]
        put("Date", y, "TOTAL")
        for name, value in totals.items():
            put(name, y, value + dash)
        lines.append(y + 50)
        return dict(width=1000, height=lines[-1] + 10, rows=lines, cols=edges, words=words)

    def test_handwritten_sheet_words(self):
        import paper_sheet as ps
        page = self.page([("12-3-26", "Pune to Satara", {"Petrol": "so", "Auto": "180"}), ("13/3/26", "Local", {"Auto": "60", "Xerox": "35"}), ("1-3-26", "Local", {"Xerox": "10"})],
                         {"Petrol": "50", "Auto": "240", "Xerox": "46"})
        got = ps.understand(page, "2026-03-11", "2026-03-20")
        rows = {(x["category"], x["amount"]): x for x in got["rows"]}
        self.assertEqual(set(rows), {("Petrol", "50"), ("Auto", "180"), ("Auto", "60"), ("Xerox", "35"), ("Xerox", "10")})
        self.assertEqual((rows["Petrol", "50"]["date"], rows["Auto", "60"]["date"], rows["Auto", "60"]["description"]), ("2026-03-12", "2026-03-13", "Local"))
        self.assertEqual(rows["Auto", "180"]["check"], "")
        self.assertIn("date", rows["Xerox", "10"]["check"].lower())
        self.assertIn("does not add up", rows["Xerox", "35"]["check"])
        self.assertEqual({t["category"]: (t["added"], t["written"], t["agrees"]) for t in got["totals"]},
                         {"Petrol": ("50", "50", True), "Auto": ("240", "240", True), "Xerox": ("45", "46", False)})
        # 20/- is often read as 201. The total settles which it is.
        page = self.page([("12-3-26", "A", {"Auto": "201"}), ("13-3-26", "B", {"Auto": "401", "Courier": "85/-"})], {"Auto": "601", "Courier": "85/-"})
        self.assertEqual([x["amount"] for x in ps.understand(page, "2026-03-11", "2026-03-20")["rows"]], ["20", "85", "40"])
        self.assertEqual([ps.nearest_day(x, "2026-12-11", "2026-12-20")[0][-2:] for x in ("2/12/26", "20/12/26", "18.12.2026", "1S-12-26")], ["12", "20", "18", "15"])
        self.assertTrue(ps.understand(dict(width=10, height=10, rows=[], cols=[], words=[]), "2026-03-11", "2026-03-20")["problem"])

    def test_expenses_format_photo_words(self):
        import expense_format
        import paper_sheet as ps
        labels = [x[1] for x in expense_format.HEADS.values()]
        cols, lines = [0, 300, 400, 500, 600], [0, 30, 60] + [60 + 20 * n for n in range(1, len(labels) + 1)]
        word = lambda text, x, y, w=80: dict(text=text, confidence=.99, box=[x + 5, y + 2, x + w, y + 18])
        words = [word("12/03/26", 300, 6), word("13/03/26", 400, 6), word("Total", 500, 6), word("Pune to Satara", 300, 36)]
        words += [word(label, 0, 60 + 20 * n, 250) for n, label in enumerate(labels)]
        names = [x[0] for x in expense_format.HEADS.values()]
        for name, col, value in [("Petrol", 300, "120"), ("Petrol", 400, "80"), ("Petrol", 500, "200"), ("Lunch", 400, "150"), ("Lunch", 500, "160")]:
            words.append(word(value, col, 60 + 20 * names.index(name)))
        got = ps.understand(dict(width=600, height=lines[-1] + 10, rows=lines, cols=cols, words=words), "2026-03-11", "2026-03-20")
        self.assertEqual([(x["date"][-2:], x["category"], x["amount"]) for x in got["rows"]], [("12", "Petrol", "120"), ("13", "Petrol", "80"), ("13", "Lunch", "150")])
        self.assertEqual(got["rows"][0]["description"], "Pune to Satara")
        self.assertEqual({t["category"]: t["agrees"] for t in got["totals"]}, {"Petrol": True, "Lunch": False})

    def test_handwritten_sheet_to_final_sheet(self):
        import paper_sheet as ps
        from unittest.mock import patch
        sid, phone, api = self.make("Paper QA")
        sheet = self.bill(sid, dict(date="2026-03-12", description="Bus", amounts={"Train fare": "70"}), dict(date="2026-03-13", description="Copies", amounts={"Xerox": "30"}))
        page = self.page([("12-3-26", "Pune to Satara", {"Travelling": "70"}), ("13-3-26", "Local", {"Xerox": "35", "Auto": "60"})], {"Travelling": "70", "Xerox": "35", "Auto": "60"})
        self.ok(phone.post(api + "paper", data=dict(kind="expense", **self.PERIOD), files={"file": ("sheet.png", self.picture(201), "image/png")}))
        with connect() as db:
            bid = db.execute("SELECT id FROM fs_bill WHERE supervisor=?", (sid,)).fetchone()[0]
        url = f"/api/supervisor-submissions/photo-sheet/{bid}"
        self.assertEqual(self.ok(self.acct.get(url))["state"], "Waiting")
        self.assertGreaterEqual(self.field.get(url).status_code, 400)
        with patch.object(ps, "scan", return_value=(self.picture(202), page)):
            while ps.read_one():
                pass
        d = self.ok(self.acct.get(url))
        self.assertEqual((d["state"], d["flat"], [(x["category"], x["amount"]) for x in d["rows"]]), ("Read", True, [("Travelling", "70"), ("Xerox", "35"), ("Auto", "60")]))
        self.assertEqual({x["category"] for x in d["recorded"]}, {"Train fare", "Xerox"})
        self.assertEqual(self.acct.get(url + "/flat").content, self.picture(202))
        # Wrong dates chosen first: the same reading is used again for the right ones.
        self.assertEqual(self.ok(self.acct.post(url + "/dates", json=dict(period_start="2026-03-01", period_end="2026-03-10")))["recorded"], [])
        d = self.ok(self.acct.post(url + "/dates", json=self.PERIOD))
        self.assertEqual((d["state"], d["rows"][0]["date"]), ("Read", "2026-03-12"))
        uid = self.ok(self.acct.post(url, json=dict(entries=d["rows"])))["id"]
        c = self.ok(self.acct.get(f"/api/supervisor-expenses/uploads/{uid}"))
        self.assertEqual((c["photo_bill"], c["counts"]["Amount differs"], c["counts"]["Only in upload"], c["counts"]["Only in records"]), (bid, 2, 1, 0))
        pick = {r["id"]: dict(choice="recorded" if r["uploaded"]["category"] == "Travelling" else "uploaded" if r["recorded"] else "include") for r in c["rows"]}
        self.ok(self.acct.post(f"/api/supervisor-expenses/uploads/{uid}/decide", json=dict(decisions=pick)))
        self.assertEqual(self.ok(self.acct.post(f"/api/supervisor-expenses/uploads/{uid}/settle", json={}))["sheet"], sheet)
        s = self.ok(self.acct.get(f"/api/supervisor-expenses/{sheet}"))
        self.assertEqual((s["category_totals"]["Train fare"], s["category_totals"]["Xerox"], s["category_totals"]["Auto"], s["total"]), ("70", "35", "60", "165"))
        self.assertEqual(self.acct.get(url).status_code, 400, "Dealt with")

    def test_handwritten_sheet_uploaded_by_accounts(self):
        import paper_sheet as ps
        from unittest.mock import patch
        sid, _, _ = self.make("Paper desk QA")
        send = lambda who, n: who.post("/api/supervisor-submissions/photo-sheet", data=dict(supervisor=sid, **self.PERIOD), files={"file": ("sheet.png", self.picture(n), "image/png")})
        self.assertGreaterEqual(send(self.field, 210).status_code, 400)
        bid = self.ok(send(self.acct, 211))["id"]
        self.assertEqual(send(self.acct, 211).status_code, 400, "Same photo")
        url = f"/api/supervisor-submissions/photo-sheet/{bid}"
        with patch.object(ps, "scan", side_effect=ValueError("The photo could not be read.")):
            while ps.read_one():
                pass
        d = self.ok(self.acct.get(url))
        self.assertEqual((d["state"], d["error"], d["rows"]), ("Failed", "The photo could not be read.", []))
        self.assertEqual(self.ok(self.acct.post(url + "/read"))["state"], "Waiting")
        # A sheet photo that came as an ordinary bill photo is asked for its dates and then read.
        with patch("supervisor_bills._ocr", return_value="Name & Contact X\nExpenses Period: 11/3"):
            b = self.ok(self.acct.post("/api/supervisor-expenses/bills", data=dict(supervisor=sid, auto="true"), files={"file": ("wa.png", self.picture(212), "image/png")}))
        url = f"/api/supervisor-submissions/photo-sheet/{b['id']}"
        d = self.ok(self.acct.get(url))
        self.assertEqual((d["period_start"], d["state"], len(d["cycles"])), ("", "", 4))
        self.assertEqual(self.ok(self.acct.post(url + "/dates", json=self.PERIOD))["state"], "Waiting")

    def test_wage_sheet_from_phone(self):
        sid, phone, api = self.make("Wage Phone")
        start = dict(kind="wage", period_start="2026-03-23", period_end="2026-03-28", ulb="Sample Nagar Panchayat")
        fid = self.ok(phone.post(api + "forms", json=start))["id"]
        teams = [dict(id="a", names=["Worker K", "Worker L"], days={"2026-03-23": dict(t="30"), "2026-03-24": dict(t="2")}),
                 dict(id="b", names=["=HYPERLINK(1)"], days={"2026-03-23": dict(t="12")})]
        f = self.fill(phone, api, fid, dict(split=False, rate="16", teams=teams))
        self.assertEqual((f["state"]["key"], f["total"], f["count"]), ("received", "44", 2))
        item = next(x for x in self.ok(self.acct.get("/api/supervisor-submissions/wages"))["items"] if x["id"] == fid)
        self.assertEqual((item["state"], item["rate"], item["total"]), ("New", "16", "44"))
        src = self.ok(self.acct.get("/api/wages/field-source", params=dict(doc=item["doc"])))
        self.assertEqual([(r["identity"], r["persons"], r["total_plates"], r["counts"]["h"]) for r in src["records"]],
                         [("Worker K & Worker L", "2", "32", None), ("=HYPERLINK(1)", "1", "12", None)])
        self.assertEqual(src["records"][0]["daily"][0]["h"], "", "Types not given stay blank, not zero")
        # Sent back, split by type, sent again.
        self.ok(self.acct.post(f"/api/supervisor-submissions/wages/{fid}/return", json=dict(reason="Give house and street plates")))
        self.ok(phone.post(f"{api}forms/{fid}/reopen"))
        teams[0]["days"] = {"2026-03-23": dict(h="20", s="10"), "2026-03-24": dict(h="2")}
        self.fill(phone, api, fid, dict(split=True, rate="16", teams=teams[:1]))
        item = next(x for x in self.ok(self.acct.get("/api/supervisor-submissions/wages"))["items"] if x["id"] == fid)
        rec = self.ok(self.acct.get("/api/wages/field-source", params=dict(doc=item["doc"])))["records"][0]
        self.assertEqual(rec["counts"], dict(h="22", s="10", l="0", d="0", m="0"))
        self.assertNotIn("total_plates", rec)
        # The next week starts with the same teams.
        copy = self.ok(phone.post(api + "forms", json=dict(start, period_start="2026-03-30", period_end="2026-04-04", copy=True)))["id"]
        self.assertEqual(self.ok(phone.get(f"{api}forms/{copy}"))["data"]["teams"], [dict(id="a", names=["Worker K", "Worker L"], days={}, note="")])
        self.ok(phone.post(f"{api}forms/{copy}/delete"))
        # Accounts use it on a wage sheet: the supervisor can no longer change it.
        counts = dict(h=22, s=10, l=0, d=0, m=0)
        self.ok(self.acct.post("/api/wage-comparisons", json=dict(ulb="Sample Nagar Panchayat", period_from="2026-03-23", period_to="2026-03-28", wage_type="Regular wages",
            accounts_doc=self.doc, field_doc=item["doc"], lines=[dict(label="Worker K", role="Worker", basis="Per plate", field=counts, accounts=counts, rate_source="Card",
                                                                      payees=[dict(name="Worker A", rate="8", person=self.w1)])])))
        f = self.ok(phone.get(f"{api}forms/{fid}"))
        self.assertEqual((f["state"]["key"], f["can_change"]), ("checking", False))
        self.assertEqual(self.acct.post(f"/api/supervisor-submissions/wages/{fid}/return", json=dict(reason="Too late")).status_code, 400)

    def test_photos_qr_and_paper(self):
        sid, phone, api = self.make("Snap Sup")
        send = lambda: phone.post(api + "bills", files={"file": ("b.png", self.picture(33), "image/png")})
        self.assertFalse(self.ok(send())["duplicate"])
        self.assertTrue(self.ok(send())["duplicate"])
        self.assertEqual(phone.post(api + "bills", files={"file": ("b.png", b"<script>", "image/png")}).status_code, 400)
        qr = dict(date="2026-03-12", amount="250", note="Xerox shop", key="a" * 20)
        self.ok(phone.post(api + "qr", data=qr, files={"file": ("q.png", self.picture(44), "image/png")}))
        rows = [x for x in self.ok(self.acct.get("/api/qr-inbox"))["items"] if x["supervisor"] == sid]
        self.assertEqual(rows[0]["note"], "Supervisor asks for ₹250 · Xerox shop")
        paper = dict(kind="wage", period_start="2026-03-23", period_end="2026-03-28", ulb="Sample Nagar Panchayat")
        self.ok(phone.post(api + "paper", data=paper, files={"file": ("sheet.png", self.picture(55), "image/png")}))
        item = next(x for x in self.ok(self.acct.get("/api/supervisor-submissions/wages"))["items"] if x["name"] == "Snap Sup")
        self.assertEqual((item["source"], item["state"]), ("photo", "New"))
        self.ok(self.acct.post(f"/api/supervisor-submissions/wages/{item['id']}/return", json=dict(not_needed=True)))
        self.ok(phone.post(api + "paper", data=dict(paper, kind="expense"), files={"file": ("exp.png", self.picture(66), "image/png")}))
        self.assertEqual(len([f for f in self.ok(phone.get(api + "home"))["forms"]]), 2)


if __name__ == "__main__":
    unittest.main(verbosity=2)
