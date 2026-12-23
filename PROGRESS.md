# FieldLedger review and development handoff

## Current state, 23 December 2026: branch `weekly-fooding-and-demo`

Continue from this branch. It holds everything on `main` and all later work.

- **Added on this branch:** weekly fooding, end-of-cycle supervisor sheets, the demo workspace, simple supervisor links, and the WhatsApp page under Expenses.
- **WhatsApp photos:** `field_interakt.py` files each photo as a bill, payment QR, wage sheet or expense sheet. Messages come from the Interakt webhook, or `field_attendance.py` reads linked supervisors' photos from the attendance website once a minute and changes nothing there. Unclear sheet dates wait for Accounts and are never guessed. See [supervisor intake](docs/SUPERVISOR_MOBILE.md).
- **Decided:** links and WhatsApp both stay until go-live. The Interakt webhook address and the attendance server are not to be changed.
- **Expense sheet:** the total is the full bill amount. Company QR, deductions and the amount to pay the supervisor are shown below it.
- **Not in Git:** `data`, `outputs`, demo logins, saved keys and sign-ins. Each computer has its own. Run `Reset demo.cmd` for new demo data, then link the supervisor number and sign in again on the Connection page.
- **Tests:** `test_extensions`, `test_fooding`, `test_workflows`, and the browser tests.
- **Next:** a separate Interakt address or number for daily use, and a trial with real handwritten sheets.

**Latest review** — See [the financial controls, workflow changes and comparative test results](docs/COMPETITIVE_REVIEW.md) for the second review. It supersedes the initial test counts below.

The branch `codex/account-enhancement` starts at `supervisor-links` commit `5f18883`, which includes `main` at `25f69be` plus supervisor phone links. No Windows-only code, private data, or independent competing model's changes were available for comparison. Compare any unpushed local work separately before switching over. The primary accounts interface is at `/`, the phone workflow is at `/f/…`, and the secondary React client is at `/v2`.

## Operational decision

Use [one private HTTPS server](docs/PRIVATE_ACCESS.md). Code distribution, server operation and financial records have separate lifecycles. GitHub lets another developer continue from a commit. The private host must be online for users to reach the latest records. A fresh clone has no live ledger. The private Windows launcher stores its data outside the checkout. A persistent Docker volume is an alternative for an always-on host. The old local launcher remains independent.

## Accountant and signatory review

- **Wage settlement.** A worker could be paid directly from a comparison and also have a claim created. The dashboard could count both. In `wage_comparisons.py`, `wage_payments.py`, `bank_details.py`, `registers.py` and `v2_api.py`, each linked worker now follows the claim route. Active direct payments block claim generation for that worker. The bank sheet, manual payment and upload preview exclude claim-linked payees. A confirmation explains the decision in the UI. Approval and payment remain separate.
- **Check the result.** For two workers earning ₹800 each, the approved comparison begins with ₹1,600 outstanding. If one is routed to a submitted claim, the direct bank sheet contains ₹800 and ₹800 awaits claim review. Approving that claim restores ₹1,600 total payable before adjustments. No transfer is inferred. If a linked claim is rejected, resolve the claim rather than assuming a direct wage is due again.
- **Before first payroll**, reconcile any historic comparison payee having both a claim and an active direct payment. Review allocations and transfer evidence before adjusting the claim. This release does not rewrite prior transactions. Recreate any previously downloaded bank instructions after routing workers to claims. A spreadsheet already sent to a bank cannot be recalled by this app.
- **Expenses.** Keep holds, deductions, outstanding advances, company QR payments and cash reimbursements separate. A ₹50 expense with ₹40 already settled by company QR leaves ₹10. Matching the same transfer must keep ₹10 payable. The existing QR and settlement tests cover these paths. Do not post a second payment based on a QR upload alone.
- **Accounting scope.** This is an operational claims, payroll and settlement system. A full general ledger, statutory reporting, automatic bank reconciliation and direct bank execution are outside the verified scope. Independently reconcile the payment evidence against actual bank and cash records.

## Field supervisor review

