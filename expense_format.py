"""Rows in the bilingual field supervisor expense form."""

HEADS = {
    10: ('Petrol', 'Petrol Expenses', 'पेट्रोल खर्च'),
    11: ('Parking charges', 'Parking Charges', 'पार्किंग शुल्क'),
    14: ('Govt / private bus', 'Govt.Bus / Pvt.Bus', 'सरकारी बस / निजी बस'),
    15: ('Train fare', 'Train Fare', 'रेलगाड़ी का किराया'),
    16: ('Extra train charges', 'Extra Charges by Train', 'रेलगाड़ी में अतिरिक्त शुल्क'),
    17: ('Platform ticket', 'Platform Ticket', 'प्लेटफ़ॉर्म टिकट'),
    18: ('Metro', 'Traveling by Metro', 'मेट्रो से आना-जाना'),
    19: ('Cab / taxi', 'Travel by Cab/Taxi', 'कैब / टैक्सी यात्रा'),
    21: ('Hotel / Lodge', 'Hotel / Lodge Rent', 'होटल / लॉज किराया'),
    22: ('Water can deposit', 'Water Cane Deposits', 'पानी के जार की सुरक्षा राशि जमा की'),
    23: ('Water can purchase', 'Water Cane New Purchase', 'पानी का नया कैन खरीदा'),
    24: ('Water can rent', 'Water Cane Rent Payment', 'पानी के जार का किराए भुगतान किया'),
    25: ('Training', 'Expenses incurred during Training', 'प्रशिक्षण के दौरान हुए खर्च'),
    26: ('Courier', 'Courier / Parcel / Speed Post', 'कूरियर / पार्सल / स्पीड पोस्ट'),
    27: ('Porter charges', 'Porter Charges', 'पोर्टर शुल्क'),
    28: ('Transport expenses', 'Transport Expenses', 'परिवहन का खर्च'),
    29: ('Toll tax', 'Toll Tax', 'टोल टैक्स'),
    32: ('Loading charges', 'Cost of Loading Goods Exp.', 'सामान ले जाने का खर्च'),
    33: ('Unloading charges', 'Cost of Unloading Goods Exp.', 'सामान उतारने का खर्च'),
    35: ('Auto', 'Auto Charges', 'ऑटो शुल्क'),
    36: ('Stationery', 'Stationery Purchase / Expenses', 'लेखन सामग्री खरीदी / खर्च'),
    37: ('Xerox', 'Xerox Expenses', 'झेरॉक्स का खर्च'),
    38: ('Room accessories', 'Room Accessories Purchase', 'कमरे के लिए आवश्यक सामान की खरीदी'),
    41: ('Breakfast', 'Breakfast', 'नाश्ता'),
    42: ('Lunch', 'Lunch', 'दोपहर का खाना'),
    43: ('Dinner', 'Dinner', 'रात का खाना'),
    45: ('Water bottle', 'Water Bottle Purchase', 'पानी की बोतल खरीदी'),
    46: ('Room rent', 'Room Rent', 'कमरे का किराया'),
    47: ('Room water bill', 'Water Bill by Room Owner', 'कमरे के मालिक द्वारा पानी का शुल्क'),
    48: ('Room electricity bill', 'Room Electric Bill', 'कमरे का बिजली बिल'),
    49: ('Repairs', 'Repairing Charges ( Fitting etc.)', 'मरम्मत (फिटिंग शुल्क ईत्यादि)'),
    50: ('Hardware', 'Hardware Purchase', 'हार्डवेयर खरेदी'),
    51: ('Promotional expenses', 'Promotional Expenses (Sweets Purchase 3rd party Meal)', 'प्रमोशनल खर्च (मिठाइयों की खरेदी, थर्ड पार्टी का भोजन ईत्यादि)'),
    52: ('Packing cartons', 'Carton Boxes for Packing Purchase', 'पैकिंग के लिए कार्टन बॉक्स की खरेदी'),
    53: ('Medical', 'Medicine / Medical Expenses', 'दवा / चिकित्सा का खर्च'),
    54: ('Newspaper', 'News Paper Purchase', 'अखबार की खरेदी'),
    55: ('Mobile recharge', 'Mobile Recharge / Mobile Expenses', 'मोबाइल रिचार्ज / मोबाइल खर्च'),
    56: ('Donation', 'Donation', 'चंदा/देन'),
    57: ('Miscellaneous', 'Miscellaneous Expenses', 'अन्य/ अतिरिक्त खर्च'),
    58: ('Late fee / penalty / commission', 'Late Fee,Penalty (TC Charges etc.), Commission', 'विलंब शुल्क, दंड (TC शुल्क आदि), कमीशन'),
    59: ('Other', 'Other Expenses', 'अन्य खर्च'),
}

