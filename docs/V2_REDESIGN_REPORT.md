# FieldLedger v2: verdict on the brief, what was built, what is left

Date: 08 Dec 2026. The new screens are at **http://127.0.0.1:8784/v2/**. The classic screens are unchanged at http://127.0.0.1:8784/. Both use the same database and the same money rules. Nothing was pushed to git.

## 1. Is the brief a good plan for this project?

Mostly yes. I checked each problem in the brief against the code.

| Brief item | Verdict | Evidence |
| --- | --- | --- |
| 1. Parallel systems (3 payment tables, 3 wage-check paths, 3 expense paths) | **True.** Payments sit in `payment`, `wage_payment` and `fs_payment`. Wage checking happens in `wage_check`, `wage_approval_sheet` and `wage_comparison`. Expenses use `claim`/`line`, `expense_submission`/`expense_audit_line` and `fs_expense_sheet`. `registers.dashboard` already has to sum all three payment tables by hand. | database.py, registers.py:116, hub.tsx |
| 2. Too many destinations | **True.** There are 17 menu entries (ui/main.tsx:27) and about 40 tabs. Reports and Report centre overlapped; one is already merged. | ui/main.tsx:27, :112 |
| 3. Packed UI source, loose typing, browser dialogs | **True.** main.tsx has lines over 2,500 characters and uses `any` throughout. | ui/main.tsx:112–128 |
| 4. Untyped `dict` bodies, raw SQL everywhere | **True.** Every POST takes `p: dict`, and SQL sits in every module. Rules are enforced well inside the modules (version checks, `require`, audit). | extensions.py, server.py |
| 5. Hash routing, one big client state | **True.** `/api/state` returns every claim, document and payment on each refresh. This will not scale to 10,000 rows. | server.py:111 |
| 6. Database snapshot and uploads in the repo | **True,** by an earlier decision. The data is test data and the repo is public. Moving it out of git is still the right step before any real data goes in. | data-snapshot/ |

Where I disagree with or changed the brief:

- **Navigation.** I kept the 7 items: Home, Inbox, Work, Approvals, Payments, Reports, Settings. Payments only shows for Accounts and Signatory, and Reports only for logins that can read reports, so a coordinator sees 5 items.
- **Two visual directions and a stop at every phase.** You prefer that I decide and build, so I picked one direction (calm, dense, light, ink-blue accent) and built it without stopping. If you want a second direction, the design tokens are at the top of `web/src/styles.css`, so it can be added without touching the screens.
- **Merging the payment and approval tables into new common tables.** This is the riskiest step for money. I built the **one inbox and one ledger as read-only views over the existing tables** (`/api/v1/*`). You get the single inbox and ledger now, and no money row was migrated. The physical table merge should be its own step, with the reconciliation tests the brief describes.
- **Postgres and a separate worker.** These are not needed while one computer serves one office. SQLite already runs in WAL mode.

## 2. What was built

**Backend** (`v2_api.py`, added to `server.py`). It is read-only, with Pydantic response models and paging.
- `/api/v1/home`: your action queue, money tiles and exceptions.
- `/api/v1/work`: one list of wage sheets, supervisor expense sheets, claims and fooding rosters. They all share one status flow (Draft → Submitted → Verified → Approved → Part paid / Paid, plus Held, Rejected and Closed) and have tabs, search and paging.
- `/api/v1/counts`: the menu badges.
- `/api/v1/payables`: everything approved and not yet paid, of every type.
- `/api/v1/ledger` and `/api/v1/ledger/total`: one ledger of wage payments, supervisor payments and company payments. Totals use Decimal on the server.
- `/api/v1/search`: global search across records, people, UTRs and files.
- `/api/v1/documents`: the paged inbox.
- `/v2`: serves the new app.

Every amount comes from the existing domain functions. Every write (submit, confirm, approve, return, reject, pay) goes through the existing endpoints, so version checks, role checks, UTR uniqueness and the audit log are unchanged.

**Frontend** (`web/`). It uses React 19, strict TypeScript, Vite, React Router, TanStack Query and lucide icons. Each new dependency has a reason:

| Dependency | Why it was added |
| --- | --- |
| Vite | Builds the app in about 5 seconds and loads each page only when it is opened. |
| React Router | Real web addresses and a working Back button, replacing `#Page` links. |
| TanStack Query | Keeps data from the server fresh and caches it, replacing the single `/api/state` call. |

