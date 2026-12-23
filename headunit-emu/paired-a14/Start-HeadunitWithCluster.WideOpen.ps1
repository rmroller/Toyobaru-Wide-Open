[CmdletBinding()]
param(
    [string]$Package,
    [string]$Python,
    [switch]$CheckOnly
)
$ErrorActionPreference = 'Stop'
# The staged runtime moved from <repo>\local-data to <repo>\local-files\local-data in Toyobaru-Wide-Open.
# Windows PowerShell 5.1 leaves $PSScriptRoot empty in param defaults, so resolve it here.
if (!$Package) { $Package = Join-Path $PSScriptRoot '..\..\local-files\local-data\emulation\paired-a14\runtime' }
$launcher = Join-Path $PSScriptRoot '..\linux-hmi\firmware_vm.py'
$arguments = @('-B', $launcher, 'cluster', '--package', [IO.Path]::GetFullPath($Package))
if ($CheckOnly) {
    $arguments += '--check'
}
if ($Python) {
    & $Python @arguments
} elseif (Get-Command uv -ErrorAction SilentlyContinue) {
    $interpreter = uv python find 3.12
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
    & $interpreter @arguments
} else {
    & py -3.12 @arguments
}
exit $LASTEXITCODE
