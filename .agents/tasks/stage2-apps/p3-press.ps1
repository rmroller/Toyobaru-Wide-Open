# Usage: .\p3-press.ps1 <faceplate button name, e.g. Home>
# Posts BM_CLICK to the first GR86 Controls button with that UIA name (the faceplate precedes the Steering Wheel section).
param([Parameter(Mandatory)][string]$Button)
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName UIAutomationClient, UIAutomationTypes
if (-not ('P3Click' -as [type])) { Add-Type @'
using System.Runtime.InteropServices;
public static class P3Click {
  [DllImport("user32.dll")] public static extern bool PostMessage(System.IntPtr h, uint m, System.IntPtr w, System.IntPtr l);
}
'@ }
$ae = [System.Windows.Automation.AutomationElement]
$panel = $ae::RootElement.FindFirst('Descendants', (New-Object System.Windows.Automation.PropertyCondition($ae::ProcessIdProperty, (Get-Process A14Panel).Id)))
if (-not $panel) { throw 'GR86 Controls window not found' }
$target = $panel.FindAll('Descendants', [System.Windows.Automation.Condition]::TrueCondition) |
    Where-Object { $_.Current.Name -eq $Button -and $_.Current.NativeWindowHandle } | Select-Object -First 1
if (-not $target) { throw "panel button '$Button' not found" }
if (-not [P3Click]::PostMessage([IntPtr]$target.Current.NativeWindowHandle, 0x00F5, [IntPtr]::Zero, [IntPtr]::Zero)) { throw 'BM_CLICK post failed' }
"clicked $Button"
