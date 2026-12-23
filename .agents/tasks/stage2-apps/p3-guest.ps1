# Run one guest stdin script (or pull a file) detached from the agent shell; output goes to work\<Name>.txt.
#   .\p3-guest.ps1 -Name x -Script work\x.sh [-Timeout 120]   |   .\p3-guest.ps1 -Name x -Pull /tmp/f -To work\f
param([Parameter(Mandatory = $true)][string]$Name, [string]$Script, [string]$Pull, [string]$To, [int]$Timeout = 120)
$dest = (Resolve-Path (Join-Path $PSScriptRoot '..\..\..')).Path
$ssh = Join-Path $dest 'headunit-emu\paired-a14\stage2-mocks\guest_ssh.py'
$log = Join-Path $PSScriptRoot "work\$Name.txt"
$args2 = if ($Pull) { @('pull', $Pull, $To) } else { @('run', $Script, $Timeout) }
& py -3.12 $ssh @args2 2>&1 | Out-File -Encoding utf8 $log
"rc=$LASTEXITCODE" | Add-Content $log
