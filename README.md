# FieldLedger

FieldLedger is a local accounts workbench for waste-management field teams. Open http://127.0.0.1:8784 on the computer running the server. This branch includes the compiled React frontend. Install Python 3.12 on the host.

**Home and office access** — follow [Private access](docs/PRIVATE_ACCESS.md) to run one shared workspace without Codex. Use **Start private FieldLedger.cmd** for that workspace. The original launcher still opens a separate local installation. See [Progress and review](PROGRESS.md) for changes, verification and remaining risks.

## Try the worksheets

Open **Wages → Worked example** for the 119-plate daily grid. **Expenses → Worked example** opens the settlement. Change the demo deduction status to compare its two balances. The public endpoint `GET /api/scanify/demo` serves an isolated fictional directory and two examples. The authenticated directory in `GET /api/state` uses the local team. External employee IDs and Total Code stay empty until a provider has supplied them. Total Code is an opaque external value. The provider boundary is in `worksheets.py`. Live integration needs the vendor's base URL, authentication contract and employee, ULB and dated work-report schemas.

A submitted wage claim saves its worker, period, wage line and evidence. The Accounts approval-sheet flow is separate: open **Wages → Approval sheets → Prepare approval sheet**, select the saved supervisor source and the matching Scanify/Accounts workbook, then compare workers for the same ULB and period. Structured XLSX, XLS and CSV field sheets fill daily H/S/L/D/M counts directly from the selected source row; supervisor images use local OCR to suggest editable workers and dated plate counts. Accounts checks the suggestions and fills unreadable fields from the original. The server re-reads the Accounts row and structured field row before saving. It compares each category and uses the lower count. M maps to Street + Slum + CT/PT/U by default. Enter each payee name; a shared group prints one line per worker, with the amount per worker and group total shown separately. Per-worker amounts round half up to the nearest rupee, matching the supplied final sample. **Save final sheet for approval** stores the comparison and final Excel in the app; the record appears under **Wages → Approval sheets**. Download that Excel to share or print it. A Signatory can record approval in the app. This step does not create a payroll claim or record a payment. Actual payment recording remains separate under **Payments**.

The additive SQLite migration creates sheet_header, line_worksheet, wage_day, line_attachment, line_review, original_line, wage_check, payment_batch and batch_item. Existing records without an identity snapshot are labelled as legacy. Existing financial source images and the live database stay outside the distributable. The team directory can include state and city. The running balance separates held and rejected amounts from approved deductions. Only a signatory can record an evidenced overpayment as a recovery due. A confirmed excess never initiates a collection or bank transfer. The existing role and team restrictions apply. Batch and reconciliation writes are authenticated at `POST /api/payment-batches`, `POST /api/payment-batches/{id}` and `POST /api/wage-checks`. A statement downloads from `GET /api/statements/{id}/xlsx`. The review screen also supports printing to PDF.

## Accounts workbench additions (feature/scanify-integration)

Navigation is grouped as **Overview** (dashboard), **Operations** (Document inbox, Scanify Data, Expenses, Wage comparison, Wages, Fooding, Advances), **Finance** (Approvals, Payments, Reconciliation), **Reports** (Reports, Report centre) and **Administration** (Workspace setup, Rate master, Integrations, Audit log).

- **Scanify (read-only).** Configure under **Integrations**; see [docs/API_CONFIGURATION.md](docs/API_CONFIGURATION.md). The token stays on the server. Background jobs store immutable snapshots; Excel import is the fallback. Live access is untested; only mocks were used.
- **Wage comparison.** Field counts vs a Scanify snapshot or Accounts workbook, lower count per H/S/L/D/M, Accounts rates, per-payee half-up rounding, unique plates, coordinator then Signatory approval, Excel/PDF. Approval is not payment.
- **Rate master.** Dated expense policies (petrol, car, auto chart, water, room accessories, fooding). Only Signatory-confirmed policies apply. Expense lines can be verified against them, with proposed (not automatic) deductions and duplicate-bill checks.
- **Registers and reports.** Advance register (7-day due date, overdue, no salary deduction), payment allocation and payables, dashboard from live data, 15 filtered Excel/PDF reports, audit log, **Auditor** access to expense review and reporting.

Guides: [User guide](docs/USER_GUIDE.md) · [Business rules](docs/BUSINESS_RULES.md) · [QA report](docs/QA_REPORT.md) · [Limitations and external dependencies](docs/LIMITATIONS.md). Environment variable names are in `.env.example`; FieldLedger does not load `.env` itself.

