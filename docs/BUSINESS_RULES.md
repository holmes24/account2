# FieldLedger business rules and source audit

**Rule handling:** `Confirmed` means explicit in the provided SOP or an accepted user instruction. `Needs setup` means the app can capture it but has no active policy/provider. `Gap` means the data model or workflow must be added. `Conflict` means the references disagree; preserve the source and ask Accounts to choose the applicable dated policy instead of hard-coding a guess.

## Wages and Scanify reconciliation

| Rule | Source | Required behavior | Current state |
|---|---|---|---|
| Compare the supervisor/field sheet against the ULB-specific Scanify/Accounts workbook. | Work SOP, “Details of Regular Wages Process”; user-approved examples | Keep both source links, source row/page and comparison result. | Implemented for workbook sources; photo/handwriting requires manual entry. |
| Confirm aliases where the download name differs from the person actually working. | SOP identity note; field sheet sample | Store actual worker, downloaded Scanify identity and who confirmed the mapping. Stop approval while identity is unresolved. | Partially implemented; confirmation is captured in the comparison flow. |
| Confirm one ULB and work period before comparing. | SOP and final account-sheet example | Reject cross-ULB/cross-period comparisons; preserve source dates and normalized match. | Implemented for wage-approval sheets. |
| Compare House, Scanning, Liquid, Dump and M separately; use the lower available count in each category. | User instruction; sample comparison | Display field, Scanify/Accounts, approved-lower and variance per category. Do not merely lower the grand total. | Implemented and regression-tested. |
| M defaults to Street + Slum + CT/PT/U. | User request and Accounts sample workbook columns | Label the mapping in the preview and exported workbook; do not silently omit mapped categories. | Implemented; preserve selected mapping with the approval. |
| Use Accounts rate, not the field sheet’s implied wage rate. | SOP; final account example | Show rate and source row; require a valid, positive rate before an approval workbook can be saved. | Implemented for the comparison tool. |
| Shared work must show one payable per person and the agreed allocation. | SOP; Panvel example | Keep total group plate count distinct from person count. Never pay the group total to every member. | Implemented in the approval export; group split still needs human confirmation. |
| Round each payee’s amount half-up to the nearest rupee. | Accepted final sample: 797×₹7.50→₹5,978 for each of two; 789×₹8→₹6,312 for each of two | Round per worker first; group total is the sum of those rounded amounts. | Implemented and regression-tested. |
| Separate regular, FE and scanning wage rules. | Expense SOP | Regular and FE can be weekly; FE may also be monthly. Scanning may be daily, weekly or monthly. Preserve the line type/frequency. | Claim types exist; keep separate in IA. |
| Weekly regular wages are processed Wednesday; monthly FE after month close. | Expense SOP | Show due timing as workflow guidance, not an automated transfer. | Not currently scheduled. |
| The supplied Panvel sheet is one illustrative ULB/period, distinct from TEST-NAGAR and July Scanify examples. | User clarification | Never join sample records by name alone; keep demo sources isolated and label them as examples. | Regression test asserts Panvel is fixture-only. |
| Saving/approving a comparison does not create a claim or execute a payment. | User clarification and current workflow | Make the artifact and its next step explicit: save/download/approve, then create or reconcile a claim only if policy calls for it; record actual payment separately. | Approval-sheet screen now names each step and repeats that approval does not submit a claim or payment. |

## Expense rules

