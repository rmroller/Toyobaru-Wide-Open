# Read-only QNX probe on the live session, detached from the agent shell. Output: work\<Name>.txt
#   .\p4-qnx.ps1 -Name p4-qnx-pps -Action --command -Value 'ls /pps'
param([Parameter(Mandatory = $true)][string]$Name, [Parameter(Mandatory = $true)][string]$Action, [string]$Value)
$rt = Join-Path $PSScriptRoot '..\..\..\local-files\local-data\emulation\paired-a14\runtime'
$control = Get-ChildItem "$rt\tmp" -Directory -Filter 'qnx-serial-rpc.*' | Sort-Object LastWriteTime -Descending |
    Where-Object { (Get-Content (Join-Path $_.FullName 'session.json') -Raw -ErrorAction SilentlyContinue) -match '"ready"' } |
    Select-Object -First 1
$log = Join-Path $PSScriptRoot "work\$Name.txt"
Push-Location $rt
py -3.12 -B tools\graphics\gr86_serial_rpc.py --control-dir $control.FullName $Action @(if ($Value) { $Value }) 2>&1 | Out-File -Encoding utf8 $log
"rc=$LASTEXITCODE" | Add-Content $log
Pop-Location
