# GR86 emulator launcher (paired A14 Home UI + QNX digital cluster + GR86 Controls panel).
# Target of the Downloads-root shortcut. Boots the same 'cluster' pair the project uses.
$ErrorActionPreference = 'Stop'
$hmi = $PSScriptRoot
# Prefer the project venv python (has the deps); fall back to py launcher.
$venvPy = 'D:\Downloads\Kiro WorkSpaces\.kiro\.venv\Scripts\python.exe'
$python = if (Test-Path $venvPy) { $venvPy } else { 'py' }
Write-Host "GR86 emulator launching from $hmi"
Write-Host "Python: $python"
Write-Host "Three windows will appear in 1-3 minutes: QEMU 'GR86 A14 Home', 'GR86 Digital Cluster', 'GR86 Controls'."
Set-Location $hmi
& $python -B firmware_vm.py cluster
Write-Host ""
Write-Host "Emulator exited (code $LASTEXITCODE). Press Enter to close."
[void][System.Console]::ReadLine()
