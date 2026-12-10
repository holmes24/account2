# FieldLedger redesign plan

## Decision

Transform FieldLedger into a calm, evidence-led financial operations workspace. The redesign will make workflow stages visible, center the work queue and original source, and keep wage comparison, claim approval, payment creation and payment allocation separate. It will not replace the local Python/React/SQLite architecture or rewrite money rules without primary evidence.

## Execution status · 28 November 2026

The grouped shell, revised dashboard, wage approval register copy, uploaded-workbook selection, structured advance checks, and first-class weekly fooding roster are implemented. The new fooding and advance workflows have isolated API tests. See `IMPLEMENTATION_REPORT.md` and `QA_REPORT.md` for results and remaining provider/policy boundaries.

## Priority order

### 1. Build a consistent shell and queue · partial

- Group navigation as Home, Work, Finance and Setup.
- Replace decorative dashboard emphasis with actionable counts, due/held exceptions, and the most recent decisions.
- Use consistent page title, purpose, period, search/filter and table patterns.
- Give each empty state the one required action.

### 2. Simplify the wage path · implemented

- Separate “Compare sheets” from claims and payment records.
- Use a clear source-pairing wizard with validation for ULB, period, actual worker/alias, category mapping, rate and group allocation.
- Keep H/S/L/D/M differences side by side and name the lower count used for approval.
- Show person-level rounding and group total before generating the workbook.
- Show where the saved approval is listed and that no wage claim/payment is created.
- Fix or remove the unavailable built-in workbook path; use the imported source or an isolated documented demo.

### 3. Make review evidence-centered · partial

- Use a record workspace with original evidence, extracted draft, corrected line, calculation, prior advance/QR/hold/deduction, and timeline together.
- Make policy provenance visible for petrol, auto, fooding and accessories; require confirmation details for exceptions.
- Keep claim status and payment status independent but visible together.

### 4. Complete missing recurring workflows · partial

- Add an additive weekly fooding roster record with day/meal eligibility, rates, coordinator/final decisions, and following-week adjustments. Do not merge it into expense meal claims.
- Add a dedicated bank advance request form that retains prior advance and pending-expense context and the seven-day due date; do not automatically deduct salary.
- Keep rate cards dated, location-aware, and source-linked; encode the approved auto slab and expense formulas only after deriving them from the source material.

### 5. Improve inbox, reports and setup · partial

- Distinguish local upload, spreadsheet import, provider webhook and manual transcription.
- Show extraction method, confidence/limits, source locator and human review state.
- Make report scope and export type explicit; mask bank details outside authorized Signatory export.
- Show missing setup requirements for each workflow (team, rate, beneficiary, connection).

## Engineering guardrails

- Retain existing API behavior where possible; only add endpoints/tables when required by a documented gap.
- Use decimal arithmetic and server-side recalculation; browser values are display/input only.
- Keep `data/` and original workbooks unchanged. Run tests against temporary SQLite data.
- Require evidence and explicit approval for financial deductions/adjustments. No bank transfer, external send, or automatic salary deduction.
- Build frontend to `static/app.js` with the existing esbuild command. Do not add infrastructure.
- Update README and report docs after implementation.

## Validation gates

1. Discovery documents 1–9 reviewed before source edits.
2. Regression suite passes before and after; add business-rule tests for new calculations and roster/advance behavior.
3. Build passes; API tests run with an isolated database; live database counts match before/after.
4. Visual walkthrough in isolated seeded environment for major modules at wide and narrow widths.
5. Audit statuses, accessibility basics, exports, and user-facing copy. Record unsupported integrations without implying they are connected.