The frontend has these parts:
- **Design system.** It uses one neutral scale, one accent and three status colours, type sizes 12/14/16/20/28, spacing 4/8/12/16/24/32 and radius 6/10. Figures use same-width digits, with money right-aligned in Indian grouping. Dates show as DD MMM YYYY.
- **Shell.** A collapsible sidebar with counts, a Ctrl+K search, and a user menu.
- **Home.** "Needs my action" first, then payable, advance and overdue tiles, then exceptions.
- **Work.** Wages, Expenses, Fooding and Advances, each with status tabs, search and server paging. Search, tab and page are kept in the web address.
- **Record pages** for wage sheets, supervisor expense sheets, claims and fooding rosters. The original file is on the left, with zoom and rotate for photos. Values, flags and the calculation are on the right. History opens in a side panel, and actions sit in a bar at the bottom. Mismatched counts are highlighted with an icon and text. A missing count shows as "missing", never as 0.
- **Wage amounts open an explanation.** Click any wage amount to see the pay basis, rate, rate source, the three sets of counts and the formula from the stored calculation. The original file is on the record page, and who changed what is under History.
- **Approvals.** One inbox with "Waiting for me", "All waiting", "Approved, not fully paid" and "Rejected".
- **Payments.** "Still to pay" across all types, plus a ledger of everything paid with a total row. Paying takes three steps (choose who → bank reference → done) for wage sheets, including bulk UTR, and for supervisor expenses (bank, UPI, cash or cheque).
- **Inbox.** Drag and drop, a "take a photo" button for phones, and a document page with the original beside what was read.
- **Reports.** The 17 ready-made reports, grouped. Each can be filtered and previewed, then downloaded as Excel or PDF.
- **Settings.** Team, expense limits, bank details (last 4 digits only), integrations and the audit log.
- **Phone.** Lists turn into cards and record pages stack into one column.
- **Accessibility.** Dialogs keep keyboard focus inside them, there is a skip link, and every field has a label. Confirm boxes and reasons are in-app dialogs, not browser pop-ups.
- **Languages.** Text is ready for Hindi and Marathi (`web/src/lib/i18n.ts`). Only English is filled in.

**Checks run**
- All existing test suites pass after the change: `run_tests.py`.
- Screenshots of 16 screens at desktop (1440px) and phone (390px) width were taken against a fictional demo database. `tools/seed_demo.py` creates it, and it refuses to touch `data/`.
- axe (WCAG 2 A/AA): 0 serious or critical problems on all 16 screens, after fixing contrast, a nested button and an underlined link.
- No browser errors on any screen.

## 3. Honest list of what is not done or not tested

- **Creating and editing records is still in the classic screens.** This covers the wage comparison stepper (upload → match → resolve → review → submit), the editable expense grid, fooding rosters, bank details, team, expense limits and Scanify. The new screens link straight to them, but they link to the right page, not the exact record.
- **No characterisation tests yet for the new `/api/v1` endpoints.** They reuse the tested domain functions, but the brief's Phase 1 (tests that lock current money results) is still to do.
- **The tables are not unified and there is no migration yet.** One inbox and one ledger are views, not new tables.
- **10,000 rows.** The API pages its results, but `/api/v1/work` still loads every row on the server before paging it. The supervisor expense list also recomputes every sheet. This is fine for today's volume. It needs SQL-level paging before it reaches thousands of sheets.
- **Missing infrastructure.** There are no generated OpenAPI types, no ESLint or Prettier, no React Hook Form or Zod, no jobs table, no nightly backup and no login rate limiting.
- **Not checked by a real user.** The new screens were tested on demo data in Edge. I did not click Approve or Pay against your real data. Those buttons call the same endpoints the classic screens use.
- **Live use.** Your running app restarted itself when `server.py` changed and serves `/v2` (checked, it returns 200).

## 4. Questions for you

1. Should the new design become the default at `/`, with the classic screens moved to `/classic`, once the wage comparison stepper is rebuilt?
2. Should a Signatory be able to approve several sheets at once from the Approvals inbox, still with one shared note? I left this out because it is an approval of money.
3. Should the data snapshot be moved out of the public GitHub repo before real data is used?

## 5. Suggested next phases

1. Characterisation tests for `/api/v1` totals against the classic registers.
2. Rebuild the wage comparison stepper and the expense grid in v2 so no work needs the classic screens.
3. Make v2 the default, then do the unified payment table migration with before and after count and money reconciliation.
