# Tile up to 4 QEMU screenshots (guest area only, scaled to 800x480, labelled) into screens\<Out>.png for review.
#   .\p3-montage.ps1 -Out p3-set-m1 -Names p3-set-clock,p3-set-clock-time
param([Parameter(Mandatory = $true)][string]$Out, [Parameter(Mandatory = $true)][string]$Names)
Add-Type -AssemblyName System.Drawing
$dir = Join-Path $PSScriptRoot 'screens'
$list = $Names -split ','
$canvas = New-Object System.Drawing.Bitmap 1600, (480 * [math]::Ceiling($list.Count / 2))
$g = [System.Drawing.Graphics]::FromImage($canvas)
$font = New-Object System.Drawing.Font 'Arial', 14
for ($i = 0; $i -lt $list.Count; $i++) {
    $src = [System.Drawing.Image]::FromFile((Join-Path $dir "$($list[$i])-QEMU-GR86-A14-Home-QNX-Linux.png"))
    # Guest scanout sits below the title and menu bars (16,122) at 2x scale in the 1632x1098 window capture.
    $g.DrawImage($src, (New-Object System.Drawing.Rectangle (800 * ($i % 2)), (480 * [math]::Floor($i / 2)), 800, 480),
        (New-Object System.Drawing.Rectangle 16, 122, 1600, 960), [System.Drawing.GraphicsUnit]::Pixel)
    $g.FillRectangle([System.Drawing.Brushes]::Yellow, 800 * ($i % 2), 480 * [math]::Floor($i / 2), 330, 22)
    $g.DrawString($list[$i], $font, [System.Drawing.Brushes]::Black, 800 * ($i % 2), 480 * [math]::Floor($i / 2))
    $src.Dispose()
}
$g.Dispose()
$canvas.Save((Join-Path $dir "$Out.png"), [System.Drawing.Imaging.ImageFormat]::Png)
$canvas.Dispose()
