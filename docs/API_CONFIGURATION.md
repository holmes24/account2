# Scanify API configuration

FieldLedger reads Scanify data only. It never writes to Scanify, and fetching data never creates wages, claims or payments.

## What has been verified

The integration was built from the supplied Postman collection and tested only against a mock transport (`FakeScanify` in `test_extensions.py`). **No call has been made to the live Scanify server.** Treat the first live connection test as the real acceptance check.

## Endpoints

| Setting | Default | Headers sent | Used for |
|---|---|---|---|
| `base_url` | `https://weight.ictsbm.com` | | All paths below |
| `ulbs_path` | `/api/Get/ListAllApp` | `Authorization` | ULB master (AppId, name) |
| `employees_path` | `/api/Get/UserListByAppId` | `Authorization`, `AppId` | Employees for one relevant ULB |
| `fe_path` | `/api/Get/GetFEWorkDetailsData` | `Authorization`, `AppId`, `FromDate`, `ToDate`, `SearchString` | FE work rows |
| `house_url` | `https://weight.ictsbm.com/api/Get/GetHouseScanifyDetailsData` | `Authorization`, `AppId`, `UserId` (-1 for all), `FromDate`, `ToDate`, `SearchString` | GetHouseScanifyDetailsData property counts |

The House URL defaults to the supplied production address when the standard Scanify base URL is used. A custom base requires its own House URL.

## Token

The bearer token is stored on the server only. It is never sent to the browser, never logged, and never written to the database. Two ways to provide it:

1. **Environment variable** `SCANIFY_TOKEN` (takes precedence, and locks the UI field).
2. **Integrations → Save token** (Signatory only). Stored in `<FIELDLEDGER_DATA>/secrets/scanify_token`, which is inside the ignored `data/` folder.

The UI shows only whether a token is configured and where it comes from; no part of the token is displayed. Status reads **Connected** only after a successful connection test with the current token and settings. Changing either resets it.

There is **no automatic token refresh**: the token-generation endpoint and its request contract have not been supplied. When the token expires, requests return 401/403 and jobs fail with "authentication failed"; save a new token and retry the job.

## Other settings

All settings can be changed by a Signatory in **Integrations → Endpoints and limits**, or fixed with environment variables named `SCANIFY_<SETTING>` in capitals (for example `SCANIFY_READ_TIMEOUT`). A value set by environment variable is shown as locked.

| Setting | Default | Allowed |
|---|---|---|
| `connect_timeout` | 10 s | 1–120 |
| `read_timeout` | 300 s | 5–1800 (large ULBs can be slow) |
| `retries` | 2 | 0–5; retries 408, 429, 5xx and timeouts with back-off; never retries 401/403 |
| `concurrency` | 2 | 1–6 parallel requests within one job |

Plain `http://` is refused except for `localhost`/`127.0.0.1`.

FieldLedger does not read `.env` files. See `.env.example` for the variable names and set them as Windows environment variables before starting the app.

## Data minimization

Only the fields Accounts needs are kept: ULB AppId and name; employee Scanify ID, name, type, ULB and active flag; FE work counts by date; property counts by category. Blood group, address, login ID and other profile fields in the API response are discarded during validation and never stored.

## Sync behaviour

- Jobs run on a background worker; the page shows progress and can be left.
- Duplicate active jobs for the same kind, ULB and period are merged.
- Each successful fetch is stored as an immutable snapshot with a content hash. Re-fetching identical data is reported as a duplicate. A newer snapshot for the same period marks the earlier one *Superseded*; nothing is deleted.
- A snapshot used by a submitted wage comparison is locked.
- ULBs missing from a later ULB list are marked "missing since", not deleted.
- Interrupted jobs are marked failed at restart and can be retried.

## Items still needed from the provider

See [LIMITATIONS.md](LIMITATIONS.md).
