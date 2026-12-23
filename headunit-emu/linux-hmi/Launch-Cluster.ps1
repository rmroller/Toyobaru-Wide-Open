# GR86 emulator launcher (paired A14 Home UI + QNX digital cluster + GR86 Controls panel).
# Target of the Downloads-root shortcut. Boots the same 'cluster' pair the project uses.
$ErrorActionPreference = 'Stop'
$hmi = $PSScriptRoot

# --- Self-healing slot-lock preflight ---------------------------------------
# A hard-killed boot leaves qemu_slot.lock behind and blocks the next launch.
# Clear it ONLY when no live staged-runtime emulator owns it. If a real owner
# is running, refuse to launch (one-operator rule) rather than stomp it.
$repoRoot   = (Resolve-Path (Join-Path $hmi '..\..')).Path          # Toyobaru-Wide-Open
$runtimeDir = Join-Path $repoRoot 'local-files\local-data\emulation\paired-a14\runtime'
$slotLock   = Join-Path $runtimeDir 'tmp\qemu_slot.lock'

function Get-StagedEmulators {
    # Staged-runtime QEMU only. Excludes the unrelated C:\Program Files\qemu guests
    # by matching the repo runtime path, so those are never considered or touched.
    Get-Process qemu-system-x86_64 -ErrorAction SilentlyContinue |
        Where-Object { $_.Path -and $_.Path -like "$runtimeDir*" }
}

if (Test-Path $slotLock) {
    $live = @(Get-StagedEmulators)
    if ($live.Count -gt 0) {
        Write-Host ""
        Write-Host "A GR86 emulator is already running and owns the slot (PID $($live.Id -join ', '))." -ForegroundColor Yellow
        Write-Host "Only one operator at a time. Close that emulator first, then relaunch." -ForegroundColor Yellow
        Write-Host ""
        Write-Host "Press Enter to close."
        [void][System.Console]::ReadLine()
        exit 1
    }
    # No live owner -> stale lock from a killed run. Safe to clear.
    $age = (Get-Item $slotLock).LastWriteTime
    Write-Host "Found a stale slot lock from $age with no live owner; clearing it." -ForegroundColor DarkYellow
    Remove-Item $slotLock -Force -ErrorAction SilentlyContinue
    if (Test-Path $slotLock) {
        Write-Host "Could not remove the stale lock at $slotLock. Remove it manually and relaunch." -ForegroundColor Red
        Write-Host "Press Enter to close."
        [void][System.Console]::ReadLine()
        exit 1
    }
}
# ----------------------------------------------------------------------------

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
