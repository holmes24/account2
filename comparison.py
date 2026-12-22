"""Compare explicit work-count columns from two source spreadsheets."""
import re
from decimal import Decimal, ROUND_HALF_UP
from pathlib import Path
from openpyxl.utils.cell import column_index_from_string
from accounts import allow_doc, finance, detail
from database import DATA, amount, fmt, require, clean
from intake import sheet_data, cell


def period_key(value):
    """Normalize date ranges so 1.11.26 and 01/11/2026 compare equally."""
    text = clean(value)
    parts = re.findall(r"(?<!\d)(?:\d{4}[-/.]\d{1,2}[-/.]\d{1,2}|\d{1,2}[-/.]\d{1,2}[-/.]\d{2,4})(?!\d)", text)
    if not parts:
        return " ".join(text.casefold().split())
    from field_wages import parse_date
    parsed = [parse_date(part) for part in parts]
    return tuple(parsed) if all(parsed) else " ".join(text.casefold().split())

def source_counts(db,u,s):
    document=allow_doc(db,u,s["doc"])
    ext=Path(document["name"]).suffix.lower()
    require(ext in {".csv",".xlsx",".xls"},"Choose a spreadsheet or CSV source.")
    data=sheet_data((DATA/"files"/document["digest"]).read_bytes(),ext)
    try: idx=int(s.get("sheet") or 1)-1
    except (TypeError,ValueError): raise ValueError("Enter a valid worksheet number.")
    require(0<=idx<len(data),"Worksheet number is outside the workbook.")
    sheet,table=data[idx]
    try:
        key=column_index_from_string(str(s["key"]).strip().upper())-1
        value=column_index_from_string(str(s["count"]).strip().upper())-1
    except ValueError: raise ValueError("Enter spreadsheet column letters for the ID and count.")
    first=int(s["first"]);last=int(s["last"])
    require(1<=first<=last<=len(table),"Select data rows within the worksheet. Exclude subtotals.")
    counts={}; issues=[]
    for n,row in enumerate(table[first-1:last],first):
        identity=cell(row[key]) if key<len(row) else ""
        count=cell(row[value]) if value<len(row) else ""
        if not identity and not count:continue
        if not identity or not count:
            issues.append(f"{sheet}, row {n}: missing identifier or count");continue
        try: units=amount(count)
        except ValueError:
            issues.append(f"{sheet}, row {n}: invalid work count");continue
        match=" ".join(identity.casefold().split())
        r=counts.setdefault(match,{"label":identity,"units":Decimal(0),"rows":[]})
        r["units"]+=units;r["rows"].append(n)
    return counts,issues

