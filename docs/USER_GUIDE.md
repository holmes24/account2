# FieldLedger user guide (Accounts workbench)

Navigation is grouped as **Overview**, **Operations**, **Finance**, **Reports** and **Administration**. Dates show as DD/MM/YYYY and amounts in ₹.

## 1. Set up Scanify (Signatory)

1. **Administration → Integrations.** Paste the bearer token and select **Save token** (or have IT set `SCANIFY_TOKEN`).
2. Check the endpoints. Leave **house url** empty until the provider confirms it.
3. Select **Test connection**. The status becomes *Connected* only if the test succeeds.
4. Select **Synchronize ULB list**. In the ULB master, tick the ULBs you work with and enter your local ULB name.
5. Select **Synchronize employees (relevant ULBs)**.

## 2. Map categories and identities

- **Scanify plate totals.** H combines house and house master plates, S combines street and street master plates, L combines liquid and liquid master plates, and D uses dump plates. The separate payable M count is zero because the master plates are included in H/S/L. Raw counts remain available in the Excel export.
- **Scanify Data → Employees & identities.** Link each Scanify ID to the FieldLedger person who actually did the work (Self, Works under this ID, or Shared team). Duplicate names are flagged; check the ID, not the name. Confirming a new mapping closes the previous one from the effective date.

## 3. Fetch counts

**Scanify Data → Fetch.** Choose the ULB, period and employee (or all), then **Fetch**. The job runs in the background; you can leave the page. If the API is unavailable, use **Excel import** with the Scanify export instead. Each result is a snapshot under **Snapshots**. Use **Use selected snapshot for wage comparison** to start a comparison from it.

## 4. Wage comparison

1. **Operations → Wage comparison → New comparison.** Pick the ULB, exact period, wage type and the Scanify snapshot (or Accounts workbook).
2. Enter each worker or shared team, the supervisor counts per category, the Accounts rate and payees. For a shared team, every payee is shown separately; each is rounded half-up to the rupee.
3. The table shows Field, Accounts and Accepted (lower) counts per category, differences highlighted, and unique plates counted once.
4. Clear all **blocking issues**, then **Submit for approval**. The snapshot is locked.
5. The assigned coordinator selects **Confirm**; the Signatory then **Approves**. Return, Reject and Revise need a note.
6. Download **Excel** or **PDF**. Optionally **Create wage claims** for linked payees. Approval is not payment: record the transfer under **Finance → Payments**.

## 5. Expenses

- **Administration → Rate master.** Select **Load reference policies** to load the SOP rates as *Pending*. A Signatory confirms each with an effective date. Only confirmed policies are used.
- On an expense claim, **Verify against expense policies** shows eligible amounts per line, manual-review flags (car without authorization, auto over 23.50 km, native-place water/fooding) and duplicate bills. **Propose deductions** creates *Proposed* deductions only; a Signatory decides them.
- **Document inbox → open a document.** Correct extracted fields, then **Verify**. Every correction is kept with its before and after values. Verified records are locked unless reopened.

## 6. Fooding

From the process sheet of 12 Dec 2026. Fooding is paid as an advance for a Monday to Sunday week.

1. **Fooding → Fooding staff.** Only people on this list get fooding. Enter each person's breakfast, lunch and dinner rate, coordinator, unit, ULB and bank account once. Untick **Gets fooding** when someone stops.
2. **Fooding → Weekly list.** Choose the week and press **Add … staff to this week**, or press **Upload fooding list (Excel)** and use the office Fooding Format. The upload shows every row first; nothing is saved until you press Save. Amounts are worked out again from days and rates, because some formulas in the format are wrong. Click a name to change days, rates or a deduction.
3. Tick the staff and press **Send to coordinator**. The coordinator approves, holds or asks for a change, person by person, and Accounts gets a notice. If the coordinator does not sign in, Accounts can enter the answer for them, with a note of what was said. Accounts and coordinator decisions are in separate columns.
4. Someone on hold does not stop the others. When the coordinator releases the hold, Accounts gets a notice and that person goes for approval and payment separately. **Cancel (not to pay)** takes a person off the week; **Undo cancel** brings them back.
5. The Signatory presses **Approve for payment**. **Download list for signing** gives the hard copy with places for the coordinators and the Authorised Signature.
6. **Bank payment sheet** lists approved staff with their bank details and one merged narration. After paying, press **Record payment** and enter the UTR. FieldLedger does not send money.
7. **Leave.** Open the person in the week that was paid and tick the meals not taken. The amount comes off that person's next list by itself. If it is more than one week's fooding, the rest comes off the week after. Leave entered in advance under **Sheets being checked → Holidays and leave** is left out when the list is prepared. Wages and salary are never touched.

