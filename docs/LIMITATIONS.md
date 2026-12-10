# Remaining external dependencies and limitations

These items are outside what can be built or verified without the provider, the organization or real data. Nothing below is claimed to work live.

## Scanify (provider confirmation needed)

| Item | Current handling | Needed |
|---|---|---|
| Live API access | Tested only against a mock transport. No live request has been made. | Run **Integrations → Test connection** with a real token, then a one-ULB, one-week fetch, and compare it with a known Excel download. |
| Token generation endpoint and request contract | Not implemented; no endpoint or parameters were invented. Token is pasted manually or set via `SCANIFY_TOKEN`. | Endpoint, credentials format and expiry/refresh behaviour. |
| Production URL for GetHouseScanifyDetailsData | `house_url` is empty; property-count jobs explain this and stop. Excel import works instead. | Confirmed production URL. Only a localhost development URL was supplied. |
| Category M | Unmapped until a Signatory approves a mapping. Comparisons with unmapped M show a blocking issue. | Which Scanify fields (if any) make up M. The relationship between MasterPlateCount fields and M is unconfirmed. |
| FE `Total` and `EmpType` meanings | Stored as received; not used in wage calculation. | Provider definition. |
| Response schemas | Field names taken from the Postman examples; unknown fields are dropped, invalid values become empty plus an issue. | Confirmation that the examples match production. |
| BeatWiseHouseScanify | Not implemented. | Endpoint, headers and response schema. |

## Other integrations

- **Tracko-field**: no API. Kilometres are entered or imported from files and must be verified by Accounts.
- **WhatsApp**: live intake requires an authorized Meta Business number, a public HTTPS webhook and the `WA_*` variables. Without them only exported-chat upload works. It is not live.
- **Bank transfers**: never executed. Bank sheets are exported for a person to process.
- **External AI providers**: none are called. Optional extraction uses a local Ollama model only if `FIELDLEDGER_OLLAMA_MODEL` is set.

## Policy items awaiting a Signatory decision

Reference policies load as *Pending confirmation* and are not used until confirmed with an effective date:

- Petrol ₹2.12/km: effective date not stated in the SOP.
- Car ₹6/km: authorizing roles not stated; each line still needs an authorization reference.
- Fooding ₹210/₹310/₹350 conflicts with other rates in `Fooding Format 4.11.26.xlsx`.
- Water can ₹30–₹50: which rate applies where is not stated.
- Room accessories: mattress, key lock and cooler appear in the SOP but have no chart rate.
- Auto chart: no rule above 23.50 km; longer trips go to manual review.

## Product limitations

- Roles are FS, LS, LSS, PCS, Field staff, Accounts, Signatory and Auditor (expense review and read access to reports). "Payment Operator" and "Reviewer" from the brief are covered by the Accounts role; there are no separate roles for them.
- A few older screens still use the browser's `prompt()` dialog for a short note (3 places).
- Date pickers use the browser's native control, whose display format follows the Windows locale; all tables and exports show DD/MM/YYYY.
- Document confidence is a heuristic by extraction method (spreadsheet High, digital text Medium, OCR/model Low), not a per-field model score.
- The app is designed for a single local server process. Shared access needs an HTTPS deployment, which is not part of this work.
- The existing live database was not opened or migrated in this work. Migrations are additive and were validated on temporary copies of an older schema only. Back up `data\` before the first start of the new version.
