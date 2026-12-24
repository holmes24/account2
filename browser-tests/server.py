"""Disposable browser workspace. Never reads the live FieldLedger database."""
import os
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

import uvicorn

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
with TemporaryDirectory(prefix="fieldledger-browser-") as root:
    os.environ["FIELDLEDGER_DATA"] = root
    os.environ.pop("SCANIFY_TOKEN", None)
    uvicorn.run("server:app", host="127.0.0.1", port=int(os.environ.get("FIELDLEDGER_TEST_PORT", "18784")))
