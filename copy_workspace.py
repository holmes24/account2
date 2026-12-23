"""Offline, verified migration of a trusted FieldLedger data folder to a new location."""
import argparse
import hashlib
import re
import shutil
import sqlite3
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory


def copy_workspace(source, destination):
    source, destination = Path(source).resolve(), Path(destination).absolute()
    if destination.exists() or destination.is_symlink() or destination.resolve().is_relative_to(source):
        raise ValueError("Choose a new folder outside the source. Existing data cannot be overwritten.")
    db_path = source / "accounts.sqlite3"
    if not db_path.is_file() or not (source / "files").is_dir():
        raise ValueError("Select the data folder containing accounts.sqlite3 and files.")
    destination.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=destination.parent) as temp:
        stage = Path(temp) / "data"
        files = stage / "files"
        files.mkdir(parents=True)
        target = stage / db_path.name
        with closing(sqlite3.connect(db_path.as_uri() + "?mode=ro", uri=True)) as original, \
                closing(sqlite3.connect(target)) as db:
            original.backup(db)
            tables = {t for t, in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
            if not {"account", "session", "document", "person", "audit"} <= tables:
                raise ValueError("This database does not look like FieldLedger.")
            if db.execute("PRAGMA integrity_check").fetchone() != ("ok",) or db.execute("PRAGMA foreign_key_check").fetchone():
                raise ValueError("Database consistency check failed. Investigate before migrating.")
            digests = set()
            for table in ("document", "fs_upload", "fs_bill", "fs_form_photo"):
                if table in tables:
                    digests.update(d for d, in db.execute(f"SELECT DISTINCT digest FROM {table}"))
            with db:
                db.execute("DELETE FROM session")
                if "fs_link" in tables:
                    db.execute("DELETE FROM fs_link")
                if "fs_link_setting" in tables:
                    db.execute("DELETE FROM fs_link_setting WHERE key='address'")
        for digest in digests:
            if not re.fullmatch("[a-f0-9]{64}", str(digest)):
                raise ValueError("An attachment reference is invalid.")
            src = source / "files" / digest
            if src.is_symlink() or not src.is_file():
                raise ValueError(f"Missing or linked file {digest}. Check the source workspace.")
            path = files / digest
            shutil.copyfile(src, path)
            with path.open("rb") as f:
                if hashlib.file_digest(f, "sha256").hexdigest() != digest:
                    raise ValueError(f"Attachment check failed for {digest}.")
        if destination.exists():
            raise ValueError("Destination already exists.")
        stage.rename(destination)
    return len(digests)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__ + " Stop both FieldLedger servers first.")
    parser.add_argument("source", type=Path)
    parser.add_argument("destination", type=Path)
    args = parser.parse_args()
    try:
        count = copy_workspace(args.source, args.destination)
    except (ValueError, sqlite3.Error, OSError) as error:
        raise SystemExit(str(error)) from None
    print(f"Copied database and verified {count} files. Protect this private folder.")
    print("Sign in again, reconnect integrations and issue new supervisor links.")
