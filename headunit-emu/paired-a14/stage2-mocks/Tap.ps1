# Tap one point of the 800x480 A14 screen through the live session's navigation inbox (QMP tablet tap).
#   .\Tap.ps1 700 276
# a14_controls refuses TAP on the software-update, update-initializing and dealer-settings (Memory Initialization)
# views and writes navigation\tap-refused. Uncataloged confirmations (Factory Data Reset) are not detected:
# capture and identify the screen first; never tap OK/Update/Initialize there.
param([Parameter(Mandatory = $true)][ValidateRange(0, 799)][int]$X, [Parameter(Mandatory = $true)][ValidateRange(0, 479)][int]$Y)
$tmp = Join-Path (Resolve-Path (Join-Path $PSScriptRoot '..\..\..')).Path 'local-files\local-data\emulation\paired-a14\runtime\tmp'
$control = Get-ChildItem $tmp -Directory -Filter 'qnx-serial-rpc.*' | Sort-Object LastWriteTime -Descending |
    Where-Object { (Get-Content (Join-Path $_.FullName 'session.json') -Raw -ErrorAction SilentlyContinue) -match '"ready"' } |
    Select-Object -First 1
if (-not $control) { Write-Error 'no ready emulator session'; exit 2 }
$dir = Join-Path $control.FullName 'navigation'
if (Test-Path (Join-Path $dir 'tap')) { Write-Error 'a navigation request is still pending'; exit 3 }
$staging = Join-Path $dir ('ui-' + [guid]::NewGuid().ToString('N'))
[IO.File]::WriteAllText($staging, "TAP:$X,$Y")
Move-Item $staging (Join-Path $dir 'tap')
"TAP:$X,$Y -> $($control.Name)"
