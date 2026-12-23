# Usage: .\p2-press.ps1 <Up|Down|Left|Right|Select|Back> <shot-prefix>
# Clicks one GR86 Controls Steering Wheel button by posting BM_CLICK to its window handle (UIA only locates it;
# WinForms buttons expose no Invoke pattern here). BM_CLICK fires the same Click handler as a mouse press without
# moving the desktop cursor. Waits for the panel status to settle, then runs shot-windows.ps1.
param([Parameter(Mandatory)][string]$Button, [Parameter(Mandatory)][string]$Prefix)
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName UIAutomationClient, UIAutomationTypes
if (-not ('P2Click' -as [type])) { Add-Type @'
using System.Runtime.InteropServices;
public static class P2Click {
  [DllImport("user32.dll")] public static extern bool SetProcessDPIAware();
  [DllImport("user32.dll")] public static extern bool PostMessage(System.IntPtr h, uint m, System.IntPtr w, System.IntPtr l);
}
'@ }
[void][P2Click]::SetProcessDPIAware()
$ae = [System.Windows.Automation.AutomationElement]
# The panel is owned by the QEMU window, so UIA may list it under that window rather than the desktop.
$panel = $ae::RootElement.FindFirst('Descendants', (New-Object System.Windows.Automation.PropertyCondition($ae::ProcessIdProperty, (Get-Process A14Panel).Id)))
if (-not $panel) { throw 'GR86 Controls window not found' }
$names = @($panel.FindAll('Descendants', [System.Windows.Automation.Condition]::TrueCondition))
$section = [array]::FindIndex([object[]]$names, [Predicate[object]]{ $args[0].Current.Name -eq 'Steering Wheel' })
# Only search after the section caption: the faceplate also has a "Back" button.
$target = $names[($section + 1)..($names.Count - 1)] | Where-Object { $_.Current.Name -eq $Button } | Select-Object -First 1
if ($section -lt 0 -or -not $target) { throw "Steering Wheel button '$Button' not found" }
$status = { ($panel.FindAll('Descendants', [System.Windows.Automation.Condition]::TrueCondition) |
  ForEach-Object { $_.Current.Name } | Where-Object { $_ -match '^(Cluster:|\w+: (sending|failed))' }) -join ' | ' }
"before: $(& $status)"
if (-not [P2Click]::PostMessage([IntPtr]$target.Current.NativeWindowHandle, 0x00F5, [IntPtr]::Zero, [IntPtr]::Zero)) { throw 'BM_CLICK post failed' }
$t0 = Get-Date
$seen = $false
do {
  Start-Sleep -Milliseconds 300; $s = & $status
  if ($s -match 'sending') { $seen = $true }
  $elapsed = ((Get-Date) - $t0).TotalSeconds
} while (($s -match 'sending' -or (-not $seen -and $elapsed -lt 3)) -and $elapsed -lt 60)
if (-not $seen) { Write-Warning 'panel never showed "sending"; the click may not have registered' }
"after: $s ($([int]((Get-Date) - $t0).TotalSeconds) s)"
# The meter window repaints several seconds after gr86_serial_rpc returns (a 2 s wait captured the previous page).
Start-Sleep 12
& "$PSScriptRoot\shot-windows.ps1" $Prefix
