"""FieldLedger v2 read API: one approval inbox, one payment ledger, global search and paging.

Everything here is read-only. Writes (submit, approve, pay) still go through the existing
endpoints, so every money rule, role check, version check and audit entry stays where it is.
Amounts come from the same domain functions the v1 screens use and are returned as decimal
strings; nothing here does arithmetic on floats.
"""
from __future__ import annotations

from decimal import Decimal
from typing import Generic, Literal, Optional, TypeVar

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel

from database import FINANCE, balances, connect, fmt, rows

T = TypeVar("T")
READERS = FINANCE | {"Auditor"}

RecordType = Literal["wage", "expense", "claim", "fooding"]
Status = Literal["Draft", "Submitted", "Verified", "Approved", "Part paid", "Paid", "Held", "Rejected", "Closed"]


class Page(BaseModel, Generic[T]):
    items: list[T]
    total: int
    page: int
    size: int


class WorkItem(BaseModel):
    key: str
    type: RecordType
    id: int
    title: str
    who: str = ""
    ulb: str = ""
    period_from: str = ""
    period_to: str = ""
    amount: Optional[str] = None
    status: Status
    raw_status: str
    waiting_on: str = ""
    problems: int = 0
    updated: str = ""


class LedgerEntry(BaseModel):
    key: str
    kind: str
    date: str
    paid_to: str
    reference: str
    amount: str
    paid_from: str = ""
    record_type: Optional[RecordType] = None
    record_id: Optional[int] = None
    record_title: str = ""
    reversed: bool = False
    reverse_reason: str = ""
    recorded_by: str = ""


class Payable(BaseModel):
    key: str
    type: RecordType
    id: int
    title: str
    who: str
    period_from: str = ""
    period_to: str = ""
    approved: str
    paid: str
    left: str
    state: str


class Metric(BaseModel):
    key: str
    label: str
    value: str
    kind: Literal["count", "money"]


class Home(BaseModel):
    user_name: str
    role: str
    queue: list[WorkItem]
    metrics: list[Metric]
    exceptions: list[dict]


class SearchHit(BaseModel):
    type: str
    id: int
    title: str
    detail: str
    status: str = ""


# ---------------------------------------------------------------------------
# Normalising the four record families into one status flow
# ---------------------------------------------------------------------------

def _paginate(items: list, page: int, size: int) -> dict:
    page, size = max(page, 1), min(max(size, 1), 200)
    start = (page - 1) * size
    return dict(items=items[start:start + size], total=len(items), page=page, size=size)


def _match(q: str, *values) -> bool:
    q = (q or "").strip().lower()
    return not q or q in " ".join(str(v or "") for v in values).lower()


def _wage_items(db, u) -> list[WorkItem]:
    import wage_comparisons as wc
    import wage_payments as wp
    if u["role"] in FINANCE:
        found = wc.listing(db, u)
        pay = wp.status_counts(db, u)
    elif u["role"] == "PCS":
        found = rows(db, "SELECT id,ulb,period_from,period_to,wage_type,status,total,blocking,created,approved FROM wage_comparison WHERE pcs=? ORDER BY id DESC", (u["id"],))
        pay = {}
    else:
        return []
    pcs = {r["id"]: r["pcs"] for r in rows(db, "SELECT id,pcs FROM wage_comparison")}
    out = []
    for c in found:
        raw = c["status"]
        paystate = (pay.get(str(c["id"])) or {}).get("state", "Unpaid")
        status = {"Draft": "Draft", "Submitted": "Submitted", "Coordinator confirmed": "Verified", "Rejected": "Rejected", "Revised": "Closed"}.get(raw)
        if raw == "Approved":
            status = "Paid" if paystate == "Paid" else "Part paid" if paystate == "Part paid" else "Approved"
        waiting = ""
        if raw == "Submitted":
            waiting = "Project coordinator" if pcs.get(c["id"]) else "Signatory"
        elif raw == "Coordinator confirmed":
            waiting = "Signatory"
        elif raw == "Draft":
            waiting = "Accounts"
        elif status in ("Approved", "Part paid"):
            waiting = "Payment"
        out.append(WorkItem(key=f"wage-{c['id']}", type="wage", id=c["id"], title=f"{c['wage_type']} · WC-{c['id']:05d}", who=c["ulb"], ulb=c["ulb"],
                            period_from=c["period_from"], period_to=c["period_to"], amount=str(c["total"]), status=status or "Draft", raw_status=raw,
                            waiting_on=waiting, problems=int(c.get("blocking") or 0), updated=c.get("approved") or c.get("created") or ""))
    return out


