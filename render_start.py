"""Run one FieldLedger instance against the Render persistent disk."""
import os
from pathlib import Path


def main():
    root = Path("/var/lib/fieldledger")
    if not root.is_mount() or not os.access(root, os.W_OK):
        raise SystemExit("A writable persistent disk must be mounted at /var/lib/fieldledger.")
    os.environ["FIELDLEDGER_DATA"] = str(root)
    os.environ["FIELDLEDGER_HTTPS"] = "1"
    from private_server import hostname, create_owner
    from database import init, connect
    os.environ["FIELDLEDGER_HOST"] = hostname(os.environ["RENDER_EXTERNAL_HOSTNAME"])
    if (root / ".single-checker-test").exists():
        raise SystemExit("Test overrides are disabled on hosted workspaces.")
    initial = os.environ.pop("INITIAL_OWNER_PASSWORD", "")
    if not (root / "accounts.sqlite3").exists() and not initial:
        raise SystemExit("No workspace found. Restore the disk or configure first startup.")
    init()
    with connect() as db:
        empty = not db.execute("SELECT 1 FROM account").fetchone()
    if empty:
        if len(initial) < 16 or initial == "demo-only-password":
            raise SystemExit("Set a unique initial owner password of at least 16 characters.")
        create_owner("Workspace owner", "signatory", initial)
    del initial
    import uvicorn
    uvicorn.run("server:app", host="0.0.0.0", port=int(os.environ["PORT"]),
                workers=1, access_log=False, proxy_headers=False)


if __name__ == "__main__":
    main()
