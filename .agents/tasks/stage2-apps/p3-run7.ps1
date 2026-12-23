$step = Join-Path $PSScriptRoot 'p3-step.ps1'
$dest = (Resolve-Path (Join-Path $PSScriptRoot '..\..\..')).Path
& (Join-Path $PSScriptRoot 'p3-bg.ps1') -Name p3-mock-start7 -Features 'director,radio,media,audioapp'
& $step -Name p3-r7-fm -Key RADIO -Wait 10
& $step -Name p3-radio-stationlist -Tap '707,277' -Wait 14
& $step -Name p3-r7-fm2 -Key RADIO -Wait 10
& $step -Name p3-radio-scan -Tap '701,171' -Wait 8
& $step -Name p3-radio-scan2 -Wait 6
& $step -Name p3-r7-am -Key AM -Wait 10
& $step -Name p3-radio-am-list -Tap '707,277' -Wait 14
& $step -Name p3-r7-usb -Key MEDIA -Wait 10
& $step -Name p3-media-browse -Tap '701,171' -Wait 14
& $step -Name p3-r7-home -Key HOME -Wait 8
$log = Join-Path $PSScriptRoot 'work\p3-clusterpage-audiofm.txt'
& powershell -NoProfile -ExecutionPolicy Bypass -File (Join-Path $dest '.agents\tasks\emu-cluster-1to1\cluster-page.ps1') audio-fm 2>&1 | Out-File -Encoding ascii $log
"rc=$LASTEXITCODE" | Add-Content $log
& powershell -NoProfile -ExecutionPolicy Bypass -File (Join-Path $dest '.agents\tasks\emu-cluster-1to1\cluster-page.ps1') -List 2>&1 | Measure-Object -Line | ForEach-Object { "List lines=$($_.Lines)" } | Add-Content $log
& (Join-Path $PSScriptRoot 'shot-windows.ps1') p3-clusterpage-audiofm 2>&1 | Out-File -Append -Encoding ascii $log
