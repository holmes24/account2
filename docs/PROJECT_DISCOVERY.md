# FieldLedger project discovery

**Discovery date:** 27 November 2026
**Project:** FieldLedger local Accounts workbench
**Workspace:** `C:\Users\Chetan\Downloads\ui-accounts\account-main`

## Product in one sentence

FieldLedger is a local finance operations workbench for reconciling work records and source documents from waste-management field teams, turning those verified records into approvals, and recording the company’s actual payments.

## What it must keep separate

1. **Intake and evidence:** a document arrives, is stored, extracted where possible, and checked by a person.
2. **Claim or wage calculation:** reported amounts and work counts are reviewed against source evidence and policy.
3. **Approval:** an authorized role accepts, holds, rejects, or changes a supported record.
4. **Payment:** a real company payment is recorded and allocated to an approved payable.

A wage comparison workbook is an approval artifact; it does not create a wage claim or a payment. A claim can be approved without a bank transfer being recorded. Exporting a bank sheet is not itself a transfer.

## Technology and runtime

- Python 3.12, FastAPI and Uvicorn; React 19 and TypeScript compiled by esbuild; SQLite.
- The static frontend is served by the same local app at `http://127.0.0.1:8784`.
- Persistent application data, original uploaded files, and the SQLite database live under `data/`.
- No Docker, external database, or required cloud service.
- The application uses additive SQLite initialization/migrations (`PRAGMA user_version=6`). The current database must be backed up before any migration work; the redesign will keep the existing database and avoid destructive schema changes.
- Project dependencies are pinned in `requirements.txt` and `package-lock.json`. There is no Git repository in this workspace, so changes cannot be compared against a tracked baseline.

## Dependency map

```mermaid
flowchart LR
  UI[React / TypeScript screens] --> API[FastAPI routes]
  API --> Logic[Accounts, comparisons, intake, wage approvals]
  Logic --> DB[(SQLite records and audit history)]
  Logic --> Files[(Private original files and generated workbooks)]
  Files --> Extract[Spreadsheet/PDF/OCR extraction queue]
  Extract --> UI
  Logic --> Export[CSV/XLSX statements and approval registers]
```

The interface is a hash-routed single-page app. `ui/main.tsx` composes the modules; `ui/forms.tsx`, `ui/review.tsx`, `ui/sheets.tsx`, `ui/compare.tsx`, and the wage-approval components provide the workflows. `server.py` owns HTTP boundaries; `accounts.py`, `comparison.py`, `wage_approvals.py`, `finance_ops.py`, `intake.py`, `field_wages.py`, and `period_wages.py` implement domain work; `database.py` owns shared data, arithmetic, roles, and migrations.

## Data model found

Core tables represent people and accounts, beneficiary and verified mappings, claims and claim lines, documents and evidence, dated rates, deductions, payments and allocations, payment batches, wage comparison checks and approval sheets, worksheet/day snapshots, and audit events. Claim lines keep money as decimal strings; payment allocations are distinct records. Original uploads are kept by digest, and generated wage sheets are stored as documents.

The model does not currently provide a first-class weekly fooding roster/meal-day record. Fooding currently enters the generic claim/line workflow, even though the SOP defines a recurring weekly advance roster. This is a material product gap to resolve additively.

## Roles and access

The app defines field roles, Project Coordinators (PCS), Accounts, and Signatory roles. Finance-only operations include account-side data, exports, comparisons, and payment handling; the Signatory role has higher approval/bank-export privileges. Claims and evidence are scoped to the worker or their PCS unless the viewer has finance access. Beneficiaries are distinct from workers and require verified mappings before a bank export or wage approval.

Authentication is local. The initial Signatory setup is available only during first-run setup; sessions use salted PBKDF2 password hashes, an HttpOnly/SameSite cookie, and a 12-hour lifetime. The live server returned the sign-in screen in this audit; authenticated data screens were therefore audited from source and public demo views, not by using a real user session.

## Integrations and honest limits

- House Scanify and Tracko-field are not live-connected. Workbooks are imported from the document inbox; Tracko distance must be supplied/verified by staff.
- WhatsApp Business intake is optional and needs provider credentials/webhook setup. WhatsApp export files can be uploaded without those credentials.
- Spreadsheet/PDF extraction and local Tesseract OCR exist. Handwriting and complex tables need human transcription and source checking. An optional local Ollama model can draft extraction suggestions; it is not a financial authority.
- No live bank transfer is made. Payment records and payment-sheet exports represent company actions that must occur outside the app.

## Local state snapshot and safeguards

Read-only inspection on 27 November 2026 found one account, three people, one wage claim, one approved wage comparison sheet, five documents, and no payment rows. These are sample/pilot records. The live database was not used for testing or modified during discovery. Test suite runs create temporary databases. The redesign must preserve this live database and compare its row counts before and after all work.

## Discovery limits

The supplied source set was found in `C:\Users\Chetan\Downloads\sahil\expenses` and included the Expense SOP, wage and expense workbooks, fooding workbook, room-accessories chart, auto/petrol chart, advance form, and wage image. Supporting WhatsApp sample images are present in `Downloads\ui-accounts`; their presence is noted for follow-up review, but no personal identifiers or bank values are reproduced here. The app was inspected live while signed out: public wage and expense worked examples rendered; other modules require a login. Route and backend behavior were also independently inspected in source.
