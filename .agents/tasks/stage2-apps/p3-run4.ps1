$step = Join-Path $PSScriptRoot 'p3-step.ps1'
& (Join-Path $PSScriptRoot 'p3-bg.ps1') -Name p3-mock-start4 -Features 'director,radio,media'
& $step -Name p3-r4-radiotile -Nav RADIO -Wait 14
& $step -Name p3-r4-home0 -Key HOME -Wait 8
& $step -Name p3-r4-mediatile -Nav MEDIA -Wait 14
& $step -Name p3-r4-settings -Key SETTINGS -Wait 10
& $step -Name p3-home-from-settings -Press Home -Wait 22
& $step -Name p3-r4-apps -Key APPS -Wait 10
& $step -Name p3-home-from-apps -Press Home -Wait 22
& $step -Name p3-r4-maint -Nav MAINTENANCE -Wait 12
& $step -Name p3-home-from-maint -Press Home -Wait 22
& $step -Name p3-r4-dealer -Press Dealer -Wait 14
& $step -Name p3-home-from-dealer -Press Home -Wait 22