- A stale phone draft was silently removed when a newer server version loaded. `ui/field.tsx` now compares versions, displays both copies, and asks before discarding the local draft. It retries failed saves on reconnect and offers a retry button. The instructions are available in English and Hindi. Copy missing entries before discarding. Conflicts are resolved by the person reviewing them.
- Draft recovery depends on browser storage. Stay on the page until **Saved** appears. An unsent change is local to that browser. Photos still require a network connection. Finish pending work before replacing links, clearing storage or changing phones.
- Link possession grants access to that supervisor's forms. Retire links for staff who leave. Keep the private Accounts endpoint off public tunnels.

## Report manager review

- **Reports → Ready-made reports → Recorded payments by source** and the Home download use the same query in `registers.py`. It includes company payments in the payment register, direct wage payments, supervisor sheet payments and paid back-dated plates. It excludes employee-paid evidence and reversed transfers. The report uses payment date and exact ULB. Standalone supervisor advances and QR activity require their separate registers. This is not a full bank statement.
- The deduction status filter previously tested the parent claim and then accepted every deduction. It now tests each deduction. Expense reports filter by line date, so a sheet crossing month end no longer includes next month's lines in this month's report. The UI hides unsupported controls and clears previous results while loading or on errors. Excel and PDF exports include all report-filtered rows across pages. Table search is display-only.
- Outstanding balances are current values. A historical date selection does not reconstruct a past closing balance. The review queue includes workspace-wide counts. Do not treat those counts as scoped payment totals.

## Engineering review and next work

1. Preserve the original workspace, migrate a stopped copy, verify the latest totals and test recovery before cutover. The default branch and prior Git history still contain a legacy snapshot described as test data. Confirm provenance of all attachments. If any are real, restrict repository visibility promptly, assess disclosure and coordinate history cleanup. This branch excludes them from the current tree.
2. Test the actual Windows launcher, approved network, role access and a second physical phone. The Docker smoke test used a synthetic account. Keep one Uvicorn process with SQLite. Network storage and multiple replicas are unsuitable for this design.
3. Before wider deployment, add network-level access controls, sign-in throttling, a scheduled encrypted backup with a restore drill and an owner for incident response. Load-test large ULB histories before expanding. `server.state` and `registers.dashboard` still query balances repeatedly. Profile before changing transaction boundaries.
4. Validate Scanify against a known weekly export and the applicable SOP. Live Scanify, WhatsApp, bank processing and real receipts were not exercised. Retain manual review for ambiguous OCR. Resolve policy assumptions with the signatory.
5. The existing benchmark favors one traceable financial record. This release applies that principle to wage routing and payment reporting. Compare future proposals against the same fixtures, including reversals, partial payments, version conflicts, rejected claims and exports.

## Initial verification and resuming

- 23 workflow and 85 extension tests passed in isolated databases. The coverage run reported 84.9% combined line and branch coverage. Two additional tests passed for migration and launcher settings. The Tailscale CLI was mocked in the launcher test.
- Rebuilt both shipped React bundles and type-checked the separate web client. All 12 browser scenarios passed across runs in Chromium, including the corrected phone fixture rerun. The phone test simulates the server and connectivity loss. The backend suite tests real temporary phone routes.
- The Docker service passed health, host restriction, secure session cookie, setup denial, owner persistence after recreation, report, Excel and asset checks. A separate fictional workspace migration verified attachment hashes, preserved three logins, cleared sessions and passed SQLite integrity checks in Docker.
- Recheck with Python 3.12 and Node 24. Install `requirements-dev.txt`, run `python -B -m pytest -s -q`, then `npm ci`, `npm run build` and `npm run test:browser`. Set `FIELDLEDGER_TEST_PYTHON` and `FIELDLEDGER_CHROMIUM` to executable paths when using alternatives to the default environment and Chrome. Run `npm ci` and `npm run typecheck` in `web/` separately.
- In a new Codex session open this branch, read this file and check `git status` and `git log -4 --oneline`. Never add a live data directory, session, token or backup to source control.
