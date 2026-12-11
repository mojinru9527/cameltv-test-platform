[CmdletBinding()]
param(
    [Parameter(Mandatory)] [string]$SuiteId,
    [Parameter(Mandatory)] [string]$OutputDirectory,
    [ValidateRange(1, 20)] [int]$Rounds = 2,
    [ValidateRange(1, 86400)] [int]$IntervalSeconds = 60,
    [string]$Python = 'F:/CamelTv/.venv312/Scripts/python.exe'
)
$ErrorActionPreference = 'Stop'
$sportsRoot = (Resolve-Path -LiteralPath (Join-Path $PSScriptRoot '../..')).Path
$sportsMetadata = Get-Content -Raw -LiteralPath (Join-Path $sportsRoot '.ai-worktree.json') | ConvertFrom-Json
$sportsBranch = & git -C $sportsRoot branch --show-current
if ($LASTEXITCODE -ne 0 -or $sportsBranch -ne 'feature/sports-qa-agent' -or $sportsMetadata.task -ne 'sports-qa-agent') {
    throw '请在体育专用分支及工作区启动连续验收。'
}
$sportsArtifacts = [IO.Path]::GetFullPath((Join-Path $sportsRoot 'artifacts/sports-qa'))
$sportsOutput = [IO.Path]::GetFullPath((Join-Path $sportsRoot $OutputDirectory))
if (-not $sportsOutput.StartsWith($sportsArtifacts + [IO.Path]::DirectorySeparatorChar, [StringComparison]::OrdinalIgnoreCase)) {
    throw '输出目录必须位于体育工作区 artifacts/sports-qa 的子目录。'
}
$sportsRuntime = Get-Content -Raw -LiteralPath (Join-Path $sportsArtifacts 'local-runtime.private.json') | ConvertFrom-Json
if ($sportsRuntime.project_id -ne 1 -or -not $sportsRuntime.username -or -not $sportsRuntime.password) {
    throw '本机体育平台凭据不完整或项目不匹配。'
}
$sportsOldPassword = $env:CAMELTV_PASSWORD
$sportsOldToken = $env:CAMELTV_JWT
try {
    $env:CAMELTV_PASSWORD = $sportsRuntime.password
    Remove-Item Env:CAMELTV_JWT -ErrorAction SilentlyContinue
    & $Python (Join-Path $PSScriptRoot 'sports_agent.py') batch `
        --control-url 'http://127.0.0.1:8367' --project-id 1 `
        --username $sportsRuntime.username --suite-id $SuiteId `
        --version-task-id $sportsRuntime.version_task_id --max-runs $Rounds `
        --interval $IntervalSeconds --output $sportsOutput
    $sportsExitCode = $LASTEXITCODE
} finally {
    $env:CAMELTV_PASSWORD = $sportsOldPassword
    $env:CAMELTV_JWT = $sportsOldToken
}
exit $sportsExitCode
