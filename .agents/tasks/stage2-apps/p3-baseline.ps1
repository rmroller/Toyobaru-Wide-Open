# Phase 3 baseline sweep (stock paths, director-only mock for entering Settings).
$step = Join-Path $PSScriptRoot 'p3-step.ps1'
& $step -Name p3-base-settings -Key SETTINGS -Wait 12
& $step -Name p3-base-panelhome -Panel HOME -Wait 14
& $step -Name p3-base-radiotile -Nav RADIO -Wait 14
& $step -Name p3-base-home2 -Key HOME -Wait 10
& $step -Name p3-base-mediatile -Nav MEDIA -Wait 14
& $step -Name p3-base-home3 -Key HOME -Wait 10
