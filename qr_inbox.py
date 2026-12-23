"""Merchant QR uploads are evidence, never proof of payment. Money is stored in paise."""
import hashlib
import io
from decimal import Decimal
from urllib.parse import parse_qs, urlsplit
from uuid import uuid4

from PIL import Image, ImageOps

import supervisor_expenses as se
from database import amount, audit, clean, day, fmt, insert, now, one, require, rows

SCHEMA = """
CREATE TABLE IF NOT EXISTS fs_qr_upload(
 id INTEGER PRIMARY KEY, token TEXT NOT NULL UNIQUE, supervisor INTEGER NOT NULL REFERENCES fs_supervisor,
 ulb TEXT NOT NULL, category TEXT NOT NULL, expense_date TEXT NOT NULL, merchant TEXT NOT NULL,
 vpa TEXT NOT NULL, bank TEXT NOT NULL DEFAULT '', suggested TEXT NOT NULL, digest TEXT NOT NULL,
 author INTEGER NOT NULL REFERENCES person, created TEXT NOT NULL,
 paid INTEGER, reference TEXT COLLATE NOCASE, confirmed_by INTEGER REFERENCES person, confirmed_at TEXT,
 manual_only INTEGER DEFAULT 0, dismissed TEXT);
CREATE UNIQUE INDEX IF NOT EXISTS qr_ref ON fs_qr_upload(reference) WHERE reference IS NOT NULL;
CREATE INDEX IF NOT EXISTS qr_period ON fs_qr_upload(expense_date,id);
CREATE INDEX IF NOT EXISTS qr_owner ON fs_qr_upload(supervisor,expense_date,category);
CREATE INDEX IF NOT EXISTS qr_digest ON fs_qr_upload(supervisor,digest,expense_date);
CREATE TABLE IF NOT EXISTS fs_qr_image(upload INTEGER PRIMARY KEY REFERENCES fs_qr_upload, data BLOB NOT NULL);
CREATE TABLE IF NOT EXISTS fs_qr_link(
 entry INTEGER PRIMARY KEY REFERENCES fs_qr_entry ON DELETE CASCADE,
 upload INTEGER NOT NULL REFERENCES fs_qr_upload, paise INTEGER NOT NULL CHECK(paise>0));
CREATE INDEX IF NOT EXISTS qr_allocated ON fs_qr_link(upload);
"""
MAX_BYTES = 6 * 1024 * 1024
AVAILABLE = "q.paid-coalesce((SELECT sum(a.paise) FROM fs_qr_link a WHERE a.upload=q.id),0)"


def paise(value):
    n = amount(value, positive=True)
    require(n == n.quantize(Decimal('0.01')), "Enter rupees with at most two decimal places.")
    return int(n * 100)


def rupees(n):
    return fmt(Decimal(n) / 100)


def read_image(raw):
    import zxingcpp
    require(0 < len(raw) <= MAX_BYTES, "Upload a QR image up to 6 MB.")
    try:
        with Image.open(io.BytesIO(raw), formats=['PNG', 'JPEG', 'WEBP']) as src:
            require(src.width * src.height <= 16000000, "Choose a smaller image.")
            image = ImageOps.exif_transpose(src).convert("RGB")
            image.thumbnail((1600, 1600))
    except (OSError, Image.DecompressionBombError) as exc:
        raise ValueError("Choose a readable PNG, JPEG or WebP image.") from exc
    out = io.BytesIO()
    image.save(out, 'PNG')
    codes = zxingcpp.read_barcodes(image, formats=zxingcpp.BarcodeFormat.QRCode)
    require(len(codes) <= 1, "Upload one merchant QR per image.")
    fields = {}
    if codes and codes[0].text.lower().startswith('upi://pay?'):
        fields = {k.lower(): v for k, v in parse_qs(urlsplit(codes[0].text).query).items()}
    def field(name):
        return clean((fields.get(name) or [''])[0], 150)
    try:
        suggested = rupees(paise(field('am'))) if field('am') else ''
    except ValueError:
        suggested = ''
    return out.getvalue(), field('pn'), field('pa'), suggested, ' · '.join(filter(None, [field('bank'), field('ifsc')]))


