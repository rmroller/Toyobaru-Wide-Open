$step = Join-Path $PSScriptRoot 'p3-step.ps1'
& $step -Name p3-base-radiotile -Nav RADIO -Wait 14
& (Join-Path $PSScriptRoot 'p3-bg.ps1') -Name p3-mock-radio-media -Features director,radio,media
& $step -Name p3-mock-radiotile -Key HOME -Wait 6
& $step -Name p3-mock-radiotile -Nav RADIO -Wait 14
& $step -Name p3-mock-radiokey -Key RADIO -Wait 12
& $step -Name p3-mock-mediakey -Key MEDIA -Wait 12
