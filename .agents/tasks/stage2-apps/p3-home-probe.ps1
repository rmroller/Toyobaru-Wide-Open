# HOME diagnosis: QNX-side panel switch components, then a panel Home press from Settings with the guest journal.
$dest = (Resolve-Path (Join-Path $PSScriptRoot '..\..\..')).Path
$rt = Join-Path $dest 'local-files\local-data\emulation\paired-a14\runtime'
$log = Join-Path $PSScriptRoot 'work\p3-home-probe.txt'
$control = Get-ChildItem "$rt\tmp" -Directory -Filter 'qnx-serial-rpc.*' | Sort-Object LastWriteTime -Descending |
    Where-Object { (Get-Content (Join-Path $_.FullName 'session.json') -Raw -ErrorAction SilentlyContinue) -match '"ready"' } |
    Select-Object -First 1
"start $(Get-Date -f HH:mm:ss) $($control.Name)" | Set-Content $log
Push-Location $rt
foreach ($p in 'ButtonPublisherForFHI', 'ButtonDispatcher') {
    "== probe-process $p" | Add-Content $log
    py -3.12 -B tools\graphics\gr86_serial_rpc.py --control-dir $control.FullName --probe-process $p 2>&1 | Out-File -Append -Encoding ascii $log
    "rc=$LASTEXITCODE" | Add-Content $log
}
Pop-Location
"panel/state=$(Get-Content (Join-Path $control.FullName 'panel\state')) capabilities=$(Get-Content (Join-Path $control.FullName 'panel\capabilities') -ErrorAction SilentlyContinue)" | Add-Content $log
"end $(Get-Date -f HH:mm:ss)" | Add-Content $log
