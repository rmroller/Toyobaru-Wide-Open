$step = Join-Path $PSScriptRoot 'p3-step.ps1'
& $step -Name p3-radio-fm -Key RADIO -Wait 10
& $step -Name p3-media-usb1 -Key MEDIA -Wait 10
& $step -Name p3-media-play -Key PLAY -Wait 8
& $step -Name p3-media-usb2 -Wait 6
& $step -Name p3-media-next -Key NEXT -Wait 8
& $step -Name p3-radio-am -Key AM -Wait 10
