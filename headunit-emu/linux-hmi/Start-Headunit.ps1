[CmdletBinding()]
param(
    [string]$Python = 'python',
    [switch]$Verify
)

$ErrorActionPreference = 'Stop'
$data = Join-Path $PSScriptRoot '..\..\local-files\local-data\emulation\linux-hmi'
$bench = Join-Path $data 'bench'
$launcher = Join-Path $PSScriptRoot 'firmware_vm.py'
if ($Verify) {
    & $Python -B $launcher verify $bench
} else {
    $media = Join-Path $data 'menu-library.raw'
    & $Python -B $launcher run $bench --usb-media $media --virtual-radios
}
exit $LASTEXITCODE
