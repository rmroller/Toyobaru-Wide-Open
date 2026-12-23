# Send one key to the running Stage 2 guest mock (/tmp/gr86-mock/ctl). Exit 3 when the mock is not running.
#   .\Send-MockKey.ps1 HOME | RADIO | MEDIA | SETTINGS | AM | TUNEUP | SEEKUP | PRESET3 | NEXT | PLAY | MODE:VIEW_MODE_X ...
param([Parameter(Mandatory = $true)][ValidatePattern('^[A-Z0-9_]{1,24}(:VIEW_MODE_[A-Z0-9_]{1,40})?$')][string]$Key)
$work = Join-Path (Resolve-Path (Join-Path $PSScriptRoot '..\..\..')).Path '.agents\tasks\stage2-apps\work'
New-Item -ItemType Directory -Force $work | Out-Null
$file = Join-Path $work ('mock-key-' + [guid]::NewGuid().ToString('N') + '.sh')
[IO.File]::WriteAllText($file, @"
[ -S /tmp/gr86-mock/ctl ] || { echo MOCK_NOT_RUNNING; exit 3; }
python3 -c "import socket; socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM).sendto(b'$Key', '/tmp/gr86-mock/ctl')" && echo SENT $Key
sleep 1; tail -n 4 /tmp/gr86-mock/mock.log
"@.Replace("`r`n", "`n"))
try { & py -3.12 (Join-Path $PSScriptRoot 'guest_ssh.py') run $file 60 } finally { Remove-Item $file -ErrorAction SilentlyContinue }
exit $LASTEXITCODE
