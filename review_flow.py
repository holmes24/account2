"""Checking stages, remarks and review time limits for wage sheets and field supervisor expense sheets.

The office process (charan's "Process New implements" sheet, Dec 2026):

    Sent for checking -> First check -> Second check -> Coordinator review -> Signatory approval -> Accounts pays

* First and second check are done by Accounts (a Signatory may also do them). The second check must be a
  different person from the first, except in local expense testing or when a Signatory checks wages.
* Coordinator review is done by the sheet's coordinator with their own login, or recorded by Accounts on
  the coordinator's behalf with what the coordinator said (many coordinators have no login yet).
  A sheet with no coordinator skips this stage.
* The Signatory approves only after these stages, and only when no remark is left open.
* Returning or rejecting a sheet cancels its checks; they are done again when it is sent back.

Remarks: anyone reviewing (Accounts, Signatory, coordinator) can raise a remark on a sheet, or on one row of it:
a query, pending, hold, rate change, deduction to make or a deduction to reverse. Accounts answers it; whoever
raised it (or a Signatory) closes it. Open remarks are shown to everyone as notices.

Time limit: each stage should be done within 3 working days. Sundays, holidays and the coordinator's leave
(for the coordinator stage) do not count. A received expense sheet still not sent for checking after 3 working
days is also shown as late.

Nothing here changes an amount, an approval or a payment by itself.
"""
import json
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal

from database import DATA, clean, day, fmt, insert, now, one, require, rows

SCHEMA = """
CREATE TABLE IF NOT EXISTS review_step(id INTEGER PRIMARY KEY, entity TEXT NOT NULL, entity_id INTEGER NOT NULL, stage TEXT NOT NULL,
  person INTEGER REFERENCES person, at TEXT NOT NULL, note TEXT NOT NULL DEFAULT '', on_behalf TEXT NOT NULL DEFAULT '',
  void TEXT, void_reason TEXT NOT NULL DEFAULT '');
CREATE INDEX IF NOT EXISTS ix_review_step ON review_step(entity, entity_id);
CREATE TABLE IF NOT EXISTS review_remark(id INTEGER PRIMARY KEY, entity TEXT NOT NULL, entity_id INTEGER NOT NULL, row_ref TEXT NOT NULL DEFAULT '',
  kind TEXT NOT NULL, text TEXT NOT NULL, person INTEGER REFERENCES person, at TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'Open',
  reply TEXT NOT NULL DEFAULT '', reply_by INTEGER REFERENCES person, reply_at TEXT,
  closed_by INTEGER REFERENCES person, closed_at TEXT, close_note TEXT NOT NULL DEFAULT '');
CREATE INDEX IF NOT EXISTS ix_review_remark ON review_remark(entity, entity_id);
CREATE TABLE IF NOT EXISTS review_holiday(id INTEGER PRIMARY KEY, day TEXT NOT NULL, name TEXT NOT NULL DEFAULT '',
  person INTEGER REFERENCES person, author INTEGER REFERENCES person, created TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS ix_review_holiday ON review_holiday(day);
"""

WAGE, EXPENSE = "wage_comparison", "fs_expense_sheet"


def single_checker_test(entity):
    return entity == EXPENSE and (DATA / ".single-checker-test").is_file()


def separate_checker(entity, u):
    return not single_checker_test(entity) and (entity == EXPENSE or u["role"] != "Signatory")


ENTITIES = {WAGE, EXPENSE}
CHECKS = ["First check", "Second check"]
COORD = "Coordinator review"
SIGN = "Signatory approval"
# CHECKED is a note of what was checked: saved against the current stage, sends no notice and never blocks approval.
CHECKED = "Checked, OK (note only)"
REMARK_KINDS = [CHECKED, "Query", "Pending", "Hold", "Rate change", "Deduction to make", "Reverse a deduction", "Other"]
NOT_OPEN = "('Closed','Note')"
LIMIT_DAYS = 3
IST = timezone(timedelta(hours=5, minutes=30))
FINANCE = {"Accounts", "Signatory"}


def migrate(db):
    db.executescript(SCHEMA)
    if "proposal" not in {r["name"] for r in db.execute("PRAGMA table_info(review_step)")}:
        db.execute("ALTER TABLE review_step ADD COLUMN proposal TEXT NOT NULL DEFAULT '{}'")
    cols = {r["name"] for r in db.execute("PRAGMA table_info(fs_expense_sheet)")}
    # received_at: date and time the supervisor's sheet reached the office. final_remark: the narration / remark
    # written at the bottom of the final sheet (deductions made, instructions received).
    for name in ("received_at", "final_remark"):
        if name not in cols:
            db.execute(f"ALTER TABLE fs_expense_sheet ADD COLUMN {name} TEXT NOT NULL DEFAULT ''")
    wcols = {r["name"] for r in db.execute("PRAGMA table_info(wage_comparison)")}
    if "received_at" not in wcols:
        db.execute("ALTER TABLE wage_comparison ADD COLUMN received_at TEXT NOT NULL DEFAULT ''")
    rcols = {r["name"] for r in db.execute("PRAGMA table_info(review_remark)")}
    if "stage" not in rcols:  # the checking stage a note-only remark was written at
        db.execute("ALTER TABLE review_remark ADD COLUMN stage TEXT NOT NULL DEFAULT ''")


# ---------------------------------------------------------------- dates

def local_day(stamp):
    """The Indian calendar date of a stored time (stored times are UTC)."""
    if not stamp:
        return None
    text = str(stamp)
    if len(text) == 10:
        return date.fromisoformat(text)
    try:
        t = datetime.fromisoformat(text)
    except ValueError:
        return date.fromisoformat(text[:10])
    if t.tzinfo is None:
        return t.date()
    return t.astimezone(IST).date()


def today():
    return datetime.now(IST).date()


def _off_days(db, person=None):
    out = set()
    for r in db.execute("SELECT day,person FROM review_holiday"):
        if r["person"] is None or (person and r["person"] == person):
            out.add(r["day"])
    return out


def working_days(start, end, off):
    """Working days after `start` up to and including `end`. Sundays and days in `off` are not counted."""
    if not start or not end or end <= start:
        return 0
    n, d = 0, start
    while d < end:
        d += timedelta(days=1)
        if d.weekday() != 6 and d.isoformat() not in off:
            n += 1
    return n


def _ddmm(d):
    d = str(d or "")[:10]
    return f"{d[8:10]}/{d[5:7]}/{d[:4]}" if len(d) == 10 else ""


