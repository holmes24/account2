"""Start one private FieldLedger behind a local HTTPS reverse proxy."""
import argparse
import os
import re
from getpass import getpass

from database import DATA, init, transaction, insert, audit, password_hash, clean


def hostname(value):
    name = value.strip().lower()
    if len(name) > 253 or "." not in name or not all(
        re.fullmatch(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?", label)
        for label in name.split(".")
    ):
        raise ValueError("Set FIELDLEDGER_HOST to the full private DNS name without https:// or a port.")
    return name


def create_owner(name, login, password):
    name, login = clean(name), clean(login, 80)
    if not name or not login:
        raise ValueError("Enter your name and login.")
    with transaction() as db:
        if db.execute("SELECT 1 FROM account").fetchone():
            raise ValueError("A login already exists. Use your existing account.")
        person = insert(db, "person", name=name, role="Signatory", pcs=None, ulb="")
        insert(db, "account", person=person, login=login, password=password_hash(password))
        audit(db, person, "Opened workspace", "person", person)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--create-owner", action="store_true")
    parser.add_argument("--container", action="store_true")
    args = parser.parse_args()
    if (DATA / ".single-checker-test").exists():
        raise ValueError("Disable the single-checker test override before sharing this workspace.")
    os.environ["FIELDLEDGER_HOST"] = hostname(os.getenv("FIELDLEDGER_HOST", ""))
    os.environ["FIELDLEDGER_HTTPS"] = "1"
    if args.create_owner:
        name, login = input("Signatory name: "), input("Login: ")
        password = getpass("Password (10 to 256 characters): ")
        if password != getpass("Confirm password: "):
            raise ValueError("Passwords differ.")
        init()
        create_owner(name, login, password)
        print("Owner created. Start the private server.")
        return

    if not (DATA / "accounts.sqlite3").is_file():
        raise ValueError("No database. Check FIELDLEDGER_DATA or run with --create-owner for a new workspace.")
    from database import connect
    with connect() as db:
        if not db.execute("SELECT 1 FROM account").fetchone():
            raise ValueError("Run with --create-owner before starting this server.")
    import uvicorn
    uvicorn.run("server:app", host="0.0.0.0" if args.container else "127.0.0.1",
                port=8000, workers=1, access_log=False, proxy_headers=False)


if __name__ == "__main__":
    try:
        main()
    except ValueError as e:
        raise SystemExit(str(e)) from None
