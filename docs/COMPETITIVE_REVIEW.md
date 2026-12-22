# FieldLedger operational review

The review covers the primary Accounts app, supervisor phone links, SQLite data paths, approval and settlement workflows, and exports. I compared two implementations myself. A used the earlier branch at `9400643`. B used the revised branch. All amounts below come from fictional test workspaces. The Windows folder, unpushed edits, real bank statements and production ledger were unavailable. This work cannot certify live balances, tax compliance or statutory accounts.

## What changed and why

| Area | Earlier behavior or risk | Implemented decision |
| --- | --- | --- |
| Accountant | A comparison could change after a revision opened. A previously grouped balance could go stale. | Recheck the original at approval and reject revisions that conflict with linked claims or direct payments. Revalidate amounts on every forward batch step. A changed batch can be held or rejected and regrouped. Separate recoveries from paid balances. |
| Supervisor | Entering today's expense required choosing a sheet and dates. Unfinished work was mixed with earlier submissions. | The Today action starts or resumes the current period. To do lists drafts, returned work and pending bills. History filters recent submissions. English and Hindi labels, a duplicate warning and a payer split support review before sending. |
| Management | Recorded payments lacked comparisons over equivalent periods. | Home → Management compares 7, 30 or 90 days against the immediately prior interval. Select an end date and exact ULB. Export the ULB comparison and the current underlying payments. A zero base has no calculated percentage. |
| Interface | Frequent actions took multiple menu visits on narrow screens. | Home switches between daily operations and management. Accounts has five phone shortcuts and desktop page search. Results clear when a filter changes. Daily work and sidebar counts reuse the same reads. |
| Developer | Repeated SQL queries scaled with individual lines, payments and allocations. | Index line, deduction, allocation and wage lookups. Read groups of up to 400 claim IDs. Aggregate decimal values separately to avoid multiplying totals in joins. Use consistent read transactions on financial endpoints. |
| Operations | Separate unit checks could miss two clerks recording the same settlement simultaneously. | Run two signed-in clients against each approved claim and check refused writes, cash totals, allocations, audit rows and database integrity. |

## Daily controls for Accounts

1. In **Reports → Open balances**, reconcile current approved payables and recoveries separately. Rows include claims, unlinked wage payees, supervisor sheets and back-dated plates. Work dates select overlapping periods. This report cannot reconstruct a historical closing balance. A wage routed to a claim appears through that claim once approved. A submitted claim remains in the review queue.
2. In **Advance reconciliation**, use issue dates. For each advance, issued = settled + pending + returned + unassigned. Outstanding = pending + unassigned. For example, ₹1,000 issued less ₹400 returned and ₹600 reserved on a draft leaves ₹0 available to allocate again and ₹600 outstanding until approval. A negative sheet carries uncovered amounts forward. Check the QR register and prior settlement evidence before returning money. Home's claim advance tile has a narrower scope.
3. In **Payment checks**, investigate references shared across registers and direct wages linked to a claim. A bulk transfer may cover multiple workers. Obtain evidence before reversing anything. Paid amounts recorded on old linked wages require manual review. No historical transfers were rewritten.
4. Match **Recorded payments by source** to bank statements and cash vouchers. It includes the payment register, direct wages, supervisor sheet payments and paid back-dated plates by payment date. It excludes employee-paid evidence and reversed transfers. Reconcile standalone supervisor advances, returns and merchant QR activity in their own registers. Record unresolved differences and obtain signatory review before payroll.
5. Keep a dated export, approval evidence and a tested backup. Search within a table is display-only. Use the report filters to scope the Excel or PDF export. Verify long descriptions in Excel because compact PDF tables can truncate text.

## Demo cross-check

With the original demo plus five fictional company QR entries, the signed-in dashboard showed ₹18,012 payable. Three direct wage rows of ₹6,296, ₹5,573 and ₹5,573 total ₹17,442. The remaining ₹570 is an approved supervisor expense. The overdue claim advance is ₹2,000. No recoveries were open.

