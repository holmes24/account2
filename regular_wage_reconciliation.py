"""Compare explicit work-count columns from two source spreadsheets."""
import re
from decimal import Decimal
from pathlib import Path
from openpyxl.utils.cell import column_index_from_string
from accounts import allow_doc, finance
from database import DATA, amount, fmt, require, day
from intake import sheet_data, cell

def source_counts(db,u,s):
    document=allow_doc(db,u,s["doc"])
    ext=Path(document["name"]).suffix.lower()
    require(ext in {".csv",".xlsx",".xls"},"Choose a spreadsheet or CSV source.")
    data=sheet_data((DATA/"files"/document["digest"]).read_bytes(),ext)
    idx=int(s.get("sheet") or 1)-1
    require(0<=idx<len(data),"Worksheet number is outside the workbook.")
    sheet,table=data[idx]
    key=column_index_from_string(str(s.get("key") or s.get("name")).upper())-1
    name_col=column_index_from_string(str(s.get("name") or s.get("key")).upper())-1
    code_col=column_index_from_string(str(s["code"]).upper())-1 if s.get("code") else None
    ulb_col=column_index_from_string(str(s["ulb"]).upper())-1 if s.get("ulb") else None
    raw_counts=s.get("counts") or s.get("count")
    if isinstance(raw_counts,str): raw_counts=[x.strip() for x in raw_counts.split(",") if x.strip()]
    require(isinstance(raw_counts,list) and len(raw_counts)>0,"Select at least one work-count column.")
    count_cols=[column_index_from_string(str(x).upper())-1 for x in raw_counts]
    master_col=column_index_from_string(str(s["master"]).upper())-1 if s.get("master") else None
    rate_col=column_index_from_string(str(s["rate"]).upper())-1 if s.get("rate") else None
    plate_amount_col=column_index_from_string(str(s["plate_amount"]).upper())-1 if s.get("plate_amount") else None
    net_amount_col=column_index_from_string(str(s["net_amount"]).upper())-1 if s.get("net_amount") else None
    raw_components=s.get("components") or []
    if isinstance(raw_components,str): raw_components=[x.strip() for x in raw_components.split(",") if x.strip()]
    component_cols=[column_index_from_string(str(x).upper())-1 for x in raw_components]
    ulb_filter=" ".join(str(s.get("ulb_value") or "").casefold().split())
    first=int(s["first"]);last=int(s["last"])
    require(1<=first<=last<=len(table),"Select data rows within the worksheet. Exclude subtotals.")
    counts={}; issues=[]
    for n,row in enumerate(table[first-1:last],first):
        identity=cell(row[key]) if key<len(row) else ""
        label=cell(row[name_col]) if name_col<len(row) else identity
        code=cell(row[code_col]) if code_col is not None and code_col<len(row) else ""
        location=cell(row[ulb_col]) if ulb_col is not None and ulb_col<len(row) else str(s.get("ulb_value") or "")
        if ulb_filter and ulb_col is not None and " ".join(location.casefold().split())!=ulb_filter:continue
        vals=[cell(row[i]) if i<len(row) else "" for i in count_cols]
        if not identity and not any(vals):continue
        if not identity:
            issues.append(f"{sheet}, row {n}: missing employee identifier");continue
        try:
            parts=[amount(x) if x else Decimal(0) for x in vals]
            units=sum(parts,Decimal(0))
        except ValueError:
            issues.append(f"{sheet}, row {n}: invalid work count");continue
        match=" ".join(identity.casefold().split())
        match=(" ".join(location.casefold().split())+"|" if location else "")+match
        r=counts.setdefault(match,{"label":identity,"name":label,"code":code,"ulb":location,"units":Decimal(0),"rows":[],"plate_amount":Decimal(0),"net_amount":Decimal(0),"rates":set()})
        r["units"]+=units;r["rows"].append(n)
        for col,key_name in ((plate_amount_col,"plate_amount"),(net_amount_col,"net_amount")):
            if col is not None and col<len(row) and cell(row[col]):
                try:r[key_name]+=amount(cell(row[col]))
                except ValueError:issues.append(f"{sheet}, row {n}: invalid {key_name.replace('_',' ')}")
        if rate_col is not None and rate_col<len(row) and cell(row[rate_col]):
            try:r["rates"].add(fmt(amount(cell(row[rate_col]))))
            except ValueError:issues.append(f"{sheet}, row {n}: invalid wage rate")
        if master_col is not None and component_cols:
            try:
                master=amount(cell(row[master_col])) if master_col<len(row) and cell(row[master_col]) else None
                component_values=[amount(cell(row[i])) if i<len(row) and cell(row[i]) else Decimal(0) for i in component_cols]
                if master is not None and sum(component_values,Decimal(0))!=master:
                    issues.append(f"{sheet}, row {n}: component counts total {fmt(sum(component_values,Decimal(0)))} but master plate count is {fmt(master)}")
            except ValueError:
                issues.append(f"{sheet}, row {n}: invalid component or master plate count")
    for record in counts.values():
        if len(record["rates"])==1:record["rate"]=next(iter(record["rates"]))
        elif len(record["rates"])>1:
            record["rate"]=None
            issues.append(f"{sheet}: {record['name']} has more than one plate rate; review the source rows separately")
        else:record["rate"]=None
        record["plate_amount"]=fmt(record["plate_amount"])
        record["net_amount"]=fmt(record["net_amount"])
    return counts,issues

