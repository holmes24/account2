import asyncio
import csv
import io
import mimetypes
import secrets
import threading
import time
from contextlib import asynccontextmanager
from urllib.parse import urlparse
from zipfile import BadZipFile
from fastapi import FastAPI, Request, UploadFile, File, Form, HTTPException, Depends
from fastapi.responses import JSONResponse, FileResponse, Response
from fastapi.staticfiles import StaticFiles
from starlette.middleware.trustedhost import TrustedHostMiddleware
from accounts import *
from intake import enqueue, extract, safe_archive, work, MAX_BYTES, EXT
from comparison import compare, save_wage_check
from regular_wage_reconciliation import reconcile_regular_wages
from worksheets import demo_data, hydrate_header, provider
from finance_ops import batches, create_batch, change_batch
from wage_approvals import (approve_wage_approval_sheet, create_wage_approval_sheet,
                            download_wage_approval_sheet, get_wage_approval_sheet,
                            list_wage_approval_sheets)
from fooding_rosters import (create_roster, get_roster, list_rosters, roster_action,
                             roster_xlsx)
import httpx

@asynccontextmanager
async def lifespan(app):
    import scanify, field_interakt, field_attendance
    init(); stop=threading.Event()
    worker=threading.Thread(target=work,args=(stop,),daemon=True); worker.start()
    interakt=threading.Thread(target=field_interakt.work,args=(stop,),daemon=True); interakt.start()
    attendance=threading.Thread(target=field_attendance.work,args=(stop,),daemon=True); attendance.start()
    sync=threading.Thread(target=scanify.work,args=(stop,),daemon=True); sync.start()
    try:
        yield
    finally:
        stop.set()
        worker.join(timeout=2)
        sync.join(timeout=2)
        interakt.join(timeout=2)
        attendance.join(timeout=2)

app=FastAPI(title="FieldLedger Accounts API",version="1.0",lifespan=lifespan)
app.add_middleware(TrustedHostMiddleware,allowed_hosts=["localhost","127.0.0.1","testserver"]+([os.environ["FIELDLEDGER_HOST"]] if os.environ.get("FIELDLEDGER_HOST") else []))

@app.middleware("http")
async def local_requests(req,call_next):
    if req.method not in {"GET","HEAD","OPTIONS"}:
        origin=req.headers.get("origin")
        if origin and urlparse(origin).netloc!=req.headers.get("host"):
            return JSONResponse({"detail":"Origin mismatch."},status_code=403)
    response=await call_next(req)
    response.headers["X-Content-Type-Options"]="nosniff"
    response.headers["Referrer-Policy"]="no-referrer"
    response.headers["X-Frame-Options"]="SAMEORIGIN"
    response.headers["Cache-Control"]="no-store" if req.url.path.startswith(("/api", "/f/")) else "no-cache"
    return response

@app.exception_handler(ValueError)
async def invalid(_,e): return JSONResponse({"detail":str(e)},status_code=400)

@app.exception_handler(KeyError)
async def missing(_,e): return JSONResponse({"detail":"A required field is missing: "+str(e)},status_code=400)

@app.exception_handler(sqlite3.IntegrityError)
async def conflict(_,e): return JSONResponse({"detail":"This identifier, payment reference, mapping or allocation already exists, or references a missing record."},status_code=409)

def user(req:Request):
    token=req.cookies.get("fl_session","")
    with connect() as db:
        r=db.execute("SELECT p.* FROM session s JOIN account a ON a.id=s.account JOIN person p ON p.id=a.person WHERE s.token=? AND s.expires>?",(hashlib.sha256(token.encode()).hexdigest(),int(time.time()))).fetchone()
    if not r: raise HTTPException(401,"Please sign in to the workspace.")
    return dict(r)

