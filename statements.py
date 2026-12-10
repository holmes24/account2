"""Produce the same statement values as the review screen, keeping decimal text exact."""
from io import BytesIO
from decimal import Decimal
from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill, Alignment
from openpyxl.utils import get_column_letter

def excel_value(value):
    if isinstance(value,str) and value.lstrip().startswith(("=","+","-","@")):
        return "'"+value
    return value

def statement(c):
    book=Workbook()
    summary=book.active
    summary.title="Statement"
    def append(sheet,*cells):
        sheet.append([excel_value(cell) for cell in cells])
    for label,value in [("Register",c["kind"]),("Submission",f"FL-{c['id']:05d}"),("Description",c["title"]),
                        ("ULB Name",c["ulb"]),("Employee Name",c["employee_name"]),("Employee ID",c["employee_id"]),
                        ("Total Code",c["total_code"]),("Identity source",c["source"]),("Designation",c["designation"]),
                        ("Coordinator",c["pcs_name"]),("From",c["start"]),("To",c["end"]),("Submitted",c["submitted"]),
                        ("Status",c["stage"]),("Claimed",c["gross"]),("Approved deductions",c["deductions"]),
                        ("Rejected amount",c["rejected"]),("After deductions and rejections",c["approved_net"]),("Hold",c["hold_amount"]),("Advances",c["advances"]),("Company QR",c["qr"]),("Direct payments",c["direct"]),("Allocated payments",c["allocated"]),("Balance",c["balance"]),("Recoverable",c["recoverable"])]:
        append(summary,label,value)
    append(summary,"Reviewed by","");append(summary,"Authorized signature","")
    detail=book.create_sheet("Lines")
    append(detail,"Transaction date","Category","Description","Basis","Quantity","Unit rate","Claimed amount","Allowance","Frequency","Workers","Source account","Confirmation","Verification","Source locator")
    for l in c["lines"]:
        append(detail,l["date"],l["category"],l["description"],l["basis"],l["qty"],l["unit_rate"],l["gross"],l["allowed"],l.get("frequency"),l.get("workers"),l.get("source_person"),l.get("confirmation"),(l["review"] or {}).get("decision"),l["locator"])
    if c["kind"]=="Wages":
        sheet=book.create_sheet("Daily work")
        append(sheet,"Line","Date","H","S","L","D","M","Total")
        for l in c["lines"]:
            for d in l["days"]:
                values=[d[k] for k in ("h","s","l","d","m")]
                append(sheet,l["id"],d["date"],*values,sum(values) if None not in values else None)
    if c["kind"]=="Expenses":
        sheet=book.create_sheet("Expense sheet")
        cats=list(dict.fromkeys(l["category"] for l in c["lines"]))
        append(sheet,"Date","Description / route",*cats,"Total")
        grouped={}
        for l in c["lines"]:
            row=grouped.setdefault((l["date"],l["description"],l["id"]),{})
            row[l["category"]]=row.get(l["category"],Decimal(0))+Decimal(l["gross"])
        for (stamp,desc,_),row in grouped.items():
            append(sheet,stamp,desc,*[str(row[k]) if k in row else None for k in cats],str(sum(row.values())))
        append(sheet,"Category totals",None,*[str(sum(r.get(k,0) for r in grouped.values())) for k in cats],c["gross"])
    audit=book.create_sheet("Approval history")
    append(audit,"Event","Recorded by","Date","Reason")
    for r in c["history"]:append(audit,r["event"],r["name"],r["time"],r["detail"])
    for sh in book:
        sh.freeze_panes="B2"
        sh.sheet_properties.pageSetUpPr.fitToPage=True
        sh.page_setup.fitToWidth=1
        sh.page_setup.fitToHeight=0
        sh.page_setup.orientation="landscape"
        for cell in sh[1]:
            cell.font=Font(bold=True,color="FFFFFF")
            cell.fill=PatternFill("solid",fgColor="214839")
        for index,column in enumerate(sh.columns,1):
            sh.column_dimensions[get_column_letter(index)].width=min(55,max(15,max(len(str(cell.value or "")) for cell in column)+3))
    out=BytesIO();book.save(out);return out.getvalue()

