$step = Join-Path $PSScriptRoot 'p3-step.ps1'
& $step -Name p3-f2-home4 -Key HOME -Wait 6
& $step -Name p3-apps-grid-mock -Nav APPS -Wait 10
& $step -Name p3-apps-carplay -Nav CARPLAY -Wait 10
& $step -Name p3-apps-androidauto -Nav ANDROID_AUTO -Wait 10
& $step -Name p3-apps-back -Nav BACK -Wait 8
& (Join-Path $PSScriptRoot 'p3-bg.ps1') -Name p3-mock-restore-f2 -Features 'director,radio,media,audioapp'
& $step -Name p3-f2-final-home -Key HOME -Wait 8
"DONE $(Get-Date -f HH:mm:ss)" | Set-Content (Join-Path $PSScriptRoot 'work\p3-f2-e.done')
