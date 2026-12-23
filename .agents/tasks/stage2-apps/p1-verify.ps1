# Phase 1 post-boot verification; writes p1-verify.txt next to this script.
$d = (Resolve-Path "$PSScriptRoot\..\..\..").Path
$out = "$PSScriptRoot\p1-verify.txt"
function Log($text) { $text | Out-File $out -Append -Encoding utf8 -Width 400 }
Set-Content $out "run $((Get-Date).ToString('s'))" -Encoding utf8
Log '== process cmdlines containing Toyobaru-Open-Headunit (excluding foreign robocopy 5544):'
Log (Get-CimInstance Win32_Process | Where-Object { $_.ProcessId -ne 5544 -and "$($_.CommandLine)" -match 'Toyobaru-Open-Headunit' } | ForEach-Object { "$($_.ProcessId) $($_.Name)" })
Log '== emulator processes launched from DEST:'
Log (Get-CimInstance Win32_Process | Where-Object { "$($_.CommandLine)" -match 'Toyobaru-Wide-Open' -and $_.Name -notmatch 'powershell' } | ForEach-Object { "$($_.ProcessId) $($_.Name) old-path-in-cmdline=$("$($_.CommandLine)" -match 'Toyobaru-Open-Headunit')" })
Log '== podman container mounts:'
Log (wsl -d Ubuntu --exec sh -c 'podman ps -q | xargs -r podman inspect --format "{{.Name}} {{range .Mounts}}{{.Source}} {{end}}"' 2>&1)
$active = @("$d\headunit-emu\linux-hmi", "$d\headunit-emu\paired-a14",
  "$d\local-files\local-data\emulation\paired-a14\runtime\tools",
  "$d\local-files\local-data\emulation\paired-a14\runtime\tmp\a14-home",
  "$d\.agents\tasks\emu-cluster-1to1\cluster-page.ps1", "$d\.agents\tasks\emu-cluster-1to1\work")
$skipExt = '.png', '.ppm', '.img', '.qcow2', '.exe', '.dll', '.zip', '.pdb'
$files = foreach ($r in $active) {
  Get-ChildItem $r -Recurse -File -ErrorAction SilentlyContinue |
    Where-Object { $_.Length -lt 5MB -and $_.FullName -notmatch '\\(qemu-win\\runtime|__pycache__)\\' -and $_.Extension -notin $skipExt }
}
Log "== active-path grep for Toyobaru-Open-Headunit (files scanned: $(@($files).Count)):"
Log ($files | Select-String -SimpleMatch 'Toyobaru-Open-Headunit' | ForEach-Object { "$($_.Path.Replace($d, '')):$($_.LineNumber)" })
Log '== stale <repo>\local-data layout refs in active code:'
Log ($files | Where-Object { $_.Extension -in '.ps1', '.py', '.sh', '.cs', '.json' } | Select-String -Pattern 'local-data[\\/]' |
  Where-Object { $_.Line -notmatch 'local-files[\\/]local-data' } | ForEach-Object { "$($_.Path.Replace($d, '')):$($_.LineNumber): $($_.Line.Trim())" })
Log '== shortcuts:'
$shell = New-Object -ComObject WScript.Shell
Log (Get-ChildItem "$d\headunit-emu" -Recurse -Filter *.lnk | ForEach-Object { $l = $shell.CreateShortcut($_.FullName); "$($_.Name): $($l.Arguments) | $($l.WorkingDirectory)" })
Log '== tests:'
Push-Location "$d\headunit-emu\linux-hmi"
Log (py -3.12 -B -m unittest test_native_meter 2>&1); Log "unittest rc=$LASTEXITCODE"
Log (py -3.12 -B -m py_compile firmware_vm.py 2>&1); Log "py_compile firmware_vm.py rc=$LASTEXITCODE"
Pop-Location
Log (wsl -d Ubuntu --exec sh -n '/mnt/d/Downloads/Kiro WorkSpaces/Toyobaru-Wide-Open/local-files/local-data/emulation/paired-a14/runtime/tools/graphics/prepare_stock_linux_pair_disks.sh' 2>&1)
Log "sh -n prepare_stock_linux_pair_disks.sh rc=$LASTEXITCODE"
Log "cluster-page.ps1 -List page count: $(@(powershell -NoProfile -File "$d\.agents\tasks\emu-cluster-1to1\cluster-page.ps1" -List).Count)"
Log 'done'