# ---------------------------------------------------------------- the sheet behind an entity

def sheet(db, entity, eid):
    """Plain facts about a wage sheet or an expense sheet, the same shape for both."""
    require(entity in ENTITIES, "Unknown sheet.")
    if entity == WAGE:
        c = one(db, "SELECT w.*,p.name pcs_name FROM wage_comparison w LEFT JOIN person p ON p.id=w.pcs WHERE w.id=?", (eid,))
        in_review = c["status"] in ("Submitted", "Coordinator confirmed")
        paid = db.execute("SELECT min(paid_on),count(*) FROM wage_payment WHERE comparison=? AND reversed IS NULL", (eid,)).fetchone()
        return dict(entity=entity, id=eid, kind="Wages", status=c["status"], in_review=in_review,
                    title=f"{c['wage_type']} · {c['ulb']}", who=c["ulb"], ulb=c["ulb"],
                    period_from=c["period_from"], period_to=c["period_to"], amount=c["total"],
                    coordinator=c["pcs"], coordinator_name=c["pcs_name"] or "",
                    coordinator_done=c["status"] == "Coordinator confirmed",
                    received_at=c.get("received_at") or "", created=c["created"], submitted_at=c["submitted"],
                    approved_at=c["approved"], paid_on=paid[0], payments=paid[1], version=c["version"])
    s = one(db, "SELECT e.*,s.code supervisor_code,s.pc pc_id,c.person pc_person,c.name pc_list_name FROM fs_expense_sheet e "
                "JOIN fs_supervisor s ON s.id=e.supervisor LEFT JOIN fs_pc c ON c.id=s.pc WHERE e.id=?", (eid,))
    st = s["status"] or "Draft"
    paid = db.execute("SELECT min(paid_on),count(*) FROM fs_payment WHERE sheet=? AND reversed IS NULL", (eid,)).fetchone()
    return dict(entity=entity, id=eid, kind="Expenses", status=st, in_review=st == "Submitted",
                title=f"Expenses · {s['name']}", who=s["name"], ulb=s["ulb"] or "",
                period_from=s["period_start"], period_to=s["period_end"], amount=s["approved_amount"] or "",
                coordinator=s["pc_person"], coordinator_name=s["pc_list_name"] or s["pc_name"] or "", coordinator_done=False,
                received_at=s.get("received_at") or s["submitted_on"] or "", created=s["created"], submitted_at=s["submitted_at"],
                approved_at=s["approved_at"], paid_on=paid[0], payments=paid[1], version=s["version"])


def steps(db, entity, eid):
    return rows(db, "SELECT r.*,coalesce(p.name,'') person_name FROM review_step r LEFT JOIN person p ON p.id=r.person "
                    "WHERE r.entity=? AND r.entity_id=? AND r.void IS NULL ORDER BY r.id", (entity, eid))


def stages_for(info):
    return CHECKS + ([COORD] if info["coordinator"] else []) + [SIGN]


def current_stage(db, entity, eid, info=None):
    """The stage a sheet waiting for approval is at, or None when it is not waiting (draft, approved, rejected)."""
    info = info or sheet(db, entity, eid)
    if not info["in_review"]:
        return None
    done = {s["stage"] for s in steps(db, entity, eid)}
    if info["coordinator_done"]:
        done.add(COORD)
    for stage in stages_for(info):
        if stage not in done:
            return stage
    return SIGN


def open_remarks(db, entity, eid):
    return db.execute("SELECT count(*) FROM review_remark WHERE entity=? AND entity_id=? AND status NOT IN " + NOT_OPEN, (entity, eid)).fetchone()[0]


def require_stage(db, entity, eid, stage):
    info = sheet(db, entity, eid)
    now_at = current_stage(db, entity, eid, info)
    if stage == SIGN:
        require(now_at == SIGN, f"This sheet is not ready for approval yet: {now_at or info['status']} is still to be done."
                if now_at else "This sheet is not waiting for approval.")
        n = open_remarks(db, entity, eid)
        require(n == 0, f"{n} remark(s) on this sheet are still open. Answer and close them before approving.")
    else:
        require(now_at == stage, f"This sheet is at “{now_at}”, not “{stage}”." if now_at else "This sheet is not waiting for checking.")
    return info


def _person(db, pid):
    return one(db, "SELECT * FROM person WHERE id=?", (pid,))


def _log(db, u, entity, eid, event, detail):
    """Write the event into the sheet's own history, so it shows with everything else that happened to it."""
    if entity == WAGE:
        db.execute("UPDATE wage_comparison SET version=version+1,modified=? WHERE id=?", (now(), eid))
        db.execute("INSERT INTO audit(actor,event,entity,entity_id,detail,time) VALUES(?,?,?,?,?,?)", (u["id"], event, WAGE, eid, detail, now()))
    else:
        import supervisor_expenses as se
        db.execute("UPDATE fs_expense_sheet SET version=version+1,modified=? WHERE id=?", (now(), eid))
        version = one(db, "SELECT version FROM fs_expense_sheet WHERE id=?", (eid,))["version"]
        se._history(db, u, eid, version, event, detail)


def expense_review(db, eid):
    import supervisor_expenses as se
    pc = next((step for step in steps(db, EXPENSE, eid) if step["stage"] == COORD), None)
    proposal = json.loads(pc["proposal"]) if pc else {}
    lines = se._lines(db, eid)
    return lines, proposal