Run all tests with `.\.venv\Scripts\python.exe -B run_tests.py`. No new Python or npm dependencies were added. Back up the `data` folder before first starting this version; the schema migration (to version 8) only adds tables and columns.

New modules: `scanify.py`, `wage_comparisons.py`, `expense_policies.py`, `intake_review.py`, `registers.py`, `pdf.py`, `extensions.py` (routes), `test_extensions.py`, `run_tests.py`; UI in `ui/workbench.tsx`, `ui/scanify.tsx`, `ui/wagecompare.tsx`, `ui/admin.tsx` and `static/workbench.css`.

## First use

1. Select **Set up workspace** and create the first named signatory login. This account can administer the workspace, check records and authorize payments. The application starts with an empty database.
2. Under **Workspace setup → Team**, add your project coordinators first, then the FS, LS and LSS who report to each coordinator. Add Accounts and Signatory logins as needed. A person may be entered without a login.
3. Add beneficiaries separately and verify each worker-to-beneficiary mapping with a confirmation reference. Bank sheet export requires account and IFSC details.
4. Upload approved policies and supporting files in **Document inbox**. Publish dated rates in **Workspace setup → Rate cards**. Enter the category that will appear on claim lines, the location or `*`, the effective date, the band and the source. For room items, use the item name as the category and **Capped units** for the maximum quantity and price per unit. No sample amounts, staff or rate cards are loaded automatically.
5. Open a document to see its source and draft entries. Check the identity, reporting period, amounts and pay basis before submitting. A submission can also be entered directly in its register with multiple evidence-linked lines.

## Registers

| Area | Main workflow |
| --- | --- |
| Wages | **Approval sheets** compares field-supervisor counts with Scanify/Accounts data and saves the final approval workbook. **Submissions** and the Regular, FE and Scanning tabs retain individual payroll claims and their source work IDs. |
| Expenses | Enter dated claim lines, verified units or kilometres and the original amount. Dated rate cards suggest passing amounts. Accounts records corrections or proposes a sourced deduction. Reviewers can attach Tracko-field and bill evidence. |
| Fooding | Prepare a separate Monday–Sunday roster for one worker. Mark breakfast, lunch and dinner by day, note leave/additions/exclusions, cite the approved rate source, then send to the assigned PCS and Signatory. Export the approved roster; record any real payment separately. Individual meal claims remain in Expenses. |
| Advances | Submit a structured request with department, purpose, requested period, items, quantity, amount, previous advance and expense-submission check. Accounts reviews it, then records any actual advance with a unique reference and due date. Allocate it later to a settlement. The request does not issue money or automatically deduct salary. |
| Approvals | PCS can confirm team records. Accounts can verify, hold, resume or reject. A signatory authorizes a verified record and decides deduction proposals. Flagged approvals require a written explanation. |
| Reports | Filter by period, team, worker, location and status. Export CSV or Excel or print the filtered report to PDF. Signatories can export an Excel bank sheet for approved balances. Bank execution takes place separately. |

For expense settlement, record the company payment once under **Approvals → Record payment** or **Advances → All payments**. Open the approved claim and select **Allocate payment**. Each allocation is limited by the claim balance and the funds remaining on the payment. Employee-paid evidence keeps its payer classification. It cannot offset the amount due from the company.

## Financial controls

- Monetary API inputs use decimal strings. The database stores the unrounded decimal representation. Inputs outside the supported range or scale are rejected with an error. Display, allocations and exports preserve the decimals, including fractions of a rupee.
- Claim balance equals gross less approved deductions and linked company allocations. A proposed deduction carries its source document, reason and reviewer. The decision records the signatory and time. Proposed and declined deductions do not reduce the balance.
- Claims retain the selected rate ID and suggested allowance at line creation. Newer or backdated cards do not recalculate existing lines. Location-specific schedules take precedence over the general schedule, using the transaction date. A blank allowance means there was no matching rule.
- Transaction references are unique after case and whitespace normalization. Evidence already used for a payment needs a distinct source line when one file documents several transactions. A payment can fund multiple claims up to its available balance.
- Original files are content-addressed. Reuploading the same file for the same submitter returns its existing inbox item. Reuse of source cells and overlapping claims are checked. Similar photos, unrelated references for the same transfer and handwriting ambiguities still require Accounts to compare the evidence.
- Review actions check a record version and use a database transaction. Amount corrections are audited. The app retains original documents, extracted text, reviewer decisions and approved payment allocations.

## Roles and access

| Role | Access |
| --- | --- |
| FS, LS, LSS | Own submissions, documents and status |
| PCS | Own and assigned team submissions and team confirmation |
| Accounts | All teams, evidence, rates, reconciliation, verification and payment recording |
| Signatory | All Accounts functions, authorization, deduction decisions, privileged account setup and bank sheet export |

