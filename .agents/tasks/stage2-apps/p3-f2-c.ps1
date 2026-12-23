$step = Join-Path $PSScriptRoot 'p3-step.ps1'
& (Join-Path $PSScriptRoot 'p3-guest.ps1') -Name p3-f2-probe3 -Script (Join-Path $PSScriptRoot 'work\p3-f2-probe3.sh')
& (Join-Path $PSScriptRoot 'p3-guest.ps1') -Name p3-f2-pull -Pull /tmp/gr86-abi2.tgz -To (Join-Path $PSScriptRoot 'work\bins\gr86-abi2.tgz')
& $step -Name p3-f2-home2 -Key HOME -Wait 6
& $step -Name p3-apps-grid -Nav APPS -Wait 10
& $step -Name p3-apps-travellink -Nav TRAVEL_LINK -Wait 12
& $step -Name p3-apps-travellink2 -Wait 10
"DONE $(Get-Date -f HH:mm:ss)" | Set-Content (Join-Path $PSScriptRoot 'work\p3-f2-c.done')