| Rule | Source | Required behavior | Current state |
|---|---|---|---|
| Petrol entitlement is ₹2.12 × verified Tracko-field km; passing is the lower of valid bill amount and entitlement. | Work SOP; handwritten note on Auto/Petrol chart | Keep bill, kilometre source, calculation, lower amount and deduction reason visible. | Dated rate cards can represent rules; no Tracko integration or preloaded policy. |
| Local car travel is ₹6/km subject to special authority confirmation. | Work SOP | Capture authority, reference and confirmation date before passing. | Gap in dedicated control. |
| Auto uses the approved distance chart effective 1 Jan 2026, not a linear rate. | “List Of Auto Charges & Petrol Rate.jpg.jpeg” | Bands: 0.00–1.50 km ₹30, then one-km bands starting 1.51–2.50 ₹40 and increasing by ₹10 per band through 22.51–23.50 ₹250. Applicable/passing chart amount and claimed amount: use lower. QR preferred; separate auto requires senior-authority permission. Distance above 23.50 km is unspecified. | Gap unless an effective dated rate card is entered; chart is not encoded. |
| Travel evidence is category-specific: tickets, lodge/hotel tariff and cross-call, cab trip details, platform tickets, parking, toll, etc. | Work SOP and Expenses Format | Keep trip/bill evidence and verification note per line. | Generic evidence and line-detail fields exist; actual checklist is incomplete. |
| Room accessories use approved maximum price and unit caps. | “List of Room Accessories.xlsx”; work SOP | Use a dated chart, cap permitted units and retain receipt. Chart items include bucket, mug, tube light, bulb, broom, supali, water heater, fan, mop, footrest, bathroom brush and Harpic. SOP also mentions mattress, lock and cooler, not all present in chart. | Rate card can represent caps; no seeded chart. Confirm missing items before policy publication. |
| Water bottle: ₹20/day, generally one a day, no native-place eligibility; water-cane users cannot also claim bottles. | Work SOP | Check place/eligibility, days and exclusivity; special 2–3 bottle instructions need an authority reference. | Gap in explicit validation. |
| Water cane: ₹30–₹50 per 15–20 litre cane every 2–3 days, coordinator approval. | Work SOP | Record quantity, size, interval and coordinator approval. | Gap in explicit validation. |
| Fooding within regular expense claims is a separate benefit from weekly fooding; no bill in the specified case; exclude native-place workers and do not also allow bottle claim. | Work SOP | Keep an expense-meal claim distinct from weekly roster; apply the effective approved rate. | Generic Fooding claim exists; policy checks need work. |
| Stationery, room, training, parcel/courier, medical, repair/hardware, promotional, penalties, etc. require category-specific evidence or coordinator/final-authority confirmation as noted in SOP. | Work SOP; Expenses Format.xlsx | Support configurable category policy, evidence checklist, amount basis and authority exception per line. | Generic flexible category input and evidence exist; policy checklist/permissions are incomplete. |
| Expense form columns contain daily amounts and per-line totals; the bottom summary is manually annotated with total, deductions, advances, QR payments, holds and net payable. | Expenses Format.xlsx; SOP | Recompute from lines; show advance/QR/deduction/hold as distinct ledger components. | Claim settlement has these components; original workbook print area is only B1:AQ5 despite 72 rows and needs correction in the source template. |

## Fooding rules

| Rule | Source | Required behavior | Current state |
|---|---|---|---|
| Weekly fooding is Monday–Sunday, reviewed by coordinator and final authority. | Work SOP | Separate recurring roster; approval/hold per person/week, preserve changes and sign-off. | First-class roster table and submit → assigned PCS confirmation → Signatory approval flow are implemented. |
| Record eligibility by day and meal; support additions, leave, exit, hold, rate change, and meal-specific exclusion. | Work SOP; Fooding Format 4.11.26.xlsx | Calculate breakfast, lunch and dinner independently by eligible days × approved rate. | App calculates each included meal per day and retains day notes for leave, additions and exclusions; rates remain selected from an approved source or Accounts note. |
| Next Monday attendance/issues may adjust the next week’s advance only after coordinator confirmation. | Work SOP | Record prior period, confirmed issue, reviewer and following-week adjustment; no automatic salary deduction. | Adjustment requires previous-week reference and reason, then separate coordinator confirmation; coordinator and Signatory notes remain separately recorded. |
| Fooding claim inside Expenses is separate; SOP lists ₹210, ₹310 or ₹350 as approved rates. | Work SOP | Apply approved effective rate per worker/location and prevent bottle double claim. | **Conflict:** workbook examples also show other daily totals/rates. Do not hard-code a global rate; use dated authorized rate and show its source. |
| The workbook has inconsistent formulas. Rows 6 onward calculate lunch/dinner with `G` rather than each meal’s own day column `J`/`M`; the payable formula in rows 6 onward subtracts lunch rather than adding it, unlike row 5. | Fooding Format 4.11.26.xlsx | Recalculate from the input day/rate cells, flag formula/cached-value differences, and do not treat template formulas as policy. | Import must warn for differences; confirm/replace workbook formulas after Accounts validates the intended treatment. |

### Weekly fooding list (process sheet of 12 Dec 2026, added 23 Dec 2026)

