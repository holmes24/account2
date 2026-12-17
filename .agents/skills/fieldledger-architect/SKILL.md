---
name: fieldledger-architect
description: Review and plan FieldLedger changes to expense settlement, QR matching, wage imports, approval stages, accounting records, reporting or data scale. Use for architecture ideas, cross-module changes and regression risk analysis in this repository.
---

# FieldLedger architecture review

Start with the user's scenario. Identify who supplies the record, who can change it, when it becomes locked and which totals and exports use it. For a review, return findings with file references, evidence, consequences and the smallest useful fixes. For implementation, carry out the authorized change and test it.

## Trace the record

- Start at the visible control in ui/, follow its API call to server.py or extensions.py, then inspect the transaction, storage and audit events. Trace the result back through the view, register and download.
- For expenses inspect supervisor_expenses.py, supervisor_settlement.py, supervisor_payments.py, supervisor_qr.py and qr_inbox.py. Check manual entry, uploaded bills and final sheet comparison against the same supervisor ID, ULB and configured period. A matching name alone cannot identify a supervisor.
- For wages inspect scanify.py, wage_comparisons.py, field_wages.py and wage_payments.py. Verify FE and regular sources, hiring overrides, team splits and rounding. Check the user's current rules before changing classification.
- For decisions inspect review_flow.py and the server's role checks. Include draft, submitted, returned, approved and partially paid records where applicable. Keep test shortcuts isolated from the main workspace.

## Check the design against examples

1. Write a small before and after ledger. A ₹50 claim with ₹40 already entered as company QR leaves ₹10. Attaching the corresponding QR must keep that balance. QR uploads alone provide no proof of transfer. Check repeat saves, stale versions and transaction rollback.
2. Distinguish deductions, temporary holds, company payments, advance spending, returns and actual transfers. Check amount units at every boundary, especially integer paise and decimal rupees. Preserve historical payments and avoid duplicate adjustments.
3. For bulk operations, inspect query plans, per-row queries, pagination, indexes and retry behavior. Measure with synthetic fixtures. Propose migrations with a recovery path and preserve the existing data folder.
4. Keep manual correction available for ambiguous matches. Never use real bank details, uploaded receipts, session cookies or API keys in fixtures or design files.

## Verify

Use the development environment in requirements-dev.txt. Run python -B -m pytest -s for isolated backend coverage. Run one legacy module at a time when narrowing failures. For UI changes run npm run build and npm run test:browser. Exercise important positive and negative paths and inspect the resulting totals. Use the local SonarQube report when available to prioritize concrete findings. Report test failures, untested external integrations and any decisions needing confirmation.
