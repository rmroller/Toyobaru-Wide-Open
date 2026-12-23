# FEAT-004 final regression on a fresh default boot (no mocks). Writes work\p4-regress.txt and work\p4-regress.done.
$dest = (Resolve-Path (Join-Path $PSScriptRoot '..\..\..')).Path
$log = Join-Path $PSScriptRoot 'work\p4-regress.txt'
$done = Join-Path $PSScriptRoot 'work\p4-regress.done'
$cp = Join-Path $dest '.agents\tasks\emu-cluster-1to1\cluster-page.ps1'
$shots = Join-Path $PSScriptRoot 'screens'
Remove-Item $done -ErrorAction SilentlyContinue
function Log($text) { $text | Out-File $log -Append -Encoding utf8 -Width 400 }
function ClusterHash($prefix) {
    (Get-FileHash (Join-Path $shots "$prefix-GR86-Digital-Cluster.png")).Hash.Substring(0, 16)
}
Set-Content $log "start $(Get-Date -f HH:mm:ss)" -Encoding utf8
& (Join-Path $PSScriptRoot 'shot-windows.ps1') p4-reg-boot | Out-Null
Log "boot cluster=$(ClusterHash p4-reg-boot)"
Log "cluster-page -List count: $(@(powershell -NoProfile -ExecutionPolicy Bypass -File $cp -List).Count)"
Log '== cluster-page audio-fm'
Log (powershell -NoProfile -ExecutionPolicy Bypass -File $cp audio-fm 2>&1)
Log "audio-fm rc=$LASTEXITCODE"
Start-Sleep 10
& (Join-Path $PSScriptRoot 'shot-windows.ps1') p4-reg-audiofm | Out-Null
Log "audio-fm cluster=$(ClusterHash p4-reg-audiofm)"
# From page-cycle index 5 this visits every Phase 2 frame: carplay, compass, popup, compass, carplay, compass, carplay.
foreach ($button in 'Right', 'Down', 'Select', 'Back', 'Up', 'Right', 'Left') {
    $prefix = "p4-reg-$($button.ToLower())-$(Get-Date -f HHmmss)"
    $out = & (Join-Path $PSScriptRoot 'p2-press.ps1') $button $prefix 2>&1
    Log "$button $prefix cluster=$(ClusterHash $prefix) :: $(($out | Where-Object { $_ -match '^(before|after):' }) -join ' / ')"
}
Log "page-cycle: $(Get-Content (Join-Path $dest '.agents\tasks\emu-cluster-1to1\work\page-cycle.json') -Raw)"
"DONE $(Get-Date -f HH:mm:ss)" | Set-Content $done