The first-run account is created on loopback. Sessions use HttpOnly, same-site cookies and expire after 12 hours. Passwords use PBKDF2 with per-user salts. Original documents require a signed-in session. Protect the app data folder with the Windows account's access controls and drive encryption appropriate to the organization.

## Running and maintaining the local installation

Double-click **Start FieldLedger.cmd** to restart the app after a reboot. Run a single server process for this installation. No Docker or database service is needed. The local server listens on 127.0.0.1 port 8784. API documentation is at http://127.0.0.1:8784/docs.

To install a source copy using PowerShell and Python 3.12:

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m uvicorn server:app --host 127.0.0.1 --port 8784
```

The built browser bundle is included. For frontend changes, install dependencies with npm ci, then run the local esbuild command from PowerShell: & ".\node_modules\.bin\esbuild.cmd" ".\ui\main.tsx" --bundle --minify --outfile=".\static\app.js". Run API and financial regression tests with `.\.venv\Scripts\python.exe -B test_workflows.py`. Tests create temporary databases. The Panvel amounts occur only in test fixtures.

The SQLite database, journal and original uploads are under `data/`. To back up the workspace, stop the server and copy the entire data directory to an access-controlled backup destination. Restore the complete directory with the server stopped. The source ZIP excludes operating data, credentials and virtual environments.

## Document extraction and integrations

A durable per-file queue processes supported files independently. The local worker resumes interrupted extractions after restart. The inbox accepts XLSX, XLS, CSV, PDF, PNG, JPEG, WebP, DOCX, text and ZIP. The import limit is 25 MB per file. Spreadsheet extraction reads up to 30 sheets, 5,000 rows and 180 columns per sheet. Split larger inputs for review. CSV imports use UTF-8. Original files remain available to authorized reviewers.

Structured Excel imports use cached financial values and template headings. The original workbook remains the authority for source formulas. The application reads selectable PDF text and uses Tesseract for image-only pages and photos. English OCR is installed on this workstation. Set `TESSERACT_CMD` and `OCR_LANG` for other installations or language packs. Handwritten or complex tables can require manual entry from the original.

A separate **Reconcile Scanify vs wage sheet** action compares an uploaded Scanify export with the submitted regular-wages workbook by employee, ULB and period. It checks component counts against the Scanify master total and compares Scanify plates × the submitted per-plate rate with the sheet's plate wage amount; net wages remain separately visible. It is a read-only check and does not create or approve a wage claim.

Wage comparison can load saved field-worker XLSX, XLS or CSV files directly from the inbox. It reads each worker/group's dated H/S/L/D/M counts, ULB, period and book references, totals the categories, and automatically selects a unique Accounts row with the same worker, ULB and period. It applies the lower count per category. In **Wages → Approval sheets → Prepare approval sheet**, selecting a PNG, JPEG or WebP photo shows local OCR text and editable suggestions for labeled workers and dated H/S/L/D/M rows. Handwriting and unlabeled grids may need manual transcription. Existing inbox files can be selected again without uploading them again; incoming files still need an intake source such as a configured WhatsApp webhook or a Scanify export.

For optional local language-model extraction, configure `FIELDLEDGER_OLLAMA_MODEL` with an installed model and run Ollama on the same host at port 11434. The worker asks for source-linked draft lines when ordinary extraction yields none. Accounts reviews all draft amounts. Without a configured model, spreadsheet parsing, PDF extraction, OCR and rule-based draft suggestions operate locally.

For **Interakt supervisor submissions**, follow the [mobile and Interakt setup](docs/SUPERVISOR_MOBILE.md). Use the separate field server callback `/interakt` and verified sender mapping under Expenses → Supervisors → Supervisor links. Keep the Accounts server private. Use the latest HTTPS address displayed by the field server, and stop the training tunnel after practice.

The following configuration is for the separate Meta document inbox. WhatsApp export upload works without credentials. For live intake, configure an authorized Meta Business number, a reachable HTTPS webhook routed to `/api/whatsapp`, and these server environment variables before starting the service:

| Variable | Purpose |
| --- | --- |
| WA_PHONE_ID | Registered business phone number ID |
| WA_APP_SECRET | HMAC validation of incoming requests |
| WA_VERIFY_TOKEN | Webhook subscription challenge |
| WA_TOKEN | Authorized media-read credential |
| WA_GRAPH_VERSION | Supported Graph API version for the configured account |
| FIELDLEDGER_HOST | Additional allowed hostname if using a reverse proxy |
| FIELDLEDGER_HTTPS | Set to 1 for secure session cookies behind HTTPS |
| FIELDLEDGER_DATA | Optional private data directory |

WhatsApp media and text attach to the Accounts inbox. The sender reference and provider message ID are retained. Accounts identifies the claimant during review. Live delivery requires the provider setup above. Existing personal phones and chat groups can supply exported files. House Scanify and Tracko-field use file imports. No live bank transfers are executed.

## Source layout

| File | Responsibility |
| --- | --- |
| server.py | FastAPI routes, sessions, reports, private documents and signed webhook |
| database.py | SQLite schema and migrations, decimal arithmetic, transactions and dated rate lookup |
| accounts.py | Claims, deductions, approvals, identities and payment allocation |
| intake.py | Extraction worker, OCR, template readers, ZIP handling and optional local model |
| comparison.py | Source-row work-count reconciliation |
| field_wages.py | Structured field-worker daily wage sheet reader |
| field_links.py, field_routes.py | Private supervisor links: phone sheets, bills, QRs and their web addresses (ui/field.tsx is the phone page) |
| field_server.py | Separate small server that shows only the supervisor pages to outside phones |
| wage_approvals.py | Saved wage approval sheets and review status |
| ui/ | React and TypeScript interface |
| static/ | Browser bundle, stylesheet and app entry point |
| test_workflows.py | Isolated API and financial regression scenarios |

A person links to a PCS and separately to one or more verified beneficiaries. A claim belongs to the person, team, location and period. Its lines link to original evidence, rate snapshots and deduction decisions. Payment allocations join verified cash transactions to claims. Audit events retain the named actor and decision history.

This install is intended for a local Accounts pilot. Shared field access needs an authenticated HTTPS deployment and a backup owner. Direct provider delivery and site-specific SOP exceptions require validation with the organization's own accounts and approved policies.


## Moving to another computer

Use a fresh clone for a private transfer. This branch excludes the legacy data snapshot. Git pulls do not synchronize live data.

1. Clone the repository and follow the Python 3.12 setup above.
2. Before starting the app, use 7-Zip to extract the separately transferred AES archive into the project root. Confirm that data/accounts.sqlite3 and data/files exist directly inside the project. Never overwrite another workspace.
3. Run **Start FieldLedger.cmd** and sign in with your existing login. Re-enter the Scanify key under Integrations. Active sessions and the local single-checker test override are excluded.
4. Follow the OCR setup below for receipt recognition. Keep the archive, its password and the live data folder outside version control. Use one active workspace to avoid divergent records.

### Continuing development

Start with [Accounts checks](docs/ACCOUNTS_CHECKS.md), [Quality checks](docs/QUALITY.md) and the repository's FieldLedger Architect skill. Draft bill upload opens the file picker directly. Uncertain receipts stay available for review. Merchant QR uploads are separate from receipt uploads and require payment verification. Expense cycles default to 1–10, 11–20 and 21–month end. Wages remain weekly. Attendance, Tracko and live bank integrations are deferred.

### Reviewed OCR and browser checks

FieldLedger uses a separate CPU OCR environment so the optional model dependencies do not affect the accounts server. On Windows, run these commands from the project folder:

    .\.venv\Scripts\python.exe -m venv .venv-ocr
    .\.venv-ocr\Scripts\python.exe -m pip install -r requirements-ocr.txt

The first PaddleOCR run downloads the English recognition and mobile detection models. Photos and rendered PDF pages are processed locally. In automatic mode a failed Paddle run falls back to Tesseract. Set FIELDLEDGER_OCR_ENGINE to paddle or tesseract to select an engine explicitly before starting the server. In Uploaded files, open a processed photo and expand the unclear text list to highlight a reading on the original. Recognition scores help locate ambiguous text; the auditor still confirms the amount and column.

After installing the application requirements and Chrome, run npm ci, npm run build, and npm run test:browser. The browser tests launch a disposable workspace on port 18784 and run axe on the signed-in dashboard and claim analytics. Run node browser-tests/devtools-smoke.cjs to verify the live workspace on port 8784 with an isolated Chrome DevTools MCP profile. npm run devtools starts the MCP server over standard input/output.

## Optional red design

The app opens with the left-menu design. An earlier red account book design is kept as an option in `designs/red` (built screens) and on the branch `design-red-account-book` (source). On Windows, double-click **Start red design demo.cmd** to see it at http://127.0.0.1:8787 with its own made-up data. Elsewhere, set `FIELDLEDGER_DESIGN=red` before starting the server. It is a snapshot: later improvements to the left-menu design are not in it.