def issue(db,account):
    key=secrets.token_urlsafe(36)
    db.execute("DELETE FROM session WHERE expires<=?",(int(time.time()),))
    insert(db,"session",token=hashlib.sha256(key.encode()).hexdigest(),account=account,expires=int(time.time())+43200)
    response=JSONResponse({"ok":True})
    response.set_cookie("fl_session",key,httponly=True,samesite="strict",max_age=43200,secure=os.environ.get("FIELDLEDGER_HTTPS")=="1")
    return response

@app.get("/api/session")
def session(req:Request):
    with connect() as db: setup=db.execute("SELECT count(*) FROM account").fetchone()[0]==0
    try: who=user(req)
    except HTTPException: who=None
    return dict(setup=setup,user=who,demo=os.environ.get("FIELDLEDGER_DEMO")=="1")

from extensions import build_router
app.include_router(build_router(user))
from review_flow import build_router as build_review_router
app.include_router(build_review_router(user))
from wage_registers import build_router as build_registers_router
app.include_router(build_registers_router(user))
from field_routes import build_router as build_links_router, build_public_router
app.include_router(build_links_router(user))
app.include_router(build_public_router())
from weekly_fooding import build_router as build_fooding_router
app.include_router(build_fooding_router(user))
from v2_api import build_v2_router
app.include_router(build_v2_router(user))

@app.post("/api/setup")
def setup(p:dict,req:Request):
    require(os.environ.get("FIELDLEDGER_HTTPS") != "1", "Use private_server.py --create-owner on the server.")
    require(req.client and req.client.host in {"127.0.0.1","::1","testclient"},"Create the first account on the local computer.")
    with transaction() as db:
        require(not db.execute("SELECT 1 FROM account").fetchone(),"The workspace already has an owner.")
        name=clean(p.get("name")); login=clean(p.get("login"),80)
        require(name and login,"Enter your name and login.")
        pid=insert(db,"person",name=name,role="Signatory",pcs=None,ulb="")
        aid=insert(db,"account",person=pid,login=login,password=password_hash(p.get("password","")))
        audit(db,pid,"Opened workspace","person",pid)
        return issue(db,aid)

@app.post("/api/login")
def login(p:dict):
    with transaction() as db:
        r=db.execute("SELECT * FROM account WHERE login=?",(clean(p.get("login")),)).fetchone()
        if not r or not check_password(p.get("password",""),r["password"]): raise HTTPException(401,"Login or password is incorrect.")
        return issue(db,r["id"])

@app.post("/api/logout")
def logout(req:Request):
    with transaction() as db: db.execute("DELETE FROM session WHERE token=?",(hashlib.sha256(req.cookies.get("fl_session","").encode()).hexdigest(),))
    res=JSONResponse({"ok":True}); res.delete_cookie("fl_session"); return res