| Query on the sheet | Where it is | State |
|---|---|---|
| 1. Define the fooding staff out of all field staff. | `fooding_staff`; Fooding staff tab. | Implemented and tested. |
| 2, 3. Weekly fooding advance data, linked to the specific person. | One `fooding_roster` row per person and week; Excel upload `fooding_weeks.import_list` with preview. | Implemented and tested. |
| 4. Accounts and coordinator data in separate columns. | `coord_decision`, `coord_note`, `coord_by`; Weekly list tab and printed list. | Implemented and tested. |
| 5, 7. Notice to Accounts when the coordinator approves, holds or later releases someone. | `fooding_weeks.notices`; the bell. | Implemented and tested. |
| 6. Last week's leave is deducted in the current week. | `fooding_leave`, `apply_leave`; carried on when larger than a week, never taken twice, never from salary. | Implemented and tested. |
| 7. Hold per person by Accounts or by the coordinator. | `held_by`; the others go on to approval and payment. | Implemented and tested. |
| 8. Link attendance with the fooding staff. | Leave register days are left out of new lists and ticked for review on paid weeks. Attendance is not fetched from another system. | Implemented for entered leave. |
| 9. Cancel (not to pay) and undo. | Status Cancelled, back to Draft. | Implemented and tested. |

Rates come from the fooding staff list. The format uses ₹210, ₹250 and ₹290 a day; the SOP names ₹210, ₹310 and ₹350. The upload warns when a row's rates do not add up to the daily amount written in Details.

## Advances, approval and payment

| Rule | Source | Required behavior | Current state |
|---|---|---|---|
| Check last advance, whether expenses were submitted, prior period and amount before a new request. | SOP; New-Bank Adv.format.pdf | Show previous advances and pending/late expense submissions beside request. | New requests require Accounts to record previous-advance status/date/amount and previous expense status/date/amount. This is a documented human check, not a provider lookup. |
| Bank advance form captures dates, employee/department, location, requested period, previous advance/submission, approved amount, items/services, purpose, quantity and approximate value. | New-Bank Adv.format.pdf | Preserve these as structured fields, checker and approver. | Dedicated Advances form retains department, assigned ULB, requested period, prior-history check, purpose and one or more item/quantity/amount lines. |
| Expense report due within 7 days. | New-Bank Adv.format.pdf | Show due date and overdue exception for Accounts review. The form says eventual salary deduction, but SOP does not authorize automatic deduction. | Due date possible in payment record; automatic deduction forbidden. |
| Verify worker-to-beneficiary before bank-sheet export. | App schema and user screenshots | Require verified mapping and bank details; mask account values except where Signatory export is explicitly authorized. | Implemented in backend, visible approval flow. |
| Approval is separate from payment execution. | SOP and accepted user clarification | Require approved balance before payment allocation; payment reference must be unique. | Implemented and tested. |
| Employee/field QR payment is evidence, not a company payment. | Financial workflow tests | Never settle a claim based on the worker-paid QR field alone. | Implemented and tested. |
| No over-allocation. Excess requires explicit, evidenced Signatory review as recovery due. | App approval rules | Do not initiate collection or money movement. | Implemented and regression-tested. |

## Reference data defects and ambiguities

- `Expenses Format.xlsx` has a print area through row 5 while its visible/used form extends to row 72. Repair only a generated/copy template after review; preserve the original.
- `Fooding Format 4.11.26.xlsx` has formula inconsistencies described above and examples whose rates do not match the SOP’s named rate set. Preserve raw workbook evidence; calculate from confirmed policy.
- Auto chart provides no rule above 23.50 km; do not extrapolate.
- SOP mentions accessories absent from the maximum-rate chart and does not state their prices.
- Expense exception paths (car ₹6/km, bottled-water exceptions, undocumented late fees) require named authority/coordinator confirmation, not automatic pass-through.

## Rules implemented on the `feature/scanify-integration` branch

