"""Guided Windows startup. Never publish a site or modify an existing workspace."""
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
from contextlib import closing

from copy_workspace import copy_workspace


def launch():
    info = subprocess.run(["tailscale", "status", "--json"], capture_output=True, check=True)
    status = json.loads(info.stdout)
    host = status.get("Self", {}).get("DNSName", "").rstrip(".")
    if status.get("BackendState") != "Running" or not host:
        raise ValueError("Sign in to Tailscale and enable MagicDNS, then try again.")
    folder = Path(os.environ["LOCALAPPDATA"]) / "FieldLedger" / "private-data"
    env = dict(os.environ, FIELDLEDGER_DATA=str(folder), FIELDLEDGER_HOST=host)
    cmd = [sys.executable, "private_server.py"]
    print(f"Private workspace: {folder}")
    if not (folder / "accounts.sqlite3").exists():
        if folder.exists():
            raise ValueError("The folder exists without a database. Check your backup before continuing.")
        print("Stop FieldLedger and supervisor links on the old computer first.")
        print("Enter the existing data folder path, or type NEW for an empty workspace.")
        source = input("Data folder: ").strip().strip('"')
        if not source:
            return 1
        if source != "NEW":
            count = copy_workspace(source, folder)
            print(f"Copied workspace and verified {count} attachments. Sign in again and issue new supervisor links.")
    database = folder / "accounts.sqlite3"
    needs_owner = not database.exists()
    if not needs_owner:
        with closing(sqlite3.connect(database.as_uri() + "?mode=ro", uri=True)) as db:
            needs_owner = not db.execute("SELECT 1 FROM account").fetchone()
    if needs_owner:
        result = subprocess.call(cmd + ["--create-owner"], env=env)
        if result:
            return result
    print(f"Open https://{host} after configuring Tailscale Serve as described in docs/PRIVATE_ACCESS.md.")
    print("Keep this window open and this computer awake. Press Ctrl+C to stop FieldLedger.", flush=True)
    return subprocess.call(cmd, env=env)


if __name__ == "__main__":
    try:
        sys.exit(launch())
    except FileNotFoundError as error:
        sys.exit(f"File or program missing. Check that Tailscale is installed and available on PATH. {error}")
    except (OSError, ValueError, sqlite3.Error, subprocess.CalledProcessError) as error:
        sys.exit(str(error))