def reconcile_regular_wages(db,u,p):
    finance(u)
    require(str(p["field"]["doc"])!=str(p["system"]["doc"]),"Select two different source documents.")
    if p.get("period_from") or p.get("period_to"):
        require(p.get("period_from") and p.get("period_to"),"Enter both dates for the work period.")
        require(day(p["period_from"])<=day(p["period_to"]),"Work period end date must be on or after the start date.")
    left,a=source_counts(db,u,p["field"]);right,b=source_counts(db,u,p["system"])
    out=[]
    for key in sorted(left.keys()|right.keys()):
        x=left.get(key);y=right.get(key)
        status="Missing from field sheet" if not x else "Missing from system export" if not y else "Match" if x["units"]==y["units"] else "Count mismatch"
        r=x or y
        rate=x.get("rate") if x else None
        has_plate_amount=bool(p["field"].get("plate_amount"))
        expected=(y["units"]*Decimal(rate)) if y and rate is not None and has_plate_amount else None
        actual=Decimal(x["plate_amount"]) if x and rate is not None and has_plate_amount else None
        pay_status="Not configured" if expected is None or actual is None else "Match" if expected==actual else "Plate amount mismatch"
        out.append(dict(identity=r["label"],employee_code=(x or {}).get("code","") or (y or {}).get("code",""),employee_name=r.get("name",r["label"]),ulb=r.get("ulb","") or (y or {}).get("ulb",""),field=fmt(x["units"]) if x else None,system=fmt(y["units"]) if y else None,plate_count_difference=fmt(x["units"]-y["units"]) if x and y else None,field_plate_amount=x.get("plate_amount") if x and p["field"].get("plate_amount") else None,field_net_amount=x.get("net_amount") if x and p["field"].get("net_amount") else None,field_rate=rate,expected_plate_amount=fmt(expected) if expected is not None else None,plate_amount_difference=fmt(actual-expected) if actual is not None else None,pay_status=pay_status,field_rows=x["rows"] if x else [],system_rows=y["rows"] if y else [],status=status))
    employee_filter=" ".join(str(p.get("employee_filter") or "").casefold().split())
    if employee_filter:
        out=[r for r in out if employee_filter in " ".join((r["employee_code"],r["employee_name"],r["identity"]).casefold().split())]
    return {"period_from":p.get("period_from",""),"period_to":p.get("period_to",""),"ulb":p.get("ulb_value",""),"rows":out,"issues":a+b}