def wage_comparison_sheet(data):
    """Build an Accounts approval register with a line for each payee."""
    from decimal import Decimal
    comparisons=data.get("comparisons") or [data]
    book=Workbook();sheet=book.active;sheet.title="Wages for approval"
    headers=["Sr. No.","Payee name","Field worker / group","ULB","Submission period","No. of persons","H","S","L","D","M · mapped Accounts categories","Total plates","Rate per plate","Amount per worker (nearest ₹)","Workers paid","Group total amount","Field plates","Accounts plates","Difference","Calculation / source note"]
    sheet.append(["WAGES FOR PLATE WORK · APPROVAL REGISTER"]+[None]*(len(headers)-1));sheet.merge_cells(start_row=1,start_column=1,end_row=1,end_column=len(headers))
    periods=", ".join(dict.fromkeys(str(x["field"].get("period") or "") for x in comparisons))
    sheet.append(["Period(s): "+periods]+[None]*(len(headers)-1));sheet.merge_cells(start_row=2,start_column=1,end_row=2,end_column=len(headers))
    sheet.append(headers)
    totals={k:Decimal(0) for k in ("h","s","l","d","m")};all_field=Decimal(0);all_system=Decimal(0);all_amount=Decimal(0);all_count=Decimal(0);all_people=0
    row_count=0
    for index,data in enumerate(comparisons,1):
        f=data["field"];s=data["system"];approved=data["approved_categories"]
        payees=f.get("payees") or [f.get("identity") or s.get("name") or "Unassigned"]
        count=sum((Decimal(approved[k]) for k in totals),Decimal(0));rate=Decimal(str(s.get("rate") or "0"));per_person=Decimal(str(data.get("per_person_amount") or count*rate));amount=Decimal(str(data.get("calculated_amount") or per_person*len(payees)))
        field_total=Decimal(data["field_total"]);system_total=Decimal(data["system_total"])
        note=f"Lower count by category. {data['mapping']}. Per-worker wages rounded half up to the nearest rupee. Scanify row {s.get('name','')} ({s.get('source','')}); field ref {f.get('reference','')}"
        for payee_index,payee in enumerate(payees):
            sheet.append([index if payee_index==0 else None,payee,f.get("identity"),f.get("ulb"),f.get("period"),len(payees),
                          *([float(Decimal(approved[k])) for k in totals] if payee_index==0 else [None]*len(totals)),
                          float(count) if payee_index==0 else None,float(rate),float(per_person),len(payees) if payee_index==0 else None,
                          float(amount) if payee_index==0 else None,float(field_total) if payee_index==0 else None,
                          float(system_total) if payee_index==0 else None,float(field_total-system_total) if payee_index==0 else None,note])
            row_count+=1
        for k in totals:totals[k]+=Decimal(approved[k])
        all_field+=field_total;all_system+=system_total;all_amount+=amount;all_count+=count;all_people+=len(payees)
    sheet.append(["TOTAL",None,None,None,None,None,*[float(totals[k]) for k in totals],float(all_count),None,None,all_people,float(all_amount),float(all_field),float(all_system),float(all_field-all_system),"Plate totals count each worker/group once; group pay is calculated for each named payee."])
    sheet.append([]);sheet.append(["Prepared by (Accounts)",""]);sheet.append(["Checked by",""]);sheet.append(["Approved by / Signatory",""]);sheet.append(["Approval date",""])
    summary=book.create_sheet("Source comparison")
    summary.append(["Field worker / group","Scanify worker name","ULB","Period","Category","Field worker sheet","Accounts register","Approved count (lower)"])
    labels={"h":"H · House","s":"S · Scanning","l":"L · Liquid","d":"D · Dump","m":"M · As mapped on approval register"}
    for data in comparisons:
        f=data["field"];s=data["system"];approved=data["approved_categories"]
        for k in totals:summary.append([f.get("identity"),s.get("name"),f.get("ulb"),f.get("period"),labels[k],float(Decimal(f["categories"][k])),float(Decimal(s["categories"][k])),float(Decimal(approved[k]))])
        summary.append([f.get("identity"),s.get("name"),f.get("ulb"),f.get("period"),"Total",float(Decimal(data["field_total"])),float(Decimal(data["system_total"])),float(Decimal(data["approved_total"]))])
        summary.append(["Accounts ULB",s.get("ulb"),"Accounts period",s.get("period"),"Rate",s.get("rate"),"Source",s.get("source")])
        summary.append(["Field reference",f.get("reference"),"Mapping",data["mapping"]])
    daily=book.create_sheet("Field daily counts")
    daily.append(["Worker / group","ULB","Period","Date","H","S","L","D","M","Daily total"])
    for data in comparisons:
        f=data["field"]
        for item in f.get("daily",[]):
            values=[Decimal(str(item.get(k) or "0")) for k in ("h","s","l","d","m")]
            daily.append([f.get("identity"),f.get("ulb"),f.get("period"),item.get("date"),*[float(v) for v in values],float(sum(values,Decimal(0)))])
    for sh in book:
        sh.freeze_panes="A4" if sh.title=="Wages for approval" else "A2";sh.auto_filter.ref=(f"A3:T{3+row_count}" if sh.title=="Wages for approval" else sh.dimensions)
        sh.sheet_properties.pageSetUpPr.fitToPage=True;sh.page_setup.fitToWidth=1;sh.page_setup.fitToHeight=0;sh.page_setup.orientation="landscape"
        heading=3 if sh.title=="Wages for approval" else 1
        for cell in sh[heading]:cell.font=Font(bold=True,color="FFFFFF");cell.fill=PatternFill("solid",fgColor="214839");cell.alignment=Alignment(wrap_text=True,vertical="center")
        if sh.title=="Wages for approval":
            sh["A1"].font=Font(bold=True,size=15,color="FFFFFF");sh["A1"].fill=PatternFill("solid",fgColor="214839");sh["A2"].font=Font(italic=True,color="44564A")
        for col in sh.columns:
            idx=col[0].column;sh.column_dimensions[get_column_letter(idx)].width=min(55,max(14,max(len(str(c.value or "")) for c in col)+2))
        for row in sh.iter_rows():
            for cell in row:cell.alignment=Alignment(wrap_text=True,vertical="top")
    out=BytesIO();book.save(out);return out.getvalue()
