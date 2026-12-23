# Run Start-Stage2Mocks.ps1 detached from the agent shell (guest SSH in the foreground kills that shell).
#   .\p3-bg.ps1 -Name p3-mock-x -Features director,radio   |   .\p3-bg.ps1 -Name p3-mock-stop -Stop
param([Parameter(Mandatory = $true)][string]$Name, [string]$Features = 'director', [switch]$Stop)
$dest = (Resolve-Path (Join-Path $PSScriptRoot '..\..\..')).Path
$log = Join-Path $PSScriptRoot "work\$Name.txt"
"start $(Get-Date -f HH:mm:ss) features=$Features stop=$Stop" | Set-Content $log
$script = Join-Path $dest 'headunit-emu\paired-a14\stage2-mocks\Start-Stage2Mocks.ps1'
$params = @(if ($Stop) { '-Stop' } else { '-Features', $Features })  # @() keeps a 1-item array; a splatted string mangles -Stop
& powershell -NoProfile -ExecutionPolicy Bypass -File $script @params 2>&1 | Out-File -Append -Encoding ascii $log
"rc=$LASTEXITCODE end $(Get-Date -f HH:mm:ss)" | Add-Content $log
