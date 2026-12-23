"""Exercise simultaneous postings through the local API using only synthetic data."""
from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal
import json
import os
from pathlib import Path
import sys
import tempfile
from threading import Barrier


def simulate(rounds=25):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    from fastapi.testclient import TestClient
    from server import app
    from database import connect

    with TestClient(app) as owner, ThreadPoolExecutor(max_workers=2) as pool:
        def post(url, **body):
            response = owner.post("/api/" + url, json=body)
            response.raise_for_status()
            return response.json()

        post("setup", name="Sample signatory", login="simulation", password="simulation-only")
        clients = []
        for i in range(2):
            login = dict(login=f"desk{i}", password=f"sandbox-only-{i}")
            post("records/people", name=f"Test clerk {i}", role="Accounts", **login)
            desk = TestClient(app)
            desk.post("/api/login", json=login).raise_for_status()
            clients.append(desk)
        pcs = post("records/people", name="Coordinator", role="PCS", ulb="Sample")["id"]
        worker = post("records/people", name="Supervisor", role="FS", pcs=pcs, ulb="Sample")["id"]
        bank = post("records/beneficiaries", name="Supervisor", bank="Test Bank",
                    account_no="123456789", ifsc="TEST0000001")["id"]
        post("records/mappings", person=worker, beneficiary=bank, note="Simulated verification")
        doc = owner.post("/api/upload", files={"file": ("sample.txt", b"Fictional receipt")}).json()["files"][0]["id"]
        when = "2026-03-16"
        for n in range(rounds):
            cid = post("records/claims", title=f"Stationery {n}", kind="Expenses", person=worker, ulb="Sample",
                       start=when, end=when, beneficiary=bank,
                       lines=[dict(category="Stationery", gross="100.05", source=doc, date=when)])["id"]
            path = f"claims/{cid}"
            for action in ("Verify", "Approve"):
                version = owner.get("/api/"+path).json()["version"]
                post(path+"/action", action=action, version=version, note="Sample reviewed")
            # A retry with a different reference must also roll back its payment if allocation fails.
            barrier = Barrier(2, timeout=15)

            def settle(i):
                barrier.wait()
                return clients[i].post("/api/records/payments", json=dict(
                    claim=cid, person=worker, beneficiary=bank, type="Bank payment", date=when,
                    amount="100.05", ref=f"RACE-{n}-{i}", purpose="Simulated transfer"))

            results = list(pool.map(settle, range(2)))
            assert sorted(r.status_code for r in results) == [200, 400], [r.text for r in results]
            claim = owner.get("/api/"+path).json()
            assert claim["stage"] == "Paid" and Decimal(claim["balance"]) == 0
        for desk in clients:
            desk.close()
        report = owner.get("/api/reports/recorded-payments").json()["rows"]
        total = sum(Decimal(row[7]) for row in report)
        assert len(report) == rounds and total == rounds * Decimal("100.05")
        assert owner.get("/api/reports/open-balances").json()["rows"] == []
        with connect() as db:
            assert db.execute("SELECT count(*) FROM allocation").fetchone()[0] == rounds
            assert db.execute("SELECT count(*) FROM audit WHERE event='Allocated payment'").fetchone()[0] == rounds
            assert not db.execute("PRAGMA foreign_key_check").fetchall()
            assert db.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
        print(json.dumps(dict(attempts=rounds*2, posted=len(report), refused=rounds, total=str(total),
                              open_balances=0, integrity="ok")))


if __name__ == "__main__":
    with tempfile.TemporaryDirectory(prefix="ledger-settlements-") as root:
        os.environ["FIELDLEDGER_DATA"] = root
        os.environ.pop("SCANIFY_TOKEN", None)
        simulate()
