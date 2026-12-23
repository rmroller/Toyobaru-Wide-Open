# Usage: .\shot-windows.ps1 <prefix>  Saves every visible GR86/QEMU top-level window to screens\<prefix>-<slug>.png (PrintWindow, works when occluded).
param([string]$Prefix = 'shot')
Add-Type -AssemblyName System.Drawing
Add-Type @'
using System; using System.Text; using System.Runtime.InteropServices;
public static class W {
  public delegate bool EnumProc(IntPtr h, IntPtr l);
  [DllImport("user32.dll")] public static extern bool EnumWindows(EnumProc p, IntPtr l);
  [DllImport("user32.dll")] public static extern bool IsWindowVisible(IntPtr h);
  [DllImport("user32.dll", CharSet = CharSet.Unicode)] public static extern int GetWindowText(IntPtr h, StringBuilder s, int n);
  [DllImport("user32.dll")] public static extern bool GetWindowRect(IntPtr h, out RECT r);
  [DllImport("user32.dll")] public static extern bool PrintWindow(IntPtr h, IntPtr dc, uint f);
  [DllImport("user32.dll")] public static extern uint GetWindowThreadProcessId(IntPtr h, out uint pid);
  [DllImport("user32.dll")] public static extern bool SetProcessDPIAware();
  public struct RECT { public int L, T, R, B; }
}
'@
# Without DPI awareness GetWindowRect returns scaled-down sizes and the capture is clipped.
[void][W]::SetProcessDPIAware()
$out = Join-Path $PSScriptRoot 'screens'
New-Item -ItemType Directory -Force $out | Out-Null
$found = New-Object System.Collections.Generic.List[object]
[W]::EnumWindows({ param($h, $l)
  if ([W]::IsWindowVisible($h)) {
    $sb = New-Object System.Text.StringBuilder 256
    [void][W]::GetWindowText($h, $sb, 256)
    if ($sb.ToString() -match 'GR86|QEMU') { $found.Add(@($h, $sb.ToString())) }
  }
  $true }, [IntPtr]::Zero) | Out-Null
foreach ($item in $found) {
  $h, $title = $item
  $r = New-Object W+RECT
  [void][W]::GetWindowRect($h, [ref]$r)
  $width, $height = ($r.R - $r.L), ($r.B - $r.T)
  if ($width -le 0 -or $height -le 0) { continue }
  $bmp = New-Object System.Drawing.Bitmap $width, $height
  $g = [System.Drawing.Graphics]::FromImage($bmp)
  $dc = $g.GetHdc()
  # PW_RENDERFULLCONTENT (2) captures DirectX/GL surfaces such as the QEMU window.
  [void][W]::PrintWindow($h, $dc, 2)
  $g.ReleaseHdc($dc); $g.Dispose()
  $procId = 0; [void][W]::GetWindowThreadProcessId($h, [ref]$procId)
  $slug = ($title -replace '[^A-Za-z0-9]+', '-').Trim('-')
  $file = Join-Path $out "$Prefix-$slug.png"
  $bmp.Save($file, [System.Drawing.Imaging.ImageFormat]::Png); $bmp.Dispose()
  "$file`t$title`tpid=$procId`t${width}x$height"
}