def review_expenses(db, u, eid, info, stage, payload):
    import supervisor_expenses as se
    lines, proposal = expense_review(db, eid)
    edits = payload.get("edits", {})
    require(isinstance(edits, dict) and set(edits) <= {str(x["id"]) for x in lines}, "Reload the expense lines.")
    choice = payload.get("decision")
    if proposal:
        require(choice in ("pc", "accounts", "custom"), "Choose the PC deductions, Accounts figures or your own amounts.")
    if edits or proposal:
        require(str(payload.get("version")) == str(info["version"]), "Reload the sheet before editing.")
    proposed, changes = {}, []
    for line in lines:
        key = str(line["id"])
        if key not in edits and key not in proposal:
            continue
        patch = edits.get(key, {})
        require(isinstance(patch, dict), "Invalid expense edit.")
        before = line["details"].get("cuts", {})
        cuts = patch.get("cuts", before)
        if key in proposal and choice != "custom":
            cuts = proposal[key][choice]
        amounts = patch.get("amounts", line["amounts"])
        description = patch.get("description", line["description"])
        if stage == COORD:
            require(amounts == line["amounts"] and description == line["description"], "The coordinator may propose deductions only.")
        checked = se._line(dict(line, description=description, amounts=amounts, details=dict(line["details"], cuts=cuts)),
                           (info["period_from"], info["period_to"]))
        after = checked["details"].get("cuts", {})
        if stage == COORD:
            if after != before:
                proposed[key] = dict(accounts=before, pc=after)
            continue
        old = [line["description"], line["amounts"], before]
        new = [checked["description"], checked["amounts"], after]
        if old != new:
            import supervisor_qr
            supervisor_qr.check_line(db, line["id"], checked)
            changes.append(dict(line=line["id"], before=old, after=new))
            db.execute("UPDATE fs_expense_line SET description=?,amounts=?,details=? WHERE id=? AND sheet=?",
                       (new[0], json.dumps(new[1]), json.dumps(dict(line["details"], cuts=after)), line["id"], eid))
    if proposed:
        db.execute("UPDATE review_step SET void=?,void_reason='PC proposed deductions' WHERE entity=? AND entity_id=? AND void IS NULL AND stage IN (?,?)",
                   (now(), EXPENSE, eid, *CHECKS))
    if proposed or changes or proposal:
        _log(db, u, EXPENSE, eid, stage + " adjustments", json.dumps(proposed or dict(decision=choice, changes=changes), ensure_ascii=False))
    return proposed


def record(db, u, entity, eid, p):
    """Record one checking stage as done."""
    stage = clean(p.get("stage"), 40)
    note = clean(p.get("note"), 500)
    require(stage in CHECKS + [COORD], "Choose first check, second check or coordinator review.")
    info = require_stage(db, entity, eid, stage)
    if p.get("version") is not None:
        require(int(p["version"]) == int(info["version"]), "This sheet changed since you opened it. Reload and try again.")
    on_behalf = ""
    if stage in CHECKS:
        require(u["role"] in FINANCE, "An Accounts or Signatory login is needed for checking.")
        if stage == "Second check" and separate_checker(entity, u):
            first = next((s for s in steps(db, entity, eid) if s["stage"] == "First check"), None)
            require(not first or first["person"] != u["id"], "The second check must be done by someone other than the first checker.")
    else:
        own = u["role"] == "PCS" and info["coordinator"] == u["id"]
        if not own:
            require(u["role"] in FINANCE, "Only the sheet's coordinator, or Accounts on their behalf, can record the coordinator review.")
            require(len(note) >= 3, f"Write what {info['coordinator_name'] or 'the coordinator'} said (for example: checked on call, OK to pay).")
            on_behalf = info["coordinator_name"] or "Coordinator"
        else:
            require(len(note) >= 3, "Write what you checked.")
        if entity == WAGE:
            db.execute("UPDATE wage_comparison SET status='Coordinator confirmed',confirmed_by=?,confirmed=?,confirm_note=? WHERE id=?",
                       (u["id"], now(), (f"Recorded by {u['name']} for {on_behalf}: " if on_behalf else "") + note, eid))
    proposal = review_expenses(db, u, eid, info, stage, p) if entity == EXPENSE else {}
    insert(db, "review_step", entity=entity, entity_id=eid, stage=stage, person=u["id"], at=now(), note=note, on_behalf=on_behalf, proposal=json.dumps(proposal))
    who = f"{u['name']} for {on_behalf}" if on_behalf else u["name"]
    _log(db, u, entity, eid, f"{stage} done", f"{stage} by {who}" + (f": {note}" if note else ""))
    return dict(id=eid, stage=current_stage(db, entity, eid))


def add_step(db, u, entity, eid, stage, note):
    """Used by the old coordinator Confirm on wage sheets, which already writes its own history."""
    insert(db, "review_step", entity=entity, entity_id=eid, stage=stage, person=u["id"], at=now(), note=note)


def void(db, entity, eid, reason):
    """A sheet returned to draft or rejected starts its checks again."""
    db.execute("UPDATE review_step SET void=?,void_reason=? WHERE entity=? AND entity_id=? AND void IS NULL", (now(), clean(reason, 300), entity, eid))


# ---------------------------------------------------------------- remarks

def _require_sheet_access(u, info):
    if u["role"] in FINANCE or u["role"] == "Auditor":
        return
    require(u["role"] == "PCS" and info["coordinator"] == u["id"], "This sheet belongs to another coordinator.")


def remarks(db, entity, eid):
    return rows(db, "SELECT r.*,coalesce(a.name,'') by_name,coalesce(b.name,'') reply_name,coalesce(c.name,'') closed_name FROM review_remark r "
                    "LEFT JOIN person a ON a.id=r.person LEFT JOIN person b ON b.id=r.reply_by LEFT JOIN person c ON c.id=r.closed_by "
                    "WHERE r.entity=? AND r.entity_id=? ORDER BY r.status IN " + NOT_OPEN + ", r.id DESC", (entity, eid))


def add_remark(db, u, entity, eid, p):
    info = sheet(db, entity, eid)
    require(u["role"] in FINANCE or u["role"] == "PCS", "An Accounts, Signatory or coordinator login is needed to add a remark.")
    _require_sheet_access(u, info)
    kind = clean(p.get("kind"), 30) or "Query"
    require(kind in REMARK_KINDS, "Choose what kind of remark this is.")
    text = clean(p.get("text"), 1000)
    require(len(text) >= 3, "Type the remark.")
    note_only = kind == CHECKED
    stage = (current_stage(db, entity, eid, info) or "") if note_only else ""
    rid = insert(db, "review_remark", entity=entity, entity_id=eid, row_ref=clean(p.get("row_ref"), 200), kind=kind, text=text,
                 person=u["id"], at=now(), status="Note" if note_only else "Open", stage=stage)
    ref = f"{clean(p.get('row_ref'), 200)}: " if p.get("row_ref") else ""
    if note_only:
        _log(db, u, entity, eid, "Check note", (f"{stage}: " if stage else "") + ref + text)
    else:
        _log(db, u, entity, eid, f"Remark added: {kind}", ref + text)
    return dict(id=rid)


