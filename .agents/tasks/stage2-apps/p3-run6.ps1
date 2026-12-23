$step = Join-Path $PSScriptRoot 'p3-step.ps1'
& $step -Name p3-r6-fm -Key RADIO -Wait 10
& $step -Name p3-radio-stationlist -Tap '707,277' -Wait 14
& $step -Name p3-r6-fm2 -Key RADIO -Wait 10
& $step -Name p3-radio-scan -Tap '701,171' -Wait 8
& $step -Name p3-radio-scan2 -Wait 6
& $step -Name p3-r6-am -Key AM -Wait 10
& $step -Name p3-radio-am-list -Tap '707,277' -Wait 14
& $step -Name p3-r6-usb -Key MEDIA -Wait 10
& $step -Name p3-media-browse -Tap '701,171' -Wait 14
