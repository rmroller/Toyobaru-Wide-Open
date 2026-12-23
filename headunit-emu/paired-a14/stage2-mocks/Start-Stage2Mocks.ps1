# Push and start the opt-in Stage 2 guest mock (per boot; the guest root is a snapshot, files live in /tmp/gr86-mock).
#   .\Start-Stage2Mocks.ps1 -Features director,radio,media[,audioapp][,phone][,wifi]   (all six can run together)
#   .\Start-Stage2Mocks.ps1 -Stop      # stop the mock and restart the stock owners it replaced
# Ownership rule: before serving service S, the stock binary that imports S's server constructor is stopped.
param([string]$Features = 'director', [switch]$Stop)
$ErrorActionPreference = 'Stop'
$dest = (Resolve-Path (Join-Path $PSScriptRoot '..\..\..')).Path
$work = Join-Path $dest '.agents\tasks\stage2-apps\work'
$ssh = Join-Path $PSScriptRoot 'guest_ssh.py'
New-Item -ItemType Directory -Force $work | Out-Null
$owners = @{  # feature -> stock binary, systemd unit, server constructor symbol, service library
    radio    = 'radio_ps', 'radio.service', '_ZN8nativesc7usradio17UsRadioSvcServiceC1Ev', 'libUsRadioSvcsvcontainer.so'
    media    = 'solidmv_ps', 'solidmv.service', '_ZN8nativesc7solidmv17SolidMVSvcServiceC1Ev', 'libSolidMVSvcsvcontainer.so'
    audioapp = 'audioapp_ps', 'audioapp.service', '_ZN8nativesc8audioapp18AudioAppsvcServiceC1Ev', 'libAudioAppsvcsvcontainer.so'
    # proc_tel dlopens its service libraries, so objdump -T shows no import; /proc/<pid>/maps proves the load.
    phone    = 'proc_tel', 'tel.service', '_ZN8nativesc22TelApplicationLauncher36TelApplicationLauncherServiceServiceC1Ev', 'libTelApplicationLauncherServicesvcontainer.so'
    wifi     = 'proc_tel', 'tel.service', '_ZN8nativesc10connection24ConnectionServiceServiceC1Ev', 'libConnectionServicesvcontainer.so'
}
$list = @($Features -split ',' | ForEach-Object { $_.Trim() } | Where-Object { $_ })
foreach ($f in $list) { if ($f -notin @('director') + $owners.Keys) { throw "unknown feature $f" } }

function Invoke-Guest([string]$name, [string]$script, [int]$timeout = 90) {
    $file = Join-Path $work "mock-$name.sh"
    [IO.File]::WriteAllText($file, ($script -replace "`r`n", "`n"))
    & py -3.12 $ssh run $file $timeout
    if ($LASTEXITCODE -ne 0) { throw "guest step '$name' failed (rc $LASTEXITCODE)" }
}

$stopOld = @'
B=/tmp/gr86-mock
if [ -s $B/mock.pid ] && kill -0 $(cat $B/mock.pid) 2>/dev/null; then kill $(cat $B/mock.pid); sleep 1; echo "MOCK_STOPPED $(cat $B/mock.pid)"; fi
rm -f $B/mock.pid $B/ctl
if [ -s $B/stopped-units ]; then for u in $(cat $B/stopped-units); do systemctl start $u && echo "RESTARTED $u"; done; rm -f $B/stopped-units; fi
'@
$marker = Join-Path $work 'mock-running'  # read by A14Panel.cs MockHome()
Remove-Item $marker -ErrorAction SilentlyContinue
if ($Stop) { Invoke-Guest 'stop' $stopOld; return }

# /tmp is noexec in the guest; service-listener.so needs an exec-capable mount.
Invoke-Guest 'prep' "mkdir -p /tmp/gr86-mock && { mountpoint -q /tmp/gr86-mock || mount -t tmpfs -o size=8m,mode=0700 gr86mock /tmp/gr86-mock; }`n$stopOld"
& py -3.12 $ssh push (Join-Path $PSScriptRoot 'guest') /tmp/gr86-mock/
if ($LASTEXITCODE -ne 0) { throw 'scp to the guest failed' }
& py -3.12 $ssh push (Join-Path $dest 'headunit-emu\linux-hmi\guest\service-listener.so') /tmp/gr86-mock/
if ($LASTEXITCODE -ne 0) { throw 'scp to the guest failed' }

# The guest Python has no py_compile module, so syntax is checked with the builtin compile().
$setup = "B=/tmp/gr86-mock`ncp `$B/guest/* `$B/ && rm -rf `$B/guest`ncd `$B && python3 -c 'import sys; [compile(open(f).read(), f, `"exec`") for f in sys.argv[1:]]' *.py && echo PY_COMPILE_OK || exit 1`n"
foreach ($f in $list) {
    if (-not $owners.ContainsKey($f)) { continue }
    $bin, $unit, $sym, $lib = $owners[$f]
    $setup += @"
pid=`$(pidof $bin | cut -d' ' -f1)
# phone and wifi share proc_tel: the second feature finds it already stopped.
if grep -qx '$unit' `$B/stopped-units 2>/dev/null; then echo "OWNER_ALREADY_STOPPED $f $unit"
elif objdump -T /usr/bin/$bin | grep -q '$sym' || { [ -n "`$pid" ] && grep -q '$lib' /proc/`$pid/maps; }; then
  if systemctl is-active -q $unit; then systemctl stop $unit && echo $unit >> `$B/stopped-units && echo "OWNER_STOPPED $f $bin $unit"; else echo "OWNER_INACTIVE $f $unit"; fi
else echo "OWNER_NOT_$bin $f"; fi

"@
}
if ($list -contains 'media') {
    $setup += "mountpoint -q /media/usb-gr86mock || { mkdir -p /media/usb-gr86mock && mount -t tmpfs -o size=16m,mode=0755 gr86mock /media/usb-gr86mock; }`npython3 `$B/make_media.py`n"
}
$setup += @"
python3 `$B/launch.py $(($list + 'director' | Select-Object -Unique) -join ',')
i=0; while [ `$i -lt 60 ]; do grep -q READY `$B/mock.log 2>/dev/null && break; kill -0 `$(cat `$B/mock.pid) 2>/dev/null || break; sleep 1; i=`$((i+1)); done
tail -n 40 `$B/mock.log
grep -q READY `$B/mock.log
"@
# A failed start has already stopped stock owners: kill the half-started mock and restart them before failing.
try { Invoke-Guest 'start' $setup 150 } catch { Invoke-Guest 'restore' $stopOld; throw }
Set-Content $marker $list -Encoding ascii
