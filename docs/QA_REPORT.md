# FieldLedger QA report

Date: 28 November 2026

## Automated checks

| Check | Result |
|---|---|
| Workflow suite | **21 passed** with `python -B test_workflows.py`; test suite uses a temporary SQLite workspace. |
| Python syntax compilation | **Passed** for all top-level Python modules. |
| React bundle | **Passed** with the documented PowerShell esbuild command; output was about 346 KB. |
| Fooding lifecycle | Create, calculate, submit, assigned-coordinator confirmation, Signatory approval, retained decision notes, XLSX export and unchanged payment count passed. |
| Advance request | Missing prior-expense check rejected; complete history and request details persisted. |
| Period register | `source=sample` rejected; an uploaded XLSX loaded and returned its wage row. |
| Wage comparison | Existing source revalidation, H/S/L/D/M category minimums, M mapping, person-level rounding and approval workbook tests passed. |

`npm run build` could not be used in this managed shell because its esbuild relative paths were resolved as package paths outside the readable workspace. The equivalent direct PowerShell command documented in `README.md` built the bundle successfully.

## Isolated data and live workspace

All automated workflow tests ran with `FIELDLEDGER_DATA` pointed at a temporary directory. The live SQLite workspace was inspected read-only before the app restart. App initialization adds the new fooding table; it does not create or alter wage claims, payments or approval rows. Counts are recorded after startup verification.

## Known QA limits

- No live Scanify, Tracko-field, WhatsApp delivery or bank transfer was attempted; those connections are not configured.
- Handwritten counts require human confirmation.
- Authenticated pages were not opened using a real user login. Role permissions and actions are covered by API tests; live account credentials were not used.


## Update: feature/scanify-integration (30 November 2026)

| Check | Result |
|---|---|
| Full suite | **52 passed** with `python -B run_tests.py` (22 existing workflow tests + 30 new tests in `test_extensions.py`). Each suite runs in its own temporary data directory. |
| Scanify | 11 tests against a mock transport: not-configured state and token never returned to the browser; authentication failure keeps previous data; ULB sync with duplicates, renames and disappearance (no deletion); employee AppId header and duplicate names; partial failure across ULBs; identity mapping confirmation and history; FE date parsing and duplicates; property-count validation, privacy field stripping and mapping; slow response timeout and overlapping snapshots; Excel fallback and permissions; request validation. |
| Wage comparison | 6 tests: lower-count rule, per-payee half-up rounding, unique plates, blocking issues (period mismatch, unmapped M, missing counts, unconfirmed identity), approval chain and role checks, claims as a separate step, XLSX/PDF export. |
| Expense policies | 6 tests: pending vs confirmed policies, effective dating, petrol/car/auto/water/fooding rules, duplicate bills, proposed deductions. |
| Registers, intake, fooding, migration | Advance due/overdue, payment allocation status, Auditor read-only access, document corrections and verification lock, next-week fooding review gate, migration of an older-version database with data preserved. |
| UI | Bundle builds with esbuild. Key screens were opened in headless Chrome against a temporary demo database with fictional data; no console errors. The fooding next-week flow was exercised end to end in the browser and exposed a missing-ULB bug on draft edits, now fixed and covered by the test. |

### Not tested

- **No live Scanify request was made.** All Scanify behaviour is verified against mocks built from the Postman examples. Passing mock tests does not prove the live integration works.
- The real local database was not opened or migrated. Migration was validated on temporary databases only.
- WhatsApp, Tracko-field, bank transfers and external AI were not used.
- Windows: the launcher is unchanged; tests ran on Linux with Python 3.12.
