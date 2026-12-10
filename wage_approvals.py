"""Persistent wage comparison sheets that are independent from payment claims."""
import json
from decimal import Decimal

from accounts import allow_doc, finance, sign
from database import amount, audit, clean, fmt, insert, now, one, require, rows
from intake import enqueue
from statements import wage_comparison_sheet
from comparison import compare, period_key

CATEGORIES = ("h", "s", "l", "d", "m")


def normalize(value):
    return " ".join(clean(value).casefold().split())


def prepare_comparisons(db, u, comparisons):
    require(isinstance(comparisons, list) and 0 < len(comparisons) <= 300,
            "Add at least one worker or group before saving the approval sheet.")
    output = []
    batch_ulb = batch_period = None
    seen = set()
    for item in comparisons:
        require(isinstance(item, dict), "A comparison row is incomplete.")
        field = dict(item.get("field") or {})
        system = dict(item.get("system") or {})
        field_doc = field.get("doc"); accounts_doc = system.get("doc")
        require(field_doc and accounts_doc and str(field_doc) != str(accounts_doc),
                "Choose separate field-worker and Scanify source files.")
        require(system.get("row") and field.get("format") in {"manual", "field-register"},
                "Run the comparison again and select the matching Scanify row.")

        # Re-read both source configurations on the server. Counts, rates and totals
        # sent by the browser are display data and must not be trusted for payroll.
        verified = compare(db, u, {"field": field, "system": {
            "doc": accounts_doc, "format": "accounts-register",
            "m_mapping": system.get("m_mapping", "combined"), "row": system["row"]}})
        require(verified["ulb_match"] and verified["period_match"],
                "The field sheet and Scanify row must have the same ULB and work period before approval.")
        field = verified["field"]
        system = verified["system"]
        ulb = clean(field.get("ulb")); period = clean(field.get("period"))
        require(ulb and period, "Every worker row needs a ULB and work period.")
        if batch_ulb is None:
            batch_ulb, batch_period = ulb, period
        require(normalize(ulb) == normalize(batch_ulb) and period_key(period) == period_key(batch_period),
                "One approval sheet can contain only one ULB and work period. Start a separate sheet for other records.")
        identity = clean(field.get("identity")); require(identity, "A worker or group name is missing.")
        key = normalize(identity)
        require(key not in seen, "This worker/group is already on the approval sheet.")
        seen.add(key)

        field_counts = field.get("categories") or {}
        system_counts = system.get("categories") or {}
        approved = verified["approved_categories"]
        expected_field = {k: amount(field_counts.get(k, "0")) for k in CATEGORIES}
        expected_system = {k: amount(system_counts.get(k, "0")) for k in CATEGORIES}
        require(all(v == v.to_integral_value() for v in (*expected_field.values(), *expected_system.values())),
                "Plate counts must be whole numbers.")
        expected_approved = {k: min(expected_field[k], expected_system[k]) for k in CATEGORIES}
        require(all(amount(approved.get(k, "-1")) == expected_approved[k] for k in CATEGORIES),
                "The source comparison changed. Run it again before saving.")
        field_total = sum(expected_field.values(), Decimal(0))
        system_total = sum(expected_system.values(), Decimal(0))
        approved_total = sum(expected_approved.values(), Decimal(0))
        require(amount(verified.get("field_total", "-1")) == field_total and
                amount(verified.get("system_total", "-1")) == system_total and
                amount(verified.get("approved_total", "-1")) == approved_total,
                "A comparison total does not match its category counts. Re-run the comparison.")

        payees = field.get("payees") or [identity]
        require(isinstance(payees, list) and 0 < len(payees) <= 20,
                "Enter the names that should appear on the approval sheet.")
        payees = [clean(name, 200) for name in payees if clean(name)]
        require(payees and len({normalize(name) for name in payees}) == len(payees),
                "Enter each payee name once.")
        persons = clean(field.get("persons"))
        if persons:
            people_count = amount(persons)
            require(people_count == people_count.to_integral_value() and int(people_count) == len(payees),
                    "The payee names must match the number of people on the field sheet.")
        field["identity"] = identity
        amount(system.get("rate", "0"), positive=True)
        field["payees"] = payees
        field["persons"] = str(len(payees))
        verified.update(field=field, system=system,
                        field_total=fmt(field_total), system_total=fmt(system_total),
                        approved_categories={k: fmt(expected_approved[k]) for k in CATEGORIES},
                        approved_total=fmt(approved_total),
                        calculated_amount=fmt(Decimal(verified["per_person_amount"]) * len(payees)))
        output.append(verified)
    return output, batch_ulb, batch_period


