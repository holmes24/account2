# FieldLedger quality checks

## Backend

Use the project root with Python 3.12. Run these commands in PowerShell.

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
.\.venv\Scripts\python.exe -B -m pytest -s -q
```

The outer Pytest run reports two jobs. Each invokes Pytest for one legacy module in a fresh interpreter with temporary storage. The database module resolves its data path at import time, so running both legacy files together in a single interpreter can mix test records. Run a single file by name for troubleshooting. The legacy run_tests.py command is still available without the extra development dependencies.

Find each suite's JUnit XML, combined coverage.xml and html/index.html in outputs/quality. Coverage measures the Python application. Browser tests run separately with npm run test:browser after npm ci and npm run build. Tests use synthetic inputs and mocked Scanify responses.

## Browser coverage

Use Node 24. The coverage fixture serves an in-memory source-mapped build to Chrome in the isolated test workspace. It leaves the normal application bundle unchanged.

```powershell
npm.cmd ci
npm.cmd run build
$env:FIELDLEDGER_BROWSER_COVERAGE = '1'
try { npm.cmd run test:browser } finally { Remove-Item Env:FIELDLEDGER_BROWSER_COVERAGE }
```

Run the full suite for a complete report. The HTML report and lcov.info are in outputs/quality/browser. A filtered run only measures the selected tests. For a local SonarQube scan generate both backend and browser coverage first.

## Architecture review

Ask Codex to use $fieldledger-architect for a change that affects several workflows. The repository skill lives under .agents/skills/fieldledger-architect. If this session has not discovered the new skill yet, open SKILL.md directly.

## Local quality scan on Windows

For a fresh installation with Docker Desktop running, create a loopback-only evaluation server once.

```powershell
docker run -d --name fieldledger-quality -p 127.0.0.1:19000:9000 -e SONAR_ES_BOOTSTRAP_CHECKS_DISABLE=true sonarqube@sha256:823d10b1fb7b1524c9abd339f13caefbe52a5d1e26f5b3d436099b0aa7e941dc
# Wait until the server status is UP, then initialize only this new instance.
.\tools\scan_local.ps1 -Initialize
```

The local admin credential is encrypted for the current Windows user in secrets/sonar-local.xml. Keep that file private. Run the following after generating both the backend XML and browser LCOV reports.

```powershell
.\tools\scan_local.ps1
```

Open outputs/quality/sonar.html for the exported findings. The offline report does not need a login. Use the dashboard for issue history and the current quality gate.

The helper creates a temporary project token and revokes it after the scan. It mounts a read-only copy of the source files, tests and coverage XML. It skips the database, payment records, uploads, Git history and compiled JavaScript bundle. Review the project at http://127.0.0.1:19000/dashboard?id=fieldledger. To open it as admin, retrieve the local credential privately with Import-Clixml. Use docker stop fieldledger-quality to free memory and docker start fieldledger-quality to resume. This instance uses the embedded database and is intended for local evaluation.

## GitHub Actions

The workspace job runs on pushes and pull requests. It retains XML reports for 14 days. The separate SonarQube job runs after successful workspace checks on pushes to main when the SONAR_HOST_URL repository variable is set. Use a server reachable by the runner with a fieldledger project and a project-scoped SONAR_TOKEN repository secret. Set the variable only after the secret is configured. Never expose the local evaluation server or use localhost as the hosted runner's URL. The scan waits for the quality gate and fails if it fails.
