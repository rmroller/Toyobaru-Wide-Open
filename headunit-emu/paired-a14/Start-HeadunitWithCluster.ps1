[CmdletBinding()]
param(
    [string]$Package,
    [string]$Python,
    [switch]$CheckOnly
)

$ErrorActionPreference = 'Stop'
$launcher = Join-Path $PSScriptRoot '..\linux-hmi\firmware_vm.py'
$arguments = @('-B', $launcher, 'cluster')
if ($Package) {
    $arguments += @('--package', $Package)
}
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
