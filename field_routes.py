"""Web addresses for the supervisor links (field_links.py).

build_public_router: the supervisor's own phone page. Every address carries the private token; the workspace sign-in
is never used. field_server.py serves only these addresses, so the rest of FieldLedger stays on this computer.
build_router: what Accounts use, behind the normal sign-in.
"""
from decimal import Decimal
from pathlib import Path

from fastapi import APIRouter, Depends, File, Form, UploadFile
from fastapi.responses import FileResponse, JSONResponse
from starlette.concurrency import run_in_threadpool

import field_links as fl
import supervisor_bills as sb
import supervisor_expenses as se
from database import BASE, connect, day, require, transaction


def build_public_router():
    r = APIRouter()

    def page(name):
        return FileResponse(BASE / "static" / name, headers={"Cache-Control": "no-cache"})

    def act(token, fn):
        try:
            with transaction() as db:
                u, sup = fl.visitor(db, token)
                return fn(db, u, sup)
        except PermissionError as e:
            return JSONResponse({"detail": str(e), "link": "off"}, status_code=403)

    async def picture(token, file):
        """(refusal, name, photo). A wrong link is refused before its photo is read."""
        bad = await run_in_threadpool(act, token, lambda db, u, sup: None)
        if bad is not None:
            return bad, "", b""
        return None, *await run_in_threadpool(fl.photo, file.filename, await file.read(fl.MAX_PHOTO + 1))

    @r.get("/f/app.js")
    def script():
        return page("field.js")

    @r.get("/f/app.css")
    def style():
        return page("field.css")

    @r.get("/f/{token}")
    def field_page(token: str):
        return page("field.html")

    @r.get("/f/{token}/api/home")
    def field_home(token: str):
        def go(db, u, sup):
            fl.opened(db, sup)
            return fl.home(db, u, sup)
        return act(token, go)

    @r.get("/f/{token}/api/ulbs")
    def field_ulbs(token: str):
        return act(token, lambda db, u, sup: {"items": fl.ulb_names(db)})

    @r.post("/f/{token}/api/forms")
    def field_start(token: str, p: dict):
        return act(token, lambda db, u, sup: fl.start_form(db, u, sup, p))

    @r.get("/f/{token}/api/forms/{fid}")
    def field_form(token: str, fid: int):
        return act(token, lambda db, u, sup: fl.get_form(db, u, sup, fid))

    @r.post("/f/{token}/api/forms/{fid}")
    def field_save(token: str, fid: int, p: dict):
        return act(token, lambda db, u, sup: fl.save_form(db, u, sup, fid, p))

    @r.post("/f/{token}/api/forms/{fid}/send")
    def field_send(token: str, fid: int, p: dict):
        return act(token, lambda db, u, sup: fl.send_form(db, u, sup, fid, p))

    @r.post("/f/{token}/api/forms/{fid}/reopen")
    def field_reopen(token: str, fid: int):
        return act(token, lambda db, u, sup: fl.reopen_form(db, u, sup, fid))

    @r.post("/f/{token}/api/forms/{fid}/delete")
    def field_delete(token: str, fid: int):
        return act(token, lambda db, u, sup: fl.delete_form(db, u, sup, fid))

    @r.post("/f/{token}/api/forms/{fid}/bill/{bid}")
    def reuse(token: str, fid: int, bid: int):
        return act(token, lambda db, u, sup: fl.reuse_bill(db, sup, fid, bid))

    @r.post("/f/{token}/api/photos")
    async def field_photo(token: str, form: int = Form(...), file: UploadFile = File(...)):
        bad, name, raw = await picture(token, file)
        return bad or await run_in_threadpool(act, token, lambda db, u, sup: fl.add_photo(db, u, sup, form, name, raw))

    @r.get("/f/{token}/api/photos/{pid}")
    def field_photo_file(token: str, pid: int):
        found = act(token, lambda db, u, sup: fl.photo_file(db, pid, sup))
        return found if isinstance(found, JSONResponse) else FileResponse(found[0], filename=found[1], content_disposition_type="inline")

    @r.post("/f/{token}/api/bills")
    async def field_bill(token: str, line: int = Form(0), file: UploadFile = File(...)):
        bad, name, raw = await picture(token, file)
        if bad:
            return bad
        if line:
            return await run_in_threadpool(act, token, lambda db, u, sup: fl.late_bill(db, u, sup, line, name, raw))
        if await run_in_threadpool(act, token, lambda db, u, sup: fl.have_bill(db, sup, raw)):
            return dict(duplicate=True, added=None)
        text = await run_in_threadpool(sb.read_text, raw, Path(name).suffix)  # Slow, so it runs before the database is held.

        def go(db, u, sup):
            fl.room(db, sup)
            x = sb.upload(db, u, sup["id"], name, raw, auto=True, text=text)
            added = x.get("added")
            return dict(duplicate=x["duplicate"], added=added and {k: added[k] for k in ("date", "category", "amount")})
        return await run_in_threadpool(act, token, go)

    @r.post("/f/{token}/api/qr")
    async def field_qr(token: str, date: str = Form(...), amount: str = Form(""), note: str = Form(""), key: str = Form(...), file: UploadFile = File(...)):
        import qr_inbox
        bad, name, raw = await picture(token, file)
        if bad:
            return bad
        require(not name.endswith(".pdf"), "Send a photo or screenshot of the QR.")
        require(day(date) <= fl.today().isoformat(), "Choose today or an earlier date.")
        asked = f"Supervisor asks for ₹{se._inr(Decimal(qr_inbox.rupees(qr_inbox.paise(amount))))}" if amount.strip() else ""
        words = " · ".join(x for x in (asked, fl._text(note, 200)) if x)
        image = await run_in_threadpool(qr_inbox.read_image, raw)

        def go(db, u, sup):
            fl.room(db, sup)
            x = qr_inbox.upload(db, u, sup["id"], "", date, key, image)
            db.execute("UPDATE fs_qr_upload SET note=? WHERE id=?", (words, x["id"]))
            return dict(id=x["id"], merchant=x.get("merchant") or "")
        return await run_in_threadpool(act, token, go)

    @r.post("/f/{token}/api/paper")
    async def field_paper(token: str, kind: str = Form(...), period_start: str = Form(...), period_end: str = Form(...), ulb: str = Form(""),
                          file: UploadFile = File(...)):
        if str(file.filename or "").lower().endswith(".xlsx"):
            from zipfile import BadZipFile
            from intake import safe_archive
            bad = await run_in_threadpool(act, token, lambda db, u, sup: None)
            if bad is not None:
                return bad
            name, raw = fl._text(Path(file.filename.replace("\\", "/")).name, 120), await file.read(fl.MAX_EXCEL + 1)
            require(0 < len(raw) <= fl.MAX_EXCEL, "The Excel file must be under 10 MB.")
            try:
                safe_archive(raw).close()
            except BadZipFile:
                raise ValueError("This Excel file could not be opened. Save it again and send it.")
            name = name if name.lower().endswith(".xlsx") else "sheet.xlsx"
        else:
            bad, name, raw = await picture(token, file)
            if bad:
                return bad
        p = dict(kind=kind, period_start=period_start, period_end=period_end, ulb=ulb)
        text = ""
        if kind == "expense" and not name.endswith(".xlsx"):
            text = await run_in_threadpool(sb.read_text, raw, Path(name).suffix)
        return await run_in_threadpool(act, token, lambda db, u, sup: fl.send_paper(db, u, sup, p, name, raw, sheet_text=text))

    return r