def upload(db, u, supervisor, category, date, token, image):
    sid = se.submission_owner(db, u, supervisor)
    sup = se._supervisor(db, sid)
    require(not sup["archived"], "Choose an active supervisor.")
    # Older clients can send a hint. Only an Accounts allocation establishes the expense category.
    category = category if u["role"] != "FS" and category in se.CATEGORIES else ""
    data, merchant, vpa, suggested, bank = image
    token = clean(token, 80)
    require(token, "Reload the upload form.")
    prior = db.execute("SELECT id FROM fs_qr_upload WHERE token=? AND author=?", (token,u["id"])).fetchone()
    if prior:
        return dict(id=prior[0])
    digest = hashlib.sha256(data).hexdigest()
    date = day(date)
    require(not db.execute("""SELECT 1 FROM fs_qr_upload WHERE supervisor=? AND expense_date=? AND digest=?
        AND paid IS NULL AND dismissed IS NULL""", (sid,date,digest)).fetchone(),
        "This QR is already pending for this supervisor and date. Check the inbox first.")
    qid = insert(db, 'fs_qr_upload', supervisor=sid, category=category, expense_date=date, ulb=sup['ulb'],
                 author=u['id'], created=now(), digest=digest, merchant=merchant, vpa=vpa, bank=bank, suggested=suggested, token=token)
    insert(db, 'fs_qr_image', upload=qid, data=data)
    audit(db,u['id'],'Merchant QR uploaded','fs_qr_upload',qid)
    return dict(id=qid, merchant=merchant, suggested=suggested)


def listing(db,u,start='',end='',search='',status='',page=0,supervisor=0,ulb='',category='',scoped=False):
    if u["role"] == "FS":
        supervisor = se.submission_owner(db,u,supervisor)
    else:
        se.reader(u)
    conditions, args = ["q.dismissed IS NULL"], []
    if scoped:
        require(supervisor and start and end and start<=end, "Select a supervisor and a valid period.")
    if supervisor and (scoped or category) and not ulb:
        conditions.append("q.ulb=''")
    for expr,value in [('expense_date>=',day(start) if start else ''),('expense_date<=',day(end) if end else ''),
                       ('supervisor=',supervisor),('ulb=',ulb),('category=',category)]:
        if value:
            conditions.append("q."+expr+"?")
            args.append(value)
    if search.strip():
        conditions.append("lower(s.name||' '||s.code||' '||q.ulb||' '||coalesce(p.name,'')||' '||q.category||' '||q.merchant||' '||q.vpa||' '||q.bank||' '||coalesce(q.reference,'')||' '||q.id) LIKE ?")
        args.append('%'+clean(search,100).lower()+'%')
    sql = f"""WITH inbox AS (SELECT q.id,q.supervisor,q.ulb,q.category,q.expense_date,q.created,q.merchant,q.vpa,q.bank,
        q.suggested,q.note,q.paid,q.reference,s.name,s.code,p.name pc,{AVAILABLE} available
        FROM fs_qr_upload q JOIN fs_supervisor s ON s.id=q.supervisor LEFT JOIN fs_pc p ON p.id=s.pc
        WHERE {' AND '.join(conditions)}) """
    counts = one(db,sql+"""SELECT count(*) total,count(paid) paid,count(*)-count(paid) pending,
        count(CASE WHEN available>0 THEN 1 END) unlinked,coalesce(sum(paid),0) total_paid FROM inbox""",args)
    where = {'pending':'paid IS NULL','paid':'paid IS NOT NULL','unlinked':'available>0','remaining':'paid IS NULL OR available>0','':'1'}
    require(status in where and 0 <= page <= 1000000, "Check the inbox filter.")
    items = rows(db,sql+f"SELECT * FROM inbox WHERE {where[status]} ORDER BY expense_date DESC,id DESC LIMIT 50 OFFSET ?",(*args,page*50))
    for item in items:
        if u['role']=='FS':
            item.pop('reference')
        elif item['paid']:
            item['links'] = rows(db, """SELECT l.sheet,a.paise,e.category FROM fs_qr_link a JOIN fs_qr_entry e ON e.id=a.entry
                JOIN fs_expense_line l ON l.id=e.line WHERE a.upload=?""",(item['id'],))
    return dict(items=items,counts=counts)


def overview(db,sheet):
    return one(db,f"""SELECT count(CASE WHEN paid IS NULL THEN 1 END) pending,
        coalesce(sum({AVAILABLE}),0) unallocated FROM fs_qr_upload q
        WHERE supervisor=? AND ulb=? AND expense_date BETWEEN ? AND ? AND dismissed IS NULL""",
        (sheet['supervisor'],sheet['ulb'],sheet['period_start'],sheet['period_end']))