def reply_remark(db, u, rid, p):
    r = one(db, "SELECT * FROM review_remark WHERE id=?", (rid,))
    require(r["status"] not in ("Closed", "Note"), "This remark is already closed." if r["status"] == "Closed" else "A check note needs no answer.")
    info = sheet(db, r["entity"], r["entity_id"])
    require(u["role"] in FINANCE or (u["role"] == "PCS" and info["coordinator"] == u["id"]), "An Accounts login is needed to answer a remark.")
    text = clean(p.get("text"), 1000)
    require(len(text) >= 2, "Type the answer.")
    db.execute("UPDATE review_remark SET status='Answered',reply=?,reply_by=?,reply_at=? WHERE id=?", (text, u["id"], now(), rid))
    _log(db, u, r["entity"], r["entity_id"], f"Remark answered: {r['kind']}", f"{r['text']} → {text}")
    return dict(id=rid)


def close_remark(db, u, rid, p):
    r = one(db, "SELECT * FROM review_remark WHERE id=?", (rid,))
    require(r["status"] not in ("Closed", "Note"), "This remark is already closed." if r["status"] == "Closed" else "A check note is not open, so there is nothing to close.")
    require(u["role"] == "Signatory" or r["person"] == u["id"], "Only the person who wrote the remark, or a Signatory, can close it.")
    note = clean(p.get("note"), 500)
    db.execute("UPDATE review_remark SET status='Closed',closed_by=?,closed_at=?,close_note=? WHERE id=?", (u["id"], now(), note, rid))
    _log(db, u, r["entity"], r["entity_id"], f"Remark closed: {r['kind']}", r["text"] + (f" ({note})" if note else ""))
    return dict(id=rid)


# ---------------------------------------------------------------- one sheet's review, for the screen

def _late(db, info, stage, since):
    off = _off_days(db, info["coordinator"] if stage == COORD else None)
    start = local_day(since)
    used = working_days(start, today(), off) if start else 0
    return dict(since=since, working_days=used, late=used > LIMIT_DAYS)


def state(db, u, entity, eid):
    info = sheet(db, entity, eid)
    _require_sheet_access(u, info)
    done = steps(db, entity, eid)
    at = current_stage(db, entity, eid, info)
    plan = []
    by_stage = {s["stage"]: s for s in done}
    for stage in stages_for(info):
        s = by_stage.get(stage)
        if stage == COORD and not s and info["coordinator_done"]:
            s = dict(person_name=info["coordinator_name"], at=None, note="Confirmed", on_behalf="")
        if stage == SIGN and info["approved_at"]:
            s = dict(person_name="", at=info["approved_at"], note="", on_behalf="")
        plan.append(dict(stage=stage, done=bool(s), by=(s or {}).get("person_name") or "", at=(s or {}).get("at"),
                         note=(s or {}).get("note") or "", on_behalf=(s or {}).get("on_behalf") or "", current=stage == at))
    since = None
    if at:
        prior = [s["at"] for s in done]
        since = max(prior) if prior else info["submitted_at"]
    can = dict(single_checker_test=single_checker_test(entity), check=u["role"] in FINANCE and at in CHECKS,
               coordinator=at == COORD and (u["role"] in FINANCE or (u["role"] == "PCS" and info["coordinator"] == u["id"])),
               approve=u["role"] == "Signatory" and at == SIGN,
               remark=u["role"] in FINANCE or u["role"] == "PCS")
    if at == "Second check" and separate_checker(entity, u):
        first = by_stage.get("First check")
        if first and first["person"] == u["id"]:
            can["check"] = False
            can["why_not"] = "You did the first check. Someone else must do the second check."
    editable, proposal = [], {}
    if entity == EXPENSE and (can["check"] or can["coordinator"]):
        lines, proposal = expense_review(db, eid)
        editable = [dict(id=x["id"], date=x["date"], description=x["description"], amounts=x["amounts"],
                         payment_mode=x["payment_mode"], details={key:x["details"].get(key,{}) for key in ("category_qr","category_modes")},
                         cuts=x["details"].get("cuts", {})) for x in lines]
    return dict(editable=editable, proposal=proposal, sheet=info, stages=plan, stage=at, timing=_late(db, info, at, since) if at else None,
                remarks=remarks(db, entity, eid), open_remarks=open_remarks(db, entity, eid), can=can, kinds=REMARK_KINDS)


# ---------------------------------------------------------------- everything waiting, for notices and the coordinator page

def _review_sheets(db):
    out = []
    for (cid,) in db.execute("SELECT id FROM wage_comparison WHERE status IN ('Submitted','Coordinator confirmed')").fetchall():
        out.append((WAGE, cid))
    for (sid,) in db.execute("SELECT id FROM fs_expense_sheet WHERE status='Submitted'").fetchall():
        out.append((EXPENSE, sid))
    return out


def _who_acts(stage):
    return {"First check": "Accounts", "Second check": "Accounts", COORD: "Coordinator", SIGN: "Signatory"}.get(stage, "Accounts")


def waiting(db, u):
    """Sheets being checked, with their stage and how long they have waited."""
    out = []
    for entity, eid in _review_sheets(db):
        info = sheet(db, entity, eid)
        if u["role"] == "PCS" and info["coordinator"] != u["id"]:
            continue
        at = current_stage(db, entity, eid, info)
        done = steps(db, entity, eid)
        since = max([s["at"] for s in done] or [info["submitted_at"]])
        t = _late(db, info, at, since)
        mine = (u["role"] in FINANCE and at in CHECKS) or (at == COORD and (u["role"] in FINANCE or info["coordinator"] == u["id"])) \
            or (at == SIGN and u["role"] == "Signatory")
        if at == "Second check" and separate_checker(entity, u) and any(s["stage"] == "First check" and s["person"] == u["id"] for s in done):
            mine = False
        out.append(dict(entity=entity, id=eid, amount=info["amount"], title=info["title"], who=info["who"], kind=info["kind"], period_from=info["period_from"],
                        period_to=info["period_to"], stage=at, by=_who_acts(at), coordinator_name=info["coordinator_name"], mine=mine,
                        open_remarks=open_remarks(db, entity, eid), **t))
    return out


def _late_drafts(db):
    """Expense sheets received but not yet sent for checking after the time limit."""
    out = []
    off = _off_days(db)
    for s in rows(db, "SELECT id,name,period_start,period_end,received_at,submitted_on,created FROM fs_expense_sheet WHERE coalesce(status,'Draft')='Draft'"):
        since = s["received_at"] or s["submitted_on"] or s["created"]
        used = working_days(local_day(since), today(), off)
        if used > LIMIT_DAYS:
            out.append(dict(entity=EXPENSE, id=s["id"], title=f"Expenses · {s['name']}", who=s["name"], kind="Expenses",
                            period_from=s["period_start"], period_to=s["period_end"], stage="Not sent for checking", by="Accounts",
                            since=since, working_days=used, late=True, mine=True, open_remarks=0, coordinator_name=""))
    return out


