$step = Join-Path $PSScriptRoot 'p3-step.ps1'
& $step -Name p3-f2-home -Key HOME -Wait 8
& $step -Name p3-phone-add -Nav PHONE -Wait 10
& $step -Name p3-phone-wait -Tap '215,292' -Wait 10
& $step -Name p3-phone-keypad -Nav KEYPAD -Wait 10
"DONE $(Get-Date -f HH:mm:ss)" | Set-Content (Join-Path $PSScriptRoot 'work\p3-f2-a.done')