def compare(db,u,p):
    finance(u)
    require(isinstance(p,dict) and isinstance(p.get("field"),dict) and isinstance(p.get("system"),dict),
            "Choose a field worker source and a Scanify/Accounts source.")
    require(p["field"].get("doc") and p["system"].get("doc"),
            "Choose both source files before comparing.")
    require(str(p["field"]["doc"])!=str(p["system"]["doc"]),"Select two different source documents.")
    if p["field"].get("doc"):
        allow_doc(db,u,p["field"]["doc"])
    if p["field"].get("format") in {"manual","field-register"} and p["system"].get("format")=="accounts-register":
        from period_wages import read_register
        field_input=dict(p["field"])
        if field_input.get("format")=="field-register":
            from field_wages import read_field_sheet
            field_doc=allow_doc(db,u,field_input["doc"])
            field_records=read_field_sheet((DATA/"files"/field_doc["digest"]).read_bytes(),Path(field_doc["name"]).suffix.lower())["records"]
            record=next((r for r in field_records if str(r["key"])==str(field_input.get("record_key"))),None)
            require(record,"Choose a worker/group row from the field workbook again.")
            require("total_plates" not in record,"This sheet gives only total plates. Make a wage sheet on the Wages page and split them by type there.")
            label=clean(record.get("identity") or field_input.get("identity"))
            field_ulb=clean(record.get("ulb") or field_input.get("ulb"))
            field_period=clean(record.get("period") or field_input.get("period"))
            field_input.update(identity=label,ulb=field_ulb,period=field_period,
                               persons=record.get("persons") or field_input.get("persons"),
                               reference=record.get("reference") or field_input.get("reference"),
                               counts=record["counts"],daily=record["daily"])
        else:
            label=clean(field_input.get("identity"))
            field_ulb=clean(field_input.get("ulb"));field_period=clean(field_input.get("period"))
        require(label,"Enter the field sheet worker or group name.")
        field={k:amount(field_input.get("counts",{}).get(k,"0")) for k in ("h","s","l","d","m")}
        require(all(v==v.to_integral_value() for v in field.values()),"Daily plate counts must be whole numbers.")
        d=allow_doc(db,u,p["system"]["doc"])
        register=read_register((DATA/"files"/d["digest"]).read_bytes())
        candidates=[]
        m_mode=p["system"].get("m_mapping","combined")
        m_columns={"combined":(7,10,11),"street":(7,),"slum":(10,),"ctptu":(11,)}
        require(m_mode in m_columns,"Choose a valid Accounts category mapping for M.")
        for rec in register["records"]:
            c=rec["cells"]
            candidates.append({"row":int(rec["source"].rsplit("row ",1)[-1]),"name":c[1],"ulb":c[3],"period":c[21],"persons":c[4],"rate":c[13],"plates_amount":c[14],"net":c[19],"remark":c[20],"individual":rec["individual"],"source":rec["source"],"categories":{"h":c[6] or "0","s":c[5] or "0","l":c[8] or "0","d":c[9] or "0","m":fmt(sum((amount(str(c[i] or "0")) for i in m_columns.get(m_mode,m_columns["combined"])),Decimal(0)))}})
        if not p["system"].get("row"):
            norm=lambda value:" ".join(clean(value).casefold().split())
            matching=[r for r in candidates if norm(r["name"])==norm(label) and norm(r["ulb"])==norm(field_ulb) and period_key(r["period"])==period_key(field_period)]
            return {"candidates":candidates,"suggested_row":matching[0]["row"] if len(matching)==1 else None,"field":{**field_input,"identity":label,"ulb":field_ulb,"period":field_period,"categories":{k:fmt(v) for k,v in field.items()}},"issues":register["warnings"]}
        try: selected_row=int(p["system"]["row"])
        except (TypeError,ValueError): raise ValueError("Choose a valid Scanify/Accounts row.")
        selected=next((r for r in candidates if r["row"]==selected_row),None)
        require(selected,"Choose a valid Accounts register row.")
        selected={**selected,"doc":p["system"]["doc"],"m_mapping":m_mode}
        system={k:amount(selected["categories"][k]) for k in field}
        approved={k:min(field[k],system[k]) for k in field}
        mapping_text={"combined":"Street + Slum + CT/PT/U","street":"Street count only","slum":"Slum count only","ctptu":"CT/PT/U count only"}.get(m_mode,"Street + Slum + CT/PT/U")
        normalize=lambda value:" ".join(clean(value).casefold().split())
        payees=field_input.get("payees") or [label]
        if isinstance(payees,str):payees=[x.strip() for x in re.split(r"[,;\n]+",payees) if x.strip()]
        persons=clean(field_input.get("persons"))
        if persons:
            n=amount(persons);require(n==n.to_integral_value() and int(n)==len(payees),"Enter one payee name for each person in the field group.")
        field_record={**field_input,"identity":label,"ulb":field_ulb,"period":field_period,"categories":{k:fmt(v) for k,v in field.items()},"payees":payees,"persons":str(len(payees))}
        result={"field":field_record,"system":selected,"approved_categories":{k:fmt(v) for k,v in approved.items()},"field_total":fmt(sum(field.values(),Decimal(0))),"system_total":fmt(sum(system.values(),Decimal(0))),"approved_total":fmt(sum(approved.values(),Decimal(0))),"ulb_match":normalize(p["field"].get("ulb"))==normalize(selected["ulb"]),"period_match":period_key(p["field"].get("period"))==period_key(selected["period"]),"issues":register["warnings"],"mapping":f"H=House; S=Scanning; L=Liquid; D=Dump; M={mapping_text}"}
        rate=amount(str(selected["rate"] or "0"));result["per_person_amount"]=fmt((Decimal(result["approved_total"])*rate).quantize(Decimal("1"),rounding=ROUND_HALF_UP));result["calculated_amount"]=fmt(Decimal(result["per_person_amount"])*len(payees))
        return result
    if p["field"].get("format")=="manual":
        label=clean(p["field"].get("identity"));require(label,"Enter the worker or shared group as written on the supervisor sheet.")
        units=amount(p["field"].get("count"));left={" ".join(label.casefold().split()):{"label":label,"units":units,"rows":[p["field"].get("reference") or "manual entry"]}};a=[]
    else:left,a=source_counts(db,u,p["field"])
    if p["system"].get("format")=="accounts-register":
        from period_wages import read_register
        document=allow_doc(db,u,p["system"]["doc"])
        register=read_register((DATA/"files"/document["digest"]).read_bytes())
        right={};b=register["warnings"]
        rows=p["system"].get("rows") or []
        selected={int(n) for n in rows if str(n).isdigit()}
        for rec in register["records"]:
            row_no=int(rec["source"].rsplit("row ",1)[-1])
            if selected and row_no not in selected:continue
            c=rec["cells"]
            identity=" ".join(str(c[1] or "").casefold().split())
            if not identity:continue
            item=right.setdefault(identity,{"label":c[1],"units":Decimal(0),"rows":[],"ulb":c[3],"rate":c[13],"amount":c[14],"net":c[19],"period":c[21],"shared":rec["individual"],"categories":{}})
            item["units"]+=amount(str(c[12] or "0"));item["rows"].append(row_no)
            for label,index in (("Scanning",5),("House",6),("Street",7),("Liquid",8),("Dump",9),("Slum",10),("CT/PT/U",11)):
                v=c[index]
                if v not in (None,""):
                    try:item["categories"][label]=fmt(Decimal(item["categories"].get(label,"0"))+amount(str(v)))
                    except ValueError:pass
        # Keep the parsed register context on the result for ULB/period and rate review.
        p["system"]["register_warnings"]=b
    else:
        right,b=source_counts(db,u,p["system"])
    out=[]
    for key in sorted(left.keys()|right.keys()):
        x=left.get(key);y=right.get(key)
        status="Missing from field sheet" if not x else "Missing from system export" if not y else "Match" if x["units"]==y["units"] else "Count mismatch"
        out.append(dict(identity=(x or y)["label"],field=fmt(x["units"]) if x else None,system=fmt(y["units"]) if y else None,field_rows=x["rows"] if x else [],system_rows=y["rows"] if y else [],status=status,ulb=y.get("ulb") if y else None,rate=y.get("rate") if y else None,amount=y.get("amount") if y else None,net=y.get("net") if y else None,period=y.get("period") if y else None,shared=y.get("shared",False) if y else False,categories=y.get("categories",{}) if y else {}))
    return {"rows":out,"issues":a+b,"rule":"Use the lower available count as the comparison baseline; Accounts confirms identity, shared-work allocation, ULB and period before approving the wage line."}

