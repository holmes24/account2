"""Replay signed Interakt events against an isolated workspace. No network, real keys or payments."""
import hashlib
import hmac
import json
import os
import sys
import tempfile
import time
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def rehearse(folder):
    from fastapi.testclient import TestClient
    import field_interakt as wa
    from field_server import app as receiver
    from server import app
    from database import connect

    media = {}
    sender = "919999999993"
    with patch.object(wa, "fetch", side_effect=media.__getitem__), TestClient(app) as accounts, TestClient(receiver) as webhook:
        def post(url, data):
            response = accounts.post("/api/" + url, json=data)
            response.raise_for_status()
            return response.json()
        post("setup", dict(name="Demo", login="demo", password="isolated-workspace-only"))
        sup = post("supervisor-expenses/supervisors", dict(name="Charan", pc_name="Kiran", ulb="Aarmori Nagar Parishad"))
        sid = sup["id"]
        path = post(f"supervisor-links/{sid}",dict(action="create"))["path"]
        post(f"supervisor-links/interakt/{sid}",dict(phone=sender))
        samples = [("Bill","01*"), ("Bill","02*"), ("Bill","03*"), ("QR","04*"), ("Wages","05*"), ("Expenses","06*")]
        for index, (caption, pattern) in enumerate(samples):
            file = next(folder.glob(pattern))
            handle = f"https://demo.invalid/media/{index}"
            media[handle] = file.read_bytes()
            payload = dict(type="message_received", timestamp="2026-12-22T09:00:00", data=dict(
                customer=dict(channel_phone_number=sender), message=dict(id=str(index),
                message_content_type="Document" if file.suffix==".xlsx" else "Image", message=caption, media_url=handle)))
            raw = json.dumps(payload).encode()
            signature = "sha256=" + hmac.new(wa.secret(), raw, hashlib.sha256).hexdigest()
            for _ in range(2):
                webhook.post("/interakt", content=raw, headers={"Interakt-Signature": signature}).raise_for_status()
        deadline = time.monotonic() + 180
        while time.monotonic() < deadline:
            with connect() as db:
                jobs = db.execute("SELECT state,result FROM fs_interakt_job ORDER BY id").fetchall()
            if all(row[0] in ("Check","Received") for row in jobs):
                break
            time.sleep(.4)
        for row in jobs:
            print(*row)
        assert len(jobs)==len(samples) and all(row[0]=="Received" for row in jobs)
        home = accounts.get(path+"/api/home").json()
        assert len(home["forms"]) == 2 and len(home["qrs"]) == 1 and home["qrs"][0]["status"] == "pending"
        assert len(home["bills"])==3
        for bill in home["bills"]:
            print(bill["name"],bill.get("date"),bill.get("category"),bill.get("amount"),bill["tab"])
        item = accounts.get("/api/supervisor-submissions/wages").json()["items"][0]
        src = accounts.get("/api/wages/field-source",params={"doc":item["doc"]}).json()
        assert len(src["records"])==2
        print("PASS. Six files delivered twice each. One record per file. No live WhatsApp connection used.")


if __name__ == "__main__":
    with tempfile.TemporaryDirectory(prefix="interakt-rehearsal-") as temp:
        os.environ["FIELDLEDGER_DATA"] = temp
        os.environ["INTERAKT_WEBHOOK_SECRET"] = "isolated-test-key"
        os.environ.pop("SCANIFY_TOKEN", None)
        rehearse(Path(sys.argv[1]) if len(sys.argv)>1 else ROOT/"outputs"/"Demo-Interakt")