def state(db,u):
    fin=u["role"] in FINANCE
    people=[p for p in rows(db,"SELECT * FROM person ORDER BY name") if fin or p["id"] in {u["id"],u["pcs"]} or p["pcs"]==u["id"]]
    claims=[c for c in rows(db,"SELECT * FROM claim ORDER BY id DESC") if visible(u,c)]
    financials = claim_totals(db,claims)
    headers = {r["claim"]:r for r in rows(db,"SELECT * FROM sheet_header")}
    people_by_id = {p["id"]:p for p in people}
    for c in claims:
        summary, categories = financials[c["id"]]
        c.update(summary)
        header = headers.get(c["id"])
        if header:
            c.update({k:v for k,v in header.items() if k!="claim"})
        elif c["person"] in people_by_id and (not c["pcs"] or c["pcs"] in people_by_id):
            person = people_by_id[c["person"]]
            c.update(employee_name=person["name"], designation=person["role"], employee_id=None,
                     total_code=None, pcs_name=people_by_id.get(c["pcs"], {}).get("name"),
                     submitted=c["created"][:10], source="Legacy local record")
        else:
            hydrate_header(db,c)
        c["category_totals"]=categories
        c["categories"]=list(categories)
        c["payment_status"]=("Recovery due" if Decimal(c["recoverable"])>0 else "Paid" if c["stage"]=="Paid" else "Partially Paid" if Decimal(c["allocated"])>0 else "Pending payment" if c["stage"]=="Approved" else "On hold" if c["stage"]=="On hold" else "Unpaid")
        location=people_by_id.get(c["person"]) or db.execute("SELECT state,city FROM person WHERE id=?",(c["person"],)).fetchone()
        c.update(state=location["state"],city=location["city"])
    docs=rows(db,"SELECT id,name,owner,channel,received,status,error,json_extract(result,'$.kind') kind FROM document ORDER BY id DESC")
    ownids={p["id"] for p in people if p["id"]==u["id"] or p["pcs"]==u["id"]}
    if not fin:
        docs=[d for d in docs if d["owner"] in ownids]
    payments=[p for p in rows(db,"SELECT * FROM payment ORDER BY id DESC") if fin or p["person"] in ownids]
    used = {}
    for pid, value in db.execute("SELECT a.payment,a.amount FROM allocation a JOIN claim c ON c.id=a.claim WHERE c.kind!='Advances'"):
        used[pid] = used.get(pid, Decimal(0)) + Decimal(value)
    for p in payments:
        p["unallocated"] = fmt(Decimal(p["amount"]) - used.get(p["id"], 0))
    maps=[m for m in rows(db,"SELECT * FROM mapping") if fin or m["person"] in ownids]
    bids={m["beneficiary"] for m in maps}
    beneficiaries=[b for b in rows(db,"SELECT id,name,bank,substr(account_no,-4) last_four,ifsc FROM beneficiary") if fin or b["id"] in bids]
    directory=[dict(person=p["id"],ulb_name=p["ulb"],**provider.employee(p,p["ulb"],"","")) for p in people]
    return dict(batches=batches(db,u) if fin else [],scanify=dict(mode="unconfigured",employees=directory),people=people,claims=claims,documents=docs,payments=payments,mappings=maps,beneficiaries=beneficiaries,rates=rows(db,"SELECT * FROM rate ORDER BY start DESC,category"),whatsapp=bool(os.environ.get("WA_TOKEN") and os.environ.get("WA_PHONE_ID") and os.environ.get("WA_APP_SECRET") and os.environ.get("WA_VERIFY_TOKEN")),model=os.environ.get("FIELDLEDGER_OLLAMA_MODEL",""))

@app.post("/api/payment-batches")
def new_batch(p:dict,u=Depends(user)):
    with transaction() as db: return dict(id=create_batch(db,u,p))

@app.post("/api/payment-batches/{bid}")
def review_batch(bid:int,p:dict,u=Depends(user)):
    with transaction() as db: return dict(id=change_batch(db,u,bid,p))

@app.get("/api/wages/period-register")
def wages_period_register(source:str="",u=Depends(user)):
    from period_wages import read_register
    from zipfile import BadZipFile
    finance(u)
    require(source.isdigit(),"Choose an Excel file from Uploaded files.")
    with connect() as db: item=allow_doc(db,u,int(source))
    require(item["name"].lower().endswith(".xlsx"),"Select an XLSX workbook.")
    path=DATA/"files"/item["digest"]
    try: return read_register(path.read_bytes())
    except (BadZipFile,KeyError,OSError) as e: raise ValueError("This wage workbook could not be read.") from e

@app.get("/api/wages/field-source")
def wages_field_source(doc:int,u=Depends(user)):
    from pathlib import Path
    from field_wages import read_field_sheet
    finance(u)
    with connect() as db: item=allow_doc(db,u,doc)
    extension = Path(item["name"]).suffix.lower()
    path = DATA/"files"/item["digest"]
    if extension == ".pdf":
        from field_wages import image_wage_drafts
        from supervisor_bills import read_text
        return image_wage_drafts(json.loads(item["result"] or "{}").get("text") or read_text(path.read_bytes(), extension))
    if extension in {".png", ".jpg", ".jpeg", ".webp"}:
        from PIL import Image
        from intake import ocr
        from field_wages import image_wage_drafts
        cached = json.loads(item["result"] or "{}")
        text = cached.get("text")
        if text is None:
            with Image.open(path) as image:
                text = ocr(image)
        return image_wage_drafts(text)
    return read_field_sheet(path.read_bytes(), extension)