def notices(db, u):
    """Open remarks and late or waiting reviews, for the bell at the top of every screen."""
    require(u["role"] in FINANCE or u["role"] in ("PCS", "Auditor"), "Sign in to see notices.")
    items = []
    for r in rows(db, "SELECT r.*,coalesce(a.name,'') by_name FROM review_remark r LEFT JOIN person a ON a.id=r.person WHERE r.status NOT IN " + NOT_OPEN + " ORDER BY r.id DESC"):
        try:
            info = sheet(db, r["entity"], r["entity_id"])
        except ValueError:
            continue
        if u["role"] == "PCS" and info["coordinator"] != u["id"] and r["person"] != u["id"]:
            continue
        action = ("Answer it" if r["status"] == "Open" and u["role"] in FINANCE else
                  "Close it if the answer is fine" if r["status"] == "Answered" and (r["person"] == u["id"] or u["role"] == "Signatory") else "")
        items.append(dict(type="remark", entity=r["entity"], id=r["entity_id"], remark=r["id"], title=info["title"], who=info["who"],
                          period_from=info["period_from"], period_to=info["period_to"], kind=r["kind"], text=r["text"], row_ref=r["row_ref"],
                          status=r["status"], reply=r["reply"], by_name=r["by_name"], at=r["at"], action=action, mine=bool(action)))
    wait = waiting(db, u)
    if u["role"] in FINANCE:
        wait += _late_drafts(db)
    for w in wait:
        if w["mine"] or w["late"]:
            items.append(dict(type="late" if w["late"] else "waiting", **w))
    import weekly_fooding
    items = weekly_fooding.notices(db, u) + items
    return dict(items=items, count=sum(1 for i in items if i.get("mine") or i["type"] == "late"),
                late=sum(1 for i in items if i["type"] == "late"), remarks=sum(1 for i in items if i["type"] == "remark"))


# ---------------------------------------------------------------- summary of a sheet, readable by its coordinator

def summary(db, u, entity, eid):
    info = sheet(db, entity, eid)
    _require_sheet_access(u, info)
    reader = {"id": u["id"], "role": "Signatory", "name": u["name"]}
    if entity == WAGE:
        import wage_comparisons as wc
        c = wc.get(db, reader, eid)
        items = []
        for line in c["lines"]:
            for y in line["payees"]:
                items.append(dict(row=line["label"], name=y["name"], work=(f"{line['accepted_total']} plates" if line["basis"] == "Per plate" else
                                                                          f"{y['units']} days" if line["basis"] in ("Per day", "Per FE unit") else "Fixed"),
                                  rate=y["rate"], amount=y["amount"], remarks=line["remarks"]))
        return dict(sheet=info, kind="Wages", items=items, total=c["total"], note=c["note"])
    import supervisor_expenses as se
    s = se.detail(db, reader, eid)
    items = []
    for x in s["lines"]:
        cuts = (x.get("details") or {}).get("cuts") or {}
        items.append(dict(row=f"{_ddmm(x['date'])} {x['description'] or ''}".strip(), date=x["date"], description=x["description"],
                          heads=", ".join(f"{k} ₹{v}" for k, v in x["amounts"].items()), amount=x["total"],
                          cut=fmt(sum((Decimal(v) for v in cuts.values()), Decimal(0))) if cuts else "", paid_by=x["payment_mode"],
                          narration=(x.get("details") or {}).get("narration") or x["note"] or "",
                          faulty=((x.get("details") or {}).get("bill_faulty") or {}).get("reason", "")))
    st = s["settlement"]
    return dict(sheet=info, kind="Expenses", items=items, total=s["total"], deductions=st["deductions"], advance=st["advance"],
                company_qr=st["company_qr"], old_balance=st.get("old_balance", "0"), hold=st["hold"], payable=st["payable"],
                **{k: v for k, v in se.signed(st).items() if k != "old_balance"},
                final_remark=s.get("final_remark") or "", note=s.get("note") or "")


# ---------------------------------------------------------------- holidays and leave

def holidays(db, u):
    require(u["role"] in FINANCE or u["role"] in ("PCS", "Auditor"), "Sign in to see holidays.")
    return rows(db, "SELECT h.id,h.day,h.name,h.person,coalesce(p.name,'') person_name FROM review_holiday h LEFT JOIN person p ON p.id=h.person ORDER BY h.day DESC")


def add_holiday(db, u, p):
    require(u["role"] in FINANCE, "An Accounts or Signatory login is needed.")
    start = day(p.get("day") or "")
    end = day(p.get("to") or start)
    require(start <= end and (date.fromisoformat(end) - date.fromisoformat(start)).days <= 60, "Check the dates (at most two months at a time).")
    name = clean(p.get("name"), 120)
    person = p.get("person") or None
    if person:
        _person(db, int(person))
    require(name or person, "Name the holiday, or choose who is on leave.")
    d, added = date.fromisoformat(start), 0
    while d.isoformat() <= end:
        if not db.execute("SELECT 1 FROM review_holiday WHERE day=? AND coalesce(person,0)=?", (d.isoformat(), int(person or 0))).fetchone():
            insert(db, "review_holiday", day=d.isoformat(), name=name or "On leave", person=int(person) if person else None, author=u["id"], created=now())
            added += 1
        d += timedelta(days=1)
    return dict(added=added)


def remove_holiday(db, u, hid):
    require(u["role"] in FINANCE, "An Accounts or Signatory login is needed.")
    db.execute("DELETE FROM review_holiday WHERE id=?", (hid,))
    return dict(ok=True)


# ---------------------------------------------------------------- timeline report

