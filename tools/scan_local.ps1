# Windows helper for this machine's loopback-only SonarQube instance.
[CmdletBinding()]
param([switch]$Initialize)
$ErrorActionPreference = 'Stop'
$root = Split-Path $PSScriptRoot -Parent
$credentialPath = Join-Path $root 'secrets/sonar-local.xml'
$base = 'http://127.0.0.1:19000/api'
$server = docker inspect fieldledger-quality | ConvertFrom-Json
if ($LASTEXITCODE -ne 0 -or $server.NetworkSettings.Ports.'9000/tcp'[0].HostIp -ne '127.0.0.1' -or
    $server.NetworkSettings.Ports.'9000/tcp'[0].HostPort -ne '19000') {
    throw 'Start the FieldLedger SonarQube container on 127.0.0.1 port 19000 first.'
}
if ((Invoke-RestMethod "$base/system/status").status -ne 'UP') { throw 'SonarQube is starting. Retry once it is ready.' }
function Invoke-QualityRequest($path, $body, $credential) {
    $pair = 'admin:' + $credential.GetNetworkCredential().Password
    $headers = @{ Authorization = 'Basic ' + [Convert]::ToBase64String([Text.Encoding]::UTF8.GetBytes($pair)) }
    Invoke-RestMethod -Uri "$base/$path" -Method Post -Headers $headers -Body $body -MaximumRedirection 0
}
function Export-QualityReport($credential) {
    $pair = 'admin:' + $credential.GetNetworkCredential().Password
    $headers = @{ Authorization = 'Basic ' + [Convert]::ToBase64String([Text.Encoding]::UTF8.GetBytes($pair)) }
    $page = 1
    $items = do {
        $result = Invoke-RestMethod "$base/issues/search?componentKeys=fieldledger&resolved=false&ps=500&p=$page" -Headers $headers -MaximumRedirection 0
        $result.issues
        $page++
    } while (($page - 1) * 500 -lt $result.paging.total)
    $style = '<meta charset="utf-8"><style>body{font:15px system-ui;margin:4%;color:#142940}table{border-collapse:collapse;width:100%}td,th{padding:12px;text-align:left;border-bottom:1px solid #dde6ee;vertical-align:top}th{background:#11253b;color:white;position:sticky;top:0}td:first-child{color:#08756c;font-weight:600}tr:hover{background:#eff9f7}</style>'
    $summary = "<h1>FieldLedger code review</h1><p>$(Get-Date -Format 'yyyy-MM-dd HH:mm') · $($result.paging.total) open findings · SonarQube Community Build</p><p>Review each finding before changing behavior. These are automated checks.</p>"
    $items | Sort-Object type,component,line | Select-Object type,severity,rule,@{Name='File';Expression={$_.component -replace '^fieldledger:',''}},line,message |
        ConvertTo-Html -Head $style -Title 'FieldLedger code review' -PreContent $summary |
        Set-Content -Path (Join-Path $root 'outputs/quality/sonar.html') -Encoding UTF8
}
if ($Initialize) {
    if (Test-Path $credentialPath) { throw 'Local SonarQube credentials already exist.' }
    $null = New-Item -Path (Split-Path $credentialPath) -ItemType Directory -Force
    $newPassword = [guid]::NewGuid().ToString('N') + 'aA9!'
    $cred = [pscredential]::new('admin',(ConvertTo-SecureString $newPassword -AsPlainText -Force))
    $original = [pscredential]::new('admin',(ConvertTo-SecureString 'admin' -AsPlainText -Force))
    $null = Invoke-QualityRequest 'users/change_password' @{login='admin';previousPassword='admin';password=$newPassword} $original
    $cred | Export-Clixml -Path $credentialPath -NoClobber
    $null = Invoke-QualityRequest 'projects/create' @{project='fieldledger';name='FieldLedger';visibility='private'} $cred
    Write-Output 'Initialized local project FieldLedger.'
    return
}
$cred = Import-Clixml -Path $credentialPath
$name = 'local-' + [guid]::NewGuid().ToString('N')
$existing = $env:SONAR_TOKEN
try {
    $env:SONAR_TOKEN = (Invoke-QualityRequest 'user_tokens/generate' @{name=$name;type='PROJECT_ANALYSIS_TOKEN';projectKey='fieldledger'} $cred).token
    & (Join-Path $root '.venv/Scripts/python.exe') -B (Join-Path $PSScriptRoot 'scan_local.py')
    Export-QualityReport $cred
    if ($LASTEXITCODE -ne 0) { throw 'Check the scanner result above.' }
} finally {
    $env:SONAR_TOKEN = $existing
    $null = Invoke-QualityRequest 'user_tokens/revoke' @{name=$name} $cred
}
