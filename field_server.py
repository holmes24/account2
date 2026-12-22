"""Opens only the supervisor link pages (/f/...) to phones outside this computer. FieldLedger itself stays private.

"Start supervisor links.cmd" runs this file: it starts this small server on port 8786, asks ngrok for a public https
address, and saves that address so FieldLedger can show full links to copy. Accounts pages, files and bank details
are not served here at all: any other address answers "Not found".
"""
import json
import os
import field_interakt
import shutil
import sqlite3
import subprocess
import sys
import time
import urllib.request

from fastapi import FastAPI
from fastapi.responses import JSONResponse

from database import connect, transaction
from field_routes import build_public_router

PORT = int(os.getenv("FIELD_PORT", "8786"))
app = FastAPI(title="FieldLedger supervisor links", docs_url=None, redoc_url=None, openapi_url=None)
app.include_router(build_public_router())
app.include_router(field_interakt.router)


@app.middleware("http")
async def headers(req, call_next):
    response = await call_next(req)
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "no-referrer"
    response.headers["X-Robots-Tag"] = "noindex, nofollow"
    if "/api/" in req.url.path:
        response.headers["Cache-Control"] = "no-store"
    return response


@app.exception_handler(ValueError)
async def invalid(_, e):
    return JSONResponse({"detail": str(e)}, status_code=400)


@app.exception_handler(sqlite3.IntegrityError)
async def conflict(_, e):
    return JSONResponse({"detail": "This was already sent."}, status_code=409)


def public_address():
    """The https address ngrok gave this computer, or blank while it is still starting."""
    try:
        with urllib.request.urlopen("http://127.0.0.1:4040/api/tunnels", timeout=3) as r:
            found = [t for t in json.load(r)["tunnels"] if t["public_url"].startswith("https://") and str(PORT) in t["config"]["addr"]]
        return found[0]["public_url"] if found else ""
    except (OSError, ValueError, KeyError):
        return ""


def main():
    import field_links
    from run_fieldledger import HERE, stamp
    if not shutil.which("ngrok"):
        sys.exit("ngrok is not installed, so phones outside cannot reach this computer.")
    with connect() as db:
        if not db.execute("SELECT 1 FROM sqlite_master WHERE name='fs_link'").fetchone():
            sys.exit("Start FieldLedger first, then run this again.")

    import socket
    with socket.socket() as check:
        try:
            check.bind(("127.0.0.1", PORT))
        except OSError:
            sys.exit(f"Port {PORT} is busy. Close the previous supervisor server before restarting.")
    def serve():
        return subprocess.Popen([sys.executable, "-m", "uvicorn", "field_server:app", "--host", "127.0.0.1", "--port", str(PORT), "--no-access-log"], cwd=HERE)

    def tunnel():
        return subprocess.Popen(["ngrok", "http", str(PORT), "--inspect=false", "--log", "stderr", "--log-level", "error"], cwd=HERE)

    seen, server, saved = stamp(), serve(), ""
    time.sleep(2)
    if server.poll() is not None:
        sys.exit("Supervisor server failed to start.")
    outside = tunnel()
    try:
        while True:
            time.sleep(3)
            if stamp() != seen or server.poll() is not None:
                time.sleep(1)
                seen = stamp()
                server.terminate()
                server.wait(15)
                server = serve()
            if outside.poll() is not None:
                print("\n  ngrok stopped. Trying again in 20 seconds.\n", flush=True)
                time.sleep(20)
                outside = tunnel()
            found = public_address()
            if found and found != saved:
                with transaction() as db:
                    field_links.set_address(db, None, found)
                saved = found
                print(f"\n  Supervisor links are open at {found}\n  In FieldLedger: Expenses, Supervisor links, Copy link.\n", flush=True)
    except KeyboardInterrupt:
        pass
    finally:
        outside.terminate()
        server.terminate()
        if saved:
            with transaction() as db:
                if field_links.address(db) == saved:
                    field_links.set_address(db, None, "")


if __name__ == "__main__":
    main()
