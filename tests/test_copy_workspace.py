import hashlib
import sqlite3
from contextlib import closing

import pytest

from copy_workspace import copy_workspace


def test_verified_copy_with_wal_and_local_secrets(tmp_path):
    original = tmp_path / "original"
    dest = tmp_path / "private"
    (original / "files").mkdir(parents=True)
    (original / ".single-checker-test").touch()
    (original / "secrets").mkdir()
    (original / "secrets" / "scanify_token").write_text("fixture")
    raw = b"example receipt"
    digest = hashlib.sha256(raw).hexdigest()
    attachment = original / "files" / digest
    with closing(sqlite3.connect(original / "accounts.sqlite3")) as db:
        db.executescript("""
            PRAGMA journal_mode=WAL;
            CREATE TABLE account(login TEXT);
            CREATE TABLE person(id INTEGER);
            CREATE TABLE audit(event TEXT);
            CREATE TABLE session(token TEXT);
            CREATE TABLE fs_link(token TEXT);
            CREATE TABLE document(digest TEXT);
            INSERT INTO account VALUES('owner');
            INSERT INTO session VALUES('old');
            INSERT INTO fs_link VALUES('old');
        """)
        db.execute("INSERT INTO document VALUES(?)", (digest,))
        db.commit()
        with pytest.raises(ValueError, match="Missing"):
            copy_workspace(original, dest)
        attachment.write_bytes(b"damaged")
        with pytest.raises(ValueError, match="Attachment check failed"):
            copy_workspace(original, dest)
        assert not dest.exists()
        attachment.write_bytes(raw)
        assert copy_workspace(original, dest) == 1
        assert db.execute("SELECT * FROM session").fetchone() == ("old",)
        assert db.execute("SELECT * FROM fs_link").fetchone() == ("old",)
        with pytest.raises(ValueError, match="cannot be overwritten"):
            copy_workspace(original, dest)
    assert not (dest / "secrets").exists()
    assert not (dest / ".single-checker-test").exists()
    assert (dest / "files" / digest).read_bytes() == raw
    with closing(sqlite3.connect(dest / "accounts.sqlite3")) as copied:
        assert copied.execute("SELECT * FROM account").fetchone() == ("owner",)
        assert not copied.execute("SELECT * FROM session").fetchone()
        assert not copied.execute("SELECT * FROM fs_link").fetchone()
