"""Runs the demo copy of FieldLedger: made-up names only, in its own folder and on its own address.

    .venv\\Scripts\\python.exe tools\\demo.py start     (Start demo.cmd)
    .venv\\Scripts\\python.exe tools\\demo.py reset     (Reset demo.cmd)

The real `data` folder is never opened. The demo opens at http://localhost:8785, a different address from
the real app (http://127.0.0.1:8784), so signing in to one does not sign you out of the other.
"""
import json
import os
import shutil
import subprocess
import sys
import threading
import time
import urllib.request
import webbrowser
from datetime import date
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent
OUT = HERE / "outputs"
DATA, FILES = OUT / "DemoDB", OUT / "Demo files"
MARK = "demo data - safe to reset.txt"
PORT = 8785
URL = f"http://localhost:{PORT}"


def running():
    """'demo' when the demo is already open, 'other' when another program uses the port."""
    import socket
    with socket.socket() as s:
        s.settimeout(1)
        if s.connect_ex(("127.0.0.1", PORT)):
            return ""
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{PORT}/api/session", timeout=5) as r:
            return "demo" if json.load(r).get("demo") else "other"
    except (OSError, ValueError):
        return "other"


def environment(folder):
    env = {k: v for k, v in os.environ.items() if not k.startswith(("SCANIFY_", "WA_", "FIELDLEDGER_"))}
    return dict(env, FIELDLEDGER_DATA=str(folder), FIELDLEDGER_DEMO="1", FIELDLEDGER_DEMO_FILES=str(FILES), PYTHONUTF8="1")


def clear(folder):
    """Remove a demo folder this script made. Anything without the demo mark is left alone."""
    if not folder.exists():
        return
    if not (folder / MARK).is_file():
        sys.exit(f"{folder} was not made by the demo, so it was left as it is. Rename it and try again.")
    shutil.rmtree(folder)


def fill():
    """Make the sample data in a side folder first, so a stopped run never leaves a half-filled demo."""
    print("\n  Making the demo data. This takes about 20 seconds.\n", flush=True)
    new = OUT / "DemoDB-new"
    clear(new)
    new.mkdir(parents=True)
    (new / MARK).write_text(date.today().isoformat(), encoding="utf-8")
    if subprocess.run([sys.executable, "-B", str(HERE / "tools" / "seed_demo.py")], cwd=HERE, env=environment(new)).returncode:
        sys.exit("The demo data could not be made. See the message above.")
    clear(DATA)
    for _ in range(10):
        try:
            new.rename(DATA)
            return
        except PermissionError:  # antivirus can hold a new file for a moment
            time.sleep(1)
    sys.exit("The demo folder is in use. Close the other demo window and try again.")


def start():
    state = running()
    if state == "demo":
        print("\n  The demo is already open in another window. Opening the browser.")
        webbrowser.open(URL)
        return
    if state:
        sys.exit(f"Another program is using port {PORT}. Close it and try again.")
    if not (DATA / "accounts.sqlite3").is_file():
        fill()
    made = DATA / MARK
    old = (date.today() - date.fromisoformat(made.read_text(encoding="utf-8").strip())).days if made.is_file() else 0
    print(f"\n  FieldLedger DEMO: made-up names only. Your real data is not used.\n\n  Address:  {URL}\n  Logins:   signatory, accounts, pc"
          f"\n  Password: written in {FILES / 'Demo logins.txt'}\n\n  Keep this window open during the demo. Close it to stop.\n")
    if old > 3:
        print(f"  The sample dates are {old} days old. Close this window and run \"Reset demo.cmd\" for fresh dates.\n")
    threading.Timer(4, webbrowser.open, (URL,)).start()
    try:
        subprocess.run([sys.executable, "-B", "-m", "uvicorn", "server:app", "--host", "127.0.0.1", "--port", str(PORT), "--no-access-log"],
                       cwd=HERE, env=environment(DATA))
    except KeyboardInterrupt:
        pass


def reset():
    if running():
        sys.exit("Close the black demo window first, then run this again.")
    fill()
    print("\n  The demo is fresh again. Open it with \"Start demo.cmd\".\n")


if __name__ == "__main__":
    {"start": start, "reset": reset}.get(sys.argv[1] if len(sys.argv) > 1 else "start", start)()
