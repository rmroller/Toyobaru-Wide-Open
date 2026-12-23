$step = Join-Path $PSScriptRoot 'p3-step.ps1'
& (Join-Path $PSScriptRoot 'p3-bg.ps1') -Name p3-mock-start-f2a -Features 'director,radio,media,audioapp,phone'
& $step -Name p3-f2-home3 -Key HOME -Wait 6
& $step -Name p3-phone-mock-none -Nav PHONE -Wait 10
foreach ($n in 0..4) {
    & $step -Name "p3-phone-pt$n-key" -Key "PROCTEL$n" -Wait 4
    & $step -Name "p3-phone-pt$n-home" -Key HOME -Wait 5
    & $step -Name "p3-phone-pt$n" -Nav PHONE -Wait 10
}
"DONE $(Get-Date -f HH:mm:ss)" | Set-Content (Join-Path $PSScriptRoot 'work\p3-f2-d.done')
