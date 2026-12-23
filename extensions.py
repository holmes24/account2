"""API routes for Scanify integration, wage comparison, policies, registers and audit.

Every route enforces its role checks in the backend module it calls.
"""
from fastapi import APIRouter, Depends, File, Form, UploadFile
from fastapi.responses import Response

from database import connect, transaction

XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


def _file(raw, name, mime=XLSX):
    return Response(raw, media_type=mime, headers={"Content-Disposition": f'attachment; filename="{name}"'})


def build_router(user):
    import scanify
    from accounts import finance, sign
    r = APIRouter(prefix="/api")
    import expense_audit

    @r.get("/expense-audit")
    def audit_sheets(u=Depends(user)):
        with connect() as db:
            return expense_audit.listing(db, u)

    @r.get("/expense-audit/{cid}")
    def audit_sheet(cid: int, u=Depends(user)):
        with connect() as db:
            return expense_audit.detail(db, u, cid)

    @r.post("/expense-audit/{cid}/budget")
    def expense_budget(cid: int, p: dict, u=Depends(user)):
        with transaction() as db:
            expense_audit.save_budget(db, u, cid, p)
        return {"ok": True}

    @r.post("/expense-audit/{cid}/lines/{lid}")
    def audit_expense_line(cid: int, lid: int, p: dict, preview: bool=False, u=Depends(user)):
        with transaction() as db:
            return expense_audit.review_line(db, u, cid, lid, p, preview)

    @r.get("/expense-audit/{cid}/evidence/{did}")
    def expense_evidence(cid: int, did: int, u=Depends(user)):
        from database import DATA
        from fastapi.responses import FileResponse
        expense_audit.reviewer(u)
        with connect() as db:
            expense_audit.sheet(db, cid)
            doc = expense_audit.evidence(db, cid, did)
        return FileResponse(DATA/"files"/doc["digest"], filename=doc["name"])

    @r.post("/expense-audit/{cid}/evidence")
    async def attach_audit_evidence(cid: int, version: int=Form(...), file: UploadFile=File(...), u=Depends(user)):
        from intake import MAX_BYTES, enqueue
        expense_audit.reviewer(u)
        raw = await file.read(MAX_BYTES+1)
        with transaction() as db:
            expense_audit.editable(db, u, cid, {"version": version})
            did, _ = enqueue(db, file.filename or "evidence", raw, u["id"], "Expense audit")
            db.execute("INSERT OR IGNORE INTO evidence VALUES(?,?)", (cid, did))
            expense_audit.record_change(db, u, cid, "Attached expense audit evidence", f"Document {did}")
        return {"id": did}

    # ---------------- Integrations ----------------
    @r.get("/integrations/scanify")
    def scanify_status(u=Depends(user)):
        finance(u)
        with connect() as db:
            data = scanify.status(db)
            data["jobs"] = scanify.list_jobs(db, 20)
            data["tests"] = [dict(x) for x in db.execute("SELECT t.ok,t.http_status,t.message,t.tested,p.name tested_by FROM integration_test t LEFT JOIN person p ON p.id=t.tested_by WHERE provider='scanify' ORDER BY t.id DESC LIMIT 10")]
            return data

    @r.post("/integrations/scanify/settings")
    def scanify_settings(p: dict, u=Depends(user)):
        with transaction() as db:
            return scanify.save_settings(db, u, p)

    @r.post("/integrations/scanify/token")
    def scanify_token(p: dict, u=Depends(user)):
        with transaction() as db:
            scanify.store_token(db, u, p.get("token", ""))
        return {"ok": True}

    @r.post("/integrations/scanify/test")
    def scanify_test(u=Depends(user)):
        with transaction() as db:
            return scanify.test_connection(db, u)

    # ---------------- Scanify data ----------------
    @r.get("/scanify/ulbs")
    def scanify_ulbs(search: str = "", relevant: str = "", u=Depends(user)):
        finance(u)
        with connect() as db:
            return scanify.list_ulbs(db, search, relevant)

    @r.post("/scanify/ulbs/{app_id}")
    def scanify_ulb_update(app_id: str, p: dict, u=Depends(user)):
        with transaction() as db:
            return {"app_id": scanify.update_ulb(db, u, app_id, p)}

    @r.get("/scanify/employees")
    def scanify_employees(app_id: str, search: str = "", u=Depends(user)):
        finance(u)
        with connect() as db:
            return scanify.list_employees(db, app_id, search)

    @r.post("/scanify/engagement")
    def scanify_engagement(p: dict, u=Depends(user)):
        with transaction() as db:
            scanify.set_engagement(db, u, p["app_id"], p["employee_key"], p["engagement"])
        return {"saved": True}

    @r.post("/scanify/jobs")
    def scanify_job(p: dict, u=Depends(user)):
        with transaction() as db:
            return {"id": scanify.create_job(db, u, p)}

    @r.get("/scanify/jobs")
    def scanify_jobs(u=Depends(user)):
        finance(u)
        with connect() as db:
            return scanify.list_jobs(db)

    @r.get("/scanify/jobs/{jid}")
    def scanify_job_detail(jid: int, u=Depends(user)):
        finance(u)
        with connect() as db:
            from database import one
            return one(db, "SELECT * FROM scanify_job WHERE id=?", (jid,))

    @r.post("/scanify/jobs/{jid}/retry")
    def scanify_retry(jid: int, u=Depends(user)):
        with transaction() as db:
            return {"id": scanify.retry_job(db, u, jid)}

    @r.get("/scanify/snapshots")
    def scanify_snapshots(kind: str = "", app_id: str = "", u=Depends(user)):
        finance(u)
        with connect() as db:
            return scanify.list_snapshots(db, kind, app_id)

    @r.get("/scanify/snapshots/{sid}")
    def scanify_snapshot(sid: int, u=Depends(user)):
        finance(u)
        with connect() as db:
            return scanify.snapshot_detail(db, sid)

    @r.get("/scanify/snapshots/{sid}/xlsx")
    def scanify_snapshot_xlsx(sid: int, u=Depends(user)):
        finance(u)
        with connect() as db:
            raw = scanify.snapshot_xlsx(db, sid)
        return _file(raw, f"Scanify-snapshot-{sid}.xlsx")

    @r.post("/scanify/snapshots/{sid}/xlsx")
    def scanify_staff_xlsx(sid: int, staff: dict[str, str], u=Depends(user)):
        finance(u)
        with connect() as db:
            raw = scanify.snapshot_xlsx(db, sid, staff)
        return _file(raw, f"Scanify-snapshot-{sid}.xlsx")

    @r.post("/scanify/import")
    def scanify_import(p: dict, u=Depends(user)):
        with transaction() as db:
            return scanify.import_file(db, u, p)

    @r.get("/scanify/mappings")
    def scanify_mappings(u=Depends(user)):
        finance(u)
        with connect() as db:
            return {"mappings": scanify.mappings(db), "active": scanify.active_mapping(db), "fields": list(scanify.COUNT_FIELDS),
                    "workbook_m": "Accounts workbook: M = Street + Slum + CT/PT/U (kept separately for workbook comparisons)"}

    @r.get("/scanify/identities")
    def scanify_identities(app_id: str = "", qr_emp_id: str = "", u=Depends(user)):
        finance(u)
        with connect() as db:
            return scanify.identities(db, app_id, qr_emp_id)

    @r.post("/scanify/identities")
    def scanify_identity_new(p: dict, u=Depends(user)):
        with transaction() as db:
            return {"id": scanify.propose_identity(db, u, p)}

    @r.post("/scanify/identities/{iid}")
    def scanify_identity_decide(iid: int, p: dict, u=Depends(user)):
        with transaction() as db:
            return {"id": scanify.decide_identity(db, u, iid, p)}

    # ---------------- Wage comparison ----------------
    import wage_comparisons as wc

    @r.get("/wage-comparisons/rates")
    def approved_rates(app_id: str, wage_type: str, start: str, u=Depends(user)):
        with connect() as db:
            return wc.rate_history(db, u, app_id, wage_type, start)

    @r.get("/wage-comparisons")
    def wc_list(status: str = "", ulb: str = "", u=Depends(user)):
        with connect() as db:
            return wc.listing(db, u, status, ulb)

    @r.post("/wage-comparisons/preview")
    def wc_preview(p: dict, u=Depends(user)):
        with connect() as db:
            return wc.preview(db, u, p)

    @r.post("/wage-comparisons")
    def wc_create(p: dict, u=Depends(user)):
        with transaction() as db:
            return {"id": wc.create(db, u, p)}

    @r.get("/wage-comparisons/{cid}")
    def wc_get(cid: int, u=Depends(user)):
        with connect() as db:
            return wc.get(db, u, cid)

    @r.post("/wage-comparisons/{cid}")
    def wc_update(cid: int, p: dict, u=Depends(user)):
        with transaction() as db:
            return {"id": wc.update(db, u, cid, p)}

    @r.post("/wage-comparisons/{cid}/action")
    def wc_action(cid: int, p: dict, u=Depends(user)):
        with transaction() as db:
            return {"id": wc.action(db, u, cid, p)}

    @r.post("/wage-comparisons/{cid}/claims")
    def wc_claims(cid: int, p: dict, u=Depends(user)):
        with transaction() as db:
            return wc.create_claims(db, u, cid, p)

    @r.get("/wage-comparisons/{cid}/xlsx")
    def wc_xlsx(cid: int, u=Depends(user)):
        with connect() as db:
            raw, c = wc.xlsx(db, u, cid)
        return _file(raw, f"Wage-comparison-WC{cid:05d}.xlsx")

    @r.get("/wage-comparisons/{cid}/pdf")
    def wc_pdf(cid: int, u=Depends(user)):
        with connect() as db:
            raw, c = wc.pdf(db, u, cid)
        return _file(raw, f"Wage-comparison-WC{cid:05d}.pdf", "application/pdf")

    # ---------------- Field supervisor expenses (entered by hand) ----------------
    import supervisor_expenses as se

    import supervisor_qr as qr

    import qr_inbox as inbox

    @r.get("/qr-inbox")
    def inbox_list(start:str="", end:str="", search:str="", status:str="", page:int=0,
                   supervisor:int=0, ulb:str="", category:str="", scoped:bool=False, u=Depends(user)):
        with connect() as db:
            return inbox.listing(db,u,start,end,search,status,page,supervisor,ulb,category,scoped)

    @r.get("/expense-exceptions")
    def expense_exceptions(u=Depends(user)):
        se.writer(u)
        import field_links as fl
        with connect() as db:
            return dict(db.execute(f"""SELECT
                (SELECT count(*) FROM fs_bill WHERE status='To check') bills,
                (SELECT count(*) FROM fs_upload WHERE status='Open') comparisons,
                {fl.waiting_wages(db)} wages,
                (SELECT count(*) FROM fs_qr_upload WHERE dismissed IS NULL AND paid IS NULL) pending,
                (SELECT count(*) FROM fs_qr_upload q WHERE dismissed IS NULL AND {inbox.AVAILABLE}>0) unmatched,
                (SELECT count(*) FROM fs_adjust h JOIN fs_expense_sheet e ON e.id=h.sheet
                 WHERE e.status IN ('Submitted','Approved') AND h.kind='hold'
                 AND round(100*h.amount)>coalesce((SELECT sum(round(100*r.amount)) FROM fs_adjust r
                     WHERE r.kind='release' AND r.hold_ref=h.id),0)) holds""").fetchone())

    @r.get("/qr-inbox/categories")
    def inbox_categories(u=Depends(user)):
        return se.CATEGORIES

    @r.post("/qr-inbox")
    async def inbox_upload(file:UploadFile=File(...), supervisor:int=Form(0), category:str=Form(""),
                           date:str=Form(...), token:str=Form(...), u=Depends(user)):
        from starlette.concurrency import run_in_threadpool
        with connect() as db:
            se.submission_owner(db,u,supervisor)
        image = await run_in_threadpool(inbox.read_image, await file.read(inbox.MAX_BYTES+1))
        with transaction() as db:
            return inbox.upload(db,u,supervisor,category,date,token,image)

    @r.get("/qr-inbox/{qid}/image")
    def inbox_image(qid:int, u=Depends(user)):
        se.reader(u)
        with connect() as db:
            from database import one
            data = one(db,"SELECT data FROM fs_qr_image WHERE upload=?", (qid,))["data"]
        return Response(data,media_type="image/png",headers={"Cache-Control":"private, no-store"})

    @r.post("/qr-inbox/confirm")
    def inbox_confirm(p:dict,u=Depends(user)):
        with transaction() as db:
            return inbox.confirm(db,u,p.get("items"))

    @r.post("/qr-inbox/{qid}/dismiss")
    def inbox_dismiss(qid:int,p:dict,u=Depends(user)):
        from database import audit,clean,require
        se.writer(u)
        reason = clean(p.get("reason"),250)
        require(reason,"Enter a reason.")
        with transaction() as db:
            result=db.execute("UPDATE fs_qr_upload SET dismissed=? WHERE id=? AND paid IS NULL AND dismissed IS NULL",(reason,qid))
            require(result.rowcount==1,"Only pending QR uploads can be dismissed.")
            audit(db,u["id"],"QR upload dismissed","fs_qr_upload",qid,reason)
            return {"id":qid}

    @r.get("/supervisor-expenses/qr")
    def qr_list(u=Depends(user)):
        with connect() as db:
            return qr.entries(db, u)

    @r.post("/supervisor-expenses/qr")
    def qr_save(p: dict, u=Depends(user)):
        with transaction() as db:
            return qr.save(db, u, p)

    @r.post("/supervisor-expenses/qr/{qid}/undo")
    def qr_undo(qid: int, u=Depends(user)):
        with transaction() as db:
            return qr.undo(db, u, qid)

    @r.get("/supervisor-expenses/options")
    def fs_options(u=Depends(user)):
        with connect() as db:
            return se.pick_lists(db, u)

    @r.get("/supervisor-expenses/supervisors")
    def fs_supervisors(archived: bool = False, u=Depends(user)):
        with connect() as db:
            return {"items": se.supervisors(db, u, archived)}

    @r.post("/supervisor-expenses/supervisors")
    def fs_new_supervisor(p: dict, u=Depends(user)):
        with transaction() as db:
            sid = se.create_supervisor(db, u, p)
            s = db.execute("SELECT code,person FROM fs_supervisor WHERE id=?", (sid,)).fetchone()
            return {"id": sid, "person": s["person"], "code": s["code"]}

    @r.post("/supervisor-expenses/resolve")
    def fs_resolve(p: dict, u=Depends(user)):
        with transaction() as db:
            return se.resolve(db, u, p)

    @r.get("/supervisor-expenses/pcs")
    def fs_pcs(archived: bool = False, u=Depends(user)):
        with connect() as db:
            return {"items": se.pcs(db, u, archived)}

    @r.post("/supervisor-expenses/pcs")
    def fs_new_pc(p: dict, u=Depends(user)):
        with transaction() as db:
            return se.create_pc(db, u, p)

    @r.post("/supervisor-expenses/pcs/{pid}")
    def fs_edit_pc(pid: int, p: dict, u=Depends(user)):
        with transaction() as db:
            return se.update_pc(db, u, pid, p)

    @r.post("/supervisor-expenses/supervisors/{sid}")
    def fs_edit_supervisor(sid: int, p: dict, u=Depends(user)):
        with transaction() as db:
            return {"id": se.update_supervisor(db, u, sid, p)}

    @r.get("/supervisor-expenses/find")
    def fs_find(supervisor: int, start: str, end: str, u=Depends(user)):
        from database import day
        with connect() as db:
            return {"sheet": se.find_sheet(db, u, supervisor, day(start), day(end)), "overlaps": se.overlapping(db, supervisor, day(start), day(end))}

    @r.get("/supervisor-expenses/uploads")
    def fs_uploads(sheet: int = 0, u=Depends(user)):
        with connect() as db:
            return {"items": se.uploads(db, u, sheet or None)}

    @r.post("/supervisor-expenses/uploads")
    async def fs_upload(supervisor: int = Form(...), period_start: str = Form(...), period_end: str = Form(...),
                        file: UploadFile = File(...), u=Depends(user)):
        from intake import MAX_BYTES
        raw = await file.read(MAX_BYTES + 1)
        from database import require
        require(len(raw) <= MAX_BYTES, "The file is too large.")
        with transaction() as db:
            return {"id": se.upload_sheet(db, u, supervisor, period_start, period_end, file.filename or "supervisor-sheet.xlsx", raw)}

    @r.get("/supervisor-expenses/uploads/{uid}")
    def fs_upload_detail(uid: int, u=Depends(user)):
        with connect() as db:
            return se.upload_detail(db, u, uid)

    @r.get("/supervisor-expenses/uploads/{uid}/file")
    def fs_upload_file(uid: int, u=Depends(user)):
        from fastapi.responses import FileResponse
        with connect() as db:
            path, name = se.upload_file(db, u, uid)
        return FileResponse(path, filename=name)

    @r.post("/supervisor-expenses/uploads/{uid}/decide")
    def fs_upload_decide(uid: int, p: dict, u=Depends(user)):
        with transaction() as db:
            return se.decide(db, u, uid, p)

    @r.post("/supervisor-expenses/uploads/{uid}/recompare")
    def fs_upload_recompare(uid: int, u=Depends(user)):
        with transaction() as db:
            return se.recompare(db, u, uid)

    # ---- Settlement: advances register, advance / company QR adjustments, last paid expense ----
    import supervisor_settlement as ss

    # ---------------- Bill photos sent by field supervisors ----------------
    import supervisor_bills as sb

    @r.get("/supervisor-expenses/bills")
    def fs_bills(supervisor: int = 0, status: str = "", u=Depends(user)):
        with connect() as db:
            return {"items": sb.listing(db, u, supervisor, status)}

    @r.post("/supervisor-expenses/bills")
    async def fs_bill_upload(supervisor: int = Form(...), draft: int = Form(0), auto: bool = Form(False), file: UploadFile = File(...), u=Depends(user)):
        raw = await file.read(sb.MAX_BYTES + 1)
        with transaction() as db:
            return sb.upload(db, u, supervisor, file.filename, raw, auto=auto, draft=draft)

    @r.get("/supervisor-expenses/bills/drafts")
    def fs_bill_drafts(supervisor: int, u=Depends(user)):
        with connect() as db:
            return {"items": sb.drafts(db, u, supervisor)}

    @r.get("/supervisor-expenses/bills/{bid}/file")
    def fs_bill_file(bid: int, u=Depends(user)):
        from fastapi.responses import FileResponse
        with connect() as db:
            path, name = sb.file(db, u, bid)
        return FileResponse(path, filename=name, content_disposition_type="inline")

    @r.post("/supervisor-expenses/bills/{bid}/add")
    def fs_bill_add(bid: int, p: dict, u=Depends(user)):
        with transaction() as db:
            return sb.add_to_sheet(db, u, bid, p)

    @r.post("/supervisor-expenses/bills/{bid}/attach")
    def fs_bill_attach(bid: int, p: dict, u=Depends(user)):
        with transaction() as db:
            return sb.attach(db, u, bid, p)

    @r.get("/supervisor-expenses/bills-awaited")
    def fs_bills_awaited(supervisor: int = 0, u=Depends(user)):
        with connect() as db:
            return {"items": se.awaited_bills(db, u, supervisor)}

    @r.post("/supervisor-expenses/lines/{lid}/bill")
    def fs_line_bill(lid: int, p: dict, u=Depends(user)):
        with transaction() as db:
            return se.bill_status(db, u, lid, p)

    @r.post("/supervisor-expenses/lines/{lid}/photo")
    async def fs_line_photo(lid: int, file: UploadFile = File(...), u=Depends(user)):
        raw = await file.read(sb.MAX_BYTES + 1)
        with transaction() as db:
            return sb.attach_to_line(db, u, lid, file.filename, raw)

    @r.get("/supervisor-expenses/statement/{sid}")
    def fs_statement(sid: int, u=Depends(user)):
        with connect() as db:
            return ss.statement(db, u, sid)

    @r.post("/supervisor-expenses/bills/{bid}/skip")
    def fs_bill_skip(bid: int, p: dict, u=Depends(user)):
        with transaction() as db:
            return sb.skip(db, u, bid, p)

    @r.post("/supervisor-expenses/bills/{bid}/reopen")
    def fs_bill_reopen(bid: int, u=Depends(user)):
        with transaction() as db:
            return sb.reopen(db, u, bid)

    @r.get("/supervisor-expenses/advances")
    def fs_advances(supervisor: int = 0, open: str = "", u=Depends(user)):
        with connect() as db:
            return {"items": ss.advances(db, u, supervisor or None, open == "1")}

    @r.post("/supervisor-expenses/advances")
    def fs_new_advance(p: dict, u=Depends(user)):
        with transaction() as db:
            return ss.add_advance(db, u, p)

    @r.post("/supervisor-expenses/advances/{aid}/cancel")
    def fs_cancel_advance(aid: int, p: dict, u=Depends(user)):
        with transaction() as db:
            return ss.cancel_advance(db, u, aid, p)

    @r.post("/supervisor-expenses/advances/{aid}/edit")
    def fs_edit_advance(aid: int, p: dict, u=Depends(user)):
        with transaction() as db:
            return ss.edit_advance(db, u, aid, p)

    @r.post("/supervisor-expenses/advances/{aid}/return")
    def fs_return_advance(aid: int, p: dict, u=Depends(user)):
        with transaction() as db:
            return ss.recover_advance(db, u, aid, p)

    @r.post("/supervisor-expenses/adjustments/{jid}/remove")
    def fs_remove_adjustment(jid: int, p: dict, u=Depends(user)):
        with transaction() as db:
            return ss.remove_adjustment(db, u, jid, p)

    @r.post("/supervisor-expenses/{sheet_id}/adjust")
    def fs_adjust(sheet_id: int, p: dict, u=Depends(user)):
        with transaction() as db:
            return ss.add_adjustment(db, u, sheet_id, p)

    @r.post("/supervisor-expenses/{sheet_id}/last-paid")
    def fs_last_paid(sheet_id: int, p: dict, u=Depends(user)):
        with transaction() as db:
            return ss.set_last_paid(db, u, sheet_id, p)

    @r.post("/supervisor-expenses/uploads/{uid}/settle")
    def fs_upload_settle(uid: int, p: dict, u=Depends(user)):
        with transaction() as db:
            return se.settle(db, u, uid, p)

    # ---- Approval and payment of supervisor sheets (same flow as wages) ----
    import supervisor_payments as sp

    @r.get("/supervisor-payments")
    def fs_pay_list(start: str = "", end: str = "", search: str = "", pc: str = "", reversed: str = "", mode: str = "", u=Depends(user)):
        with connect() as db:
            return sp.listing(db, u, start, end, search, pc, reversed == "1", mode)

    @r.get("/supervisor-payments/xlsx")
    def fs_pay_xlsx(start: str = "", end: str = "", search: str = "", pc: str = "", mode: str = "", u=Depends(user)):
        with connect() as db:
            raw = sp.xlsx(db, u, start=start, end=end, search=search, pc=pc, mode=mode)
        return _file(raw, "Paid-supervisor-expenses.xlsx")

    @r.get("/supervisor-payments/counts")
    def fs_pay_counts(u=Depends(user)):
        with connect() as db:
            return sp.counts(db, u)

    @r.post("/supervisor-payments")
    def fs_pay(p: dict, u=Depends(user)):
        with transaction() as db:
            return sp.mark_paid(db, u, p)

    @r.post("/supervisor-payments/import")
    def fs_pay_import(p: dict, u=Depends(user)):
        commit = bool(p.get("commit"))
        with (transaction() if commit else connect()) as db:
            return sp.import_preview(db, u, p.get("document"), p.get("paid_on") or "", p.get("paid_from") or "", commit, p.get("signed_sheet"))

    @r.get("/supervisor-payments/bank-sheet")
    def fs_period_sheet(start: str, end: str, paid_from: str = "", remark: str = "", rows: str = "unpaid", u=Depends(user)):
        with transaction() as db:
            raw = sp.period_sheet(db, u, start, end, paid_from, remark, rows != "all")
        return _file(raw, f"Supervisor-bank-payments-{start}-to-{end}.xlsx")

    @r.post("/supervisor-payments/{wid}/reverse")
    def fs_pay_reverse(wid: int, p: dict, u=Depends(user)):
        with transaction() as db:
            return {"id": sp.reverse(db, u, wid, p)}

    @r.post("/supervisor-expenses/cycle")
    def save_expense_cycle(p: dict, u=Depends(user)):
        with transaction() as db:
            se.writer(u)
            from database import audit
            scope = str(p.get("scope", ""))
            if scope.startswith("sup:"):
                se._supervisor(db, int(scope[4:]))
            elif not (scope == "accounts" or scope.startswith("ulb:") and scope[4:].strip()):
                raise ValueError("Choose a valid cycle scope.")
            old = db.execute("SELECT start,end FROM fs_cycle WHERE scope=?", (scope,)).fetchone()
            before = " to ".join(old) if old else "default"
            if p.get("reset") is True:
                db.execute("DELETE FROM fs_cycle WHERE scope=?", (scope,))
                after = "default"
            else:
                start, end = se._period(p)
                db.execute("INSERT INTO fs_cycle(scope,start,end) VALUES(?,?,?) ON CONFLICT(scope) DO UPDATE SET start=excluded.start,end=excluded.end", (scope,start,end))
                after = f"{start} to {end}"
            audit(db,u["id"],"Expense cycle changed","fs_cycle",None,f"{scope}: {before} -> {after}")
            return {"saved": True}

    @r.get("/supervisor-expenses")
    def fs_list(summary: bool = False, page: int = -1, archived: bool = False, search: str = "", pc: str = "", supervisor: str = "", ulb: str = "", start: str = "", end: str = "", u=Depends(user)):
        with connect() as db:
            if page != -1:
                return se.listing(db, u, search, pc, supervisor, ulb, start, end, page, archived)
            return {"items": se.listing(db, u, search, pc, supervisor, ulb, start, end, summary=summary)}

    @r.post("/supervisor-expenses")
    def fs_add_bill(p: dict, u=Depends(user)):
        with transaction() as db:
            return se.add_bill(db, u, p)

    @r.get("/supervisor-expenses/{sheet_id}")
    def fs_detail(sheet_id: int, u=Depends(user)):
        if u["role"] in ("Accounts", "Signatory"):
            # Opening a draft sheet takes off any advance given within its dates that is not on a sheet yet,
            # so advances never wait for a button (only writes when there is one to take off).
            with transaction() as db:
                row = db.execute("SELECT status FROM fs_expense_sheet WHERE id=?", (sheet_id,)).fetchone()
                if row and (row["status"] or "Draft") == "Draft":
                    ss.auto_adjust_period_advances(db, u, sheet_id)
        with connect() as db:
            return se.detail(db, u, sheet_id)

    @r.post("/supervisor-expenses/{sheet_id}")
    def fs_edit(sheet_id: int, p: dict, u=Depends(user)):
        with transaction() as db:
            return se.edit_sheet(db, u, sheet_id, p)

    @r.post("/supervisor-expenses/{sheet_id}/action")
    def fs_action(sheet_id: int, p: dict, u=Depends(user)):
        with transaction() as db:
            return sp.action(db, u, sheet_id, p)

    @r.post("/supervisor-expenses/{sheet_id}/bank")
    def fs_bank(sheet_id: int, p: dict, u=Depends(user)):
        with transaction() as db:
            return sp.set_bank(db, u, sheet_id, p)

    @r.get("/supervisor-expenses/{sheet_id}/bank-sheet")
    def fs_bank_sheet(sheet_id: int, paid_from: str = "", remark: str = "", u=Depends(user)):
        with transaction() as db:
            raw, name = sp.bank_sheet(db, u, sheet_id, paid_from, remark)
        return _file(raw, name)

    @r.post("/supervisor-expenses/{sheet_id}/merge")
    def fs_merge(sheet_id: int, p: dict, u=Depends(user)):
        with transaction() as db:
            return se.merge_sheets(db, u, sheet_id, p)

    @r.post("/supervisor-expenses/{sheet_id}/delete")
    def fs_delete(sheet_id: int, p: dict, u=Depends(user)):
        with transaction() as db:
            return se.delete_sheet(db, u, sheet_id, p)

    @r.get("/supervisor-expenses/{sheet_id}/xlsx")
    def fs_xlsx(sheet_id: int, u=Depends(user)):
        with connect() as db:
            raw, name = se.xlsx(db, u, sheet_id)
        return _file(raw, name)

    @r.get("/supervisor-expenses/{sheet_id}/print")
    def fs_print(sheet_id: int, u=Depends(user)):
        from fastapi.responses import HTMLResponse
        with connect() as db:
            return HTMLResponse(se.print_html(db, u, sheet_id))

    # ---------------- Bank details for wage payees ----------------
    import bank_details as bd

    @r.get("/bank-details")
    def bank_list(search: str = "", u=Depends(user)):
        with connect() as db:
            return {"items": bd.listing(db, u, search), "sources": bd.SOURCES, "relations": bd.RELATIONS}

    @r.get("/bank-details/employees")
    def bank_employees(source: str = "", ulb: str = "", search: str = "", u=Depends(user)):
        with connect() as db:
            return {"employees": bd.employees(db, u, source, ulb, search), "ulbs": bd.ulbs(db, u)}

    @r.get("/bank-details/suggest")
    def bank_suggest(name: str = "", code: str = "", u=Depends(user)):
        with connect() as db:
            return bd.suggestions(db, u, name, code)

    @r.post("/bank-details")
    def bank_new(p: dict, u=Depends(user)):
        with transaction() as db:
            return {"id": bd.create(db, u, p)}

    @r.post("/bank-details/{bid}")
    def bank_edit(bid: int, p: dict, u=Depends(user)):
        with transaction() as db:
            return {"id": bd.update(db, u, bid, p)}

    @r.post("/bank-details/{bid}/delete")
    def bank_delete(bid: int, u=Depends(user)):
        with transaction() as db:
            return bd.remove(db, u, bid)

    @r.post("/bank-details/{bid}/restore")
    def bank_restore(bid: int, u=Depends(user)):
        with transaction() as db:
            return {"id": bd.restore(db, u, bid)}

    @r.get("/wage-comparisons/{cid}/payees")
    def wc_payees(cid: int, u=Depends(user)):
        with connect() as db:
            return bd.payees(db, u, cid)

    @r.post("/wage-comparisons/payees/{pid}/bank")
    def wc_payee_bank(pid: int, p: dict, u=Depends(user)):
        with transaction() as db:
            return {"id": bd.assign_payee(db, u, pid, p)}

    @r.get("/wage-comparisons/{cid}/bank-sheet")
    def wc_bank_sheet(cid: int, paid_from: str = "", remark: str = "", u=Depends(user)):
        with transaction() as db:
            raw = bd.bank_sheet(db, u, cid, paid_from, remark)
        return _file(raw, f"Bank-payments-WC{cid:05d}.xlsx")

    @r.get("/bank-sheets")
    def period_bank_sheet(start: str, end: str, wage_type: str = "", paid_from: str = "", remark: str = "", rows: str = "unpaid", u=Depends(user)):
        with transaction() as db:
            raw = bd.period_sheet(db, u, start, end, wage_type, paid_from, remark, rows != "all")
        return _file(raw, f"Bank-payments-{start}-to-{end}.xlsx")

    # ---------------- Wage payments (marking approved wages paid) ----------------
    import wage_payments as wp

    @r.post("/wage-payments")
    def wage_pay(p: dict, u=Depends(user)):
        with transaction() as db:
            return wp.mark_paid(db, u, p)

    @r.post("/wage-payments/{wid}/reverse")
    def wage_pay_reverse(wid: int, p: dict, u=Depends(user)):
        with transaction() as db:
            return {"id": wp.reverse(db, u, wid, p)}

    @r.get("/wage-payments")
    def wage_pay_list(start: str = "", end: str = "", ulb: str = "", wage_type: str = "", search: str = "", reversed: str = "", u=Depends(user)):
        with connect() as db:
            return wp.listing(db, u, start, end, ulb, wage_type, search, reversed == "1", with_backdated=True)

    @r.get("/wage-payments/xlsx")
    def wage_pay_xlsx(start: str = "", end: str = "", ulb: str = "", wage_type: str = "", search: str = "", u=Depends(user)):
        with connect() as db:
            raw = wp.xlsx(db, u, start=start, end=end, ulb=ulb, wage_type=wage_type, search=search)
        return _file(raw, "Paid-wages.xlsx")

    @r.get("/wage-payments/status")
    def wage_pay_status(u=Depends(user)):
        with connect() as db:
            return wp.status_counts(db, u)

    @r.post("/wage-payments/import")
    def wage_pay_import(p: dict, u=Depends(user)):
        commit = bool(p.get("commit"))
        with (transaction() if commit else connect()) as db:
            return wp.import_preview(db, u, p.get("document"), p.get("paid_on") or "", p.get("paid_from") or "", commit)

    @r.post("/wage-comparisons/{cid}/pc-name")
    def wc_pc_name(cid: int, p: dict, u=Depends(user)):
        with transaction() as db:
            return {"id": bd.set_pc_name(db, u, cid, p)}

    # ---------------- Expense policies ----------------
    import expense_policies as ep

    @r.get("/policies")
    def policies(u=Depends(user)):
        finance(u)
        with connect() as db:
            return {"policies": ep.listing(db), "codes": ep.CODES}

    @r.post("/policies")
    def policy_new(p: dict, u=Depends(user)):
        with transaction() as db:
            if p.get("load_reference"):
                return {"ids": ep.load_reference(db, u)}
            return {"id": ep.create(db, u, p)}

    @r.post("/policies/{pid}/edit")
    def policy_edit(pid: int, p: dict, u=Depends(user)):
        with transaction() as db:
            return {"id": ep.revise(db, u, pid, p)}

    @r.post("/policies/{pid}")
    def policy_decide(pid: int, p: dict, u=Depends(user)):
        with transaction() as db:
            return {"id": ep.decide(db, u, pid, p)}

    @r.post("/expenses/evaluate")
    def expense_evaluate(p: dict, u=Depends(user)):
        with connect() as db:
            return ep.preview_line(db, u, p)

    @r.get("/claims/{cid}/policy-check")
    def claim_policy_check(cid: int, u=Depends(user)):
        with connect() as db:
            return ep.claim_check(db, u, cid)

    @r.post("/claims/{cid}/policy-deductions")
    def claim_policy_deductions(cid: int, p: dict, u=Depends(user)):
        with transaction() as db:
            return {"ids": ep.propose_deductions(db, u, cid, p)}

    # ---------------- Document intake review ----------------
    import intake_review as ir

    @r.get("/documents/{did}/review")
    def document_review(did: int, u=Depends(user)):
        with connect() as db:
            return ir.review(db, u, did)

    @r.post("/documents/{did}/review")
    def document_review_save(did: int, p: dict, u=Depends(user)):
        with transaction() as db:
            return {"id": ir.save(db, u, did, p)}

    # ---------------- Registers, dashboard, audit and reports ----------------
    import registers as rg

    @r.get("/management/payments")
    def management_payments(start: str, end: str, ulb: str = "", u=Depends(user)):
        from financial_insights import compare_payments
        with connect() as db:
            db.execute("BEGIN")
            return compare_payments(db, u, start, end, ulb)

    @r.get("/dashboard")
    def dashboard(start: str = "", end: str = "", ulb: str = "", u=Depends(user)):
        with connect() as db:
            db.execute("BEGIN")  # one read snapshot across all payment sources
            return rg.dashboard(db, u, start, end, ulb)

    @r.get("/registers/advances")
    def advances(start: str = "", end: str = "", ulb: str = "", person: str = "", u=Depends(user)):
        with connect() as db:
            return rg.advance_register(db, u, start, end, ulb, person)

    @r.get("/registers/payments")
    def payments(start: str = "", end: str = "", ulb: str = "", person: str = "", u=Depends(user)):
        with connect() as db:
            return rg.payment_register(db, u, start, end, ulb, person)

    @r.get("/registers/payables")
    def payables(ulb: str = "", person: str = "", u=Depends(user)):
        with connect() as db:
            return rg.payables(db, u, ulb, person)

    @r.get("/audit")
    def audit_log(entity: str = "", actor: str = "", start: str = "", end: str = "", search: str = "", u=Depends(user)):
        with connect() as db:
            return rg.audit_log(db, u, entity, actor, start, end, search)

    @r.get("/reports")
    def report_list(u=Depends(user)):
        rg.reader(u)
        return rg.REPORTS

    @r.get("/reports/{name}")
    def report(name: str, format: str = "json", ulb: str = "", person: str = "", pcs: str = "", start: str = "", end: str = "", status: str = "", u=Depends(user)):
        filters = dict(ulb=ulb, person=person, pcs=pcs, start=start, end=end, status=status)
        with connect() as db:
            db.execute("BEGIN")
            title, headers, data = rg.report(db, u, name, filters)
        if format == "json":
            return {"title": title, "headers": headers, "rows": data}
        raw, mime, ext = rg.export(title, headers, data, "pdf" if format == "pdf" else "xlsx", filters)
        return _file(raw, f"FieldLedger-{name}.{ext}", mime)

    # ---------------- Fooding additions ----------------
    import fooding_rosters as fr

    @r.post("/fooding-rosters/{rid}/edit")
    def fooding_edit(rid: int, p: dict, u=Depends(user)):
        with transaction() as db:
            return {"id": fr.edit_roster(db, u, rid, p)}

    @r.post("/fooding-rosters/{rid}/next-week")
    def fooding_next(rid: int, u=Depends(user)):
        with transaction() as db:
            return {"id": fr.prepare_next_week(db, u, rid)}

    return r
