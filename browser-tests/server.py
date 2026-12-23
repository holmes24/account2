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
    import paper_sheet

    def scan(raw, ext):
        """The words of a small made-up sheet, so the screens can be tested without the photo reader."""
        import io
        shares = [0, *(share for _, share in paper_sheet.OLD)]
        put = lambda col, y, text: dict(text=text, confidence=.99, box=[int(1000 * shares[col]) + 4, y + 8, int(1000 * shares[col + 1]) - 4, y + 32])
        words = [put(i, 0, name) for i, (name, _) in enumerate(paper_sheet.OLD)]
        words += [put(0, 60, "02-3-26"), put(1, 60, "Local"), put(3, 60, "35"), put(9, 60, "60"), put(0, 110, "03-3-26"), put(1, 110, "Site"), put(3, 110, "10")]
        words += [put(0, 160, "TOTAL"), put(3, 160, "46"), put(9, 160, "60")]
        picture = io.BytesIO(); paper_sheet.photograph(raw, ext).resize((1000, 220)).save(picture, "JPEG")
        return picture.getvalue(), dict(width=1000, height=220, rows=[0, 60, 110, 160, 210], cols=[int(1000 * x) for x in shares], words=words)

    paper_sheet.scan = scan
    uvicorn.run("server:app", host="127.0.0.1", port=18784)