@app.get("/api/scanify/demo")
def scanify_demo():
    return demo_data()

@app.get("/api/state")
def getstate(u=Depends(user)):
    with connect() as db:
        db.execute("BEGIN")
        return state(db,u)

@app.get("/api/claims/{cid}")
def claim(cid:int,u=Depends(user)):
    with connect() as db: return detail(db,u,cid)

@app.post("/api/claims/{cid}/action")
def action(cid:int,p:dict,u=Depends(user)):
    with transaction() as db: return dict(id=claim_action(db,u,cid,p))

@app.post("/api/records/{resource}")
def create(resource:str,p:dict,u=Depends(user)):
    funcs=dict(people=person_create,beneficiaries=beneficiary_create,mappings=verify_mapping,rates=rate_create,claims=create_claim,payments=record_payment,allocations=allocate)
    require(resource in funcs,"Unknown register.")
    with transaction() as db: return dict(id=funcs[resource](db,u,p))

@app.post("/api/upload")
async def upload(file:UploadFile=File(...),channel:str=Form("Web upload"),u=Depends(user)):
    require(channel in {"Web upload","WhatsApp export","House Scanify","Tracko-field"},"Unknown intake channel.")
    raw=await file.read(MAX_BYTES+1); require(len(raw)<=MAX_BYTES,"File exceeds 25 MB.")
    name=file.filename or "untitled"
    entries=[]
    if name.lower().endswith(".zip"):
        try:
            with safe_archive(raw) as z:
                files=[f for f in z.infolist() if not f.is_dir()]
                require(len(files)<=100,"Import at most 100 files per archive.")
                for f in files:
                    try:
                        require(f.file_size<=MAX_BYTES,"File exceeds 25 MB.")
                        with transaction() as db: ident,dupe=enqueue(db,f.filename,z.read(f),u["id"],channel)
                        entries.append(dict(name=f.filename,id=ident,duplicate=dupe))
                    except (ValueError,BadZipFile,RuntimeError) as e: entries.append(dict(name=f.filename,error=str(e)))
        except BadZipFile: raise ValueError("Unreadable ZIP archive.")
    else:
        with transaction() as db: ident,dupe=enqueue(db,name,raw,u["id"],channel)
        entries.append(dict(name=name,id=ident,duplicate=dupe))
    return dict(files=entries)

@app.get("/api/documents/{did}")
def doc(did:int,u=Depends(user)):
    with connect() as db: d=allow_doc(db,u,did)
    d["result"]=json.loads(d["result"]); d.pop("digest")
    return d

@app.get("/api/documents/{did}/original")
def original(did:int,u=Depends(user)):
    with connect() as db: d=allow_doc(db,u,did)
    inline=Path(d["name"]).suffix.lower() in {".png",".jpg",".jpeg",".webp",".pdf"}
    return FileResponse(DATA/"files"/d["digest"],filename=d["name"],media_type=mimetypes.guess_type(d["name"])[0] or "application/octet-stream",content_disposition_type="inline" if inline else "attachment")

@app.post("/api/documents/{did}/retry")
def retry(did:int,u=Depends(user)):
    with transaction() as db:
        d=allow_doc(db,u,did); require(d["status"]=="Needs attention","Only failed files can be retried.")
        db.execute("UPDATE document SET status='Queued',error='' WHERE id=?",(did,))
    return dict(ok=True)

