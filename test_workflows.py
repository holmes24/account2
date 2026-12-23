"""Regression and integration tests use an isolated temporary database."""
import io
import os
import tempfile
import unittest
import zipfile
from pathlib import Path
from decimal import Decimal

sandbox=tempfile.TemporaryDirectory(prefix="fieldledger-tests-")
os.environ["FIELDLEDGER_DATA"]=sandbox.name
os.environ["FIELDLEDGER_SHEET_READER"] = "off"  # Tests hand over the words of a photo themselves.
from fastapi.testclient import TestClient
from server import app
from database import connect, apply_rate, DATA
from intake import extract
from openpyxl import Workbook

class Workflows(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.context=TestClient(app)
        cls.api=cls.context.__enter__()
        cls.api.post("/api/setup",json=dict(name="Test signatory",login="owner",password="test-only-secret")).raise_for_status()
        cls.pcs=cls.put("people",name="Test coordinator",role="PCS",ulb="Fixture ULB",login="coordinator",password="test-coordinator")
        cls.worker=cls.put("people",name="Test worker",role="FS",pcs=cls.pcs,ulb="Fixture ULB",login="worker",password="worker-only-secret")
        cls.payee=cls.put("beneficiaries",name="Different beneficiary",bank="Fixture Bank",ifsc="TEST0000001",account_no="000000001")
        cls.put("mappings",person=cls.worker,beneficiary=cls.payee,note="Verified test mapping")
        cls.doc=cls.upload("review.txt",b"Test-only evidence for controlled calculation")
    @classmethod
    def tearDownClass(cls):
        cls.context.__exit__(None,None,None)
    @classmethod
    def put(cls,resource,**p):
        r=cls.api.post("/api/records/"+resource,json=p);r.raise_for_status();return r.json()["id"]
    @classmethod
    def upload(cls,name,b):
        r=cls.api.post("/api/upload",files={"file":(name,b)});r.raise_for_status();return r.json()["files"][0]["id"]
    def claim(self,kind="Expenses",category="Travel",when="2026-08-18",**line):
        line=dict(category=category,qty="1",gross="25.05",source=self.doc)|line
        return self.put("claims",kind=kind,person=self.worker,ulb="Fixture ULB",beneficiary=self.payee,title="Test "+category,start=when,end=when,lines=[line])
    def get(self,ident):return self.api.get(f"/api/claims/{ident}").json()
    def act(self,ident,action,**data):
        r=self.api.post(f"/api/claims/{ident}/action",json=dict(action=action,version=self.get(ident)["version"],**data));r.raise_for_status()
    def authorize(self,ident):
        self.act(ident,"Verify");self.act(ident,"Approve",note="Verified fixture evidence.")
    def test_panvel_is_only_a_fixture(self):
        c=self.claim(gross="5872.31")
        self.act(c,"Propose deduction",amount="418",line=self.get(c)["lines"][0]["id"],source=self.doc,note="Adjustment documented on sample review sheet; reason verified for test only")
        self.assertEqual(self.get(c)["balance"],"5872.31")
        proposal=self.get(c)["deduction_rows"][0]
        self.assertEqual((proposal["status"],proposal["reviewer_name"],proposal["source"]),("Proposed","Test signatory",self.doc))
        self.act(c,"Approve deduction",deduction=proposal["id"])
        self.assertEqual(self.get(c)["balance"],"5454.31")
        self.authorize(c)
        for typ,n,ref in [("Advance issued","2000","TEST-ADV"),("Company QR","3000","TEST-QR")]:
            pm=self.put("payments",type=typ,person=self.worker,beneficiary=self.payee,date="2026-08-19",amount=n,purpose="Fixture",ref=ref,source=self.doc,source_locator=typ)
            self.put("allocations",payment=pm,claim=c,amount=n)
            self.assertNotEqual(self.api.post("/api/records/allocations",json=dict(payment=pm,claim=c,amount="0.01")).status_code,200)
            self.assertEqual(self.api.post("/api/records/payments",json=dict(type=typ,person=self.worker,beneficiary=self.payee,date="2026-08-19",amount=n,purpose="Fixture",ref=ref.lower())).status_code,409)
        self.assertEqual(self.get(c)["balance"],"454.31")
    def test_dated_rate_and_decimal(self):
        for start,rate in [("2026-01-01","2.123"),("2026-07-01","3.10")]:
            self.put("rates",method="Per unit",category="Test petrol",ulb="*",start=start,value=rate,source=self.doc)
        old=self.claim(category="Test petrol",when="2026-03-01",qty="11.11",gross="100")
        self.assertEqual(self.get(old)["lines"][0]["allowed"],"23.58653")
        new=self.claim(category="Test petrol",when="2026-07-01",qty="11.11",gross="100")
        self.assertEqual(self.get(new)["lines"][0]["allowed"],"34.4410")
        self.put("rates",method="Per unit",category="Test petrol",ulb="*",start="2026-02-01",value="1",source=self.doc)
        self.assertEqual(self.get(old)["lines"][0]["allowed"],"23.58653")
    def test_wages_meals_and_unverified_payee(self):
        c=self.claim("Wages","Scanning",basis="Per day",qty="2",unit_rate="400",description="119 plates counted")
        self.assertEqual(self.get(c)["gross"],"800")
        ben=self.put("beneficiaries",name="Unverified alternate")
        self.act(c,"Payee",beneficiary=ben);self.act(c,"Verify")
        r=self.api.post(f"/api/claims/{c}/action",json=dict(action="Approve",version=self.get(c)["version"],note="test"))
        self.assertEqual(r.status_code,400)
        c=self.put("claims",kind="Fooding",person=self.worker,beneficiary=self.payee,start="2026-11-02",end="2026-11-08",ulb="Fixture ULB",title="Partial meals",lines=[dict(category=cat,basis="Per meal",qty=q,unit_rate=r,source=self.doc) for cat,q,r in [("Breakfast","5","50"),("Lunch","5","80"),("Dinner","4","80")]])
        self.assertEqual(self.get(c)["gross"],"970")
        self.act(c,"Record PCS confirmation",note="Coordinator checked meal counts",source=self.doc)
        self.authorize(c)
        self.assertEqual(self.get(c)["stage"],"Approved")
    def test_file_idempotency_and_partial_batch(self):
        raw=io.BytesIO()
        with zipfile.ZipFile(raw,"w") as z:
            z.writestr("valid.txt","Evidence for ZIP");z.writestr("invalid.exe","Unsupported")
        r=self.api.post("/api/upload",files={"file":("test.zip",raw.getvalue())}).json()["files"]
        self.assertIn("id",r[0]);self.assertIn("error",r[1])
        self.assertEqual(self.upload("duplicate.txt",b"Evidence for ZIP"),r[0]["id"])
        w=Workbook();s=w.active;s.append(["Description","Date","Amount"]);s.append(["Fare","2026-01-01","19.010"]);buf=io.BytesIO();w.save(buf)
        name=DATA/"sheet.xlsx";name.write_bytes(buf.getvalue())
        self.assertEqual(extract(name,name.name)["candidates"][0]["amount"],"19.010")
    def test_permissions(self):
        outsider=TestClient(app)
        self.assertEqual(outsider.get("/api/state").status_code,401)
        outsider.post("/api/login",json={"login":"worker","password":"worker-only-secret"}).raise_for_status()
        self.assertEqual(outsider.post("/api/records/beneficiaries",json={"name":"Denied"}).status_code,400)
        self.assertEqual(outsider.get("/api/wage-approval-sheets").status_code,400)
        self.assertEqual(outsider.post("/api/wage-approval-sheets",json={}).status_code,400)
        self.assertEqual(outsider.post("/api/wage-approval-sheets/1/approve",json={"version":1}).status_code,400)
        private=self.upload("private.txt",b"Unrelated private office file")
        self.assertEqual(outsider.get(f"/api/documents/{private}/original").status_code,400)
        self.assertEqual(outsider.get("/api/export").status_code,400)
        self.assertEqual(outsider.post("/api/records/people",json={},headers={"origin":"https://elsewhere.invalid"}).status_code,403)
    def test_employee_qr_never_settles_and_no_overallocation(self):
        claim=self.claim(category="QR verification");self.authorize(claim)
        pm=self.put("payments",type="Employee paid",person=self.worker,date="2026-08-18",amount="20",ref="SELF-1",purpose="Self-paid fare")
        self.assertEqual(self.api.post("/api/records/allocations",json=dict(payment=pm,claim=claim,amount="20")).status_code,400)
        pm=self.put("payments",type="Company QR",person=self.worker,date="2026-08-18",amount="20",ref="COMPANY-1",purpose="Shared bill")
        self.assertEqual(self.api.post("/api/records/allocations",json=dict(payment=pm,claim=claim,amount="21")).status_code,400)
        self.put("allocations",payment=pm,claim=claim,amount="12.01")
        other=self.claim(category="Other allocation");self.authorize(other)
        self.put("allocations",payment=pm,claim=other,amount="7.99")
        self.assertEqual(self.get(claim)["balance"],"13.04")

    def test_comparison_evidence_and_precision(self):
        self.assertEqual(self.api.post("/api/compare",json={}).status_code,400)
        left=self.upload("field.csv",b"Worker,Count\nAlias One,5\nAlias One,5\nAlias Two,7\n")
        right=self.upload("scanify.csv",b"Worker,Count\nalias one,10\nAlias Two,8\nAlias Three,4\n")
        def columns(ident):
            return dict(doc=ident,sheet=1,key="A",count="B",first=2,last=4)
        r=self.api.post("/api/compare",json=dict(field=columns(left),system=columns(right)))
        self.assertEqual({x["status"] for x in r.json()["rows"]},{"Match","Count mismatch","Missing from field sheet"})
        c=self.claim(category="Correctable claim")
        self.act(c,"Correct amount",line=self.get(c)["lines"][0]["id"],amount="25.0111",note="Verified receipt")
        self.assertEqual(self.get(c)["gross"],"25.0111")
        self.assertIn("25.05",self.get(c)["history"][0]["detail"])
        p=dict(type="Company QR",person=self.worker,date="2026-08-18",amount="1.1111",purpose="Fixture",source=left)
        self.put("payments",ref="INTAKE-REF-1",**p)
        r=self.api.post("/api/records/payments",json=dict(ref="OTHER-REF",**p))
        self.assertEqual(r.status_code,400)

    def test_exports_and_signed_whatsapp_retry(self):
        import hashlib,hmac,json
        from unittest.mock import patch
        env=dict(WA_TOKEN="fixture",WA_APP_SECRET="fixture",WA_PHONE_ID="1",WA_GRAPH_VERSION="v1.0",WA_VERIFY_TOKEN="fixture")
        raw=json.dumps({"entry":[{"changes":[{"value":{"metadata":{"phone_number_id":"1"},"messages":[{"id":"fixture-message","type":"text","from":"fixture","text":{"body":"Sample test message"}}]}}]}]}).encode()
        with patch.dict(os.environ,env):
            self.assertEqual(self.api.post("/api/whatsapp",content=raw).status_code,403)
            headers={"x-hub-signature-256":"sha256="+hmac.new(b"fixture",raw,hashlib.sha256).hexdigest()}
            for _ in range(2): self.api.post("/api/whatsapp",content=raw,headers=headers).raise_for_status()
            with connect() as db:self.assertEqual(db.execute("SELECT COUNT(*) FROM inbound WHERE message='fixture-message'").fetchone()[0],1)
        self.assertTrue(self.api.get("/api/export?format=xlsx").content.startswith(b"PK"))
        self.assertIn("Approved deductions",self.api.get("/api/export").text)

    def test_demo_examples_are_public_and_isolated(self):
        with TestClient(app) as guest:
            data=guest.get("/api/scanify/demo").json()
            self.assertEqual(data["mode"],"demo")
            self.assertEqual(sum(sum(row[k] for k in "hsldm") for row in data["wage"]["days"]),119)
            self.assertEqual((data["expense"]["before"],data["expense"]["after"]),("872.31","454.31"))
            self.assertEqual(guest.get("/api/state").status_code,401)
        self.assertFalse(any(p["name"]=="Anika Rao" for p in self.api.get("/api/state").json()["people"]))

    def test_sheet_persistence_and_review(self):
        evidence=self.upload("worksheet.txt",b"Supporting bill for the worksheet test")
        cid=self.claim(category="Auto",attachments=[evidence],fields={"bill_number":"000015","distance_km":"2.50","payer":"Employee"})
        c=self.get(cid);line=c["lines"][0]
        self.assertEqual(line["fields"]["bill_number"],"000015")
        self.assertIn(evidence,line["attachments"])
        self.assertIsNone(c["employee_id"])
        self.assertEqual(c["employee_name"],"Test worker")
        self.act(cid,"Review line",line=line["id"],decision="On hold",note="Clarify the route")
        self.act(cid,"Verify")
        r=self.api.post(f"/api/claims/{cid}/action",json=dict(action="Approve",note="Review",version=self.get(cid)["version"]))
        self.assertEqual(r.status_code,400)
        self.act(cid,"Review line",line=line["id"],decision="Accepted",note="Route verified")
        self.authorize(cid)
        from openpyxl import load_workbook
        book=load_workbook(io.BytesIO(self.api.get(f"/api/statements/{cid}/xlsx").content))
        self.assertIn("Expense sheet",book.sheetnames)
        self.assertEqual(book["Expense sheet"]["D3"].value,"25.05")

    def test_wage_types_and_counts(self):
        for category,frequency in [("Regular wages","Work period"),("FE wages","Monthly"),("Scanning","Weekly")]:
            cid=self.claim("Wages",category,basis="Per day",qty="2",unit_rate="400.15",frequency=frequency,workers="1",
                           source_person="External account",confirmation="Coordinator confirmed",
                           days=[dict(date="2026-08-18",h=0,s=28,l=24,d=0,m=0)])
            c=self.get(cid)
            self.assertEqual(c["gross"],"800.30")
            self.assertEqual(c["lines"][0]["days"][0]["s"],28)
            self.assertEqual(c["lines"][0]["frequency"],frequency)
        bad=dict(kind="Wages",person=self.worker,ulb="Fixture ULB",title="Bad frequency",start="2026-08-18",
                 lines=[dict(category="FE wages",frequency="Daily",gross="40")])
        self.assertEqual(self.api.post("/api/records/claims",json=bad).status_code,400)

    def test_advance_request_requires_prior_advance_and_expense_check(self):
        base=dict(department="Field Operations",prior_advance_status="Outstanding",last_advance_date="2026-11-10",
                  last_advance_amount="2500",prior_expense_status="Submitted",last_expense_submitted_date="2026-11-16",
                  last_expense_amount="1800",requested_period="1–7 Dec 2026",advance_purpose="Travel and field supplies")
        payload=dict(kind="Advances",person=self.worker,ulb="Fixture ULB",title="December field advance",
                     start="2026-12-01",end="2026-12-07",lines=[dict(category="Advance request",basis="Claimed amount",
                     qty="1",gross="1200",description="Travel and supplies",fields=base)])
        invalid=dict(payload,lines=[dict(payload["lines"][0],fields={**base,"prior_expense_status":""})])
        self.assertEqual(self.api.post("/api/records/claims",json=invalid).status_code,400)
        response=self.api.post("/api/records/claims",json=payload)
        self.assertEqual(response.status_code,200,response.text)
        claim=self.get(response.json()["id"])
        self.assertEqual(claim["lines"][0]["fields"]["last_advance_amount"],"2500")
        self.assertEqual(claim["lines"][0]["fields"]["prior_expense_status"],"Submitted")

    def test_period_register_uses_uploaded_workbook_not_missing_local_sample(self):
        from period_wages import COLUMNS
        workbook=Workbook();sheet=workbook.active;sheet.append(COLUMNS)
        record=[None]*len(COLUMNS);record[0]=1;record[1]="Fixture Worker";record[3]="Fixture ULB"
        record[19]="970";record[21]="1.11.2026 to 2.11.2026";sheet.append(record)
        raw=io.BytesIO();workbook.save(raw)
        uploaded=self.upload("period-fixture.xlsx",raw.getvalue())
        self.assertEqual(self.api.get("/api/wages/period-register?source=sample").status_code,400)
        response=self.api.get(f"/api/wages/period-register?source={uploaded}")
        self.assertEqual(response.status_code,200,response.text)
        self.assertEqual(response.json()["records"][0]["cells"][1],"Fixture Worker")

    def test_weekly_fooding_roster_lifecycle_and_export(self):
        from datetime import date,timedelta
        with connect() as db:payments_before=db.execute("SELECT COUNT(*) FROM payment").fetchone()[0]
        start=date(2026,11,23)
        days=[dict(date=(start+timedelta(days=i)).isoformat(),breakfast=i<5,lunch=i<5,dinner=i<4,reason="Approved leave" if i==5 else "") for i in range(7)]
        payload=dict(person=self.worker,ulb="Fixture ULB",week_start=start.isoformat(),days=days,
                     rates={"breakfast":"50","lunch":"80","dinner":"80"},source=self.doc,note="Fixture rates")
        invalid=dict(payload,week_start="2026-11-24")
        self.assertEqual(self.api.post("/api/fooding-rosters",json=invalid).status_code,400)
        created=self.api.post("/api/fooding-rosters",json=payload)
        self.assertEqual(created.status_code,200,created.text)
        rid=created.json()["id"]
        record=self.api.get(f"/api/fooding-rosters/{rid}").json()
        self.assertEqual((record["gross"],record["payable"],record["status"]),("970","970","Draft"))
        self.assertEqual(self.api.post("/api/fooding-rosters",json=payload).status_code,400)
        self.api.post(f"/api/fooding-rosters/{rid}/action",json=dict(action="Submit",version=record["version"])).raise_for_status()
        record=self.api.get(f"/api/fooding-rosters/{rid}").json()
        self.assertEqual(record["status"],"Pending coordinator review")
        self.assertEqual(self.api.post(f"/api/fooding-rosters/{rid}/action",json=dict(action="Confirm",version=record["version"],note="Wrong role")).status_code,400)
        with TestClient(app) as coordinator:
            coordinator.post("/api/login",json=dict(login="coordinator",password="test-coordinator")).raise_for_status()
            coordinator.post(f"/api/fooding-rosters/{rid}/action",json=dict(action="Confirm",version=record["version"],note="Checked fixture attendance")).raise_for_status()
        record=self.api.get(f"/api/fooding-rosters/{rid}").json()
        self.api.post(f"/api/fooding-rosters/{rid}/action",json=dict(action="Approve",version=record["version"],note="Fixture approval")).raise_for_status()
        record=self.api.get(f"/api/fooding-rosters/{rid}").json()
        self.assertEqual(record["status"],"Approved")
        self.assertEqual(record["payload"]["coordinator_confirmation"],"Checked fixture attendance")
        self.assertEqual(record["payload"]["approval_note"],"Fixture approval")
        export=self.api.get(f"/api/fooding-rosters/{rid}/xlsx")
        self.assertEqual(export.status_code,200,export.text)
        from openpyxl import load_workbook
        book=load_workbook(io.BytesIO(export.content),data_only=True)
        self.assertEqual(book.active["F11"].value,"Approved leave")
        self.assertEqual(book.active["B19"].value,"Checked fixture attendance")
        with connect() as db:self.assertEqual(db.execute("SELECT COUNT(*) FROM payment").fetchone()[0],payments_before)

    def test_changed_balances_require_fresh_batch(self):
        cid=self.claim(category="Stale batch")
        self.authorize(cid)
        draft=dict(name="Stale batch",claims=[cid])
        bid=self.api.post("/api/payment-batches",json=draft).json()["id"]
        url=f"/api/payment-batches/{bid}"
        for version,status in enumerate(["Pending Verification","Verified","Awaiting Approval"],1):
            self.api.post(url,json=dict(status=status,version=version)).raise_for_status()
        self.put("payments",type="Company QR",person=self.worker,date="2026-08-18",amount="10.01",
                 ref="BATCH-DRIFT",purpose="Already paid",claim=cid)
        result=self.api.post(url,json=dict(status="Approved",version=4))
        self.assertEqual(result.status_code,400)
        self.assertIn("changed after batching",result.text)
        batch=next(b for b in self.api.get("/api/state").json()["batches"] if b["id"]==bid)
        self.assertTrue(batch["stale"])
        self.assertEqual((batch["status"],batch["remaining"]),("Awaiting Approval","15.04"))
        self.api.post(url,json=dict(status="Rejected",version=4,note="Regroup updated amount")).raise_for_status()
        self.api.post("/api/payment-batches",json=draft).raise_for_status()

    def test_payment_batch_approval_and_partial_settlement(self):
        cid=self.claim(category="Batch fixture")
        self.authorize(cid)
        draft=dict(name="Test batch",claims=[cid])
        bid=self.api.post("/api/payment-batches",json=draft).json()["id"]
        self.assertEqual(self.api.post("/api/payment-batches",json=draft).status_code,400)
        url=f"/api/payment-batches/{bid}"
        for version,status in enumerate(["Pending Verification","Verified","Awaiting Approval","Approved","Payment Processing"],1):
            self.api.post(url,json=dict(status=status,version=version)).raise_for_status()
        pm=self.put("payments",type="Company QR",person=self.worker,date="2026-08-18",amount="10",ref="BATCH-PARTIAL",purpose="Batch test")
        self.put("allocations",payment=pm,claim=cid,amount="10")
        batch=next(b for b in self.api.get("/api/state").json()["batches"] if b["id"]==bid)
        self.assertEqual((batch["payment_status"],batch["remaining"]),("Partially Paid","15.05"))

    def test_three_way_wage_reconciliation(self):
        cid=self.claim("Wages","Regular wages",basis="Per plate",qty="2",unit_rate="400")
        c=self.get(cid)
        def source(name,content):return dict(doc=self.upload(name,content),sheet=1,key="A",count="B",first=2,last=2)
        p=dict(claim=cid,version=c["version"],line=c["lines"][0]["id"],field=source("submitted-worker.csv",b"ID,Count\nActual,119"),
               system=source("downloaded-worker.csv",b"ID,Count\nDownloaded,118"),field_key="Actual",system_key="Downloaded",
               approved_count="119",field_rate="400",system_rate="390",sharing_note="individual",note="Actual worker confirmed by coordinator")
        self.assertEqual(self.api.post("/api/wage-checks",json=p).status_code,400)
        p["approved_count"]="118"
        accepted=self.api.post("/api/wage-checks",json=p)
        self.assertEqual(accepted.status_code,200,accepted.text)
        check=self.get(cid)["lines"][0]["checks"][0]
        self.assertEqual((check["field_count"],check["system_count"],check["approved_count"]),("119","118","118"))
        self.assertEqual(self.api.post("/api/wage-checks",json=p).status_code,400)

    def test_recovery_requires_review_and_actual_company_payment(self):
        cid=self.claim(category="Recovery fixture",gross="24.95")
        self.authorize(cid)
        bid=self.api.post("/api/payment-batches",json=dict(name="Excess",claims=[cid])).json()["id"]
        for version,status in enumerate(["Pending Verification","Verified","Awaiting Approval","Approved","Payment Processing"],1):
            self.api.post(f"/api/payment-batches/{bid}",json=dict(status=status,version=version)).raise_for_status()
        pid=self.put("payments",type="Company QR",person=self.worker,date="2026-08-18",amount="25.00",ref="EXCESS-5P",purpose="Confirmed transfer fixture")
        allocation=dict(claim=cid,payment=pid,amount="25.00")
        self.assertEqual(self.api.post("/api/records/allocations",json=allocation).status_code,400)
        self.put("allocations",**allocation,confirm_recovery=True,source=self.doc,note="Both amounts verified from transaction")
        c=self.get(cid)
        self.assertEqual((c["stage"],c["balance"],c["recoverable"]),("Recovery due","-0.05","0.05"))
        batch=next(b for b in self.api.get("/api/state").json()["batches"] if b["id"]==bid)
        self.assertEqual((batch["payment_status"],batch["recovery"]),("Recovery due","0.05"))
        query="?ulb=Fixture%20ULB&start=2026-08-18&end=2026-08-18"
        data=self.api.get("/api/reports/open-balances"+query).json()["rows"]
        row=next(r for r in data if r[0]==f"FL-{cid:05d}")
        self.assertEqual(row[6:],["24.95","25.00","0","0.05"])
        dash=self.api.get("/api/dashboard"+query).json()
        self.assertEqual(sum(Decimal(r[9]) for r in data), Decimal(dash["recovery_due"]))
        self.assertEqual(sum(Decimal(r[8]) for r in data), Decimal(next(m["value"] for m in dash["metrics"] if m["key"]=="approved_payable")))
        from openpyxl import load_workbook
        book=load_workbook(io.BytesIO(self.api.get("/api/reports/open-balances"+query+"&format=xlsx").content))
        xrow=next(r for r in book.active.values if r[0]==row[0])
        self.assertEqual(xrow[6:],(24.95,25,0,0.05))

    def test_rejected_and_held_lines_retain_original(self):
        cid=self.put("claims",kind="Expenses",person=self.worker,ulb="Fixture ULB",title="Split review",
            start="2026-08-18",beneficiary=self.payee,lines=[dict(category="Auto",gross="30.15"),dict(category="Travel",gross="10.11")])
        first,second=self.get(cid)["lines"]
        self.act(cid,"Review line",line=first["id"],decision="Rejected",note="Duplicate charge")
        self.act(cid,"Review line",line=second["id"],decision="On hold",note="Ticket pending")
        c=self.get(cid)
        self.assertEqual((c["gross"],c["rejected"],c["hold_amount"],Decimal(c["payable"])),("40.26","30.15","10.11",Decimal(0)))
        self.act(cid,"Review line",line=second["id"],decision="Accepted",note="Ticket checked")
        self.authorize(cid)
        self.assertEqual(self.get(cid)["balance"],"10.11")

    def test_supervisor_photo_to_final_wages(self):
        import shutil
        from PIL import Image, ImageDraw, ImageFont
        from period_wages import COLUMNS
        engine = os.environ.get("TESSERACT_CMD") or shutil.which("tesseract") or r"C:\Program Files\Tesseract-OCR\tesseract.exe"
        if not Path(engine).is_file():
            self.skipTest("Local OCR engine unavailable")
        image = Image.new("RGB", (950, 420), "white")
        draw = ImageDraw.Draw(image)
        lines = ["ULB: Fixture Town", "Worker: Demo Worker", "Date H S L D M",
                 "01/11/2026 102 2 3 4 5"]
        for index, line in enumerate(lines):
            draw.text((30, 20 + index * 80), line.replace(" ", "    ") if index >= 2 else line, fill="black", font=ImageFont.load_default(size=40))
        raw = io.BytesIO()
        image.save(raw, format="PNG")
        doc = self.upload("fictional-supervisor.png", raw.getvalue())
        response = self.api.get("/api/wages/field-source", params={"doc": doc})
        response.raise_for_status()
        draft, = response.json()["records"]
        self.assertTrue(draft["daily"], response.json()["text"])
        counts = {k: draft["daily"][0][k] for k in "hsldm"}
        self.assertEqual(counts, dict(h="102", s="2", l="3", d="4", m="5"))
        book = Workbook()
        book.active.append(COLUMNS)
        values = {"Sr. No.":1, "Name":"Demo Worker", "ULB":"Fixture Town", "No. of Persons":1,
                  "House Count (H/M)":100, "Total Plates (P)":100, "Average per plate (Incl. PG.)":7.5,
                  "Submission Period":"01/11/26 to 02/11/26"}
        book.active.append([values.get(c, 0) for c in COLUMNS])
        output = io.BytesIO()
        book.save(output)
        source = self.upload("fictional-scanify.xlsx", output.getvalue())
        payload = {"field":{"format":"manual", "doc":doc, "identity":draft["identity"], "ulb":draft["ulb"],
                            "period":"1.11.2026 to 2.11.2026", "persons":"1", "payees":[draft["identity"]],
                            "counts":counts, "daily":draft["daily"]},
                   "system":{"format":"accounts-register", "doc":source, "m_mapping":"combined"}}
        match = self.api.post("/api/compare", json=payload)
        match.raise_for_status()
        payload["system"]["row"] = match.json()["suggested_row"]
        compared = self.api.post("/api/compare", json=payload)
        compared.raise_for_status()
        self.assertEqual(compared.json()["calculated_amount"], "750")
        saved = self.api.post("/api/wage-approval-sheets", json={"comparisons":[compared.json()]})
        saved.raise_for_status()
        report = self.api.get(f"/api/wage-approval-sheets/{saved.json()['id']}/xlsx")
        report.raise_for_status()
        self.assertTrue(zipfile.is_zipfile(io.BytesIO(report.content)))

    def test_wage_approval_rechecks_sources_rounds_each_payee_and_exports(self):
        import copy
        from openpyxl import load_workbook
        from period_wages import COLUMNS

        workbook=Workbook();sheet=workbook.active;sheet.title="Wages"
        sheet.append(COLUMNS)
        def append_row(number,name,plates,rate):
            values={"Sr. No.":number,"Name":name,"Staff / Contractor / Photographer / Supervisor":"Individuals",
                    "ULB":"Fixture Panvel","No. of Persons":2,"Scanning (S)":0,"House Count (H/M)":plates,
                    "Street Count (ST)":0,"Liquid Count (L)":0,"Dump Count (D)":0,"Slum Count plates (P)":0,
                    "CT/PT/U Count":0,"Total Plates (P)":plates,"Average per plate (Incl. PG.)":rate,
                    "Plates Amount":plates*rate,"Average per Scanning":0,"Scanning amount":0,"Photographer":0,
                    "Local Supervisor Wages":0,"Net Amount":plates*rate,"Remark / Rate per day":"Per plate",
                    "Submission Period":"01/11/26 to 02/11/26"}
            sheet.append([values.get(column) for column in COLUMNS])
        append_row(1,"Amit Lavate",797,7.5)
        append_row(2,"Raju Londhe",789,8)
        buf=io.BytesIO();workbook.save(buf)
        accounts_doc=self.upload("Scanify-fixture.xlsx",buf.getvalue())

        def compare_group(identity,payees,plates,row):
            field={"doc":self.doc,"format":"manual","identity":identity,"ulb":"Fixture Panvel",
                   "period":"1.11.2026 to 2.11.2026","persons":"2","payees":payees,
                   "counts":{"h":str(plates),"s":"0","l":"0","d":"0","m":"0"},"reference":"fixture books"}
            system={"doc":accounts_doc,"format":"accounts-register","m_mapping":"combined"}
            automatic=self.api.post("/api/compare",json={"field":field,"system":system})
            automatic.raise_for_status()
            self.assertEqual(automatic.json()["suggested_row"],row)
            system["row"]=row
            result=self.api.post("/api/compare",json={"field":field,"system":system})
            result.raise_for_status()
            return result.json()

        amit=compare_group("Amit Lavate",["Amit Lavate","Tanvi Pawar"],800,2)
        raju=compare_group("Raju Londhe",["Raju Londhe","Jasbir Singh"],800,3)
        self.assertEqual((amit["approved_total"],amit["per_person_amount"],amit["calculated_amount"]),("797","5978","11956"))
        self.assertEqual((raju["approved_total"],raju["per_person_amount"],raju["calculated_amount"]),("789","6312","12624"))

        forged=copy.deepcopy(amit)
        forged["system"]["rate"]="999"
        forged["system"]["categories"]["h"]="999999"
        forged["approved_categories"]["h"]="999999"
        forged["calculated_amount"]="999999999"
        wrong_ulb=copy.deepcopy(raju)
        wrong_ulb["field"]["ulb"]="Different ULB"
        wrong_ulb["ulb_match"]=True
        before_sheets=len(self.api.get("/api/wage-approval-sheets").json())
        self.assertEqual(self.api.post("/api/wage-approval-sheets",json={"comparisons":[wrong_ulb]}).status_code,400)

        with connect() as db:
            before_claims=db.execute("SELECT COUNT(*) FROM claim").fetchone()[0]
            before_payments=db.execute("SELECT COUNT(*) FROM payment").fetchone()[0]
        created=self.api.post("/api/wage-approval-sheets",json={"comparisons":[forged,raju]})
        created.raise_for_status();ident=created.json()["id"]
        detail=self.api.get(f"/api/wage-approval-sheets/{ident}");detail.raise_for_status();detail=detail.json()
        self.assertEqual(detail["status"],"Submitted")
        self.assertEqual(len(detail["field_sources"]),1)
        self.assertEqual(len(detail["accounts_sources"]),1)
        self.assertEqual(detail["payload"]["comparisons"][0]["system"]["rate"],"7.5")
        self.assertEqual(detail["payload"]["comparisons"][0]["approved_categories"]["h"],"797")
        listed=next(x for x in self.api.get("/api/wage-approval-sheets").json() if x["id"]==ident)
        self.assertEqual((listed["people"],listed["groups"],listed["plates"],listed["amount"]),(4,2,"1586","24580"))
        excel=self.api.get(f"/api/wage-approval-sheets/{ident}/xlsx");excel.raise_for_status()
        result_book=load_workbook(io.BytesIO(excel.content),data_only=True)
        result_sheet=result_book["Wages for approval"]
        self.assertEqual(result_sheet.freeze_panes,"A4")
        self.assertEqual((result_sheet["N4"].value,result_sheet["P4"].value,result_sheet["N5"].value),(5978,11956,5978))
        self.assertEqual((result_sheet["N6"].value,result_sheet["P6"].value,result_sheet["L8"].value,result_sheet["P8"].value),(6312,12624,1586,24580))
        self.assertEqual(result_book["Source comparison"]["B2"].value,"Amit Lavate")
        self.assertEqual((self.api.post(f"/api/wage-approval-sheets/{ident}/approve",json={"version":detail["version"],"note":"Fixture approval"}).status_code),200)
        self.assertEqual(self.api.get(f"/api/wage-approval-sheets/{ident}").json()["status"],"Approved")
        with connect() as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM claim").fetchone()[0],before_claims)
            self.assertEqual(db.execute("SELECT COUNT(*) FROM payment").fetchone()[0],before_payments)
        self.assertEqual(len(self.api.get("/api/wage-approval-sheets").json()),before_sheets+1)

    def test_wage_comparison_m_mapping_uses_street_slum_and_ctptu(self):
        from period_wages import COLUMNS
        workbook=Workbook();sheet=workbook.active;sheet.append(COLUMNS)
        values={"Sr. No.":1,"Name":"M Count Worker","Staff / Contractor / Photographer / Supervisor":"Individual",
                "ULB":"Fixture ULB","No. of Persons":1,"Scanning (S)":0,"House Count (H/M)":0,
                "Street Count (ST)":2,"Liquid Count (L)":0,"Dump Count (D)":0,"Slum Count plates (P)":3,
                "CT/PT/U Count":4,"Total Plates (P)":9,"Average per plate (Incl. PG.)":10,"Plates Amount":90,
                "Net Amount":90,"Submission Period":"1.11.26 to 2.11.26"}
        sheet.append([values.get(column) for column in COLUMNS]);buf=io.BytesIO();workbook.save(buf)
        accounts_doc=self.upload("Scanify-M-fixture.xlsx",buf.getvalue())
        field={"doc":self.doc,"format":"manual","identity":"M Count Worker","ulb":"Fixture ULB",
               "period":"01/11/2026 to 02/11/2026","persons":"1","payees":["M Count Worker"],
               "counts":{"h":"0","s":"0","l":"0","d":"0","m":"7"}}
        response=self.api.post("/api/compare",json={"field":field,"system":{"doc":accounts_doc,"format":"accounts-register","m_mapping":"combined","row":2}})
        response.raise_for_status();result=response.json()
        self.assertEqual((result["system"]["categories"]["m"],result["approved_categories"]["m"],result["approved_total"]),("9","7","7"))

    def test_structured_field_wage_sheet_reads_and_groups_daily_counts(self):
        from period_wages import COLUMNS
        workbook=Workbook();sheet=workbook.active
        sheet.append(["Worker","ULB","Period","Persons","Date","H","S","L","D","M","Book Number"])
        sheet.append(["Fixture worker","Fixture ULB","1.11.2026 to 2.11.2026",1,"2026-11-01",4,1,0,0,0,4001])
        sheet.append([None,None,None,None,"2026-11-02",3,2,0,1,0,4002])
        buf=io.BytesIO();workbook.save(buf);doc=self.upload("structured-field-counts.xlsx",buf.getvalue())
        response=self.api.get(f"/api/wages/field-source?doc={doc}");response.raise_for_status()
        record=response.json()["records"][0]
        self.assertEqual(record["identity"],"Fixture worker")
        self.assertEqual(record["counts"],{"h":"7","s":"3","l":"0","d":"1","m":"0"})
        self.assertEqual(record["reference"],"4001, 4002")

        account_book=Workbook();account_sheet=account_book.active;account_sheet.append(COLUMNS)
        values={"Sr. No.":1,"Name":"Fixture worker","Staff / Contractor / Photographer / Supervisor":"Individual",
                "ULB":"Fixture ULB","No. of Persons":1,"Scanning (S)":3,"House Count (H/M)":6,
                "Street Count (ST)":0,"Liquid Count (L)":0,"Dump Count (D)":1,"Slum Count plates (P)":0,
                "CT/PT/U Count":0,"Total Plates (P)":10,"Average per plate (Incl. PG.)":10,"Plates Amount":100,
                "Net Amount":100,"Submission Period":"01/11/26 to 02/11/26"}
        account_sheet.append([values.get(column) for column in COLUMNS]);account_buf=io.BytesIO();account_book.save(account_buf)
        accounts_doc=self.upload("Scanify-field-source-fixture.xlsx",account_buf.getvalue())
        field_config={"doc":doc,"format":"field-register","record_key":"1","identity":"Wrong name",
                      "ulb":"Wrong ULB","period":"Wrong period","persons":"1","payees":["Fixture worker"],
                      "counts":{"h":"999","s":"0","l":"0","d":"0","m":"0"}}
        system_config={"doc":accounts_doc,"format":"accounts-register","m_mapping":"combined"}
        match=self.api.post("/api/compare",json={"field":field_config,"system":system_config})
        match.raise_for_status()
        self.assertEqual(match.json()["suggested_row"],2)
        system_config["row"]=2
        result=self.api.post("/api/compare",json={"field":field_config,"system":system_config})
        result.raise_for_status();comparison=result.json()
        self.assertEqual((comparison["field"]["identity"],comparison["field"]["ulb"],comparison["field"]["categories"]["h"]),
                         ("Fixture worker","Fixture ULB","7"))
        self.assertEqual((comparison["approved_categories"]["h"],comparison["approved_total"]),("6","10"))
        saved=self.api.post("/api/wage-approval-sheets",json={"comparisons":[comparison]})
        saved.raise_for_status()
        saved_detail=self.api.get(f"/api/wage-approval-sheets/{saved.json()['id']}").json()
        saved_group=saved_detail["payload"]["comparisons"][0]
        self.assertEqual(saved_group["field"]["format"],"field-register")
        self.assertEqual((saved_group["field"]["categories"]["h"],saved_group["approved_total"],saved_group["calculated_amount"]),("7","10","100"))

    def test_regular_wage_reconciliation_checks_ulb_master_and_plate_amount(self):
        field=self.upload("field-wages.csv",b"Name,ULB,Plate Total,Rate,Plate Amount,Net Amount\nAsha,ULB1,100,7.5,740,900\nAsha,ULB2,50,7.5,375,500\n")
        scanify=self.upload("scanify-employees.csv",b"Employee Code,Employee Name,ULB,House,Liquid,Street,Dump,Master Plate Count\nE-01,Asha,ULB1,60,10,20,10,100\nE-01,Asha,ULB2,50,0,0,0,50\nE-02,Bob,ULB1,10,0,0,0,9\n")
        spec=lambda doc,key,name,code,ulb,counts,first,last,master=None,components=None,rate=None,plate_amount=None,net_amount=None:dict(doc=doc,sheet=1,key=key,name=name,code=code,ulb=ulb,ulb_value="ULB1",counts=counts,first=first,last=last,master=master,components=components,rate=rate,plate_amount=plate_amount,net_amount=net_amount)
        result=self.api.post("/api/regular-wage-reconciliation",json={"period_from":"2026-07-13","period_to":"2026-07-19","ulb_value":"ULB1","field":spec(field,"A","A",None,"B","C",2,3,rate="D",plate_amount="E",net_amount="F"),"system":spec(scanify,"B","B","A","C","H",2,4,"H","D,E,F,G")})
        result.raise_for_status();data=result.json()
        self.assertEqual({x["status"] for x in data["rows"]},{"Match","Missing from field sheet"})
        asha=next(x for x in data["rows"] if x["employee_name"]=="Asha")
        self.assertEqual((asha["employee_code"],asha["ulb"],asha["field"],asha["system"]),("E-01","ULB1","100","100"))
        self.assertEqual((asha["field_rate"],asha["expected_plate_amount"],asha["field_plate_amount"],asha["plate_amount_difference"],asha["field_net_amount"],asha["pay_status"]),("7.5","750.0","740","-10.0","900","Plate amount mismatch"))
        invalid=self.api.post("/api/regular-wage-reconciliation",json={"period_from":"2026-07-20","period_to":"2026-07-13","field":spec(field,"A","A",None,"B","C",2,3),"system":spec(scanify,"B","B","A","C","H",2,4)})
        self.assertEqual(invalid.status_code,400)
        self.assertTrue(any("component counts total 10 but master plate count is 9" in x for x in data["issues"]))

if __name__=="__main__":unittest.main(verbosity=2)

