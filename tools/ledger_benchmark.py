"""Compare ledger read paths on identical fictional workspaces. Never opens a real database."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import statistics
import sys
import tempfile
import time
from decimal import Decimal


def run(count, repeats):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    from database import connect, init
    from registers import dashboard
    from server import state

    init()
    user = dict(id=1, role="Accounts", pcs=None)
    days = ["2026-01-10", "2026-02-10", "2026-03-10"]
    with connect() as db:
        db.execute("INSERT INTO person(id,name,role,ulb) VALUES (1,'Finance','Accounts','')")
        db.executemany("INSERT INTO person(id,name,role,ulb) VALUES (?,?,'FS',?)",
                       [(i+2,f'Worker {i}',f'ULB {i%20}') for i in range(200)])
        db.executemany("""INSERT INTO claim(id,kind,person,ulb,start,end,title,stage,creator,created)
                         VALUES (?,'Expenses',?,?,?,?,?,'Approved',1,?)""",
                       [(i+1,i%200+2,f'ULB {i%20}',days[i%3],days[i%3],f'Sheet {i}',days[i%3]) for i in range(count)])
        db.executemany("""INSERT INTO line(id,claim,date,category,description,qty,unit_rate,basis,gross)
                         VALUES (?,?,?,'Auto','Fixture','1','10.01','Claimed amount','10.01')""",
                       ((i+1,i//10+1,days[(i//10)%3]) for i in range(count*10)))
        db.executemany("""INSERT INTO payment(id,type,person,amount,date,ref,purpose,author)
                         VALUES (?,'Company QR',?,'3.33',?,?,'Fixture',1)""",
                       ((i+1,(i//2)%200+2,days[(i//2)%3],f'PAY-{i}') for i in range(count*2)))
        db.executemany("INSERT INTO allocation VALUES (?,?,?)", ((i+1,i//2+1,'3.33') for i in range(count*2)))
        db.execute("INSERT INTO document(id,name,digest,owner,channel,received,status) VALUES(1,'Test','sample',1,'Test','2026-01-10','Verified')")
        db.executemany("""INSERT INTO deduction(line,amount,reason,source,reviewer,status,approver)
                          VALUES (?,'0.11','Fixture',1,1,'Approved',1)""", [(10*i+1,) for i in range(count)])
    expected = Decimal('93.33') * count
    output = dict(claims=count, lines=count*10, payments=count*2, deductions=count, repeats=repeats)
    for name, function in [("state",state),("dashboard",dashboard)]:
        elapsed = []
        with connect() as db:
            for _ in range(repeats):
                queries = 0
                def record(_sql):
                    nonlocal queries
                    queries += 1
                db.set_trace_callback(record)
                begin = time.perf_counter()
                result = function(db, user)
                elapsed.append(round((time.perf_counter()-begin)*1000, 2))
                db.set_trace_callback(None)
                if name == "state":
                    assert len(result["claims"]) == count
                    assert all(Decimal(c["balance"]) == Decimal('93.33') for c in result["claims"])
                else:
                    values = {m["key"]: Decimal(m["value"]) for m in result["metrics"]}
                    assert values["approved_payable"] == expected and values["paid"] == Decimal("6.66")*count
        output[name] = dict(queries=queries, median_ms=statistics.median(elapsed), timings_ms=elapsed,
                            digest=hashlib.sha256(json.dumps(result if name=="state" else result["metrics"],sort_keys=True).encode()).hexdigest())
    print(json.dumps(output, indent=2))


if __name__ == "__main__":
    args = argparse.ArgumentParser()
    args.add_argument("--claims", type=int, default=2000)
    args.add_argument("--repeats", type=int, default=3)
    options = args.parse_args()
    with tempfile.TemporaryDirectory(prefix="ledger-test-") as root:
        os.environ["FIELDLEDGER_DATA"] = root
        os.environ.pop("SCANIFY_TOKEN", None)
        run(options.claims, options.repeats)