@app.get("/api/export")
def export(kind:str="All",start:str="",end:str="",pcs:str="",person:str="",ulb:str="",stage:str="",search:str="",employee_id:str="",total_code:str="",designation:str="",city:str="",region:str="",category:str="",payment_status:str="",format:str="csv",u=Depends(user)):
    from openpyxl import Workbook
    finance(u)
    with connect() as db:
        s=state(db,u); names={x["id"]:x["name"] for x in s["people"]}
        bank=kind=="Bank sheet"
        if bank: sign(u)
        hdr=["Claim","Register","Employee","PCS","ULB","From","To","Description","Status","Claimed","Approved deductions","Allocated","Balance","Employee ID","Total Code","Designation","Submitted date"]
        if bank: hdr+=["Beneficiary","Account number","IFSC","Bank"]
        data=[hdr]
        for c in s["claims"]:
            if kind not in {"All","Bank sheet",c["kind"]} or (start and c["end"]<start) or (end and c["start"]>end) or (pcs and str(c["pcs"])!=pcs) or (person and str(c["person"])!=person) or (ulb and ulb!=c["ulb"]) or (stage and stage!=c["stage"]): continue
            if any(value and c.get(key)!=value for key,value in {"employee_id":employee_id,"total_code":total_code,"designation":designation,"city":city,"state":region,"payment_status":payment_status}.items()) or (category and category not in c["categories"]):continue
            if search and search.casefold() not in " ".join(str(v) for v in (c["title"],c["ulb"],names.get(c["person"]),c["kind"],c["stage"],c["employee_id"] or "",c["total_code"] or "")).casefold(): continue
            if bank and (c["stage"]!="Approved" or Decimal(c["balance"])<=0): continue
            r=[c["id"],c["kind"],c["employee_name"],c["pcs_name"],c["ulb"],c["start"],c["end"],c["title"],c["stage"],c["gross"],c["deductions"],c["allocated"],c["balance"],c["employee_id"],c["total_code"],c["designation"],c["submitted"]]
            if bank:
                if c["kind"]=="Wages": check_wage_payment(db,c["id"])
                b=one(db,"SELECT * FROM beneficiary WHERE id=?",(c["beneficiary"],)); require(b["account_no"] and b["ifsc"],"An approved beneficiary is missing bank details.")
                r.extend([b["name"],b["account_no"],b["ifsc"],b["bank"]])
            data.append(["'"+v if isinstance(v,str) and v.lstrip().startswith(("=","+","-","@")) else v for v in r])
        if kind=="Payments":
            data=[["Transaction reference","Payment type","Employee","ULB","Date","Amount","Available","Purpose","Settlement due"]]
            for payment in s["payments"]:
                worker=next(p for p in s["people"] if p["id"]==payment["person"])
                if (start and payment["date"]<start) or (end and payment["date"]>end) or (person and str(worker["id"])!=person) or (pcs and str(worker["pcs"] or worker["id"])!=pcs) or (ulb and ulb!=worker["ulb"]):continue
                if search and search.lower() not in " ".join([payment["ref"],payment["type"],payment["purpose"],worker["name"]]).lower():continue
                row=[payment["ref"],payment["type"],worker["name"],worker["ulb"],payment["date"],payment["amount"],payment["unallocated"],payment["purpose"],payment["due"]]
                data.append(["'"+v if isinstance(v,str) and v.lstrip().startswith(("=","+","-","@")) else v for v in row])
    if format=="xlsx":
        out=io.BytesIO(); wb=Workbook(); s=wb.active;s.title="Register"
        for r in data:s.append(r)
        s.freeze_panes="A2"; s.auto_filter.ref=s.dimensions; wb.save(out)
        raw=out.getvalue(); mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    else:
        out=io.StringIO(); csv.writer(out).writerows(data);raw=out.getvalue().encode("utf-8-sig");mime="text/csv";format="csv"
    return Response(raw,media_type=mime,headers={"Content-Disposition":f'attachment; filename="fieldledger-{kind.replace(" ","-")}.{format}"'})