def save_wage_check(db,u,p):
    import json
    from database import audit, clean, insert, now, one
    finance(u); claim=detail(db,u,p["claim"])
    require(claim["kind"]=="Wages" and claim["stage"] in {"Submitted","Verified","On hold"},"Select an open wages submission.")
    require(claim["version"]==p.get("version"),"The wages record changed. Reopen comparison.")
    line=one(db,"SELECT * FROM line WHERE id=? AND claim=?",(p["line"],claim["id"]))
    require(line["basis"]=="Per plate","Choose a per-plate wages line so the approved plate count and Accounts rate update the wage amount.")
    require(str(p["field"]["doc"])!=str(p["system"]["doc"]),"Select two distinct source documents.")
    if p["field"].get("format")=="manual":
        allow_doc(db,u,p["field"]["doc"])
        label=clean(p["field"].get("identity"));counts=p["field"].get("counts") or {}
        field_units=sum((amount(counts.get(k,"0")) for k in ("h","s","l","d","m")),Decimal(0)) if counts else amount(p["field"].get("count"))
        left={" ".join(label.casefold().split()):{"label":label,"units":field_units,"rows":[p["field"].get("reference") or "manual entry"]}}
    else:left,_=source_counts(db,u,p["field"])
    a=left.get(" ".join(clean(p.get("field_key")).casefold().split()))
    if p["system"].get("format")=="accounts-register":
        from period_wages import read_register
        d=allow_doc(db,u,p["system"]["doc"]);register=read_register((DATA/"files"/d["digest"]).read_bytes())
        match=" ".join(clean(p.get("system_key")).casefold().split())
        b=None
        m_columns={"combined":(7,10,11),"street":(7,),"slum":(10,),"ctptu":(11,)}
        misc=m_columns.get(p["system"].get("m_mapping","combined"),m_columns["combined"])
        for record in register["records"]:
            if p["system"].get("row") and int(record["source"].rsplit("row ",1)[-1])!=int(p["system"]["row"]):continue
            c=record["cells"]
            if p["system"].get("row") or " ".join(str(c[1] or "").casefold().split())==match:
                if b is None:b={"label":c[1],"units":Decimal(0),"rows":[]}
                b["units"]+=sum((amount(str(c[i] or "0")) for i in (6,5,8,9,*misc)),Decimal(0));b["rows"].append(int(record["source"].rsplit("row ",1)[-1]))
    else:
        right,_=source_counts(db,u,p["system"])
        b=right.get(" ".join(clean(p.get("system_key")).casefold().split()))
    require(a or b,"Choose at least one source identity.")
    reason=clean(p.get("note"));require(reason,"Confirm the actual worker and explain your calculation.")
    sharing=clean(p.get("sharing_note"));require(sharing in {"individual","shared-equal","shared-agreed","shared-unsure"},"Select how the worker’s count relates to shared work.")
    if sharing.startswith(("shared-equal","shared-agreed","shared-unsure")):
        require(len(reason)>=8,"For shared work, describe the group allocation in the decision reason.")
    external_rate=lambda k:fmt(amount(p[k])) if p.get(k) not in (None,"") else None
    units=amount(line["qty"]);rate=amount(line["unit_rate"]);approved_count=amount(p.get("approved_count"))
    require(approved_count==approved_count.to_integral_value(),"Approved properties must be a whole count.")
    if a and b:
        require(approved_count<=min(a["units"],b["units"]),"Approved count cannot exceed the lower source count. Resolve the source difference first.")
    if p.get("system_rate") not in (None,""):rate=amount(p["system_rate"])
    units=approved_count
    db.execute("UPDATE line SET qty=?,unit_rate=?,gross=? WHERE id=?",(fmt(units),fmt(rate),fmt(units*rate),line["id"]))
    ident=insert(db,"wage_check",line=line["id"],field_doc=p["field"]["doc"],system_doc=p["system"]["doc"],
        field_config=json.dumps(p["field"]),system_config=json.dumps(p["system"]),
        field_key=a["label"] if a else None,system_key=b["label"] if b else None,
        field_count=fmt(a["units"]) if a else None,system_count=fmt(b["units"]) if b else None,
        approved_count=fmt(approved_count),field_rate=external_rate("field_rate"),system_rate=external_rate("system_rate"),
        approved_rate=fmt(rate),pay_units=fmt(units),confirmation=(f"{sharing}: " if sharing else "")+reason,reviewer=u["id"],created=now())
    for doc in [p["field"]["doc"],p["system"]["doc"]]:
        db.execute("INSERT OR IGNORE INTO evidence VALUES(?,?)",(claim["id"],doc))
        db.execute("INSERT OR IGNORE INTO line_attachment VALUES(?,?)",(line["id"],doc))
    if p.get("approval_sheet"):
        from statements import wage_comparison_sheet
        from intake import enqueue
        raw=wage_comparison_sheet(p["approval_sheet"])
        sheet_doc,_=enqueue(db,f"Wages approval - {claim['title']}.xlsx",raw,u["id"],"Generated wages approval sheet")
        db.execute("INSERT OR IGNORE INTO evidence VALUES(?,?)",(claim["id"],sheet_doc))
        db.execute("INSERT OR IGNORE INTO line_attachment VALUES(?,?)",(line["id"],sheet_doc))
    db.execute("UPDATE claim SET stage=CASE WHEN stage='Verified' THEN 'Submitted' ELSE stage END,version=version+1 WHERE id=?",(claim["id"],))
    audit(db,u["id"],"Reconciled wage sources","claim",claim["id"],f"Line {line['id']} · "+reason)
    return ident

