$step = Join-Path $PSScriptRoot 'p3-step.ps1'
& (Join-Path $PSScriptRoot 'p3-guest.ps1') -Name p3-f2-probe2 -Script (Join-Path $PSScriptRoot 'work\p3-f2-probe2.sh')
& (Join-Path $PSScriptRoot 'p3-guest.ps1') -Name p3-f2-pull -Pull /tmp/gr86-abi2.tgz -To (Join-Path $PSScriptRoot 'work\bins\gr86-abi2.tgz')
& $step -Name p3-phone-open2 -Nav PHONE -Wait 4
& $step -Name p3-phone-open2b -Wait 15
& $step -Name p3-phone-keypad2 -Tap '605,454' -Wait 8
& $step -Name p3-phone-adddev -Tap '176,454' -Wait 8
"DONE $(Get-Date -f HH:mm:ss)" | Set-Content (Join-Path $PSScriptRoot 'work\p3-f2-b.done')
