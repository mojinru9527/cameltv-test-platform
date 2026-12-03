[CmdletBinding()]
param(
    [ValidateSet('demo', 'doctor', 'import', 'run', 'watch', 'loop', 'batch', 'worker')]
    [string]$Mode = 'doctor',
    [string]$ControlBaseUrl = 'http://127.0.0.1:8367',
    [Parameter(Mandatory)] [int]$ProjectId,
    [string]$SuiteId,
    [string]$SuiteFile,
    [string]$SessionId,
    [int]$VersionTaskId,
    [string]$Username,
    [string]$NodeId = 'sports-local',
    [string]$Python = 'python',
    [int]$MaxRuns = 1,
    [int]$IntervalSeconds = 3600,
    [string]$OutputDirectory = 'artifacts/sports-qa'
)
$ErrorActionPreference = 'Stop'
$root = (Resolve-Path -LiteralPath (Join-Path $PSScriptRoot '../..')).Path
if ($Mode -eq 'demo') {
    # Only a loopback fixture and an isolated SQLite fixture are used in this mode.
    $env:SPORTS_QA_EXPORT_DIR = Join-Path $root $OutputDirectory
    Push-Location (Join-Path $root 'test-platform-v2/backend')
    try {
        & $Python -m pytest 'tests/test_sports_qa.py::test_real_http_browser_admin_runner_roundtrip' -q -p no:cacheprovider
        $resultCode = $LASTEXITCODE
    } finally {
        Pop-Location
        Remove-Item Env:SPORTS_QA_EXPORT_DIR -ErrorAction SilentlyContinue
    }
    exit $resultCode
} elseif ($Mode -eq 'worker') {
    # Token/password remain in the process environment, never in command arguments.
    $runnerArgs = @((Join-Path $PSScriptRoot 'aiqe_local_runner.py'), '--base-url', $ControlBaseUrl,
        '--project-id', $ProjectId, '--node-id', $NodeId)
    if ($Username) { $runnerArgs += @('--username', $Username) }
    & $Python @runnerArgs
} else {
    $operatorArgs = @((Join-Path $PSScriptRoot 'sports_agent.py'), $Mode,
        '--control-url', $ControlBaseUrl, '--project-id', $ProjectId,
        '--max-runs', $MaxRuns, '--interval', $IntervalSeconds,
        '--output', (Join-Path $root $OutputDirectory))
    if ($SuiteId) { $operatorArgs += @('--suite-id', $SuiteId) }
    if ($SuiteFile) { $operatorArgs += @('--suite-file', $SuiteFile) }
    if ($SessionId) { $operatorArgs += @('--session-id', $SessionId) }
    if ($VersionTaskId) { $operatorArgs += @('--version-task-id', $VersionTaskId) }
    if ($Username) { $operatorArgs += @('--username', $Username) }
    & $Python @operatorArgs
}
exit $LASTEXITCODE
