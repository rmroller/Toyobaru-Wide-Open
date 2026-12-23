# Stop the newest ready DEST session (if any) and boot a fresh visible one (GR86_SESSION_SEC=3600, the launcher maximum).
param([Parameter(Mandatory = $true)][int]$N)
$dest = (Resolve-Path (Join-Path $PSScriptRoot '..\..\..')).Path
$rt = Join-Path $dest 'local-files\local-data\emulation\paired-a14\runtime'
$log = Join-Path $PSScriptRoot "work\p3-reboot-$N.txt"
"start $(Get-Date -f HH:mm:ss)" | Set-Content $log
$control = Get-ChildItem "$rt\tmp" -Directory -Filter 'qnx-serial-rpc.*' | Sort-Object LastWriteTime -Descending |
    Where-Object { (Get-Content (Join-Path $_.FullName 'session.json') -Raw -ErrorAction SilentlyContinue) -match '"ready"' } |
    Select-Object -First 1
if ($control) {
    Push-Location $rt
    py -3.12 -B tools\graphics\gr86_serial_rpc.py --control-dir $control.FullName --stop 2>&1 | Out-File -Append -Encoding ascii $log
    "stop rc=$LASTEXITCODE $($control.Name)" | Add-Content $log
    Pop-Location
    for ($i = 0; $i -lt 60 -and (Test-Path "$rt\tmp\qemu_slot.lock"); $i++) { Start-Sleep 2 }
}
"lock present=$(Test-Path "$rt\tmp\qemu_slot.lock") qemu=$((Get-Process qemu* -ErrorAction SilentlyContinue).Id -join ',')" | Add-Content $log
$env:GR86_SESSION_SEC = '3600'
$p = Start-Process py -ArgumentList '-3.12', '-B', 'firmware_vm.py', 'cluster' -WorkingDirectory (Join-Path $dest 'headunit-emu\linux-hmi') `
    -RedirectStandardOutput (Join-Path $PSScriptRoot "p3-boot-$N-stdout.log") -RedirectStandardError (Join-Path $PSScriptRoot "p3-boot-$N-stderr.log") -PassThru
"boot pid=$($p.Id) $(Get-Date -f HH:mm:ss)" | Add-Content $log
