"""Extract structured daily H/S/L/D/M worker counts from field wage sheets."""
import re
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from pathlib import Path

from database import amount, fmt, require
from intake import cell, sheet_data


def norm(value):
    return re.sub(r"[^a-z0-9]", "", str(value or "").casefold())


ALIASES = {
    "identity": {"name", "worker", "workername", "workergroup", "employee", "employeename", "person"},
    "ulb": {"ulb", "ulbname", "location", "municipality"},
    "period": {"period", "workperiod", "submissionperiod", "reportingperiod"},
    "date": {"date", "workdate", "day", "dateofwork"},
    "persons": {"persons", "numberofpersons", "noofpersons", "workers"},
    "h": {"h", "house", "housecount", "hcount", "hm"},
    "s": {"s", "scanning", "scanningcount", "scancount"},
    "l": {"l", "liquid", "liquidcount", "lcount"},
    "d": {"d", "dump", "dumpcount", "dcount"},
    "m": {"m", "misc", "miscellaneous", "miscellaneouscount", "mcount", "other"},
    "total": {"totalplates", "plates", "platecount"},
    "book": {"book", "booknumber", "bookno", "bookreference", "reference"},
}


def parse_date(value):
    if isinstance(value, (datetime, date)):
        return value.date().isoformat() if isinstance(value, datetime) else value.isoformat()
    text = cell(value)
    for fmt_ in ("%Y-%m-%d", "%d.%m.%Y", "%d.%m.%y", "%d/%m/%Y", "%d/%m/%y", "%d-%m-%Y", "%d-%m-%y"):
        try:
            return datetime.strptime(text, fmt_).date().isoformat()
        except ValueError:
            pass
    return ""


def read_field_sheet(raw, extension):
    require(extension.lower() in {".xlsx", ".xls", ".csv"}, "Structured field count import supports XLSX, XLS or CSV. Enter counts manually for a photo or unsupported workbook.")
    records = {}
    warnings = []
    found_header = False
    for sheet_name, table in sheet_data(raw, extension.lower()):
        header = None
        last_identity = last_ulb = last_period = last_persons = ""
        for row_number, row in enumerate(table, 1):
            labels = [norm(v) for v in row]
            mapped = {}
            for canonical, aliases in ALIASES.items():
                ix = next((i for i, label in enumerate(labels) if label in aliases), None)
                if ix is not None:
                    mapped[canonical] = ix
            if all(k in mapped for k in ("identity", "date", "h", "s", "l", "d", "m")):
                header = mapped
                found_header = True
                continue
            if not header:
                continue
            def get(key):
                index = header.get(key)
                return cell(row[index]) if index is not None and index < len(row) else ""
            identity = get("identity")
            ulb = get("ulb") or last_ulb
            period = get("period") or last_period
            persons = get("persons") or last_persons
            raw_day = get("date")
            if identity.casefold() == "total":
                continue
            if not identity and raw_day:
                identity = last_identity
            counts = {}
            has_count = False
            invalid = False
            for key in ("h", "s", "l", "d", "m"):
                text = get(key)
                if text:
                    has_count = True
                try:
                    value = amount(text or "0")
                    require(value == value.to_integral_value(), "Plate counts must be whole numbers.")
                    counts[key] = fmt(value)
                except (ValueError, InvalidOperation):
                    warnings.append(f"{sheet_name}, row {row_number}: invalid {key.upper()} count; check the original.")
                    invalid = True
            # A sheet that gives only the plates of the day: the types stay blank, never zero.
            whole = get("total") if not has_count else ""
            if whole:
                if not whole.isdigit():
                    warnings.append(f"{sheet_name}, row {row_number}: invalid total plates; check the original.")
                    continue
                counts = dict(dict.fromkeys(counts, ""), total=whole)
            if not raw_day and not has_count and not whole:
                continue
            date_value = parse_date(row[header["date"]] if header["date"] < len(row) else None)
            if not date_value or not identity:
                warnings.append(f"{sheet_name}, row {row_number}: missing worker or work date; row skipped.")
                continue
            if invalid:
                continue
            if not ulb or not period:
                warnings.append(f"{sheet_name}, row {row_number}: ULB or work period is missing.")
            last_identity, last_ulb, last_period, last_persons = identity, ulb, period, persons
            key = (" ".join(identity.casefold().split()), " ".join(ulb.casefold().split()), " ".join(period.casefold().split()))
            record = records.setdefault(key, {"identity": identity, "ulb": ulb, "period": period, "persons": persons, "daily": [], "references": [], "source_rows": []})
            record["daily"].append({"date": date_value, **counts})
            reference = get("book")
            if reference and reference not in record["references"]:
                record["references"].append(reference)
            record["source_rows"].append(f"{sheet_name}, row {row_number}")
    require(found_header, "No daily field wage table was found. Required columns: worker/name, date, H, S, L, D and M.")
    require(records, "No dated worker count rows were found in this sheet.")
    result = []
    for index, record in enumerate(records.values(), 1):
        unsplit = [d for d in record["daily"] if "total" in d]
        totals = {k: None if unsplit else fmt(sum((Decimal(day[k]) for day in record["daily"]), Decimal(0))) for k in ("h", "s", "l", "d", "m")}
        if unsplit:
            record["total_plates"] = fmt(sum((Decimal(d["total"]) if "total" in d else sum(Decimal(d[k]) for k in "hsldm") for d in record["daily"]), Decimal(0)))
        record.update(counts=totals, reference=", ".join(record["references"]), key=str(index))
        result.append(record)
    return {"records": result, "warnings": warnings}

def image_wage_drafts(text):
    """Suggest editable rows only where the image labels identify their meaning."""
    records = []
    ulb = ""
    worker = None
    columns = []
    for raw_line in text.splitlines():
        line = raw_line.strip().strip("|").strip()
        label = re.fullmatch(r"(ULB|Worker|Team|Employee|Team name|Worker name)\s*[:=]\s*(.+)", line, re.I)
        if label:
            if label[1].lower() == "ulb":
                ulb = label[2].strip()
                if worker:
                    worker["ulb"] = ulb
            else:
                worker = {"key": str(len(records)+1), "identity": label[2].strip(), "ulb": ulb, "daily": []}
                records.append(worker)
                columns = []
            continue
        if worker is None:
            continue
        tokens = re.split(r"[\s|]+", line)
        if tokens[0].lower() == "date":
            columns = list("".join(tokens[1:]).lower())
            if sorted(columns) != sorted("hsldm"):
                columns = []
            continue
        day = parse_date(tokens[0])
        if not day:
            continue
        values = {}
        if columns and len(tokens) == 6:
            values = {key: token if token.isdecimal() else "" for key, token in zip(columns, tokens[1:])}
        else:
            pairs = re.findall(r"\b([HSLDM])\s*[:=]\s*(\d+)\b(?![.,]\d)", line, re.I)
            if len({k.lower() for k,v in pairs}) == len(pairs):
                values = {k.lower(): v for k,v in pairs}
        if values:
            worker["daily"].append({"date": day, **{k: values.get(k, "") for k in "hsldm"}})
    return {"ocr": True, "text": text, "records": records}