def add_form(book, sheet, footer):
    from datetime import date
    from decimal import Decimal
    from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
    from openpyxl.utils import get_column_letter

    standard = {name for name, _, _ in HEADS.values()}
    extras = sorted({name for line in sheet["lines"] for name in line["amounts"]} - standard)
    heads = {**HEADS, **{61+i: (name, name, "") for i, name in enumerate(extras)}}
    total = 62 + len(extras)
    edge = Side(style="thin", color="CCDAD8")
    def text(cell, value):
        cell.value = value or ""
        cell.data_type = "s"

    for page, offset in enumerate(range(0, max(1, len(sheet["lines"])), 10)):
        ws = book.create_sheet("Expenses Format" + (f" {page+1}" if page else ""), page)
        ws.sheet_view.showGridLines = False
        ws.freeze_panes = "E10"
        ws.sheet_properties.pageSetUpPr.fitToPage = True
        ws.page_setup.orientation = "landscape"
        ws.page_setup.paperSize = ws.PAPERSIZE_A3
        ws.page_setup.fitToWidth = 1
        ws.page_setup.fitToHeight = 1
        ws.print_area = f"A1:O{total+6}"
        ws.column_dimensions["A"].width = 5
        ws.column_dimensions["B"].width = 36
        ws.column_dimensions["C"].width = 3
        ws.column_dimensions["D"].width = 38
        for col in range(5,16):
            ws.column_dimensions[get_column_letter(col)].width = 15
        def band(r, start, end, value, color="E6F4F1"):
            ws.merge_cells(start_row=r,end_row=r,start_column=start,end_column=end)
            cell = ws.cell(r,start)
            text(cell,value)
            cell.fill = PatternFill("solid",fgColor=color)
            cell.font = Font(name="Calibri",bold=True,color="FFFFFF" if color=="134E4A" else "163B37",size=14 if r==1 else 11)
            cell.alignment = Alignment(vertical="center",wrap_text=True)
            ws.row_dimensions[r].height = 32
        band(1,1,15,"EXPENSES SHEET","134E4A")
        band(3,1,3,"Name  ·  "+sheet["name"])
        band(3,4,6,"Contact  ·  "+sheet["phone"])
        band(3,7,15,"Submitted  ·  "+sheet["submitted_on"])
        band(5,1,3,"ULB / Place  ·  "+sheet["ulb"])
        band(5,4,6,"Expenses period  ·  "+sheet["period_start"]+" to "+sheet["period_end"])
        band(5,7,15,"Coordinator  ·  "+sheet["pc_name"])
        for r,label in [(13,"Travelling expenses   /   यात्रा खर्च"),(31,"Labour charges   /   मजदूरी शुल्क"),(40,"Fooding expenses   /   खाने-पीने का खर्च")]:
            band(r,1,15,label)
        for r,(_,label,hindi) in {8:("", "Date","तारीख"),9:("", "Details of expenses","खर्चों का विवरण"),**heads,60:("", "Remark for other expenses","अन्य खर्चों के लिए टिप्पणी"),total:("", "TOTAL","कुल")}.items():
            ws.cell(r,2,label)
            ws.cell(r,4,hindi)
            ws.row_dimensions[r].height = 50 if r in (9,60) else 32
            for col in range(2,16):
                cell = ws.cell(r,col)
                cell.border = Border(bottom=edge,right=edge)
                cell.alignment = Alignment(vertical="center",wrap_text=True,horizontal="left" if col<5 else "center")
                if col>=5:
                    cell.number_format = '#,##0.00;[Red](#,##0.00);"-"'
                if r in (8,total) or col==15:
                    cell.fill = PatternFill("solid",fgColor="134E4A")
                    cell.font = Font(bold=True,color="FFFFFF")
                elif col<5 or r%2==0:
                    cell.fill = PatternFill("solid",fgColor="F1F6F5")
            if r in heads:
                ws.cell(r,15,f"=SUM(E{r}:N{r})")
        ws["O8"]="Total"
        for col,line in enumerate(sheet["lines"][offset:offset+10],5):
            ws.cell(8,col,date.fromisoformat(line["date"])).number_format="dd-mm-yyyy"
            text(ws.cell(9,col), line["description"])
            text(ws.cell(60,col), line["note"])
            for r,(name,_,_) in heads.items():
                if name in line["amounts"]:
                    ws.cell(r,col,Decimal(line["amounts"][name]))
        for col in range(5,16):
            letter = get_column_letter(col)
            ws.cell(total,col,f"=SUM({letter}10:{letter}{total-1})")
        band(total+4,5,8,"Net expenses submitted (₹)")
        ws.cell(total+4,9,f"=O{total}").number_format="#,##0.00"
        band(total+4,12,15,"Signature")
        if not page:
            for row in footer:
                ws.append(row)
            for r in range(total+5,ws.max_row+1):
                ws.cell(r,2).alignment = Alignment(wrap_text=True)
                ws.row_dimensions[r].height = 32
                ws.merge_cells(start_row=r,end_row=r,start_column=3,end_column=6)
    book.active = 0


def read_form(book, parse_date, parse_amount, fmt, require):
    items = []
    found = False
    for page, ws in enumerate(book.worksheets):
        grid = list(ws.iter_rows(max_row=85,max_col=15,values_only=True))
        if len(grid)<60 or not str(grid[7][0] or grid[7][1]).strip().lower().startswith("date") or "xerox" not in str(grid[36][0] or grid[36][1]).lower():
            continue
        found = True
        heads = {r:name for r,(name,_,_) in HEADS.items()}
        for r in range(61,len(grid)+1):
            label = grid[r-1][1]
            if label in ("Travelling","Water can","Mattress","Fooding","Room rent & bills","Parking & toll","Porter & labour","Repair & hardware"):
                heads[r] = label
            else:
                break
        for col in range(4,14):
            when = parse_date(grid[7][col])
            for row,category in heads.items():
                raw = grid[row-1][col]
                if raw in (None,"","-",0,"0","0.00"):
                    continue
                value = parse_amount(raw)
                require(value and when, f"Check the date and amount on {ws.title}, column {chr(65+col)}, row {row}.")
                items.append(dict(row=row,entry=page*10+col-3,date=when,category=category,amount=fmt(value),
                                  description=str(grid[8][col] or "")[:500],note=str(grid[59][col] or "")[:1000],payment_mode=""))
    if found:
        require(items,"Enter dated amounts in the expense form.")
        return items
