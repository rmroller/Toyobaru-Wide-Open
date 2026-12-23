# Usage: .\cluster-page.ps1 <page> [-Shot <name>] | -List | -All [-Prefix <p>] | -Next/-Prev [-Shot <name>] [-ControlDir <dir>]
# Supersedes ..\emu-meter-pages\meter-page.ps1 (kept unchanged as a regression target). Switches the emulated cluster page via
# PPS writes (gr86_serial_rpc.py --meter-set) on a running emulator launched from the staged runtime. -Shot saves the CURRENT
# frame-disk slot to evidence\<name>.png plus work\<name>.txt. -Next/-Prev step through $cycle (index in work\page-cycle.json),
# a PPS-level stand-in for MID page navigation until a real steering-switch path is found.
param([Parameter(Position = 0)][string]$Page, [string]$Shot, [switch]$List, [switch]$All, [string]$Prefix = '',
  [switch]$Next, [switch]$Prev, [string]$ControlDir)
$ErrorActionPreference = 'Stop'
$repo = (Resolve-Path "$PSScriptRoot\..\..\..").Path
$rt = "$repo\local-files\local-data\emulation\paired-a14\runtime"
$parked = 'met_ign:n:1;powermode_type:n:0;screen_status:n:1'
# dest_vehicle (region) changes the AUDIO layout (FEAT-003), so base pages reset it to the boot default 0.
$main = "$parked;interrupt_id:n:0;dest_vehicle:n:0"
$compass = "$main;base_type:n:6;navi_condition:n:2"
$audio = "$main;base_type:n:8"
# Car capture 2026-12-21: VolDisp_Popup[Index][IconKind][OnsKind] -> volume_value/volume_icon/volume_mute.
# MIDDraw 0x157dc7 draws the level only when volume_mute is neither 0 (Mute OFF) nor 1 (Mute ON); the car sent OnsKind 2.
$vol = 'interrupt_id:n:130;volume_icon:n:1;volume_mute:n:2;volume_value:n:'
# UsbRadio_FmFrequency is kHz x10 (93300 = 93.3 MHz); captured source ModeID 0x4015.
$fm = "$audio;audiosource:n:16405;fmfrequency:n:93300"
# Reset the optional FM fields so pages do not inherit each other's PPS state.
$fmReset = 'radiostationnamesize:n:0;radiosongnamesize:n:0;hdfmsettingstatus:n:0;fmhdradioon:n:0;fmradiostatus:n:0'
# FEAT-002. TBT1 stock path A (0x15eddf) draws turn guidance only for navi_guide_state 3/4 with navi_update_flag != 0.
# AA/CP status cleared so 0x15f855 does not take path C. Only the distance-unit glyph renders today (see evidence.md).
$tbt = "$main;base_type:n:7;navi_condition:n:2;dest:n:0;aa_navi_guide_status:n:0;cp_navi_guide_status:n:0"
$guide = 'navi_guide_state:n:3;navi_guide_icon:n:1;navi_guide_type:n:1;navi_road_shield_icon:n:1;navi_dist_unit:n:1;navi_distance:s:0.3;navi_guide_point_name:s:Main St;navi_exit_num:s:12;navi_road_name:s:Main St;navi_imagepath:s:/tmp/naviImage0.png;navi_update_flag:n:1'
# Mock metadata [I]; the string fields are accepted by PPS but no AUDIO/INFORM draw has shown them yet.
$song = 'Hotel California'
$fmMeta = "$fm;stationnameradio:s:KQED;radiostationnamesize:n:4;songnameradio:s:$song;radiosongnamesize:n:16;fmhdradioon:n:1;hdfmsettingstatus:n:1"
$phone = 'interrupt_id:n:128;phonestatus:n:1;telby:n:1;telfirstname:s:Alex;tellastname:s:Smith;telphonenumber:s:5551234'
# Pages whose draw path reads a file staged by work\stage_file.py (staged at ~16 B/s; checked with the stage_b64 sum op).
$needs = @{ 'tbt-stock' = 'naviImage0.png'; 'nav-popup' = 'naviImage0.png' }
$pages = [ordered]@{
  'compass'        = "$compass;navi_vehicle_direction:n:0;navi_vehicle_positon_valid:n:1"
  'compass-east'   = "$compass;navi_vehicle_direction:n:90;navi_vehicle_positon_valid:n:1"
  'audio-fm'       = "$fm;$fmReset"
  # MIDDraw applies the FIRST copy of a key repeated in one write (PPS keeps the last), so override in place, never append.
  'audio-fm-dest1' = "$fm;$fmReset" -replace 'dest_vehicle:n:0', 'dest_vehicle:n:1'
  'audio-fm-dest2' = "$fm;$fmReset" -replace 'dest_vehicle:n:0', 'dest_vehicle:n:2'
  'audio-fm-92.9'  = "$audio;audiosource:n:16405;fmfrequency:n:92900;$fmReset"
  'audio-am'       = "$audio;audiosource:n:16406;amfrequency:n:1010;amradiostatus:n:0"
  # Connection-state resets keep the idle source pages from inheriting the *-meta pages' state.
  'audio-bt'       = "$audio;audiosource:n:16393;btconnectstate:n:0"
  'audio-usb'      = "$audio;audiosource:n:16388;usbconnectstate:n:0"
  'audio-aux'      = "$audio;audiosource:n:16395;auxconnectstate:n:0"
  'audio-carplay'  = "$audio;audiosource:n:16420;carplayconnectstate:n:0;cpaastatus:n:0"
  'volume'         = "${vol}13"
  'volume-low'     = "${vol}0"
  'volume-high'    = "${vol}19"
  'volume-max'     = "${vol}38"
  'volume-muteoff' = 'interrupt_id:n:130;volume_icon:n:1;volume_mute:n:0;volume_value:n:20'
  'volume-mute'    = 'interrupt_id:n:130;volume_icon:n:1;volume_mute:n:1;volume_value:n:20'
  'vr'             = 'interrupt_id:n:129;vr_change_icon:n:2'
  'vr-listening'   = 'interrupt_id:n:129;vr_change_icon:n:1'
  # telcallStatus 1 / telcallerdisplay 1 / tellabel 4 = values read back on a fresh default boot (FEAT-003 r-default).
  'phone'          = 'interrupt_id:n:128;phonestatus:n:1;telby:n:1;telcallStatus:n:1;telcallerdisplay:n:1;tellabel:n:4'
  'tbt-stock'      = "$tbt;$guide"
  'nav-popup'      = "interrupt_id:n:132;$guide"
  'audio-fm-meta'  = "$fmMeta;fmradiostatus:n:0"
  'audio-fm-seeking'  = "$fmMeta;fmradiostatus:n:2"
  'audio-fm-scanning' = "$fmMeta;fmradiostatus:n:3"
  'audio-am-seeking'  = "$audio;audiosource:n:16406;amfrequency:n:1010;amradiostatus:n:2;stationnameradio:s:KQED;radiostationnamesize:n:4"
  'audio-bt-meta'  = "$audio;audiosource:n:16393;btconnectstate:n:2;appledevicestate:n:0;btatracktitlevalid:n:1;btaartistnamevalid:n:1;btatrackinfosupportstatus:n:1;btaplaysupportstatus:n:1;btaplaystate:n:1;btastreamingstate:n:1;tracktitlebta:s:$song;artistnamebta:s:Eagles"
  'audio-usb-meta' = "$audio;audiosource:n:16388;carplayconnectstate:n:0;usbconnectstate:n:2;usbloadingstate:n:0;usbdevicestate:n:3;usbplaymode:n:0;rootusbvideo:n:0;usbaudiofilevalid:n:1;usbaudiotrackvalid:n:1;usbaudioartistvalid:n:1;tracknameusbaudio:s:$song;artistnameusbaudio:s:Eagles"
  'audio-carplay-meta' = "$audio;audiosource:n:16420;carplayconnectstate:n:1;cpaastatus:n:2;carplaytitlenamevalid:n:1;carplayartistnamevalid:n:1;tracktitlecarplay:s:$song;artistnamecarplay:s:Eagles"
  'audio-aa-meta'  = "$audio;audiosource:n:16419;androidautoconnectstate:n:3;cpaastatus:n:1;androidautotitlenamevalid:n:1;androidautoartistnamevalid:n:1;tracktitleandroidauto:s:$song;artistnameandroidauto:s:Eagles"
  'audio-ipod-meta' = "$audio;audiosource:n:16390;cpaastatus:n:0;carplayconnectstate:n:0;ipodconnectstate:n:2;ipoderrorstate:n:0;ipoddevicestate:n:1;ipodplaystate:n:1;ipodtracktitlevalid:n:1;ipodartistnamevalid:n:1;tracktitleipod:s:$song;artistnameipod:s:Eagles"
  'audio-aux-connected' = "$audio;audiosource:n:16395;auxconnectstate:n:2"
  'volume-icon2'   = 'interrupt_id:n:130;volume_icon:n:2;volume_mute:n:2;volume_value:n:13'
  'volume-icon3'   = 'interrupt_id:n:130;volume_icon:n:3;volume_mute:n:2;volume_value:n:13'
  'volume-icon4'   = 'interrupt_id:n:130;volume_icon:n:4;volume_mute:n:2;volume_value:n:19'
  'volume-icon5'   = 'interrupt_id:n:130;volume_icon:n:5;volume_mute:n:2;volume_value:n:13'
  'volume-icon6'   = 'interrupt_id:n:130;volume_icon:n:6;volume_mute:n:2;volume_value:n:13'
  'volume-icon7'   = 'interrupt_id:n:130;volume_icon:n:7;volume_mute:n:2;volume_value:n:13'
  'phone-calling-unknown'  = "$phone;telcallStatus:n:2;telcallerdisplay:n:1;tellabel:n:1"
  'phone-calling'          = "$phone;telcallStatus:n:3;telcallerdisplay:n:0;tellabel:n:0"
  'phone-incoming-blocked' = "$phone;telcallStatus:n:4;telcallerdisplay:n:2;tellabel:n:2"
  'phone-incoming'         = "$phone;telcallStatus:n:4;telcallerdisplay:n:3;tellabel:n:1"
  'phone-in-progress'      = "$phone;telcallStatus:n:5;telcallerdisplay:n:4;tellabel:n:3"
  'phone-carplay-incoming' = 'interrupt_id:n:128;phonestatus:n:2;telby:n:1;carplaytelcallstatus:n:4;carplaytellabel:n:1'
  # FEAT-003. Any interrupt_id outside 128/129/130/132 takes MIDDraw's fallback row (table 0x2ffa1c0, scene 10 WARNING).
  'warning'        = 'interrupt_id:n:131'
  'mode-ign-off'   = "$compass;navi_vehicle_direction:n:0" -replace 'met_ign:n:1', 'met_ign:n:0'
  'mode-power-acc' = "$compass;navi_vehicle_direction:n:0" -replace 'powermode_type:n:0', 'powermode_type:n:1'
  # Grounded mock vehicle state [community-Turbo CAN decodes, I for index meanings]. MIDDraw accepts it but draws none of it.
  'vehicle-mock'   = "$compass;navi_vehicle_direction:n:0;dmspd_val:n:65;tachorev_val:n:3000;odo_val:n:12345;trip_val:n:123;rng_val:n:280;instcnsp_val:n:30;aven_tripa_val:n:28;fuelseg_val:n:8;tempseg_val:n:4;tpms_sup:n:1;tpms_unit:n:0;tpms_fl_va:n:35;tpms_fr_va:n:35;tpms_rl_va:n:34;tpms_rr_va:n:36;speed_limit:n:65;gsi_sup:n:1;sft_disp:n:3"
  'clear'          = 'interrupt_id:n:0'
}
$cycle = @('compass', 'audio-fm', 'audio-am', 'audio-bt', 'audio-usb', 'audio-aux', 'audio-carplay')
$cycleFile = "$PSScriptRoot\work\page-cycle.json"
if ($List -or -not ($Page -or $All -or $Next -or $Prev)) { $pages.Keys; return }
# -ControlDir pins one session (the GR86 Controls Steering Wheel passes its own); default is the newest.
$ctrl = if ($ControlDir) { Get-Item -LiteralPath $ControlDir } else { Get-ChildItem "$rt\tmp" -Directory -Filter 'qnx-serial-rpc.*' | Where-Object { Test-Path "$($_.FullName)\session.json" } |
  Sort-Object LastWriteTime -Descending | Select-Object -First 1 }
