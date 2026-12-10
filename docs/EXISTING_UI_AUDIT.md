# Existing UI audit

## What was observed

The local app at `http://127.0.0.1:8784` rendered a sign-in screen in the inspected session. Wages → Worked example and Expenses → Worked example were available without signing in. The wage demo shows day-by-day H/S/L/D/M totals plus actual worker, Scanify alias, confirmation and beneficiary. The expense demo shows category totals, advance and QR offsets, a proposed deduction, approval state and remaining payable. Other authenticated screens were mapped from their source components; no real user credentials were used.

## Current visual system

- Fixed dark-green left navigation; pale green/gray page background; white panels; thin sage borders; compact green primary action.
- 10 top-level destinations: Overview, Wages, Expenses, Fooding, Advances, Payments, Document inbox, Approvals, Reports, Workspace setup.
- Hash navigation; each area has horizontal sub-tabs. Table/list, filter-modal, upload-modal and review-modal patterns are reused.
- Existing mobile CSS collapses the sidebar to a drawer at narrower widths. The public demo rendered as a single narrow column during live inspection.
- Existing visual assets include decorative dashboard contours and colored ledger cards; the structure is functional but does not consistently prioritize the next decision.

## Strengths to retain

- The app distinguishes Wages/Expenses/Fooding/Advances and separately exposes Payments and Approvals.
- Evidence and source locators can be attached to claim lines. Review history is visible.
- The wage example makes alias mismatch concrete; the expense example distinguishes a proposed deduction from an approved one.
- Search, period and advanced filters are present; exported statements are available.
- Role-based actions are enforced on the server, not only hidden in the UI.

## Usability issues and product risks

1. **Process boundaries are technically correct but cognitively unclear.** A user can confuse “compare and save a wage approval sheet” with “create a wage claim,” then expect that comparison to appear in a claim-only dropdown. The screen must label exactly where the saved artifact appears and what it does next.
2. **The comparison wizard uses finance terminology without a simple task statement.** Repeated source/worker selectors, account-line selection, group allocation and decision notes are dense. The “actual wage line” concept should appear only when linking an existing claim is the task.
3. **Modal-first review hides the record’s full context.** Source, line evidence, financial summary, history and actions need an aligned review workspace with a clear action bar.
4. **A generic payment action appears in both Approvals and Payments.** The creation action needs clear copy and permissions so an approval does not look like a payment.
5. **Fooding has no first-class roster screen/data model**, despite recurring weekly approval and reconciliation being central to the SOP.
6. **Rate and policy gaps are silent.** The user can enter a number, but the UI does not consistently distinguish a verified rate from a manual amount or require the documented special authority.
7. **Empty states lack next steps.** A blank queue/dropdown can look broken. Empty lists should explain which record is needed and link to the right task.
8. **Information density and responsive tables.** The daily counts, source line and rich claim form place many fields in a tall modal. Narrow screens need stacked evidence/decision panels and explicit horizontal-table affordances.
9. **Accessibility review remains to be done.** Keyboard focus order, non-color status labels, contrast, semantic controls, and reduced-motion behavior need a complete pass.
10. **Connection state is easy to misread.** The current product can show a Scanify demo or local workbook while the live provider is “unconfigured.” The visual system must distinguish demonstration/import/provider data.

## Audit boundary

Authenticated data pages were not browsed under the live account during discovery; the UI branch map and component source were reviewed instead. A later isolated demo database/browser session should exercise these pages without touching the user’s live database. Screenshots and QA results should be added after implementation.

## Changes made after discovery

- The shell now groups destinations under Home, Work, Finance and Setup. The dashboard says what needs review, what is approved for payment, and what has actually been paid.
- Wages now puts the comparison approval register first for Accounts users. The list explains that a comparison workbook, a wage claim and a payment are separate records. The unused “Actual worker’s wages submission” selector was removed; it belonged to a different claim-reconciliation path.
- The period register now reads a chosen uploaded XLSX. The broken hard-coded sample path is removed, and an empty state points to Document inbox.
- Advance requests capture prior advance/expense checks and structured request details. Weekly fooding has a separate roster with meal eligibility, day notes, rates, coordinator confirmation, Signatory approval and an export.
- The visual system uses grouped navigation, clearer status labels, larger focus states, responsive form/table layouts and fewer decorative elements.

The API and source-level QA covers the main new workflows. A separate isolated browser walkthrough of authenticated pages remains an outstanding visual QA item; no live credentials were used.