def allocate(db,u,sheet,line,head,upload_id,value):
    import supervisor_qr
    q = one(db,f"SELECT q.*,{AVAILABLE} available FROM fs_qr_upload q WHERE q.id=?", (upload_id,))
    require(sheet['status']=='Draft' and q['supervisor']==sheet['supervisor'] and q['ulb']==sheet['ulb']
            and head in line['amounts'] and sheet['period_start']<=q['expense_date']<=sheet['period_end'],
            "Choose a confirmed QR for this supervisor, ULB and expense period.")
    require(value>0 and value <= (q['available'] or 0), "QR balance changed or insufficient. Refresh the QR selection.")
    entry = insert(db,'fs_qr_entry',line=line['id'],category=head,amount=rupees(value),token=str(uuid4()),
                   bank=f"QR #{upload_id} "+(q['reference'] or q['vpa'] or q['bank']),beneficiary=q['merchant'],author=u['id'],created=now())
    insert(db,'fs_qr_link',entry=entry,upload=upload_id,paise=value)
    supervisor_qr.check_line(db,line['id'],line)
    audit(db,u['id'],'QR allocated','fs_qr_upload',upload_id,f"Line {line['id']} · {head} · {rupees(value)}")


def apply_picks(db,u,sid,picks):
    """Save only explicit finance selections inside the sheet transaction."""
    if not picks:
        return
    se.writer(u)
    sheet = se._sheet_row(db,sid)
    se.unlocked(sheet)
    lines = {l['id']:l for l in se._lines(db,sid)}
    confirmations = {}
    for lid,selection in picks.items():
        require(lid in lines and isinstance(selection,dict), "Invalid QR selection.")
        for head,parts in selection.items():
            require(isinstance(parts,dict) and head in lines[lid]['amounts'], "Choose an expense for the QR.")
            for qid,value in parts.items():
                require(str(qid).isdecimal(), "Choose a valid QR.")
                qid = int(qid)
                if isinstance(value, dict):
                    # A split payment is confirmed just once. Any failed link rolls it back.
                    info = value.get('confirmation')
                    require(isinstance(info, dict) and info.get('verified') is True,
                            "Verify that the company paid this QR before allocating it.")
                    if qid in confirmations:
                        require(info == confirmations[qid], "Use the same paid amount and reference for each split.")
                    else:
                        confirm(db, u, [dict(info, id=qid)])
                        confirmations[qid] = info
                    value = value.get('amount')
                allocate(db,u,sheet,lines[lid],head,qid,paise(value))


def comparison_picks(rows,groups,selections):
    """Map the chosen Excel rows to the same per-category allocation format as Quick entry."""
    require(isinstance(selections,list), "Check QR selections.")
    targets = {r['id']:se._final_item(r) for r in rows}
    manual = {r['id']:Decimal(r.get('qr_manual') or 0) for r in rows}
    for part in selections:
        require(isinstance(part,dict), "Invalid payment selection.")
        item = targets.get(part.get("row"))
        if item:
            item["origin"] = se.group_of(item, groups)
        require(item and item['origin'] in groups, "Choose an included final expense for each selected QR.")
        g = groups[item['origin']]
        head = item['category']
        require(not se.company_paid(g['payment_mode']), "This expense is already marked company paid.")
        qid = str(part.get('id') or '')
        require(qid.isdecimal(), "Choose a valid payment.")
        value = paise(part.get('amount'))
        picks = g.setdefault('qr_picks',{}).setdefault(head,{})
        require(qid not in picks, "The same QR is selected twice for one expense.")
        picks[qid] = rupees(value)
        if 'confirmation' in part:
            picks[qid] = dict(amount=rupees(value), confirmation=part['confirmation'])
        details = g['details']
        qr = details.setdefault('category_qr',{})
        covered = min(manual[part["row"]], Decimal(value)/100)
        manual[part["row"]] -= covered
        qr[head] = fmt(Decimal(qr.get(head) or 0) + Decimal(value)/100 - covered)
        if head in details.get('category_modes',{}):
            details['category_modes'].pop(head)


def confirm(db,u,items):
    se.writer(u)
    require(isinstance(items,list) and 0<len(items)<=50,"Choose up to 50 payments.")
    for item in items:
        qid = int(item['id'])
        q = one(db,"SELECT * FROM fs_qr_upload WHERE id=?", (qid,))
        require(q['paid'] is None and not q['dismissed'],f"QR #{qid} is no longer pending. Refresh the inbox.")
        reference = clean(item.get('reference'),100) or None
        require(not reference or not db.execute("SELECT 1 FROM fs_qr_upload WHERE reference=?", (reference,)).fetchone(),
                "This payment reference has already been confirmed.")
        value = paise(item.get('amount'))
        bank = q['bank'] or clean(item.get('bank'), 150)
        db.execute("UPDATE fs_qr_upload SET paid=?,reference=?,bank=?,confirmed_by=?,confirmed_at=? WHERE id=?",
                   (value,reference,bank,u['id'],now(),qid))
        audit(db,u['id'],'QR payment confirmed','fs_qr_upload',qid,rupees(value))
    return dict(confirmed=len(items),linked=0)
