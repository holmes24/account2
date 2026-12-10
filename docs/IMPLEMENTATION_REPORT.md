# FieldLedger implementation report

Date: 28 November 2026

## Summary

The accounts application has been reorganized around a clear handoff from source documents to review, approval and separately recorded payments. The existing FastAPI, React and SQLite design remains in place.

## Changes delivered

- Grouped navigation under Home, Work, Finance and Setup; changed the dashboard to distinguish submissions needing review, approved payables, advances and documents.
- Kept wage comparisons in their own approval-sheet register. The screen says that a saved comparison is not a wage claim or a payment. Removed the unused “Actual worker’s wages submission” selector that had suggested the comparison should appear in a claim dropdown.
- Changed the period register to use an uploaded XLSX from Document inbox. The missing hard-coded workbook path is no longer a default.
- Added a structured advance-request section for department, covered period, purpose, prior advance status/date/amount, previous expense submission status/date/amount and item/quantity/amount lines. The API validates the history check. It does not issue funds or apply a salary deduction.
- Added a separate weekly fooding roster record for one worker and one Monday–Sunday week. Meal totals are calculated from per-meal daily eligibility and approved rates. Day notes capture leave, additions and exclusions. A coordinator confirms it before Signatory approval; both notes are retained separately in the exported XLSX.
- Added additive SQLite storage and APIs for fooding rosters. Approval and export do not create a payment.
- Updated the navigation, form, table, status and empty-state visual language for the redesigned workflows.

## Financial and data boundaries

- Existing wage counts and rounding rules were retained: compare H/S/L/D/M independently, use the lower count per category, map M to Street + Slum + CT/PT/U by default, use Accounts rates and round each payee half-up.
- Distinct sample ULBs and periods remain separate. Panvel figures are test fixtures only.
- No money was transferred. The current Scanify/Tracko-field providers remain unconfigured, so workbook import/manual confirmation is still required.
- Fooding rates and several expense-policy examples conflict between supplied references. Rates are selected from an approved source or documented Accounts note; no new rates were silently invented.

## Remaining work boundaries

Photo/handwriting count entry still needs a human. The advance-history fields are a required Accounts check rather than a live reconciliation to external banking systems. Petrol, auto, water and accessory rules need verified, dated rate cards and provider data before they can be enforced automatically. A weekly fooding approval is still separate from entering the actual payment.