def timeline(db, u, kind="", start="", end=""):
    """When each sheet was received, sent for checking, checked, reviewed, approved and paid."""
    require(u["role"] in FINANCE or u["role"] == "Auditor", "An Accounts, Signatory or Auditor login is needed.")
    ids = []
    for label, entity, table, first, last in (
        ("Wages", WAGE, "wage_comparison", "period_from", "period_to"),
        ("Expenses", EXPENSE, "fs_expense_sheet", "period_start", "period_end"),
    ):
        if kind and kind != label:
            continue
        where = ["status != 'Revised'"] if entity == WAGE else ["1=1"]
        args = []
        if start:
            where.append(f"{last} >= ?")
            args.append(start)
        if end:
            where.append(f"{first} <= ?")
            args.append(end)
        query = f"SELECT id FROM {table} WHERE {' AND '.join(where)} ORDER BY {first} DESC,id DESC"
        ids.extend((entity, r[0]) for r in db.execute(query, args))
    out = []
    off = _off_days(db)
    for entity, eid in ids:
        info = sheet(db, entity, eid)
        if start and info["period_to"] < start:
            continue
        if end and info["period_from"] > end:
            continue
        done = {s["stage"]: s for s in steps(db, entity, eid)}
        if entity == WAGE and COORD not in done and info["coordinator_done"]:
            c = one(db, "SELECT confirmed,k.name FROM wage_comparison w LEFT JOIN person k ON k.id=w.confirmed_by WHERE w.id=?", (eid,))
            done[COORD] = dict(at=c["confirmed"], person_name=c["name"] or "", on_behalf="")
        got = info["received_at"] or info["created"]
        finish = info["approved_at"] or None
        row = dict(entity=entity, id=eid, kind=info["kind"], title=info["title"], who=info["who"], ulb=info["ulb"],
                   period_from=info["period_from"], period_to=info["period_to"], status=info["status"],
                   stage=current_stage(db, entity, eid, info), received=got, entered=info["created"], sent=info["submitted_at"],
                   approved=info["approved_at"], paid_on=info["paid_on"],
                   days_to_send=working_days(local_day(got), local_day(info["submitted_at"]) or today(), off) if got else None,
                   days_to_approve=working_days(local_day(info["submitted_at"]), local_day(finish) or today(), off) if info["submitted_at"] else None)
        for stage in CHECKS + [COORD]:
            s = done.get(stage)
            row[stage] = dict(at=s["at"], by=(s["person_name"] + (f" for {s['on_behalf']}" if s.get("on_behalf") else ""))) if s else None
        out.append(row)
    return out


def timeline_xlsx(db, u, kind="", start="", end=""):
    from io import BytesIO
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font, PatternFill
    from openpyxl.utils import get_column_letter
    items = timeline(db, u, kind, start, end)
    safe = lambda v: "'" + v if isinstance(v, str) and v.lstrip().startswith(("=", "+", "-", "@")) else v

    def when(stamp):
        if not stamp:
            return ""
        text = str(stamp)
        if len(text) == 10:
            return _ddmm(text)
        try:
            t = datetime.fromisoformat(text).astimezone(IST)
            return t.strftime("%d/%m/%Y %I:%M %p")
        except ValueError:
            return _ddmm(text)

    book = Workbook()
    sheet_ = book.active
    sheet_.title = "Review timeline"
    sheet_.append(["REVIEW TIMELINE: when each sheet was received, checked, approved and paid"])
    sheet_["A1"].font = Font(bold=True, size=13)
    sheet_.append([f"Working days leave out Sundays and holidays. Each stage should take at most {LIMIT_DAYS} working days."])
    sheet_.append([])
    head = ["Sr. No", "Type", "Sheet", "ULB", "Period", "Status", "Now at", "Received", "Entered", "Sent for checking",
            "Working days to send", "First check", "Second check", "Coordinator review", "Approved", "Working days in checking", "First paid on"]
    sheet_.append(head)
    top = sheet_.max_row
    for cell in sheet_[top]:
        cell.font = Font(bold=True, color="FFFFFF")
        cell.fill = PatternFill("solid", fgColor="1F3A5F")
        cell.alignment = Alignment(wrap_text=True, vertical="center")
    late = PatternFill("solid", fgColor="F8CBAD")
    for n, r in enumerate(items, 1):
        stage = lambda k: (f"{when(r[k]['at'])} by {r[k]['by']}" if r[k] else "")
        sheet_.append([n, r["kind"], safe(r["who"]), safe(r["ulb"]), f"{_ddmm(r['period_from'])} to {_ddmm(r['period_to'])}",
                       r["status"], r["stage"] or "", when(r["received"]), when(r["entered"]), when(r["sent"]),
                       r["days_to_send"], stage("First check"), stage("Second check"), stage(COORD), when(r["approved"]),
                       r["days_to_approve"], _ddmm(r["paid_on"]) if r["paid_on"] else ""])
        row = sheet_.max_row
        if (r["days_to_send"] or 0) > LIMIT_DAYS:
            sheet_.cell(row, 11).fill = late
        if (r["days_to_approve"] or 0) > LIMIT_DAYS * 3:
            sheet_.cell(row, 16).fill = late
    for i, w in enumerate([6, 10, 26, 22, 24, 14, 20, 20, 20, 20, 12, 30, 30, 30, 20, 12, 13], 1):
        sheet_.column_dimensions[get_column_letter(i)].width = w
    sheet_.freeze_panes = sheet_.cell(top + 1, 4)
    out = BytesIO()
    book.save(out)
    return out.getvalue()


# ---------------------------------------------------------------- expense sheet facts kept after the sheet is final

def _expense_for_note(db, u, sheet_id):
    require(u["role"] in FINANCE, "An Accounts or Signatory login is needed.")
    return one(db, "SELECT * FROM fs_expense_sheet WHERE id=?", (sheet_id,))


def set_received(db, u, sheet_id, p):
    """Date and time the supervisor's expense sheet reached the office. Allowed at any step; amounts don't change."""
    s = _expense_for_note(db, u, sheet_id)
    raw = clean(p.get("received_at"), 25)
    require(raw, "Give the date and time the sheet was received.")
    try:
        t = datetime.fromisoformat(raw)
    except ValueError:
        raise ValueError("Give the date and time the sheet was received.")
    if t.tzinfo is None:
        t = t.replace(tzinfo=IST)
    require(t.astimezone(IST).date() <= today(), "The received date can't be in the future.")
    value = t.astimezone(timezone.utc).isoformat(timespec="minutes")
    db.execute("UPDATE fs_expense_sheet SET received_at=? WHERE id=?", (value, sheet_id))
    _log(db, u, EXPENSE, sheet_id, "Received date and time", t.astimezone(IST).strftime("Received on %d/%m/%Y at %I:%M %p"))
    return dict(id=sheet_id)


