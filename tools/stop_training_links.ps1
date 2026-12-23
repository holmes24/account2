# Only stop this checkout's training portal and its own ngrok child.
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
$pythonPath = Join-Path $root '.venv\Scripts\python.exe'
$listener = Get-NetTCPConnection -State Listen -LocalPort 18787 -LocalAddress 127.0.0.1 -ErrorAction SilentlyContinue
if (-not $listener) { Write-Output 'Training links already stopped.'; exit 0 }
$service = Get-CimInstance Win32_Process -Filter "ProcessId=$($listener.OwningProcess)"
$child = Get-CimInstance Win32_Process -Filter "ProcessId=$($service.ParentProcessId)"
$runner = Get-CimInstance Win32_Process -Filter "ProcessId=$($child.ParentProcessId)"
$pattern = ' -m uvicorn field_server:app --host 127.0.0.1 --port 18787 --no-access-log$'
if ($service.CommandLine -notmatch $pattern -or $child.CommandLine -notmatch $pattern -or
    $child.ExecutablePath -ne $pythonPath -or $runner.CommandLine -notmatch ' field_server\.py$') {
    throw 'Port 18787 belongs to a different process. No changes made.'
}
$tunnel = Get-CimInstance Win32_Process -Filter "ParentProcessId=$($runner.ProcessId) AND Name='ngrok.exe'" |
    Where-Object { $_.CommandLine -match ' http 18787 --inspect=false ' }
Stop-Process -Id $runner.ProcessId
if ($tunnel) { Stop-Process -Id $tunnel.ProcessId -ErrorAction SilentlyContinue }
Stop-Process -Id $service.ProcessId -ErrorAction SilentlyContinue
$env:FIELDLEDGER_DATA = Join-Path $root 'outputs\TrainingDB'
Set-Location -LiteralPath $root
@'
import field_links as fl
from database import transaction
with transaction() as db:
    if fl.address(db).endswith('.ngrok-free.dev'):
        fl.set_address(db,None,'')
'@ | & $pythonPath -B -
Write-Output 'Training supervisor tunnel closed. Accounts can still run locally.'