def build_router(user):
    r = APIRouter(prefix="/api")

    @r.get("/supervisor-links")
    def link_list(u=Depends(user)):
        with connect() as db:
            return fl.links(db, u)

    @r.post("/supervisor-links/webhook/secret")
    def set_webhook(p: dict, u=Depends(user)):
        import field_interakt
        with transaction() as db:
            return field_interakt.configure(db, u, p.get("secret"))

    @r.post("/supervisor-links/interakt/{sid}")
    def set_sender(sid: int, p: dict, u=Depends(user)):
        import field_interakt
        with transaction() as db:
            return field_interakt.bind(db, u, sid, p.get("phone"))

    @r.post("/supervisor-links/import/{sid}")
    def manual_import(sid: int, file: UploadFile = File(...), caption: str = Form(""), u=Depends(user)):
        import field_interakt as wa
        import hashlib
        se.writer(u)
        with connect() as db:
            try:
                _, sup = wa.identity(db, sid)
            except PermissionError:
                raise ValueError("Link this supervisor's WhatsApp number first.")
            fl.room(db, sup)
        raw = file.file.read(fl.MAX_PHOTO + 1)
        require(len(raw) <= fl.MAX_PHOTO, "File too large.")
        media = wa.prepare(raw, caption)
        when = fl.today().isoformat()
        key = hashlib.sha256(f"local/{sid}/{when}".encode()+raw).hexdigest()
        with transaction() as db:
            return dict(result=wa.by_hand(db, u, sid, key, caption, when, raw, media))

    @r.get("/whatsapp-inbox")
    def whatsapp_inbox(u=Depends(user)):
        import field_interakt
        with connect() as db:
            return field_interakt.inbox(db, u)

    @r.get("/whatsapp-inbox/{jid}/file")
    def whatsapp_file(jid: int, u=Depends(user)):
        import field_interakt
        with connect() as db:
            path, name = field_interakt.job_file(db, u, jid)
        return FileResponse(path, filename=name, content_disposition_type="attachment" if name.endswith(".xlsx") else "inline")

    @r.post("/whatsapp-inbox/{jid}/move")
    def whatsapp_move(jid: int, p: dict, u=Depends(user)):
        import field_interakt
        return field_interakt.move(u, jid, p)

    @r.post("/whatsapp-inbox/reply-key")
    def whatsapp_reply_key(p: dict, u=Depends(user)):
        import field_interakt
        with transaction() as db:
            return field_interakt.set_reply_key(db, u, p.get("key"))

    @r.post("/whatsapp-inbox/attendance")
    def whatsapp_from_attendance(p: dict, u=Depends(user)):
        import field_attendance
        if p.get("stop"):
            with transaction() as db:
                return field_attendance.stop_reading(db, u)
        return field_attendance.sign_in(u, p)

    @r.post("/whatsapp-inbox/pass-on")
    def whatsapp_pass_on(p: dict, u=Depends(user)):
        import field_interakt
        with transaction() as db:
            return field_interakt.set_pass(db, u, p.get("address"))

    @r.post("/supervisor-links/address")
    def link_address(p: dict, u=Depends(user)):
        with transaction() as db:
            return fl.set_address(db, u, p.get("address"))

    @r.post("/supervisor-links/{sid}")
    def link_change(sid: int, p: dict, u=Depends(user)):
        with transaction() as db:
            return fl.change_link(db, u, sid, p.get("action"))

    @r.get("/supervisor-submissions/photo-sheet/{bid}")
    def read_photo(bid: int, again: bool = False, u=Depends(user)):
        return fl.read_photo_sheet(u, bid, again)

    @r.post("/supervisor-submissions/paper-expense")
    async def office_paper(supervisor: int = Form(...), period_start: str = Form(...), period_end: str = Form(...), file: UploadFile = File(...), u=Depends(user)):
        """Accounts add the photo of a hand-filled sheet that came on WhatsApp or on paper."""
        se.writer(u)
        name, raw = await run_in_threadpool(fl.photo, file.filename, await file.read(fl.MAX_PHOTO + 1))
        require(not name.endswith(".pdf"), "Upload a photo of the sheet (JPG or PNG).")

        def go():
            with transaction() as db:
                sup = se._supervisor(db, supervisor)
                return fl.send_paper(db, u, sup, dict(kind="expense", period_start=period_start, period_end=period_end), name, raw)
        return await run_in_threadpool(go)

    @r.post("/supervisor-submissions/photo-sheet/{bid}")
    def review_photo(bid: int, p: dict, u=Depends(user)):
        with transaction() as db:
            return fl.review_photo(db, u, bid, p)

    @r.get("/supervisor-submissions/wages")
    def wages(u=Depends(user)):
        with connect() as db:
            return fl.wage_inbox(db, u)

    @r.post("/supervisor-submissions/wages/{fid}/return")
    def wages_back(fid: int, p: dict, u=Depends(user)):
        with transaction() as db:
            return fl.return_wage(db, u, fid, p)

    @r.post("/supervisor-submissions/expenses/{uid}/return")
    def expenses_back(uid: int, p: dict, u=Depends(user)):
        with transaction() as db:
            return fl.return_expense(db, u, uid, p)

    @r.get("/supervisor-submissions/photos/{pid}")
    def submission_photo(pid: int, u=Depends(user)):
        se.reader(u)
        with connect() as db:
            path, name = fl.photo_file(db, pid)
        return FileResponse(path, filename=name, content_disposition_type="inline")

    return r
