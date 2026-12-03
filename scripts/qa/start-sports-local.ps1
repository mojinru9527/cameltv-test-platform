[CmdletBinding()]
param(
    [ValidateSet('start', 'stop', 'status')] [string]$Action = 'status',
    [string]$Python = 'F:/CamelTv/.venv312/Scripts/python.exe',
    [string]$Node = 'C:/Users/xiaoxiang/.cache/codex-runtimes/codex-primary-runtime/dependencies/node/bin/node.exe'
)
$ErrorActionPreference = 'Stop'
$sportsRoot = (Resolve-Path -LiteralPath (Join-Path $PSScriptRoot '../..')).Path
$sportsRuntimePath = Join-Path $sportsRoot 'artifacts/sports-qa/local-runtime.private.json'
$sportsRuntime = Get-Content -Raw -LiteralPath $sportsRuntimePath | ConvertFrom-Json
$sportsNormalizedRoot = $sportsRoot.Replace('/', '\')
# Venv launchers can exit while their child keeps serving; identify the actual
# processes by this worktree and known entry points, never just a recycled PID.
$sportsProcesses = @(Get-CimInstance Win32_Process | Where-Object {
    $sportsCommand = [string]$_.CommandLine
    $sportsCommand.Replace('/', '\').Contains($sportsNormalizedRoot) -and
    ($sportsCommand -match 'uvicorn|vite\.js|aiqe_local_runner\.py')
})
if ($Action -eq 'stop') {
    # venv python.exe can be a launcher process; stop its owned descendants too.
    $sportsInventory = @(Get-CimInstance Win32_Process)
    $sportsParents = @($sportsProcesses.ProcessId)
    for ($sportsDepth = 0; $sportsDepth -lt 8; $sportsDepth++) {
        $sportsChildren = @($sportsInventory | Where-Object { $_.ParentProcessId -in $sportsParents -and $_.ProcessId -notin $sportsProcesses.ProcessId })
        if ($sportsChildren.Count -eq 0) { break }
        $sportsProcesses += $sportsChildren
        $sportsParents = @($sportsChildren.ProcessId)
    }
    $sportsProcesses | ForEach-Object { Stop-Process -Id $_.ProcessId -ErrorAction SilentlyContinue }
    Write-Output 'Stopped owned sports preview processes.'
    exit 0
}
if ($Action -eq 'status') {
    $sportsProcesses | Select-Object ProcessId, Name
    Write-Output $sportsRuntime.frontend_url
    exit 0
}
if ($sportsProcesses.Count -gt 0) { throw 'Sports processes already exist; use -Action status or stop first.' }
foreach ($sportsPort in @(5367, 8367)) {
    if (Get-NetTCPConnection -LocalPort $sportsPort -State Listen -ErrorAction SilentlyContinue) {
        throw "Port $sportsPort is occupied; refusing to touch the existing process."
    }
}
$sportsBackend = Join-Path $sportsRoot 'test-platform-v2/backend'
$sportsFrontend = Join-Path $sportsRoot 'test-platform-v2/frontend'
$sportsOutput = Join-Path $sportsRoot 'artifacts/sports-qa'
$env:CAMELTV_NODE_TOKEN = $sportsRuntime.node_token
$env:AIQE_SECRET_SPORTS_ADMIN_STATE = Get-Content -Raw -LiteralPath (Join-Path $sportsOutput 'admin-storage-state.private.json')
$sportsAuthProfile = Join-Path $sportsOutput 'admin-login-profile.private.json'
if (Test-Path -LiteralPath $sportsAuthProfile) { $env:SPORTS_QA_ADMIN_PROFILE = $sportsAuthProfile }
$sportsUserProfile = Join-Path $sportsOutput 'user-login-profile.private.json'
if (Test-Path -LiteralPath $sportsUserProfile) { $env:SPORTS_QA_USER_PROFILE = $sportsUserProfile }
$env:PYTHONIOENCODING = 'utf-8'
$sportsApi = Start-Process -FilePath $Python -ArgumentList @('-m', 'uvicorn', 'app.main:app', '--app-dir', $sportsBackend, '--host', '127.0.0.1', '--port', '8367') -WorkingDirectory $sportsBackend -WindowStyle Hidden -PassThru -RedirectStandardOutput (Join-Path $sportsOutput 'api.out.log') -RedirectStandardError (Join-Path $sportsOutput 'api.err.log')
$sportsUi = Start-Process -FilePath $Node -ArgumentList @((Join-Path $sportsFrontend 'node_modules/vite/bin/vite.js'), '--config', (Join-Path $sportsFrontend 'vite.config.ts'), '--host', '127.0.0.1', '--port', '5367', '--strictPort') -WorkingDirectory $sportsFrontend -WindowStyle Hidden -PassThru -RedirectStandardOutput (Join-Path $sportsOutput 'frontend.out.log') -RedirectStandardError (Join-Path $sportsOutput 'frontend.err.log')
$sportsRuntime | Add-Member -NotePropertyName api_pid -NotePropertyValue $sportsApi.Id -Force
$sportsRuntime | Add-Member -NotePropertyName frontend_pid -NotePropertyValue $sportsUi.Id -Force
$sportsRuntime | ConvertTo-Json -Depth 8 | Set-Content -LiteralPath $sportsRuntimePath -Encoding UTF8
$sportsReady = $false
for ($sportsAttempt = 0; $sportsAttempt -lt 30; $sportsAttempt++) {
    try { Invoke-RestMethod -Uri 'http://127.0.0.1:8367/health' -TimeoutSec 1 | Out-Null; $sportsReady = $true; break } catch { Start-Sleep -Seconds 1 }
}
if (-not $sportsReady) { throw 'Sports API did not start; inspect artifacts/sports-qa/api.err.log.' }
$sportsWorker = Start-Process -FilePath $Python -ArgumentList @((Join-Path $sportsRoot 'scripts/qa/aiqe_local_runner.py'), '--base-url', 'http://127.0.0.1:8367', '--project-id', '1', '--node-id', $sportsRuntime.node_id) -WorkingDirectory $sportsRoot -WindowStyle Hidden -PassThru -RedirectStandardOutput (Join-Path $sportsOutput 'worker.out.log') -RedirectStandardError (Join-Path $sportsOutput 'worker.err.log')
$sportsRuntime | Add-Member -NotePropertyName api_pid -NotePropertyValue $sportsApi.Id -Force
$sportsRuntime | Add-Member -NotePropertyName frontend_pid -NotePropertyValue $sportsUi.Id -Force
$sportsRuntime | Add-Member -NotePropertyName worker_pid -NotePropertyValue $sportsWorker.Id -Force
$sportsRuntime | ConvertTo-Json -Depth 8 | Set-Content -LiteralPath $sportsRuntimePath -Encoding UTF8
Write-Output "Sports preview ready: $($sportsRuntime.frontend_url)"
