# Use one FieldLedger workspace from home and the office

Choose one trusted host that can stay awake and online. It keeps the SQLite database and files. Everyone else uses a browser over a private network. The app runs independently of Codex limits and GitHub. Git tracks the program only. A second copy of SQLite will diverge if both copies accept edits.

## Windows setup

1. Back up the original project and its entire private data directory to encrypted storage. Stop **Start FieldLedger** and **Start supervisor links**. Finish any unsent phone drafts first. Check whether the old computer uses a custom `FIELDLEDGER_DATA` folder. Preserve any local code edits separately.
2. Extract the app into a **new folder** on the host. Install [Python 3.12 with the Windows launcher](https://www.python.org/downloads/windows/) and [Tailscale](https://tailscale.com/download/windows). Use an organization-approved private network with MFA. Sign in on both machines, enable MagicDNS and HTTPS, and restrict access to the host's TCP 443 to the intended users. Tailscale certificates disclose the hostname in public certificate logs, so use a neutral device name.
3. Double-click **Start private FieldLedger.cmd** on the host. It installs dependencies in a virtual environment and reads your Tailscale DNS name. At the first prompt, enter the path to the existing **data** folder containing `accounts.sqlite3` and `files`. If the data lives on another machine, transfer a stopped copy securely first. Type `NEW` only for a blank workspace and create your Signatory account in the terminal.
4. Wait for the server to start. In a second PowerShell window on that host, check `tailscale serve status`. If HTTPS port 443 is already serving an app, use a dedicated host. Otherwise run the following command once. Follow any Tailscale HTTPS authorization prompt.

   ```powershell
   tailscale serve --bg http://127.0.0.1:8000
   ```

5. Open the exact **https** address printed by Tailscale on both devices. Sign in with separate named accounts. Compare the latest sheet, open a receipt, verify balances and export the payment details before entering new work. Keep the former copy closed. Re-enter integration keys under Integrations and issue fresh supervisor links. If using private phone access, the phones must be authorized on the private network. Set the supervisor link address to this HTTPS address. Treat links like passwords.
6. Keep the host awake and the launcher running. After reboot or sign-out, start it again. Users on other computers only need Tailscale and a browser. The ordinary local launcher opens a different workspace. To stop private routing for this dedicated endpoint run `tailscale serve --https=443 off`. Check with `tailscale serve status` before using port 8000 for anything else.

The private launcher always uses `%LOCALAPPDATA%\FieldLedger\private-data` under the current Windows user. It ignores the local launcher's data path. A copy includes the database, user accounts, history and verified referenced attachments. It clears sessions and supervisor access tokens on the copy and omits integration secret files and the single-checker test flag. Keep all copies private and encrypted. This tool does not merge databases or move browser-local drafts. If a file fails verification, restore that file from a known backup and retry.

## Always-on server with Docker Compose

Use a trusted, patched Linux host if the Windows machine cannot stay online. Install Docker with Compose and Tailscale. Restrict access as above. The included Compose service uses one worker and the persistent volume `fieldledger_ledger`, publishes only on loopback and requires HTTPS through the private proxy. Set the hostname for every Compose invocation. For a **blank** server run the following from the project folder.

```sh
export FIELDLEDGER_HOST=your-host.your-network.ts.net
docker compose build
docker compose run --rm accounts python private_server.py --create-owner
docker compose up -d --wait
tailscale serve --bg http://127.0.0.1:8000
```

To **migrate** instead, stop the old servers and run `python copy_workspace.py /path/to/old/data /path/to/new/private-copy` with Python 3.12. Securely transfer that verified folder to the host. After building, replace the create-owner step with the following import into a **fresh** volume. Set the absolute source path first. This copies files only inside the container volume. Use the existing login.

```sh
export COPY=/absolute/path/to/private-copy
tar -C "$COPY" -cf - accounts.sqlite3 files | docker compose run --rm -T accounts sh -ec '
  cd /var/lib/fieldledger
  test -z "$(ls -A)"
  tar --no-same-owner -xf -
  test -s accounts.sqlite3
  test -d files'
```

If the volume already has files, stop and identify it. Never erase a volume to resolve a startup failure. Use `docker compose logs --tail 50 accounts` for diagnostics. Access logs are disabled because supervisor URLs contain secret tokens. Keep proxy logs private too. Never use Funnel, router port forwarding, or a public tunnel for the Accounts server. Tailscale Serve is [private to the tailnet](https://tailscale.com/kb/1312/serve). External WhatsApp callbacks need a separate controlled ingress.

## Backup, updates and recovery

- Designate an owner. Daily and before upgrades, stop the app and supervisor server, then back up the whole data directory or stopped named volume to encrypted storage on a second device. Keep secrets and backups outside Git. Never synchronize an active SQLite folder through OneDrive, Dropbox or a network share.
- For a verified migration copy on Windows, run `.venv\Scripts\python.exe copy_workspace.py "$env:LOCALAPPDATA\FieldLedger\private-data" "D:\EncryptedBackups\FieldLedger-01"` from PowerShell. Use a new destination each time. This is a portable recovery copy without integration credentials. Retain a separately protected full backup too.
- Test a restore in isolation before you rely on it. Check logins, a receipt, a wage sheet, approval history and report totals. Keep outbound integrations off during the test. Never run two writable production copies.
- For updates, stop the service, back up, replace the program in a fresh folder or rebuild Compose, and reuse the same private data location. For rollback, restore the matching old code and pre-upgrade data together. Reconcile any transactions entered after backup before reopening. Avoid `docker compose down -v` because it deletes the volume.
