# FieldLedger feature inventory

Status terms: **Working** is supported in source and covered by passing tests; **Partial** means a useful path exists with material manual/configuration gaps; **Gap** means the required first-class workflow is absent or too generic.

| Current area | What exists now | Status | Direction |
|---|---|---|---|
| Overview | Date filters, action-oriented financial metrics, grouped work registers, document intake and recent-submission queue. | Partial | Add aging and due-date exceptions once operational policy is configured. |
| Wages | Separate Approval sheets, Period register, Submissions, Regular wages, FE wages, Scanning, ULB summary and Worked example. | Working/Partial | Preserve types; simplify source comparison and make “saved sheet ≠ claim ≠ payment” unmistakable. |
| Wage comparison | Read selected XLSX/XLS/CSV sources, parse daily H/S/L/D/M, compare categories, lower count, M mapping, identify rate, store approval and generate XLSX. | Working | Preserve server re-read/revalidation and source-pairing guidance. |
| Period wage register | Read an uploaded account workbook and filter by period/ULB/person. | Working/Partial | Uses the selected inbox workbook; unsupported sheets still need clear source correction. |
| Expense claims | Flexible line category, date, units/kilometres, calculation basis, amount, source locator, bill details, evidence, reviewer correction and deduction. | Partial | Add policy prompts/checklists and show a transparent per-line allowance calculation. |
| Weekly fooding | Dedicated worker/week roster, meal rates and eligibility by day, day notes, previous-week adjustment, PCS confirmation, Signatory approval and XLSX. | Working/Partial | Rates must come from an approved source or Accounts note; no roster action records money. |
| Advance request | Structured department/purpose/period/item/quantity/amount fields; required previous-advance and expense-submission checks; issuance, due date and allocation remain separate. | Working/Partial | Prior history is checked and entered by Accounts; overdue review is manual and never triggers salary deduction. |
| Approvals | Queue of submitted/verified/held items; source/evidence, claim lines, deductions, payment facts, named review actions, role checks, audit history. | Working/Partial | Queue should group by action required and expose step-level states, not a long modal-first process. |
| Payments | Record company payment, payment batches, approve batch, allocate payment, track partial/full/overpayment; XLSX bank export for Signatory. | Working | Preserve payment/non-payment boundary and reduce accidental confusion with approval. |
| Document inbox | Upload documents, digest idempotency, extraction status, source preview, drafts, retry extraction, WhatsApp webhook intake. | Partial | Add explicit source type, import wizard, extraction confidence and human verification status. |
| Documents/extraction | XLS/XLSX/CSV, PDF text/OCR, images, DOCX/text/ZIP; Tesseract and optional local Ollama. | Partial | Never label an extracted value as approved; show provenance and corrections. |
| Reports | Filter and export CSV/XLSX, statement print/PDF, analytics, Signatory bank sheet. | Partial | Provide consistent filter controls and clear data-as-of/source scope. |
| Workspace setup | Team, beneficiary, mapping, dated rate cards, connections; local first-run signatory. | Partial | Show setup completion and dated active policies per category/ULB. |
| WhatsApp | Signed Meta webhook/media fetch when credentials are configured; manual exports supported. | Partial | Make connection state clear; don’t imply it is live when unconfigured. |
| Scanify / Tracko-field | Provider boundary and workbook imports. | Partial | API/schema credentials are not supplied; present import-first behavior honestly. |
| Security and audit | Role checks, local sessions, team scope, document visibility, audit events, SQL transaction helpers. | Working/Partial | Keep account data server-side and add only isolated test sessions. |
| Migration and database | SQLite schema, additive initialization and versioned upgrade; tests use temporary DB. | Working | Additive only; preserve existing `data/` and verify before/after counts. |

## Regression baseline

`python -B test_workflows.py` passed 21 tests on 28 November 2026. In addition to the original coverage, tests verify advance history checks, period-register upload selection, fooding roster authorization/calculation/export and that roster approval does not create a payment.
