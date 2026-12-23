# All emulator profiles share one local reservation. Release only after the
# owner returns and Windows, Docker and WSL all report the guests stopped.
function Test-A14PairIdle {
    $windowsGuest = Get-Process -Name qemu-system-x86_64,qemu-proven,gr86-radio-peer,paired-phone,wifi-group -ErrorAction SilentlyContinue
    $dockerGuest = & docker ps --filter ancestor=gr86-vmvga-emmc-probe:local -q
    if ($LASTEXITCODE -ne 0) { throw 'Docker guest state unavailable.' }
    $linuxGuest = & wsl.exe -d Ubuntu -- ps -C qemu-proven,qemu-system-x86_64,bt-controller -o pid=
    if ($LASTEXITCODE -notin @(0,1)) { throw 'WSL guest state unavailable.' }
    return -not ($windowsGuest -or $dockerGuest -or $linuxGuest)
}

function Invoke-A14SetupSlot {
    param(
        [Parameter(Mandatory=$true)][string]$Workspace,
        [Parameter(Mandatory=$true)][ValidatePattern('^GR86-A14-(Home|SDIO)-[a-f0-9]{32}$')][string]$Owner,
        [Parameter(Mandatory=$true)][ValidateSet('Home','SDIO')][string]$Role,
        [switch]$PairedPhone,
        [switch]$PairedProjection,
        [Parameter(Mandatory=$true)][scriptblock]$RunGuest
    )
    if ($PairedProjection -or $PairedPhone) { throw 'Only the isolated emulator is available.' }
    $lock = Join-Path $Workspace 'tmp\qemu_slot.lock'
    $stream = [IO.File]::Open($lock, [IO.FileMode]::CreateNew, [IO.FileAccess]::Write, [IO.FileShare]::Read)
    $launched = $false
    try {
        $bytes = [Text.Encoding]::ASCII.GetBytes($Owner)
        $stream.Write($bytes, 0, $bytes.Length)
        $stream.Flush()
        if (!(Test-A14PairIdle)) { throw 'Shared QEMU setup is busy.' }
        Write-Output "Reserved shared setup for A14 $Role. No radio or phone access."
        Push-Location -LiteralPath $Workspace
        try {
            $launched = $true
            & $RunGuest
        } finally {
            Pop-Location
        }
    } finally {
        $stream.Dispose()
        if ((!$launched -or (Test-A14PairIdle)) -and [IO.File]::ReadAllText($lock) -ceq $Owner) {
            Remove-Item -LiteralPath $lock
            Write-Output "Released A14 $Role reservation."
        } else {
            Write-Warning 'Shared setup still active or ownership changed. Reservation retained.'
        }
    }
}