def set_final_remark(db, u, sheet_id, p):
    """Narration / remark at the bottom of the final sheet: deductions made, instructions received from anyone."""
    _expense_for_note(db, u, sheet_id)
    text = clean(p.get("text"), 2000)
    db.execute("UPDATE fs_expense_sheet SET final_remark=? WHERE id=?", (text, sheet_id))
    _log(db, u, EXPENSE, sheet_id, "Final remark", text or "Final remark cleared")
    return dict(id=sheet_id)


def set_line_narration(db, u, line_id, p):
    """The accountant's narration for one line (for example Petrol: from, to, km). Allowed at any step."""
    require(u["role"] in FINANCE, "An Accounts or Signatory login is needed.")
    x = one(db, "SELECT * FROM fs_expense_line WHERE id=?", (int(line_id),))
    d = json.loads(x.get("details") or "{}")
    text = clean(p.get("text"), 500)
    if text:
        d["narration"] = text
    else:
        d.pop("narration", None)
    db.execute("UPDATE fs_expense_line SET details=? WHERE id=?", (json.dumps(d), x["id"]))
    _log(db, u, EXPENSE, x["sheet"], "Line narration", f"{_ddmm(x['date'])} {x['description'] or ''}: {text or 'cleared'}")
    return dict(id=x["sheet"])


def set_faulty_bill(db, u, line_id, p):
    """Mark a line's bill as faulty (with what is wrong), or clear the mark. Amounts don't change: cut the line if needed."""
    require(u["role"] in FINANCE, "An Accounts or Signatory login is needed.")
    x = one(db, "SELECT * FROM fs_expense_line WHERE id=?", (int(line_id),))
    d = json.loads(x.get("details") or "{}")
    label = f"{_ddmm(x['date'])} {x['description'] or ''}".strip()
    if p.get("action") == "cut":
        # Don't pay this bill: the whole line (what is not cut yet) is cut, with the faulty reason. Before approval only.
        st = one(db, "SELECT status FROM fs_expense_sheet WHERE id=?", (x["sheet"],))["status"] or "Draft"
        require(st in ("Draft", "Submitted"), "This sheet is already approved. Return it to draft to change amounts.")
        require(d.get("bill_faulty"), "Mark the bill faulty first, with what is wrong.")
        import supervisor_settlement as ss
        amounts = json.loads(x["amounts"]) if isinstance(x.get("amounts"), str) else (x.get("amounts") or {})
        # The QR credit already reduces reimbursement. Keep the payment and cut only the unpaid portion.
        import supervisor_expenses as se
        d["cuts"] = {}
        if not se.company_paid(x["payment_mode"]):
            for category, value in amounts.items():
                unpaid = Decimal(str(value or 0)) - Decimal(d.get("category_qr", {}).get(category, "0"))
                if unpaid > 0:
                    d["cuts"][category] = fmt(unpaid)
        d["cut_reason"] = "Faulty bill, not paid: " + d["bill_faulty"].get("reason", "")
        db.execute("UPDATE fs_expense_line SET details=? WHERE id=?", (json.dumps(d), x["id"]))
        ss._bump_history(db, u, x["sheet"], "Faulty bill not paid", f"{label}: cut ₹{fmt(sum((Decimal(str(v)) for v in d['cuts'].values()), Decimal(0)))} ({d['bill_faulty'].get('reason', '')})")
        return dict(id=x["sheet"])
    if p.get("faulty") in (False, 0, "0", "false", "no"):
        require(d.get("bill_faulty"), "This bill is not marked faulty.")
        reason = d.pop("bill_faulty").get("reason", "")
        note = clean(p.get("note"), 300)
        event, detail = "Faulty bill cleared", f"{label}: {reason} → {note or 'cleared'}"
    else:
        st = one(db, "SELECT status FROM fs_expense_sheet WHERE id=?", (x["sheet"],))["status"] or "Draft"
        require(st in ("Draft", "Submitted"), "A bill is marked faulty while the sheet is entered or checked, before approval. "
                "This sheet is already approved: return it to draft to hold a bill.")
        reason = clean(p.get("reason"), 300)
        require(len(reason) >= 3, "Say what is wrong with the bill (for example: date overwritten, no stamp, amount changed).")
        d["bill_faulty"] = dict(reason=reason, date=now()[:10], by=u.get("name") or "")
        event, detail = "Bill marked faulty", f"{label}: {reason}"
    db.execute("UPDATE fs_expense_line SET details=? WHERE id=?", (json.dumps(d), x["id"]))
    _log(db, u, EXPENSE, x["sheet"], event, detail)
    return dict(id=x["sheet"])


# ---------------------------------------------------------------- printed advance forms

