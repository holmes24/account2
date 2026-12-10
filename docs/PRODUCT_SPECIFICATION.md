# FieldLedger product specification

## Product goal

Help Accounts staff move each field submission from received evidence to a defensible amount, an authorized decision, and a traceable settlement, while reducing re-keying and making the difference between those actions obvious.

## People and jobs

- **Field worker / contractor:** submit wage or expense records and supporting documents; follow the status of the record.
- **Supervisor / Project Coordinator:** identify actual workers, ULB and period; confirm shared work, exceptions, attendance and source issues.
- **Accounts reviewer:** collect documents, inspect originals, verify count/amount/rate, document corrections and deductions, and prepare approvals.
- **Signatory:** authorize the appropriate record and bank export after review.
- **Scanning department / HR support:** provide source confirmation or Tracko-field kilometre evidence where required.

## Core objects

| Object | Meaning | Must not be confused with |
|---|---|---|
| Source document | Original received file, scan, workbook, or generated report | Extracted draft values |
| Claim | A wage, expense, meal claim, or advance request submitted for review | A transfer |
| Wage comparison | Field counts reconciled to a matching Scanify/Accounts row | A submitted wage claim |
| Wage approval sheet | A saved/exportable Accounts calculation and its source links | A payable or payment |
| Approval decision | A named reviewer’s decision and reason | Payment execution |
| Company payment | Money already disbursed, with a unique reference | A planned payment or employee QR payment |
| Allocation | The part of a company payment applied to an approved claim/advance | A new payment |
| Weekly fooding roster | One worker’s day/meal eligibility and rate for a Monday–Sunday cycle | Fooding inside an expense claim |

## End-to-end workflows

### Wages

Receive the field sheet and Scanify/Accounts workbook. Match the actual worker or shared group, alias, ULB and period. Compare H/S/L/D/M independently, explain differences, use the lower available number per category, map M to Street + Slum + CT/PT/U by default, calculate at the Accounts rate, show each payee’s amount, and produce the approval register. Signatory approval is separate. Claims, FE wages, scanning wages and payment allocation remain separately identifiable.

### Expenses

Receive expense lines and bills. For every line retain the source, date, category, quantity, claimed amount, verified basis, applicable dated rate, passing amount, reviewer note and any separately proposed deduction. Apply only the proper policy version and show the arithmetic before approval. Keep QR payments, issued advances, holds, approved deductions and rejected lines distinct in the settlement.

### Weekly fooding

Load or prepare the current week’s roster, ULB and coordinator. Record each day’s breakfast/lunch/dinner eligibility, rate, additions, leave/exit, hold and meal exclusions. Obtain coordinator review and final authority approval. At the next Monday review previous-week attendance/issues, record confirmed adjustment against the following advance, and preserve who confirmed it. Keep meal claims included in regular expenses as a separate workflow.

### Advances

Request: capture the form’s date, worker/department, location, requested period, last advance, previous expense-submission status/amount, item/service, quantity, approximate value, purpose, and check/approval. Before issuance show pending expense and prior advance context. Record actual issuance with a unique reference and due date. Later allocate it to an approved settlement. The form’s seven-day submission policy is a reminder/exception for review, not an automatic salary deduction.

### Approvals and payments

Provide one named, permission-aware queue. Separate evidence review, line decision, account verification, signatory approval, payment recording, payment allocation, and reconciliation. Keep holds/rejections and their reasons visible; a changed claim must be re-reviewed. Never turn an approval into a bank transfer.

## Required user-facing outcomes

- One clearly named next action per workflow and a visible status trail.
- Source/derived/calculated/approved/payment values visually distinguished.
- Every difference can be traced to a source and decision reason.
- Amounts show the formula, policy/date and rounding rule used.
- Errors identify the missing source, field or authorization in plain language.
- Users can download the relevant approval or payment workbook without changing ledger state.
- User can open the original document beside the extracted/reviewed values.
- Layouts remain usable on desktop, tablet, and phone.

## MVP boundary

Keep the single-user/local Accounts pilot and existing SQLite architecture. Preserve current APIs and records; add only reversible, additive schema and UI changes needed to support the documented workflows. Scanify, Tracko-field, WhatsApp delivery, and bank transfer remain integration/setup boundaries unless real provider details and test credentials are available.
