"""Read the named wage-register columns, ignoring totals and bank instructions."""
import re
from datetime import date, datetime
from io import BytesIO
from openpyxl import load_workbook
from intake import safe_archive

COLUMNS=["Sr. No.","Name","Staff / Contractor / Photographer / Supervisor","ULB","No. of Persons","Scanning (S)","House Count (H/M)","Street Count (ST)","Liquid Count (L)","Dump Count (D)","Slum Count plates (P)","CT/PT/U Count","Total Plates (P)","Average per plate (Incl. PG.)","Plates Amount","Average per Scanning","Scanning amount","Photographer","Local Supervisor Wages","Net Amount","Remark / Rate per day","Submission Period"]
def key(v):
    return re.sub(r"[^a-z0-9]","",str(v or "").lower())

def read_register(raw):
    with safe_archive(raw):pass
    wb=load_workbook(BytesIO(raw),read_only=True,data_only=True)
    records=[];warnings=[];found=False
    try:
        for sheet in wb:
            cols=None
            for n,row in enumerate(sheet.values,1):
                keys=[key(v) for v in row]
                if "srno" in keys and "name" in keys:
                    if "dumpcountst" in keys:
                        keys[keys.index("dumpcountst")]="dumpcountd"
                        warnings.append(f"{sheet.title}, row {n}: the heading ‘Dump Count (ST)’ is displayed under Dump Count (D).")
                    cols=[keys.index(key(c)) if key(c) in keys else None for c in COLUMNS]
                    if cols[3] is None or cols[19] is None:cols=None
                    else:found=True
                    continue
                if not cols:continue
                values=[row[i] if i is not None and i<len(row) else None for i in cols]
                if not str(values[0]).strip().isdigit() or not values[1]:continue
                cells=[str(v).strip() if v is not None else None for v in values]
                period=cells[-1] or ""
                dates=[]
                for d,m,y in re.findall(r"(\d{1,2})[./-](\d{1,2})[./-](\d{4}|\d{2})(?!\d)",period):
                    try: dates.append(date(int(y)+(2000 if len(y)==2 else 0),int(m),int(d)).isoformat())
                    except ValueError:pass
                records.append(dict(cells=cells,dates=dates,individual="&" in period,source=f"{sheet.title}, row {n}"))
    finally:wb.close()
    if not found:raise ValueError("No wage register header with Sr. No., Name, ULB and Net Amount was found.")
    return dict(columns=COLUMNS,records=records,warnings=warnings)