@app.get("/api/statements/{cid}/xlsx")
def export_statement(cid:int,u=Depends(user)):
    from statements import statement
    with connect() as db: data=statement(detail(db,u,cid))
    return Response(data,media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",headers={"Content-Disposition":f'attachment; filename="FL-{cid:05d}.xlsx"'})

@app.get("/api/health")
def health(): return {"status":"ok"}

@app.post("/api/wage-checks")
def submit_wage_check(p:dict,u=Depends(user)):
    with transaction() as db: return dict(id=save_wage_check(db,u,p))

@app.get("/api/wage-approval-sheets")
def wage_approval_sheets(u=Depends(user)):
    with connect() as db: return list_wage_approval_sheets(db,u)

@app.post("/api/wage-approval-sheets")
def submit_wage_approval_sheet(p:dict,u=Depends(user)):
    with transaction() as db: return dict(id=create_wage_approval_sheet(db,u,p))

@app.get("/api/wage-approval-sheets/{sid}")
def wage_approval_sheet(sid:int,u=Depends(user)):
    with connect() as db: return get_wage_approval_sheet(db,u,sid)

@app.get("/api/wage-approval-sheets/{sid}/xlsx")
def export_wage_approval_sheet(sid:int,u=Depends(user)):
    with connect() as db: doc=download_wage_approval_sheet(db,u,sid)
    raw=(DATA/"files"/doc["digest"]).read_bytes()
    return Response(raw,media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                    headers={"Content-Disposition":f'attachment; filename="{doc["name"]}"'})

@app.post("/api/wage-approval-sheets/{sid}/approve")
def approve_wage_sheet(sid:int,p:dict,u=Depends(user)):
    with transaction() as db: return dict(id=approve_wage_approval_sheet(db,u,sid,p))

@app.get("/api/fooding-rosters")
def fooding_rosters(week_start:str="",u=Depends(user)):
    with connect() as db: return list_rosters(db,u,week_start)

@app.post("/api/fooding-rosters")
def new_fooding_roster(p:dict,u=Depends(user)):
    with transaction() as db: return dict(id=create_roster(db,u,p))

@app.get("/api/fooding-rosters/{rid}")
def fooding_roster(rid:int,u=Depends(user)):
    with connect() as db: return get_roster(db,u,rid)

@app.post("/api/fooding-rosters/{rid}/action")
def act_fooding_roster(rid:int,p:dict,u=Depends(user)):
    with transaction() as db: return dict(id=roster_action(db,u,rid,p))

@app.get("/api/fooding-rosters/{rid}/xlsx")
def export_fooding_roster(rid:int,u=Depends(user)):
    with connect() as db: roster=get_roster(db,u,rid)
    raw=roster_xlsx(roster)
    return Response(raw,media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                    headers={"Content-Disposition":f'attachment; filename="Fooding-{roster["ulb"]}-{roster["week_start"]}.xlsx"'})

@app.post("/api/wage-comparison.xlsx")
def export_wage_comparison(p:dict,u=Depends(user)):
    from statements import wage_comparison_sheet
    finance(u)
    comparisons=p.get("comparisons") or [p]
    require(comparisons and all(all(k in item for k in ("field","system","approved_categories","field_total","system_total","ulb_match","period_match","mapping")) for item in comparisons),"Complete a source comparison before exporting the approval sheet.")
    raw=wage_comparison_sheet(p)
    return Response(raw,media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",headers={"Content-Disposition":"attachment; filename=FieldLedger-wages-for-approval.xlsx"})

@app.post("/api/compare")
def compare_sheets(p:dict,u=Depends(user)):
    with connect() as db: return compare(db,u,p)

@app.post("/api/regular-wage-reconciliation")
def regular_wage_reconciliation(p:dict,u=Depends(user)):
    with connect() as db: return reconcile_regular_wages(db,u,p)

@app.get("/api/whatsapp")
def verify(req:Request):
    q=req.query_params; token=os.environ.get("WA_VERIFY_TOKEN")
    if not token or q.get("hub.mode")!="subscribe" or not hmac.compare_digest(q.get("hub.verify_token",""),token): raise HTTPException(403)
    return Response(q.get("hub.challenge",""),media_type="text/plain")

@app.post("/api/whatsapp")
async def whatsapp(req:Request):
    secret=os.environ.get("WA_APP_SECRET"); token=os.environ.get("WA_TOKEN"); phone=os.environ.get("WA_PHONE_ID")
    if not all([secret,token,phone]): raise HTTPException(503,"WhatsApp account is not configured.")
    raw=await req.body(); expected="sha256="+hmac.new(secret.encode(),raw,hashlib.sha256).hexdigest()
    if not hmac.compare_digest(expected,req.headers.get("x-hub-signature-256","")): raise HTTPException(403)
    version=os.environ.get("WA_GRAPH_VERSION",""); require(version.startswith("v") and version[1:].replace(".","").isdigit(),"Configure the supported Meta Graph version.")
    payload=json.loads(raw)
    for entry in payload.get("entry",[]):
        for change in entry.get("changes",[]):
            v=change.get("value",{})
            if str(v.get("metadata",{}).get("phone_number_id"))!=phone: continue
            for msg in v.get("messages",[]):
                mid=msg["id"]; kind=msg.get("type")
                with connect() as db:
                    if db.execute("SELECT 1 FROM inbound WHERE message=?",(mid,)).fetchone(): continue
                    # Unmatched senders stay in the Accounts inbox until assigned.
                    owner=one(db,"SELECT id FROM person WHERE role='Signatory' ORDER BY id LIMIT 1")["id"]
                if kind=="text": name="WhatsApp message.txt"; content=msg["text"]["body"].encode()
                elif kind in {"image","document"}:
                    media=msg[kind]; media_id=media["id"]; require(str(media_id).isdigit(),"Invalid media identifier.")
                    async with httpx.AsyncClient(timeout=40,headers={"Authorization":"Bearer "+token}) as client:
                        meta=await client.get(f"https://graph.facebook.com/{version}/{media_id}");meta.raise_for_status()
                        info=meta.json(); url=urlparse(info["url"])
                        require(url.scheme=="https" and (url.hostname or "").endswith((".facebook.com",".fbcdn.net",".fbsbx.com")),"Unexpected media host.")
                        async with client.stream("GET",info["url"]) as response:
                            response.raise_for_status(); content=bytearray()
                            async for chunk in response.aiter_bytes():
                                content.extend(chunk);require(len(content)<=MAX_BYTES,"Incoming media exceeds limit.")
                        name=media.get("filename") or media_id+(mimetypes.guess_extension(info.get("mime_type","")) or ".jpg")
                else: continue
                with transaction() as db:
                    if db.execute("SELECT 1 FROM inbound WHERE message=?",(mid,)).fetchone(): continue
                    did,_=enqueue(db,name,bytes(content),owner,"WhatsApp Business")
                    insert(db,"inbound",message=mid,document=did)
                    audit(db,owner,"Received business message","document",did,"Sender "+clean(msg.get("from")))
    return {"ok":True}

# FIELDLEDGER_DESIGN=red shows the optional red account book design kept in designs/red. Only the screens differ;
# any file the design does not have still comes from static/.
DESIGN=BASE/"designs"/"red" if os.environ.get("FIELDLEDGER_DESIGN")=="red" else None
@app.get("/")
def index(): return FileResponse((DESIGN or BASE/"static")/"index.html")

# FieldLedger v2 (new design), built from web/ into static/v2. Every /v2 page serves the same index.html;
# the browser router picks the screen. The classic screens above stay unchanged.
V2=(BASE/"static"/"v2").resolve()
@app.get("/v2")
@app.get("/v2/{rest:path}")
def v2(rest:str=""):
    target=(V2/rest).resolve() if rest else V2
    if rest and target.is_file() and V2 in target.parents: return FileResponse(target)
    if not (V2/"index.html").exists(): raise HTTPException(404,"The new design is not built yet. In the web folder run: npm install, then npm run build.")
    return FileResponse(V2/"index.html",headers={"Cache-Control":"no-store"})

screens=StaticFiles(directory=BASE/"static")
if DESIGN: screens.all_directories=[DESIGN,*screens.all_directories]
app.mount("/static",screens,name="static")