def create_wage_approval_sheet(db, u, p):
    finance(u)
    comparisons, ulb, period = prepare_comparisons(db, u, p.get("comparisons"))
    payload = {"comparisons": comparisons}
    raw = wage_comparison_sheet(payload)
    safe_ulb = "".join(c for c in ulb if c.isalnum() or c in " -_").strip()[:60]
    safe_period = "".join(c for c in period if c.isalnum() or c in " -_").strip()[:60]
    name = f"Wages approval - {safe_ulb} - {safe_period}.xlsx"
    workbook_doc, _ = enqueue(db, name, raw, u["id"], "Generated wage approval sheet")
    field_doc = comparisons[0]["field"]["doc"]
    accounts_doc = comparisons[0]["system"]["doc"]
    ident = insert(db, "wage_approval_sheet", ulb=ulb, period=period, status="Submitted",
                   payload=json.dumps(payload, ensure_ascii=False), workbook_doc=workbook_doc,
                   field_doc=int(field_doc), accounts_doc=int(accounts_doc), author=u["id"],
                   created=now())
    audit(db, u["id"], "Submitted wage approval sheet", "wage_approval_sheet", ident,
          f"{ulb} · {period} · {len(comparisons)} worker/group rows")
    return ident


def list_wage_approval_sheets(db, u):
    finance(u)
    result = rows(db, "SELECT * FROM wage_approval_sheet ORDER BY id DESC LIMIT 300")
    for sheet in result:
        payload = json.loads(sheet["payload"])
        comparisons = payload.get("comparisons", [])
        sheet["groups"] = len(comparisons)
        sheet["people"] = sum(len(x["field"].get("payees") or [x["field"].get("identity", "")]) for x in comparisons)
        sheet["plates"] = fmt(sum((Decimal(x["approved_total"]) for x in comparisons), Decimal(0)))
        sheet["amount"] = fmt(sum((Decimal(x["calculated_amount"]) for x in comparisons), Decimal(0)))
        sheet.pop("payload", None)
        if sheet["reviewer"]:
            sheet["reviewer_name"] = one(db, "SELECT name FROM person WHERE id=?", (sheet["reviewer"],))["name"]
    return result


def get_wage_approval_sheet(db, u, ident):
    finance(u)
    sheet = one(db, "SELECT * FROM wage_approval_sheet WHERE id=?", (ident,))
    sheet["payload"] = json.loads(sheet["payload"])
    sheet["field_source"] = one(db, "SELECT id,name FROM document WHERE id=?", (sheet["field_doc"],))
    sheet["accounts_source"] = one(db, "SELECT id,name FROM document WHERE id=?", (sheet["accounts_doc"],))
    sheet["workbook"] = one(db, "SELECT id,name FROM document WHERE id=?", (sheet["workbook_doc"],))
    comparisons = sheet["payload"].get("comparisons", [])
    for side, key in (("field_sources", "field"), ("accounts_sources", "system")):
        ids = list(dict.fromkeys(c[key].get("doc") for c in comparisons if c[key].get("doc")))
        sheet[side] = rows(db, "SELECT id,name FROM document WHERE id IN (" + ",".join("?" for _ in ids) + ")", ids) if ids else []
    if sheet["reviewer"]:
        sheet["reviewer_name"] = one(db, "SELECT name FROM person WHERE id=?", (sheet["reviewer"],))["name"]
    return sheet


def approve_wage_approval_sheet(db, u, ident, p):
    sign(u)
    sheet = one(db, "SELECT * FROM wage_approval_sheet WHERE id=?", (ident,))
    require(str(sheet["version"]) == str(p.get("version")), "This approval sheet changed. Reopen it before approving.")
    require(sheet["status"] == "Submitted", "Only a submitted wage approval sheet can be approved.")
    db.execute("UPDATE wage_approval_sheet SET status='Approved',reviewer=?,reviewed=?,version=version+1 WHERE id=?",
               (u["id"], now(), ident))
    audit(db, u["id"], "Approved wage approval sheet", "wage_approval_sheet", ident,
          clean(p.get("note")) or "Approved wage comparison sheet.")
    return ident


def download_wage_approval_sheet(db, u, ident):
    finance(u)
    sheet = one(db, "SELECT workbook_doc FROM wage_approval_sheet WHERE id=?", (ident,))
    return allow_doc(db, u, sheet["workbook_doc"])