def _expense_items(db, u) -> list[WorkItem]:
    if u["role"] not in READERS:
        return []
    import supervisor_expenses as se
    out = []
    for x in se.listing(db, u):
        raw = x.get("status") or "Draft"
        st = x.get("state")
        status = {"Draft": "Draft", "Submitted": "Submitted", "Rejected": "Rejected"}.get(raw, "Approved")
        amount = x.get("payable")
        if raw == "Approved":
            status = "Paid" if st == "Paid" else "Part paid" if st == "Part paid" else "Approved"
            amount = x.get("approved_amount") or amount
        waiting = {"Draft": "Accounts", "Submitted": "Signatory"}.get(raw, "Payment" if status in ("Approved", "Part paid") else "")
        problems = int(x.get("flagged") or 0) + int(x.get("bills_awaited") or 0) + int(x.get("overlaps") or 0)
        out.append(WorkItem(key=f"expense-{x['id']}", type="expense", id=x["id"], title=f"Supervisor expenses · {x['supervisor_code']}", who=x["name"], ulb=x.get("ulb") or "",
                            period_from=x["period_start"], period_to=x["period_end"], amount=str(amount) if amount is not None else None, status=status,
                            raw_status=raw if raw != "Approved" else f"Approved · {st}", waiting_on=waiting, problems=problems, updated=x.get("modified") or ""))
    return out


def _claim_items(db, u) -> list[WorkItem]:
    from accounts import visible
    out = []
    for c in rows(db, "SELECT c.*,p.name person_name FROM claim c LEFT JOIN person p ON p.id=c.person ORDER BY c.id DESC"):
        if not visible(u, c):
            continue
        b = balances(db, c["id"])
        raw = c["stage"]
        status = {"Submitted": "Submitted", "Verified": "Verified", "Approved": "Approved", "On hold": "Held", "Paid": "Paid", "Rejected": "Rejected",
                  "Recovery due": "Approved"}.get(raw, "Draft")
        if raw == "Approved" and Decimal(b["allocated"]) > 0:
            status = "Part paid"
        waiting = {"Submitted": "Accounts", "Verified": "Signatory", "On hold": "Accounts"}.get(raw, "Payment" if status in ("Approved", "Part paid") else "")
        out.append(WorkItem(key=f"claim-{c['id']}", type="claim", id=c["id"], title=f"{c['kind']} claim · FL-{c['id']:05d}", who=c["person_name"] or "", ulb=c["ulb"] or "",
                            period_from=c["start"] or "", period_to=c["end"] or "", amount=b["gross"], status=status, raw_status=raw, waiting_on=waiting,
                            updated=c.get("created") or ""))
    return out


def _fooding_items(db, u) -> list[WorkItem]:
    import fooding_rosters as fr
    out = []
    for r in fr.list_rosters(db, u):
        raw = r["status"]
        status = {"Draft": "Draft", "Pending coordinator review": "Submitted", "Coordinator confirmed": "Verified", "Approved": "Approved",
                  "On hold": "Held", "Rejected": "Rejected"}.get(raw, "Draft")
        waiting = {"Draft": "Accounts", "Pending coordinator review": "Project coordinator", "Coordinator confirmed": "Signatory", "On hold": "Accounts"}.get(raw, "")
        out.append(WorkItem(key=f"fooding-{r['id']}", type="fooding", id=r["id"], title=f"Weekly fooding · FR-{r['id']:05d}", who=r.get("person_name") or r.get("name") or "",
                            ulb=r.get("ulb") or "", period_from=r["week_start"], period_to=r["week_end"], amount=str(r.get("payable") or "0"), status=status,
                            raw_status=raw, waiting_on=waiting, updated=r.get("reviewed") or r.get("created") or ""))
    return out


