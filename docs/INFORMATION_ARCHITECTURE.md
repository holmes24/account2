# FieldLedger information architecture

## Navigation model

Organize the application around the four questions an Accounts user asks: **What needs attention? What is the source? What has been approved? What has actually been paid?** Keep the financial work areas separate, but make the handoffs visible.

```text
Home
  Work queue · Overdue / due today / waiting on confirmation
  Recent decisions and money movement

Work
  Document inbox
  Wages
    Compare sheets
    Approval register
    Claims · Regular / FE / Scanning
    Period register · ULB summary
  Expenses
  Fooding
    Weekly roster
    Expense meal claims
  Advances
    Requests
    Issued advances · Reconciliation

Finance
  Approvals
  Payments
  Reports

Setup
  Team and ULBs
  Beneficiaries and verified mappings
  Rates and policy sources
  Connections
```

## Screen hierarchy

- **Register pages:** page title + one-sentence purpose, primary task, status filters, saved filters, search, compact financial columns and a visible empty state.
- **Record detail:** pinned identity/period/status header; evidence and extracted facts; calculation; variance/flags; reviewer decision; history. Use a full page on desktop and a structured drawer only on narrow workflows.
- **Comparison:** guided steps: choose field source → choose Scanify/Accounts source → match ULB/period/worker → compare categories and payees → save/export. The list of existing wage claims is not a prerequisite.
- **Approval sheet:** saved register list with Draft / Awaiting signatory / Approved and links to workbook and source evidence.
- **Weekly roster:** separate week register and person detail, with day × meal eligibility/rates, coordinator decision, final approval and next-week adjustment.
- **Payment:** select only approved payables; record actual company reference/date/amount/source; allocate partially or fully. Show QR-paid employee amounts separately.
- **Setup:** first show missing team, beneficiary or rate-policy configuration needed for the current workflow.

## Canonical terminology

Use **Field sheet**, **Scanify/Accounts register**, **Approved comparison**, **Wage claim**, **Approval**, **Company payment**, and **Payment allocation** exactly and consistently. Do not label a wage approval sheet as a wage submission. Use “Save comparison” / “Download approval sheet” instead of generic “Add to register” where that obscures the outcome. Explain empty selectors with what record must first be created.
