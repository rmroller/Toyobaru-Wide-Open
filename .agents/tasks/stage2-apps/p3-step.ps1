# Test driver: optional mock key, optional navigation/panel inbox request, wait, then screenshot all windows.
#   .\p3-step.ps1 -Name p3-radio-fm -Key RADIO [-Panel HOME] [-Nav SETTINGS] [-Press Home] [-Tap 700,276] [-Wait 10]
param([Parameter(Mandatory = $true)][string]$Name, [string]$Key, [string]$Panel, [string]$Nav, [string]$Press, [string]$Tap, [int]$Wait = 10)
$dest = (Resolve-Path (Join-Path $PSScriptRoot '..\..\..')).Path
$log = Join-Path $PSScriptRoot "work\$Name.txt"
$rt = Join-Path $dest 'local-files\local-data\emulation\paired-a14\runtime\tmp'
$control = Get-ChildItem $rt -Directory -Filter 'qnx-serial-rpc.*' | Sort-Object LastWriteTime -Descending |
    Where-Object { (Get-Content (Join-Path $_.FullName 'session.json') -Raw -ErrorAction SilentlyContinue) -match '"ready"' } |
    Select-Object -First 1
"start $(Get-Date -f HH:mm:ss) control=$($control.Name)" | Set-Content $log
function Drop([string]$route, [string]$command) {
    $dir = Join-Path $control.FullName $route
    $tmp = Join-Path $dir ('ui-' + [guid]::NewGuid().ToString('N'))
    [IO.File]::WriteAllText($tmp, $command)
    Move-Item $tmp (Join-Path $dir 'tap')
    "$route <- $command (state before: $((Get-Content (Join-Path $dir 'state') -ErrorAction SilentlyContinue)))" | Add-Content $log
}
if ($Panel) { Drop 'panel' $Panel }
if ($Nav) { Drop 'navigation' $Nav }
if ($Press) { & (Join-Path $PSScriptRoot 'p3-press.ps1') $Press 2>&1 | Out-File -Append -Encoding ascii $log }
if ($Tap) { $x, $y = $Tap -split '[, ]+'; & (Join-Path $dest 'headunit-emu\paired-a14\stage2-mocks\Tap.ps1') $x $y 2>&1 | Out-File -Append -Encoding ascii $log }
if ($Key) { & powershell -NoProfile -ExecutionPolicy Bypass -File (Join-Path $dest 'headunit-emu\paired-a14\stage2-mocks\Send-MockKey.ps1') $Key 2>&1 | Out-File -Append -Encoding ascii $log }
Start-Sleep $Wait
"navigation state: $(Get-Content (Join-Path $control.FullName 'navigation\state') -ErrorAction SilentlyContinue)" | Add-Content $log
& (Join-Path $PSScriptRoot 'shot-windows.ps1') $Name 2>&1 | Out-File -Append -Encoding ascii $log
"end $(Get-Date -f HH:mm:ss)" | Add-Content $log