def all_work(db, u, types: Optional[set] = None) -> list[WorkItem]:
    items: list[WorkItem] = []
    for kind, fn in (("wage", _wage_items), ("expense", _expense_items), ("claim", _claim_items), ("fooding", _fooding_items)):
        if not types or kind in types:
            items += fn(db, u)
    return items


def needs_me(item: WorkItem, u) -> bool:
    role = u["role"]
    if role == "Signatory":
        return item.waiting_on == "Signatory"
    if role == "Accounts":
        return item.waiting_on == "Accounts" or (item.status == "Draft" and item.problems > 0)
    if role == "PCS":
        return item.waiting_on == "Project coordinator"
    return False


TABS = {
    "waiting": {"Submitted", "Verified", "Held"},
    "approved": {"Approved", "Part paid"},
    "paid": {"Paid"},
    "drafts": {"Draft"},
    "rejected": {"Rejected", "Closed"},
}


def build_v2_router(user):
    r = APIRouter(prefix="/api/v1", tags=["v2"])

    @r.get("/home", response_model=Home)
    def home(u=Depends(user)):
        with connect() as db:
            items = all_work(db, u)
            queue = [x for x in items if needs_me(x, u)]
            queue.sort(key=lambda x: (x.status != "Held", x.period_from))
            metrics, exceptions = [], []
            if u["role"] in READERS:
                import registers as rg
                d = rg.dashboard(db, u)
                want = {"approved_payable", "paid", "advances", "overdue", "documents", "pending_sign"}
                metrics = [Metric(key=m["key"], label=m["label"], value=str(m["value"]), kind=m["kind"]) for m in d["metrics"] if m["key"] in want]
                exceptions = d["exceptions"][:8]
                try:
                    import supervisor_expenses as se
                    awaited = se.awaited_bills(db, u, 0)
                    metrics.append(Metric(key="bills_awaited", label="Bills awaited from supervisors", value=str(len(awaited)), kind="count"))
                except Exception:  # pragma: no cover - older data without the bills table
                    pass
        return Home(user_name=u["name"], role=u["role"], queue=queue[:50], metrics=metrics, exceptions=exceptions)

    @r.get("/work", response_model=Page[WorkItem])
    def work(type: str = "", tab: str = "", status: str = "", q: str = "", ulb: str = "", mine: bool = False,
             page: int = 1, size: int = Query(50, le=200), u=Depends(user)):
        with connect() as db:
            types = {t for t in type.split(",") if t} or None
            items = all_work(db, u, types)
        if tab in TABS:
            items = [x for x in items if x.status in TABS[tab]]
        if status:
            items = [x for x in items if x.status == status]
        if ulb:
            items = [x for x in items if x.ulb == ulb]
        if mine:
            items = [x for x in items if needs_me(x, u)]
        items = [x for x in items if _match(q, x.title, x.who, x.ulb, x.raw_status, x.id)]
        items.sort(key=lambda x: (x.period_from or "", x.id), reverse=True)
        return _paginate(items, page, size)

    @r.get("/counts")
    def counts(u=Depends(user)):
        with connect() as db:
            items = all_work(db, u)
        return dict(approvals=sum(1 for x in items if x.status in TABS["waiting"]),
                    mine=sum(1 for x in items if needs_me(x, u)),
                    payments=sum(1 for x in items if x.status in TABS["approved"] and x.type in ("wage", "expense", "claim")),
                    drafts=sum(1 for x in items if x.status == "Draft"))

    @r.get("/payables", response_model=list[Payable])
    def payables(u=Depends(user)):
        from accounts import finance
        finance(u)
        out: list[Payable] = []
        with connect() as db:
            import wage_comparisons as wc
            import wage_payments as wp
            import supervisor_expenses as se
            import registers as rg
            pay = wp.status_counts(db, u)
            for c in wc.listing(db, u, status="Approved"):
                p = pay.get(str(c["id"])) or {}
                paid = Decimal(str(p.get("paid_amount") or 0))
                if p.get("linked") and not p["payees"]:
                    continue
                total = Decimal(str(p.get("direct_amount", c["total"])))
                out.append(Payable(key=f"wage-{c['id']}", type="wage", id=c["id"], title=f"{c['wage_type']} · WC-{c['id']:05d}", who=c["ulb"],
                                   period_from=c["period_from"], period_to=c["period_to"], approved=fmt(total), paid=fmt(paid),
                                   left=fmt(max(total - paid, Decimal(0))), state=p.get("state") or "Unpaid"))
            for x in se.listing(db, u):
                if (x.get("status") or "") != "Approved":
                    continue
                out.append(Payable(key=f"expense-{x['id']}", type="expense", id=x["id"], title=f"Supervisor expenses · {x['supervisor_code']}", who=x["name"],
                                   period_from=x["period_start"], period_to=x["period_end"], approved=str(x.get("approved_amount") or "0"),
                                   paid=str(x.get("paid") or "0"), left=str(x.get("balance") or "0"), state=x.get("state") or "Unpaid"))
            for c in rg.payables(db, u):
                start, _, end = c["period"].partition(" to ")
                out.append(Payable(key=f"claim-{c['claim']}", type="claim", id=c["claim"], title=f"{c['kind']} claim · FL-{c['claim']:05d}", who=c["employee"],
                                   period_from=start, period_to=end, approved=c["approved"], paid=c["company_paid"], left=c["remaining"],
                                   state="Part paid" if Decimal(c["company_paid"]) > 0 else "Unpaid"))
        out.sort(key=lambda p: (p.state == "Paid", p.period_from))
        return out

    def _ledger(u, q, kind, start, end, include_reversed) -> list[LedgerEntry]:
        from accounts import finance
        finance(u)
        out: list[LedgerEntry] = []
        with connect() as db:
            import wage_payments as wp
            import supervisor_payments as sp
            import registers as rg
            for w in wp.listing(db, u, start, end, include_reversed=include_reversed)["items"]:
                out.append(LedgerEntry(key=f"wp-{w['id']}", kind="Wage payment", date=w["paid_on"], paid_to=w["payee_name"], reference=w["utr"], amount=w["amount"],
                                       paid_from=w.get("paid_from") or "", record_type="wage", record_id=w["comparison"],
                                       record_title=f"{w['wage_type']} · {w['ulb']} · WC-{w['comparison']:05d}", reversed=bool(w["reversed"]),
                                       reverse_reason=w.get("reverse_reason") or "", recorded_by=w.get("author_name") or ""))
            for w in sp.listing(db, u, start, end, include_reversed=include_reversed)["items"]:
                out.append(LedgerEntry(key=f"fp-{w['id']}", kind="Supervisor expense payment", date=w["paid_on"], paid_to=w.get("name") or w.get("holder") or "",
                                       reference=w.get("utr") or "", amount=w["amount"], paid_from=w.get("paid_from") or "", record_type="expense", record_id=w["sheet"],
                                       record_title=f"Supervisor expenses · sheet {w['sheet']}", reversed=bool(w.get("reversed")),
                                       reverse_reason=w.get("reverse_reason") or "", recorded_by=w.get("author_name") or ""))
            for p in rg.payment_register(db, u, start, end):
                claim = p["allocations"][0] if p["allocations"] else None
                out.append(LedgerEntry(key=f"pm-{p['id']}", kind=p["type"], date=p["date"], paid_to=p["employee"], reference=p["ref"], amount=p["amount"],
                                       record_type="claim" if claim else None, record_id=claim["claim"] if claim else None,
                                       record_title=(claim["title"] if claim else p["purpose"]) or "", recorded_by=p.get("recorded_by") or ""))
        if kind:
            out = [x for x in out if x.kind == kind]
        out = [x for x in out if _match(q, x.paid_to, x.reference, x.record_title, x.kind, x.paid_from)]
        out.sort(key=lambda x: (x.date, x.key), reverse=True)
        return out

    @r.get("/ledger", response_model=Page[LedgerEntry])
    def ledger(q: str = "", kind: str = "", start: str = "", end: str = "", include_reversed: bool = True,
               page: int = 1, size: int = Query(50, le=200), u=Depends(user)):
        return _paginate(_ledger(u, q, kind, start, end, include_reversed), page, size)

    @r.get("/ledger/total")
    def ledger_total(q: str = "", kind: str = "", start: str = "", end: str = "", u=Depends(user)):
        live = _ledger(u, q, kind, start, end, False)
        return dict(total=fmt(sum((Decimal(x.amount) for x in live), Decimal(0))), count=len(live),
                    kinds=sorted({x.kind for x in live}))

    @r.get("/search", response_model=list[SearchHit])
    def search(q: str = Query(..., min_length=2), u=Depends(user)):
        hits: list[SearchHit] = []
        with connect() as db:
            for x in all_work(db, u):
                if _match(q, x.title, x.who, x.ulb, x.id):
                    hits.append(SearchHit(type=x.type, id=x.id, title=x.title, detail=" · ".join(v for v in (x.who, x.ulb, f"{x.period_from} to {x.period_to}") if v),
                                          status=x.status))
            if u["role"] in FINANCE:
                like = f"%{q.strip()}%"
                for w in rows(db, "SELECT w.id,w.utr,w.comparison,y.name FROM wage_payment w JOIN wage_comparison_payee y ON y.id=w.payee WHERE w.utr LIKE ? OR y.name LIKE ? LIMIT 20", (like, like)):
                    hits.append(SearchHit(type="wage", id=w["comparison"], title=f"Wage payment {w['utr']}", detail=f"Paid to {w['name']}", status="Payment"))
                for p in rows(db, "SELECT id,ref,purpose FROM payment WHERE ref LIKE ? LIMIT 20", (like,)):
                    hits.append(SearchHit(type="payment", id=p["id"], title=f"Payment {p['ref']}", detail=p["purpose"] or "", status="Payment"))
                for d in rows(db, "SELECT id,name,status FROM document WHERE name LIKE ? ORDER BY id DESC LIMIT 20", (like,)):
                    hits.append(SearchHit(type="document", id=d["id"], title=d["name"], detail="Uploaded file", status=d["status"]))
        return hits[:40]

    @r.get("/documents")
    def documents(q: str = "", status: str = "", page: int = 1, size: int = Query(50, le=200), u=Depends(user)):
        with connect() as db:
            docs = rows(db, "SELECT d.id,d.name,d.owner,d.channel,d.received,d.status,d.error,json_extract(d.result,'$.kind') kind,p.name owner_name,"
                            "m.status review_status FROM document d LEFT JOIN person p ON p.id=d.owner LEFT JOIN document_meta m ON m.document=d.id ORDER BY d.id DESC")
            if u["role"] not in FINANCE:
                own = {u["id"]} | {r_["id"] for r_ in rows(db, "SELECT id FROM person WHERE pcs=?", (u["id"],))}
                docs = [d for d in docs if d["owner"] in own]
        docs = [d for d in docs if _match(q, d["name"], d["channel"], d["kind"], d["owner_name"]) and (not status or d["status"] == status)]
        return _paginate(docs, page, size)

    return r