**All weeks, one by one** keeps the older one-person view. **Meal claims** are single meals claimed inside expenses, a separate benefit.

## 7. Advances

**Operations → Advances → Advance register.** Expenses are due 7 days after the actual issue date. Overdue advances are listed for follow-up. Salary is never deducted automatically.

## 8. Payments and reconciliation

**Finance → Payments** records actual transfers. **Finance → Reconciliation** shows unallocated, partially and fully allocated payments and outstanding payables. A payment cannot be allocated beyond its amount or the claim balance. Employee-paid QR evidence never counts as a company payment.

## 9. Reports and audit

**Reports → Report centre** has 15 reports with ULB, employee, coordinator, date and status filters, exported as Excel or PDF. **Administration → Audit log** lists every important action. The **Auditor** role can read registers, reports and the audit log and can record allocations, attach evidence and review individual expense lines under **Expenses → Expense audit**. The Signatory decides proposed deductions.

## Supervisor links (sheets, bills and QRs from the phone)

1. **Expenses → Supervisor links → Make link**, then **Copy link** and send it to that supervisor only. No login is needed: the link is the key. **Make new link** stops the old one at once.
2. On the phone (English or Hindi) the supervisor can fill an **Expense sheet** or **Wage sheet**, send **bill photos**, a **payment QR**, or a photo/Excel of a **paper sheet**. Typing is saved as they go. They see whether each sheet is with Accounts, approved or paid.
3. An expense sheet arrives under **Expenses → Uploaded supervisor sheets**. Compare and decide as usual; its bill photos go onto the saved lines. A wage sheet arrives under **Wages → Wage sheets from supervisors**: press **Start wage sheet**. QRs arrive in **QR payments**.

### End of the expense cycle: matching the supervisor's sheet

Use whichever suits the supervisor. Both end in the same comparison, and only that comparison changes the expense sheet.

**A. By link (typed on the phone).** In **Supervisor links** choose **Last expense cycle** and press **Copy expense sheet** (or **Ask for sheet**, which opens WhatsApp with the message ready). The sheet opens already filled with every expense FieldLedger has for those dates from bills, QRs and typed entries. The supervisor corrects an amount, adds what is missing, removes what is wrong, and sends it. Bills that arrive while they are filling it are added by themselves.

**B. Handwritten sheet (photo).** The supervisor sends the photo through **Paper sheet** on their link, or Accounts choose it under **Upload supervisor sheet** or **Upload bill photos**. FieldLedger reads it on this computer in about a minute. Then press **Check this sheet** in **Bill photos from supervisors**:
1. The photo is on the left and the lines read from it on the right. Click a line to see where it is on the photo.
2. Yellow lines need a closer look. **Check with the total row** compares each type with the total the supervisor wrote; “differs” means an amount is wrong or missing.
3. Correct, add or remove lines. Mark **Company QR** where the sheet says it was paid by QR. Then press **Compare with our expenses**.

Handwriting is never read perfectly. Neat sheets need few corrections; crowded ones need more. Ask for a flat, bright photo of the whole page. Both printed sheets are understood: dates down the page (older) and types down the page (Expenses Format).

**Then, for A and B:** decide each difference (use ours, use the supervisor's, type an amount, add or leave out) and press **Save final sheet**. The expense lines are updated and the sheet can go for approval.

4. **Send back to supervisor** returns a sheet with your reason. The supervisor can change a sheet only until Accounts start on it.
5. The links open only on this computer until **Start supervisor links.cmd** is run. That window gives phones outside an address for the supervisor pages only; Accounts pages stay private. This computer must stay on.

## Showing a demo

Double-click **Start demo.cmd**. It opens a separate copy at `http://localhost:8785` with made-up names, a yellow **Demo data** label on every page, and a login for each role (signatory, accounts, pc). The password is in `outputs\Demo files\Demo logins.txt`. Your real data is never opened, and the demo never connects to Scanify.

- Anything you change in the demo stays there until you double-click **Reset demo.cmd**. It makes the demo data again, with dates around today. Close the demo window first.
- `outputs\Demo files` also has a sample fooding list and a sample Scanify export to upload while you show the steps.
- To show two people at once, sign in as Accounts in one browser and as Signatory in another (or in a private window).
