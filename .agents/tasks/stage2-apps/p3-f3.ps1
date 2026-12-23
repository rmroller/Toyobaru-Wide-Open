# FEAT-003 batch driver: each ";"-separated entry of -Steps is "name kind arg [wait]" (kind = Key|Nav|Tap|Panel|Shot).
# After each step the screenshot is taken by p3-step.ps1 and the live QMP PPM frame is kept in work\ppm\<name>.ppm
# so identify() hashes can be computed from the exact frame. Writes work\<Batch>.done when finished.
param([Parameter(Mandatory = $true)][string]$Batch, [Parameter(Mandatory = $true)][string]$Steps)
$step = Join-Path $PSScriptRoot 'p3-step.ps1'
$runs = Join-Path $PSScriptRoot '..\..\..\local-files\local-data\emulation\paired-a14\runtime\tmp\qnx-linux-vmvga-runs'
$ppm = Join-Path $PSScriptRoot 'work\ppm'
New-Item -ItemType Directory -Force $ppm | Out-Null
$done = Join-Path $PSScriptRoot "work\$Batch.done"
Remove-Item $done -ErrorAction SilentlyContinue
foreach ($line in $Steps -split ';') {
    $name, $kind, $arg, $wait = $line -split ' '
    $params = @{ Name = $name; Wait = $(if ($wait) { [int]$wait } else { 8 }) }
    if ($kind -ne 'Shot') { $params[$kind] = $arg }
    & $step @params
    $frame = Get-ChildItem $runs -Directory | Sort-Object LastWriteTime -Descending | Select-Object -First 1 |
        ForEach-Object { Join-Path $_.FullName 'linux-whpx.ppm' }
    Copy-Item $frame (Join-Path $ppm "$name.ppm") -ErrorAction SilentlyContinue
}
"DONE $(Get-Date -f HH:mm:ss)" | Set-Content $done