def advance_form(db, u, aid):
    """A printable form for an advance: one layout for an advance for expenses, another for daily QR payments."""
    from html import escape
    require(u["role"] in FINANCE or u["role"] == "Auditor", "An Accounts, Signatory or Auditor login is needed.")
    a = one(db, "SELECT a.*,s.name,s.code,s.ulb,s.phone,coalesce(c.name,'') pc FROM fs_advance a JOIN fs_supervisor s ON s.id=a.supervisor "
                "LEFT JOIN fs_pc c ON c.id=s.pc WHERE a.id=?", (aid,))
    e = lambda v: escape(str(v if v is not None else ""))
    from supervisor_settlement import _inr
    qr = a["kind"] == "Advance for QR payments"
    title = "ADVANCE FOR DAILY QR PAYMENTS" if qr else ("EXPENSE PAID BEFORE BILL" if a["kind"] == "Paid before bill" else "ADVANCE FOR EXPENSES")
    last = db.execute("SELECT date,amount,kind FROM fs_advance WHERE supervisor=? AND id<? AND cancelled IS NULL ORDER BY date DESC,id DESC LIMIT 1",
                      (a["supervisor"], aid)).fetchone()
    head = [("Field supervisor", f"{a['name']} ({a['code']})"), ("Contact", a["phone"] or ""), ("ULB", a["ulb"] or ""), ("PC", a["pc"]),
            ("Date given", _ddmm(a["date"])), ("Amount", _inr(a["amount"])), ("How paid", (a["mode"] or "") + (f" · {a['reference']}" if a["reference"] else "")),
            ("Paid from", a["paid_from"] or ""), ("For" if not qr else "QR payments for", a["note"] or ""),
            ("Previous advance", f"{_ddmm(last['date'])} · {_inr(last['amount'])} ({last['kind']})" if last else "None recorded")]
    rows_ = "".join(f"<tr><th>{e(k)}</th><td>{e(v)}</td></tr>" for k, v in head)
    if qr:
        body = ("<h2>Daily QR payment record</h2><p class=sub>The supervisor fills one row for every QR payment made from this advance, "
                "and returns this form with the expense sheet.</p><table class=log><thead><tr><th>Date</th><th>Paid to (shop / auto / person)</th>"
                "<th>For what</th><th>QR / UPI transaction ID</th><th>Amount ₹</th></tr></thead><tbody>"
                + "<tr><td></td><td></td><td></td><td></td><td></td></tr>" * 15 + "</tbody><tfoot><tr><td colspan=4>Total spent by QR</td><td></td></tr>"
                "<tr><td colspan=4>Balance returned / to adjust</td><td></td></tr></tfoot></table>")
    else:
        body = ("<h2>Items / services the advance is for</h2><table class=log><thead><tr><th>Item or service</th><th>Quantity</th><th>Approx. amount ₹</th></tr></thead><tbody>"
                + "<tr><td></td><td></td><td></td></tr>" * 6 + "</tbody></table><p class=sub>The expense sheet with bills is due within 7 days of the advance.</p>")
    return f"""<!DOCTYPE html><html lang=en><head><meta charset=utf-8><title>{e(title)} {e(a['name'])}</title><style>
body{{font-family:Inter,"Segoe UI",Arial,sans-serif;margin:24px;font-size:12px;color:#111}} h1{{font-size:17px;margin:0 0 8px}} h2{{font-size:14px;margin:16px 0 4px}}
table{{border-collapse:collapse;width:100%}} th,td{{border:1px solid #888;padding:5px 7px;text-align:left;vertical-align:top}} .hdr th{{background:#f1f1f1;width:170px}}
.log td{{height:22px}} .log th{{background:#f1f1f1}} .sub{{color:#555}} .sign{{display:grid;grid-template-columns:repeat(4,1fr);gap:18px;margin-top:50px}}
.sign div{{border-top:1px solid #333;padding-top:4px;text-align:center}} .bar button{{padding:8px 14px;font:inherit}} @media print{{.bar{{display:none}}}}
</style></head><body><div class=bar><button onclick="window.print()">Print</button></div><h1>{e(title)}</h1><table class=hdr>{rows_}</table>{body}
<div class=sign><div>Received by (supervisor)</div><div>Prepared by (Accounts)</div><div>Coordinator</div><div>Authorised signatory</div></div></body></html>"""


# ---------------------------------------------------------------- routes

def build_router(user):
    from fastapi import APIRouter, Depends
    from fastapi.responses import Response
    from database import connect, transaction
    r = APIRouter(prefix="/api/review")

    @r.get("/notices")
    def get_notices(u=Depends(user)):
        with connect() as db:
            return notices(db, u)

    @r.get("/waiting")
    def get_waiting(u=Depends(user)):
        with connect() as db:
            require(u["role"] in FINANCE or u["role"] in ("PCS", "Auditor"), "Sign in to see sheets being checked.")
            return dict(items=waiting(db, u))

    @r.get("/timeline")
    def get_timeline(kind: str = "", start: str = "", end: str = "", u=Depends(user)):
        with connect() as db:
            return dict(items=timeline(db, u, kind, start, end), limit=LIMIT_DAYS)

    @r.get("/timeline.xlsx")
    def get_timeline_xlsx(kind: str = "", start: str = "", end: str = "", u=Depends(user)):
        with connect() as db:
            raw = timeline_xlsx(db, u, kind, start, end)
        return Response(raw, media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                        headers={"Content-Disposition": 'attachment; filename="Review-timeline.xlsx"'})

    @r.get("/holidays")
    def get_holidays(u=Depends(user)):
        with connect() as db:
            return dict(items=holidays(db, u))

    @r.post("/holidays")
    def post_holiday(p: dict, u=Depends(user)):
        with transaction() as db:
            return add_holiday(db, u, p)

    @r.post("/holidays/{hid}/remove")
    def post_holiday_remove(hid: int, u=Depends(user)):
        with transaction() as db:
            return remove_holiday(db, u, hid)

    @r.post("/remarks/{rid}/reply")
    def post_reply(rid: int, p: dict, u=Depends(user)):
        with transaction() as db:
            return reply_remark(db, u, rid, p)

    @r.post("/remarks/{rid}/close")
    def post_close(rid: int, p: dict, u=Depends(user)):
        with transaction() as db:
            return close_remark(db, u, rid, p)

    @r.post("/expense/{sheet_id}/received")
    def post_received(sheet_id: int, p: dict, u=Depends(user)):
        with transaction() as db:
            return set_received(db, u, sheet_id, p)

    @r.post("/expense/{sheet_id}/final-remark")
    def post_final_remark(sheet_id: int, p: dict, u=Depends(user)):
        with transaction() as db:
            return set_final_remark(db, u, sheet_id, p)

    @r.post("/expense-line/{line_id}/narration")
    def post_narration(line_id: int, p: dict, u=Depends(user)):
        with transaction() as db:
            return set_line_narration(db, u, line_id, p)

    @r.post("/expense-line/{line_id}/faulty")
    def post_faulty(line_id: int, p: dict, u=Depends(user)):
        with transaction() as db:
            return set_faulty_bill(db, u, line_id, p)

    @r.get("/advance/{aid}/print")
    def get_advance_form(aid: int, u=Depends(user)):
        from fastapi.responses import HTMLResponse
        with connect() as db:
            return HTMLResponse(advance_form(db, u, aid))

    @r.get("/{entity}/{eid}")
    def get_state(entity: str, eid: int, u=Depends(user)):
        with connect() as db:
            return state(db, u, _entity(entity), eid)

    @r.get("/{entity}/{eid}/summary")
    def get_summary(entity: str, eid: int, u=Depends(user)):
        with connect() as db:
            return summary(db, u, _entity(entity), eid)

    @r.post("/{entity}/{eid}/step")
    def post_step(entity: str, eid: int, p: dict, u=Depends(user)):
        with transaction() as db:
            return record(db, u, _entity(entity), eid, p)

    @r.post("/{entity}/{eid}/remarks")
    def post_remark(entity: str, eid: int, p: dict, u=Depends(user)):
        with transaction() as db:
            return add_remark(db, u, _entity(entity), eid, p)

    return r


def _entity(name):
    e = {"wage": WAGE, "wages": WAGE, WAGE: WAGE, "expense": EXPENSE, "expenses": EXPENSE, EXPENSE: EXPENSE}.get(name)
    require(e, "Unknown sheet.")
    return e