| Rule | Where | Status |
|---|---|---|
| Scanify is read-only; fetching never creates wages, claims or payments. | `scanify.py` | Implemented, mock-tested only. |
| Snapshots are immutable; a newer fetch supersedes but never deletes; identical content is detected by hash; snapshots used by a submitted comparison are locked. | `scanify.py` | Implemented and tested. |
| Missing is not zero. Invalid or absent counts are stored empty with an issue and shown as *missing*. | `scanify.validate_*`, `map_counts` | Implemented and tested. |
| H/S/L/D map to HouseCount/StreetCount/LiquidCount/DumpCount only after Signatory approval. M stays unmapped until a mapping is approved. A Scanify field cannot be used by two categories. | `scanify.decide_mapping` | Implemented and tested. |
| Downloaded Scanify identity vs actual worker is a dated, confirmed mapping (Self / Works under this ID / Shared team). An unconfirmed mismatch blocks submission. | `scanify.decide_identity`, `wage_comparisons.compute` | Implemented and tested. |
| Comparison period must match the snapshot period exactly. | `wage_comparisons.compute` | Implemented and tested. |
| Accepted count per category = lower of field and Accounts; missing or unmapped is blocking. | `wage_comparisons.compute` | Implemented and tested. |
| Accounts rate is used; the supervisor's implied rate is shown only as a note. | `wage_comparisons.compute` | Implemented and tested. |
| Shared team: amount split per payee, each rounded half-up to the rupee with Decimal. | `wage_comparisons.compute` | Implemented and tested (₹5,977.50 → ₹5,978). |
| Unique plates count once per line, not once per payee. | `wage_comparisons.compute` | Implemented and tested. |
| Submit → coordinator Confirm (if assigned) → Signatory Approve. Return/Reject/Revise need a note. Revising after claims exist is blocked. | `wage_comparisons.action` | Implemented and tested. |
| Approval does not create claims or payments. Claims are created by a separate explicit step. | `wage_comparisons.create_claims` | Implemented and tested. |
| Policies are dated. Reference policies from the SOP load as *Pending*; only Signatory-confirmed policies with an effective date are used. Confirming closes the previous policy the day before. | `expense_policies.py` | Implemented and tested. |
| Petrol ₹2.12/km (lower of bill and entitlement); car ₹6/km only with an authorization reference; auto by band chart, no extrapolation above 23.50 km; native place → water/fooding not eligible; bottle and can not both claimed. | `expense_policies.evaluate` | Implemented and tested. |
| Policy shortfalls become *Proposed* deductions with a source document; they reduce the balance only after Signatory approval. | `expense_policies.propose_deductions` | Implemented and tested. |
| Duplicate bills: same normalized bill number and vendor, or same vendor/date/amount, across claims. | `expense_policies.duplicate_bills` | Implemented and tested. |
| Extracted fields keep confidence, per-field correction history and a human verification; verified records are locked until reopened. | `intake_review.py` | Implemented and tested. |
| Advance expenses due 7 days after actual issue; overdue listed; no automatic salary deduction. | `registers.advance_register` | Implemented and tested. |
| Fooding next week is copied from the previous roster, takes rates from a confirmed weekly meal-rate policy where one exists, and must be reviewed (checkbox and note) before submission. | `fooding_rosters.prepare_next_week` | Implemented and tested. |
| Auditor role: read-only access to registers, reports, dashboard and audit log. Creating one needs a Signatory. | `registers.py`, `accounts.py` | Implemented and tested. |

## Supervisor payment cases (added 5 Dec 2026)

| Rule | Source | Behaviour |
|---|---|---|
| Every supervisor payment and advance records how it was paid: Bank transfer, UPI, Cash or Cheque. | charan, 5 Dec 2026 | Bank transfer needs the saved bank account and UTR. UPI needs the UPI transaction ID, a cheque its number; cash takes an optional voucher number. Existing payments read as Bank transfer. |
| An expense paid straight away, before its sheet or bill, is recorded as "Paid before bill". | charan, 5 Dec 2026 | Stored with advances; needs what it was for; taken off the sheet like an advance, or returned. |
| Advances unsettled 7 days after they were given are overdue. | New-Bank Adv.format.pdf | Shown as overdue in the advances list, the sheet's settlement and the supervisor statement. No automatic salary deduction. |
| A bill may arrive after the expense is entered, approved or paid. | charan, 5 Dec 2026 | The line is marked "Bill to come" and listed under "Bills still awaited". Filing the bill (photo, "Bill received", or "No bill will come" with a reason) never changes amounts, approval or payments, and is kept in the sheet history. Paying with a bill awaited is allowed; "Hold an amount" keeps money back if wanted. |
| One statement per supervisor. | charan, 5 Dec 2026 | Advances and paid-before-bill amounts, how each was settled, every sheet with cuts, payable and payments, and the net position (company owes / supervisor holds). |

