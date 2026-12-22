"""Read-only management comparisons and current advance reconciliation."""
from datetime import date, timedelta
from decimal import Decimal

from database import day, fmt, require, rows


def compare_payments(db, user, start, end, ulb=""):
    """Compare two equal inclusive calendar windows. No forecast or extrapolation."""
    from registers import reader, recorded_payments
    reader(user)
    first, last = date.fromisoformat(day(start)), date.fromisoformat(day(end))
    days = (last - first).days + 1
    require(1 <= days <= 366 and first.toordinal() > days, "Choose a period from 1 to 366 days.")
    previous = first - timedelta(days=days)
    payments = recorded_payments(db, previous.isoformat(), last.isoformat(), ulb)
    locations, sources = {}, {}
    totals = [Decimal(0), Decimal(0)]
    counts = [0, 0]
    for payment in payments:
        i = int(payment["date"] >= first.isoformat())
        value = Decimal(payment["amount"])
        totals[i] += value
        counts[i] += 1
        for groups, key in ((locations, payment["ulb"]), (sources, payment["source"])):
            groups.setdefault(key or "Unassigned", [Decimal(0), Decimal(0)])[i] += value

    def summarize(key, pair):
        before, current = pair
        return dict(label=key, previous=fmt(before), current=fmt(current), change=fmt(current-before))

    def breakdown(groups):
        return [summarize(k, v) for k, v in sorted(groups.items(), key=lambda x: (-x[1][1], x[0]))]

    return dict(start=first.isoformat(), end=last.isoformat(), previous_start=previous.isoformat(),
                previous_end=(first-timedelta(days=1)).isoformat(), counts=counts,
                total=summarize("Recorded payments", totals), locations=breakdown(locations), sources=breakdown(sources))


def advance_reconciliation(db, user, start="", end="", ulb=""):
    """Both advance systems, with provisional reservations separated from settled money."""
    from registers import reader, advance_register, _in
    import supervisor_settlement as ss
    reader(user)
    result = []

    def add(ref, kind, who, place, issued, due, given, settled, pending, returned):
        unassigned = Decimal(given)-settled-pending-returned
        status = ("Check excess" if unassigned < 0 else "Settled" if not pending and not unassigned
                  else "Overdue" if due and due < ss._today() else "Awaiting approval" if pending else "Open")
        result.append([ref, kind, who, place, issued, due or "", status, given, fmt(settled),
                       fmt(pending), fmt(returned), fmt(unassigned), fmt(unassigned+pending)])

    for record in advance_register(db, user, start, end, ulb)["advances"]:
        add(f"P-{record['payment']}", "Claim advance", record["employee"], record["ulb"],
            record["issued"], record["due"], record["amount"], Decimal(record["settled"]), Decimal(0), Decimal(0))

    settled, pending, returned = {}, {}, {}
    for aid, amount in db.execute("SELECT advance, amount FROM fs_prior_settlement"):
        settled[aid] = Decimal(amount)
    for aid, amount in db.execute("SELECT advance, amount FROM fs_advance_back"):
        returned[aid] = returned.get(aid, Decimal(0)) + Decimal(amount)
    # Negative sheets carry the uncovered part forward. QR spending is evidence
    # against the advance, not an additional deduction from the same amount.
    carry = {}
    for row in rows(db, """SELECT j.id,j.amount,j.sheet,j.advance,e.status FROM fs_adjust j
                           JOIN fs_expense_sheet e ON e.id=j.sheet WHERE j.advance IS NOT NULL"""):
        sid, aid = row["sheet"], row["advance"]
        if sid not in carry:
            carry[sid] = ss.carried(db, sid)
        bucket = settled if row["status"] == "Approved" else pending
        bucket[aid] = bucket.get(aid, Decimal(0)) + Decimal(row["amount"]) - carry[sid].get(row["id"], Decimal(0))
    for a in rows(db, """SELECT a.*,s.name,s.ulb FROM fs_advance a JOIN fs_supervisor s ON s.id=a.supervisor
                         WHERE a.cancelled IS NULL"""):
        if (ulb and a["ulb"] != ulb) or not _in(a["date"], start, end):
            continue
        aid = a["id"]
        add(f"FA-{aid}", a["kind"], a["name"], a["ulb"], a["date"], ss._due(a["date"]), a["amount"],
            settled.get(aid, Decimal(0)), pending.get(aid, Decimal(0)), returned.get(aid, Decimal(0)))
    return sorted(result, key=lambda r: (r[6] == "Settled", r[5], r[0]))
