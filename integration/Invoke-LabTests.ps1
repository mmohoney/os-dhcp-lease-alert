[CmdletBinding()]
param(
    [switch]$Run,
    [ValidateSet('Source','Package')][string]$Mode = 'Source',
    [ValidateSet('Quick','Full','DnsOnly')][string]$Suite = 'Quick',
    [string]$LabRoot = (Join-Path $PSScriptRoot '../../../lab'),
    [string]$PackagePath,
    [string]$UpgradeFrom,
    [string]$RepositoryDir,
    [string]$Python
)
$ErrorActionPreference = 'Stop'
if (-not $Python) {
    $bundled = Join-Path $env:USERPROFILE '.cache/codex-runtimes/codex-primary-runtime/dependencies/python/python.exe'
    $Python = if (Test-Path -LiteralPath $bundled) { $bundled } else { 'python' }
}
$runnerArgs = @((Join-Path $PSScriptRoot 'run_lab.py'), '--lab-root', $LabRoot,
    '--mode', $Mode, '--suite', $Suite, '--powershell', (Get-Process -Id $PID).Path)
if ($Run) { $runnerArgs += '--run' }
if ($PackagePath) { $runnerArgs += @('--package', $PackagePath) }
if ($UpgradeFrom) { $runnerArgs += @('--upgrade-from', $UpgradeFrom) }
if ($RepositoryDir) { $runnerArgs += @('--repository-dir', $RepositoryDir) }
& $Python @runnerArgs
if ($LASTEXITCODE -ne 0) { throw "Lab runner exited with code $LASTEXITCODE" }