For the 30 days ending 20 December 2026, the selected period recorded ₹17,380.35 against ₹21,830.70 in the preceding period. The decrease is ₹4,450.35 or 20.4%. Together the periods account for all ₹39,211.05 recorded in that demo. Changing demo records or the end date changes these results.

## Competitive test

Both implementations ran the same Python harness with fresh SQLite data, 200 workers, 20 ULBs, 2,000 approved claims, 20,000 lines, 4,000 payments and 2,000 deductions. Medians below cover three calls per path on the same Cloud machine. Counts include SQLite trace events. Timing excludes HTTP, browser rendering and data generation.

| Read path | A statements | B statements | A median | B median |
| --- | ---: | ---: | ---: | ---: |
| Workspace state | 40,008 | 25 | 3,637.85 ms | 91.46 ms |
| Dashboard | 30,014 | 33 | 2,560.88 ms | 121.14 ms |

The serialized state and dashboard metric digests matched for this fixture. The dashboard digest covers the metrics array only. A separate B run used 10,000 claims, 100,000 lines, 20,000 payments and 10,000 deductions. State took 456.88 ms and 85 statements. Dashboard took 644.69 ms and 93 statements. Each claim retained ₹93.33 payable, for ₹9,33,300 total. Workload and machine load affect timings.

In a different test, two Accounts users submitted payments with distinct references against each of 25 approved ₹100.05 claims simultaneously. All 25 competing attempts were refused. Exactly 25 payments and 25 allocation audit events remained, totaling ₹2,501.25. The open balance report was empty. SQLite integrity and foreign key checks passed. This verifies the combined payment-and-allocation flow. Separate unallocated entries still require reconciliation.

## Reproduce and extend

Use Python 3.12 with requirements-dev.txt and the project's Node dependencies. The scripts below create isolated fictional workspaces. Keep Python assertions enabled. Set FIELDLEDGER_CHROMIUM and FIELDLEDGER_TEST_PYTHON if Chrome or Python is outside the default paths.

```sh
python -B -m pytest -s -q
npm run build
npm run test:browser
python tools/ledger_benchmark.py
python tools/ledger_benchmark.py --claims 10000
python tools/settlement_simulation.py
```

The isolated suites passed 24 workflows and 87 extension cases, plus a migration test and a simulated Windows launcher test. Configured backend coverage was 85.2%. All 14 Chromium tests passed, including a private-link expense and wage submission, retry after network loss, QR allocation, report download and responsive navigation. The field test submitted ₹42.25 and 48 plates and verified both in History. The management test checked a negative change across a leap day in the API and numeric Excel cells. The browser test used a separate positive comparison.

Raw results are in [benchmarks](benchmarks/). To repeat A, export the Python files and static directory at 9400643 into a clean temporary folder, place the same benchmark script in its tools directory and run it there. Use the same machine and dependencies for both runs.

## Priorities before live use

1. Compare local edits and migrate a stopped, encrypted backup to one approved private host. Follow [Private access](PRIVATE_ACCESS.md). Test restoration, access controls, Windows startup and two real devices. Keep the demo isolated. Confirm whether the legacy snapshot in upstream history ever held real records and handle any exposure with the repository owner.
2. On a controlled copy, independently match opening balances and actual bank, cash, ULB and payroll evidence. Resolve exceptions and check signatory permissions. Test integrations with authorized credentials. Automated Scanify tests use a mock service.
3. The main performance fixture stresses approved claims. Measure a production-shaped mix of large supervisor sheets, attachments, exports and simultaneous users next. The state endpoint still returns the complete visible list. Paginate if payloads dominate. The phone home feed is limited to the latest 30 records with drafts prioritized. Photos still need connectivity. The redesign targets the main app and supervisor links. The secondary /v2 client has separate layouts.