if (-not $ctrl) { throw 'No emulator control dir found; launch the emulator first.' }
$rpc = { py -3.12 -B "$rt\tools\graphics\gr86_serial_rpc.py" --control-dir $ctrl.FullName --meter-set $args[0] }
function Set-Page([string]$Name, [string]$ShotName) {
  if (-not $pages.Contains($Name)) { throw "Unknown page '$Name'. Use -List." }
  if ($needs.Contains($Name)) {
    $file = $needs[$Name]
    py -3.12 -B "$rt\tools\graphics\gr86_serial_rpc.py" --control-dir $ctrl.FullName --stage-b64 "/tmp/$file sum" *> $null
    if ($LASTEXITCODE -ne 0) {
      if (-not (Test-Path "$PSScriptRoot\work\nav\$file")) { throw "Missing work\nav\$file; run work\navgen.py with the .kiro venv." }
      py -3.12 -B "$PSScriptRoot\work\stage_file.py" "$PSScriptRoot\work\nav\$file" "/tmp/$file"
      if ($LASTEXITCODE -ne 0) { throw "Staging /tmp/$file failed" }
    }
  }
  # Interrupt popups only start on a 0 -> N transition, so clear first.
  if ($pages[$Name] -like 'interrupt_id:n:1*') { & $rpc 'interrupt_id:n:0' | Out-Null; Start-Sleep 2 }
  & $rpc $pages[$Name]
  # A failed write leaves the previous page on screen, so a shot would show the wrong page.
  if ($LASTEXITCODE -ne 0) { Write-Warning "meter-set for '$Name' failed (rc $LASTEXITCODE); a shot shows the previous page" }
  if ($ShotName) { py -3.12 -B "$PSScriptRoot\work\grab.py" $ShotName - 4 }
}
if ($All) {
  foreach ($name in @($pages.Keys)) { "== $name"; Set-Page $name "$Prefix$name" }
  return
}
if ($Next -or $Prev) {
  $index = -1
  if (Test-Path $cycleFile) { $index = [int](Get-Content $cycleFile -Raw | ConvertFrom-Json).index }
  $step = 1
  if ($Prev) { $step = -1 }
  $index = (($index + $step) % $cycle.Count + $cycle.Count) % $cycle.Count
  @{ index = $index; page = $cycle[$index] } | ConvertTo-Json | Set-Content $cycleFile -Encoding ASCII
  "== $($cycle[$index])"
  Set-Page $cycle[$index] $Shot
  return
}
Set-Page $Page $Shot
