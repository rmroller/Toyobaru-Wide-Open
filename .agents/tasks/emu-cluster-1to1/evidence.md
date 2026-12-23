# emu-cluster-1to1 evidence (Stage 1: digital cluster 1:1)

| | |
|---|---|
| Unit | Toyota GR86 2023, A14 US head unit, software `TG1CMM160-980`, paired QNX + Linux pair emulated on Windows QEMU (WHPX) |
| Dates | 2026-12-21 (FEAT-001: harvest, tooling, baseline b0; FEAT-002: TBT/nav, AUDIO metadata, popups, section 4; FEAT-003: vehicle data, warnings, modes, switch findings, car comparison, GAP list, regression, sections 5-6); 2026-12-22 (cross-FEAT integration verification, section 7) |
| Evidence types | archive inspection (static RE of carved QNX binaries), emulator measurement, community reference data |
| Check levels | **guest** = command ran in the QNX/Linux guest; **compositor** = HU screen; **meter** = MIDDraw cluster frame (frame disk / cluster window); **physical** = real car |
| Tags | `[V]` read or observed, `[I]` inferred, `[GAP]` unresolved |
| Provenance | `[V local]` this repo's binaries/emulator, `[community-Turbo]` c0rnelone/Toyobaru-Infotainment-Turbo (tree `334f243f`), `[community-68RG]` hp3721/68RG (tree `d8004fc1`), `[physical device]` on-car capture 2026-12-21 |

Community digests: `work\community\turbo-cluster.md`, `work\community\68rg.md` (fetched 2026-12-21, docs only, no scripts run, no remotes added).

## 1. Harvest and reconcile (archive inspection)

### 1.1 MET dispatch table, local MeterCore [V local]

`work\metcore.py` on `local-data\firmware\us\a14\extracted\qnx_fs\early\usr\bin\MeterCore` (189,736 B, same size as the community `MeterCore_g86.bin`). Output `work\met_dispatch.json`. Addresses use the community's Ghidra base (vaddr + 0x100000).

- [V local] Dispatch table at `0x327760`: **110 entries, ids 5..117, sentinel `0x7a`**. Ids 90, 108, 113 are absent. Every community table id is present locally, and the table holds no extra id.
- [V local] The name chain is `0x111096` (same address as the community `FUN_00111096`). It loops over the dispatch table, and only after `table[i].id == msg.id` matches does it run `cmp eax, <id>; je` blocks that log `MSG:recv %s`. The chain resolves 112 ids from 105 `SEND_*` strings.
- [V local] **101 of 110 table entries match the community name and are tagged `[V local]`.**
- Mismatches (all are community "no name in lookup" rows that the local chain does name, plus id 117):

| id | local name chain | community | note |
|---|---|---|---|
| 41 | REPLY_ROUTE_GUIDANCE_STATE | (no name) | [V local] names the community's anonymous handler |
| 42 | REPLY_GET_CURRENT_ROAD_INFO | (no name) | [V local] |
| 43 | REPLY_GET_NEXT_GUIDANCE_INFO | (no name) | [V local] |
| 44 | REPLY_GET_AA_NEXT_GUIDANCE_INFO | (no name) | [V local] |
| 45 | REPLY_GET_CP_NEXT_GUIDANCE_INFO | (no name) | [V local] |
| 76 | SOCKET_SEND_NAVI_IMAGE_UPDATE | (no name) | [V local]; the navi image update message |
| 99 | SEND_CONNECTION_SERVICE_INFO | (no name) | [V local] |
| 100 | SEND_LAYER_CONFIGURATION | (no name) | [V local] |
| 117 | (not in chain) | SEND_DAB_BANKINFO | [GAP] string exists in the binary but the chain ends at 114; 115/116 also unnamed locally (match community) |

- [V static] Off-table ids 1-4 (`SEND_CSTM_UNIT`, `SEND_XMODE_SW`, `SEND_ISS_SW`, `SEND_VDC_SW`): their name blocks are inside `0x111096`, but that function only reaches them after a dispatch-table id match, and ids 1-4 are not in the table. So they are never logged as received MET messages. [I] They are HU->meter setting messages (unit, X-MODE/ISS/VDC switch settings), consistent with the metersvc `SetCstmUnitInfoOps`/`SetIssSWInfoOps`/`SetVdcSWInfoOps`/`SetXModeSWInfoOps` ops [community-Turbo].
- [V static] `D_METMID_RECV ret=%d` is referenced once at `0x10d6ef` in function `0x10d636`, which calls `memset`, `devctl` (fd from global `0x327140`) and the logger `0x10d19b`. Its only caller is `0x10b8f5`. So the meter->HU receive is a `devctl` on the MeterCom device [V static]; what it carries is [GAP]. **Correction (FEAT-003, 5.5):** the receive is called from `metctrl_thread` `0x10b96a`; `0x10b8f5` is that thread's init helper.

### 1.2 PPS field reconcile (MeterCore vs MIDDraw) [V local]

`work\field_reconcile.json`. MeterCore names = identifier strings referenced from relocated data pointers (its encoder name tables). MIDDraw names = the 401 rows of `emu-meter-pages\work\pps_table.json`.

| set | count |
|---|---|
| MeterCore identifiers | 522 (community says "598 field-like strings"; different extraction, not compared further) |
| both | 387 |
| MeterCore only | 135 |
| MIDDraw only | 14: `display_num`, `info_type`, `map_mode`, `simple_mode`, `dms_user_icon/id/name`, `eye_sight_wrn_disp`, `eyesight_area_type`, `tt_dms*` (5) |

- [V local] `map_mode`/`simple_mode` are not written by MeterCore, matching [community-Turbo]. `display_num`/`info_type` are also MIDDraw-only.
- [V local] MeterCore-only names that matter for the cluster: `tachorev_val` (tach), `amspd_val`, `gaugetype_sp`/`gaugetype_tc`, `upsw_sts`, `downsw_sts`, `isetsw_sts`, `sisw_sts`, `s_sharpsw_sts`, `mud_sand_sw_sts`, `snow_dirt_sw_sts`, `x_sw_accept_state`, `intena_*`/`intend_*`/`intreq_*`/`intsts_*` (tbt, handsfree, voice, volume), `mml_transition_disp`, `transition_disp`. [I] `tachorev_val` and `amspd_val` exist on the HU side but MIDDraw does not register them, so tach/analog speed needles are not drawn by HU MIDDraw. The `*sw_sts` names are switch states; whether any is the steering MID up/down switch is [GAP] (FEAT-003).

### 1.3 MIDDraw field -> reader -> scene map [V static]

`work\readers.py` -> `work\field_readers.json` (`{field: [{fn, scene, addr, cmp, via}]}` + `_scene_load`, `_audio_handlers`, `_summary`). Function starts = `push rbp; mov rbp, rsp` prologues (1,126 in 0x100000-0x240000).

- Self-check: **PASS** for navi_condition `cmp 2` in BASIC, volume_value `cmp 0x26` in `0x157dc7`, aa_navi_guide_status read at `0x15f95c`, scene loads 10,5,1,8,0,11.
- 117 of 401 fields have a located reader. Per scene: AUDIO 81, TBT1 20, INFORM 18, BASIC 4, DIAG 3.
  - BASIC: `navi_condition`, `navi_direction_text`, `navi_vehicle_direction`, `navi_vehicle_positon_valid` (compass only).
  - TBT1: `aa_/cp_navi_connection_state`, `aa_/cp_navi_guide_status/update_flag/next_turn_info_icon_flag/next_turn_distance_unit`, `navi_condition`, `navi_guide_state/icon/type`, `navi_road_shield_icon`, `navi_update_flag`, `navi_dist_unit`, `dest`, `map_mode`, `simple_mode`. **Correction (FEAT-002, 4.2):** the TBT1 `map_mode`/`simple_mode` hits are scene-struct offsets (+0x24/+0x28), not PPS reads.
  - INFORM: `volume_icon/mute/value`, `vr_change_icon`, `phonestatus`, `telby`, `telcallStatus`, `tellabel`, `telcallerdisplay`, `carplaytelcallstatus`, `carplaytellabel`, `speed_limit`, `hdl_sup`, `dest`, `navi_guide_icon/type`, `navi_update_flag`, `navi_dist_unit`.
  - AUDIO per source (switch at `0x15cb74`, handler, gating fields with cmp): BT `0x4009` -> `0x159c9d` (btconnectstate 2, btatracktitlevalid 1, btaartistnamevalid 1, btaplaystate 1, btastreamingstate 1, ...); iPod `0x4006` -> `0x1599dd` (ipodconnectstate 2, ipodtracktitlevalid 1, ...); USB `0x4004` -> `0x15a6dd` (usbconnectstate 2, usbdevicestate 3/4, usbaudiotrackvalid 1, usbaudioartistvalid 1, usbplaymode 7, ...); AM `0x4016` -> `0x15ade1` (amradiostatus 2, hdamsettingstatus 1, amfrequency 0x7fffffff, radiostationnamesize, radiosongnamesize); FM `0x4015` -> `0x15b345` (fmradiostatus 3, fmhdradioon 1, hdfmsettingstatus 1, fmspsdigitalstatus 2/3, fmfrequency 0x7fffffff, radio*size); AA `0x4023` -> `0x15ba0d` (androidautoconnectstate 3, androidautotitlenamevalid 1, cpaastatus 1/3); CarPlay `0x4024` -> `0x15bbe1` (carplaytitlenamevalid 1, carplayartistnamevalid 1, cpaastatus 2/3); AUX `0x400b` -> `0x159f6d` (auxconnectstate 2); SXM `0x4002`, CD `0x4018`/`0x4007`, DAB `0x401d`, CarLife `0x402c`, WeLink `0x402d`. Full list in the JSON.
- [V static] **Scene-load finding:** init calls loader `0x163d12` at `0x163b4f..0x163b90` with scene ids 10 WARNING, 5 INFORM, 1 BASIC, 8 TBT1, 0 AUDIO, 11 DIAG only; the loader sets `sceneref+0x24 = 1` at `0x163ec5` (`mov dword ptr [rax + 0x24], 1`). DMS, EYESIGHT, IND, OPENING, SET, TOP and OPENING1 are never loaded by this init path.
- [V static] Scene-reference getter `0x163880` callers: literal ids 1 (`0x1567c6`), 11 (`0x15683c`), 0 (`0x15cb08`), 8 (`0x15f855`); table-driven callers `0x156561` (initial ids 1,8,0), `0x161d41` (8/5/1/0 tables), `0x163ed3`. **No caller fetches scene 10 (WARNING) from a literal or an initialized table** [GAP: the WARNING draw function is not located statically]. **Resolved (FEAT-003, 5.1):** the interrupt table `0x2ffa020` fallback row `0x2ffa1c0` selects scene 10 for any unregistered `interrupt_id`.
- [GAP] 284 fields have no located reader. Most vehicle fields (`tpms_*`, `tempseg_val`, `odo_val`, `trip_val`, `dmspd_val`, `tt_*`, `eye_*`, `rng_val`, `fuelseg_val`, `gsi_*`) fall here. The `[reg+disp]` scan only covers the listed draw functions, so readers in other functions are missed; FEAT-002 must not treat "no reader" as "not drawn" without a negative shot.

## 2. Tooling

- **Stale cluster-window reader fixed** (`emulation\linux-hmi\native_meter.py`, `RendererFrames.read()`): the candidate-slot read now runs on every new generation (the old `slot != self.slot or generation != self.generation + 1` guard kept a cached frame when MIDDraw redrew into the same slot). New `RendererFramesTest` (same slot next generation -> new frame; black current slot -> drawn other slot). `py -3.12 -B -m unittest test_native_meter`: 4 tests OK.
- **PPS grammar widened** (staged runtime only, `probe_qnx_vmvga_emmc_es1370_busproxy_persistent.py`): `meter_fields` names and `meter_set`/`GR86_METER_EXTRA_PPS` items accept camelCase names (`[A-Za-z][A-Za-z0-9_]*`) and spaces in `s:` values; `'`, `\`, `;`, newline still rejected (live: `bad'quote:n:1` -> `ValueError`).
- **File staging** (`work\stage_file.py <local> /tmp/<name>`): the persistent probe runs in read-only diagnostic mode and rejects `--command` (`ValueError: read-only diagnostic mode supports probe and stop`), so the planned `--command` route does not exist. Added a staged-runtime probe kind `stage_b64` (`/tmp/<name> begin | add <base64 <=600> | decode`, path regex `/tmp/[A-Za-z0-9._-]{1,64}`) and `gr86_serial_rpc.py --stage-b64`. Decode = guest `/dev/shmem/loaderfat/adapter/uudecode` + `cksum`, compared host-side with `posix_cksum`. The b0-3 guest has no `/dev/shmem/loaderfat/adapter/uudecode` (`ls`: No such file; decode rc 126), so `stage_b64` also has `reset`, `oct <\ooo x<=150>` (printf), `oct0` (pdksh print) and `sum` ops; `stage_file.py` probes for uudecode and otherwise uses printf octal chunks of 120 bytes. Success is the shell rc, because guest console noise (`GR86_BUS_WAIT ...`) interleaves with echoed text. Throughput about 16 B/s, so keep staged images small. An 1800-char chunk timed out on the QNX serial shell and the probe's timeout handling stopped that session (boot b0-2); chunks are now 480 chars.
- **Switcher** `cluster-page.ps1` supersedes `emu-meter-pages\meter-page.ps1` (left untouched): the same 19 pages and prefixes (49 pages after FEAT-002/003, see 4.6 and 5.9), plus `-Shot`, `-All [-Prefix]`, `-Next/-Prev` over `$cycle` (compass, audio-fm, audio-am, audio-bt, audio-usb, audio-aux, audio-carplay) with state in `work\page-cycle.json`. `work\grab.py` now reads back three field groups (meter_fields max 41 names each) and logs the cluster-window sha (`native-meter.ppm`) next to the frame-disk sha.

## 3. Baseline b0

Boots (all `py -3.12 -B firmware_vm.py cluster` from `emulation\linux-hmi`, detached, `GR86_SESSION_SEC=3600`, no `-Headless`, first try with no early-QNX hang; foreign QEMU PIDs 11788/24584 untouched; one stale `tmp\qemu_slot.lock` removed before b0-1 after confirming no staged QEMU and an empty `podman ps`):

| boot | control dir | result |
|---|---|---|
| b0-1 | `qnx-serial-rpc.3c2f141d…` | ready; live grammar check; stopped with `--stop` to load the stage_b64 probe |
| b0-2 | `qnx-serial-rpc.d87efa9c…` | ready; a 1800-char stage chunk timed out and the probe stopped the session |
| b0-3 | `qnx-serial-rpc.4af39e7d…` | ready; `cluster-page.ps1 -All -Prefix b0-` (below); stage test showed guest has no uudecode (rc 126); stopped with `--stop` |
| b0-4 | `qnx-serial-rpc.0fd2241ed0cd4372b43322185ae517a9` | ready 22:26; `stage_file.py` 1,024-B test file -> `/tmp/gr86-stage-test.bin` **STAGE_OK method=oct cksum=1954486016 size=1024** (63 s) [V guest]; `cluster-page.ps1 -Next -Shot b0-4-next1` -> compass, sha bfff45e0 = window (opened); left running for FEAT-002 |

Widened grammar, live [V guest]: `--meter-set "telcallStatus:n:1;tellabel:s:Main St Test"` -> `METER_SET_OK`; `--probe-meter-fields "telcallStatus|tellabel"` -> `telcallStatus:n:1`, `tellabel:s:Main St Test`; reset to 0/empty afterwards. `bad'quote:n:1` rejected host-side.

`cluster-page.ps1 -All -Prefix b0-` on b0-3. `grab.py` failed the frame-disk read 3x for audio-am and vr (podman exec read, intermittent); both were re-shot singly. Every PNG was opened. **window sha == frame-disk sha on all 19 pages**, including consecutive same-slot pages (volume 278/0 -> volume-low 303/0; volume-muteoff 385/1 -> volume-mute 412/1), which the old reader would have kept stale [V meter]. Every sha is byte-identical to a frame recorded in emu-meter-pages (column "prior").

| page | fields (beyond base) | gen/slot | sha256[:16] | nonblack | prior | opened result | level |
|---|---|---|---|---|---|---|---|
| compass | base_type 6, navi_condition 2, dir 0 | 74/0 | bfff45e0039b30f9 | 3570 | p04/p47 | "– N –", ring with red N top, W/E/S, red centre arrow | meter |
| compass-east | dir 90 | 100/0 | 59b6dd387cd938c9 | 3532 | compass-east | "– N –" header; ring rotated: E top, red N left, S right, W bottom | meter |
| audio-fm | base_type 8, 0x4015, 93300 | 121/1 | a24973ac9ab9429b | 1649 | t7-audio-fm-after-restore | "FM 1" / "93.30MHz" | meter |
| audio-fm-92.9 | 0x4015, 92900 | 143/0 | 085a552d3c939b1d | 1672 | t7-audio-fm-92.9 | "FM 1" / "92.90MHz" | meter |
| audio-am | 0x4016, amfrequency 1010 | 550/0 | d3131dc16b544da4 | 375 | p15 | "AM" only, no frequency (amradiostatus gate, see 1.3) | meter |
| audio-bt | 0x4009 | 190/0 | 58b3495714c55c5f | 1862 | p13 | BT icon, "No Device Connected" | meter |
| audio-usb | 0x4004 | 209/1 | 1d2b8639c4adaef8 | 1905 | audio-usb | USB icon, "No Device Connected" | meter |
| audio-aux | 0x400b | 233/0 | 5b42fc3fd05cda68 | 2048 | p17 | crossed AUX icon, "AUX Disconnected" | meter |
| audio-carplay | 0x4024 | 253/1 | 3effef50751b3349 | 2823 | p18 | CarPlay icon, "No Device Connected" | meter |
| volume | int 130, mute 2, value 13 | 278/0 | d7a253d849042ffe | 2200 | t7-volume-recheck | speaker "13", cyan bar about 1/3, note icon | meter |
| volume-low | value 0 | 303/0 | cfb3e49117e8b8f0 | 2009 | t7-volume-low | speaker "0", empty bar | meter |
| volume-high | value 19 | 330/1 | 691c7b5de835138d | 2288 | t7-volume-high | "19", bar about half | meter |
| volume-max | value 38 | 358/1 | fb6c85a805e0ab8a | 2600 | t7-volume-max | "38", full bar | meter |
| volume-muteoff | mute 0 | 385/1 | e07fac460098f9b0 | 688 | volume (prior) | "Mute OFF" | meter |
| volume-mute | mute 1 | 412/1 | f527004b01f1dce1 | 656 | p34 | "Mute ON" | meter |
| vr | int 129, icon 2 | 572/1 | b45c77e04bb968ac | 2114 | vr | "Thinking. Please wait a moment..." | meter |
| vr-listening | icon 1 | 465/1 | 028744f7cd77292b | 2462 | p38 | "Please wait a moment..." + speaking-face icon | meter |
| phone | int 128, phonestatus 1, telby 1 | 491/0 | e7acfaf0ab9b19e0 | 636 | phone | "Unknown" | meter |
| clear | interrupt_id 0 | 513/1 | 3effef50751b3349 | 2823 | p18 | back to the last base page (CarPlay "No Device Connected") | meter |

Correction to the FEAT-001 acceptance wording: the emu-meter-pages table row "audio-fm c42de825 / 89.90MHz" does not match its own page definition (93300). The b0 audio-fm frame shows 93.30MHz and equals the prior `t7-audio-fm-after-restore` frame; `c42de825` (89.90) belongs to an `fmfrequency 89900` stimulus that no switcher page sends [V meter].

## 4. FEAT-002: TBT/nav, AUDIO metadata, popups (2026-12-21, boot b0-4)

All shots on b0-4 (`qnx-serial-rpc.0fd2241ed0cd4372b43322185ae517a9`) with `work\grab.py`; every PNG in `evidence\n*.png` was opened. Base set `met_ign 1; powermode_type 0; screen_status 1; interrupt_id 0` unless noted. Mock values are [I] (names KQED / Hotel California / Eagles / Alex Smith / 5551234 are invented; the car capture had empty StationName/SongTitle). Black = sha `76295683fe633e29`, nonblack 0. When the frame-disk slot is black, the cluster window keeps the other (drawn) slot by design (`RendererFramesTest` case 2), so window sha != frame-disk sha on black shots only.

### 4.1 Mock nav images and staging [V guest]

`work\navgen.py` (.kiro venv Pillow) -> `work\nav\naviImage0.png` (turn-right arrow, 256x256 RGBA, 814 B), `naviImage1.png` (straight arrow, 256x256 RGBA, 837 B), `naviImage2.png` (map tile 1024x1024 palette: grey grid, blue route, white chevron, 1,604 B). Opened locally before staging. `stage_file.py` (octal route):

| file | guest path | result |
|---|---|---|
| naviImage0.png | /tmp/naviImage0.png | STAGE_OK cksum 4003443446 size 814 |
| naviImage1.png | /tmp/naviImage1.png | STAGE_OK cksum 3739426814 size 837 |
| naviImage2.png | /tmp/naviImage2.png | STAGE_OK cksum 1402570365 size 1604 |

Re-check `--stage-b64 "/tmp/naviImage0.png sum"` -> `4003443446 814` rc 0; a missing file gives rc 1 (`No such file or directory`). `cluster-page.ps1` uses this as the staging precondition (`--probe-path` only accepts diagnostic endpoints, `--command` is rejected by the read-only probe).

### 4.2 TBT1 static gating (corrects the plan) [V static]

From `emu-meter-pages\work\d_15eddf.txt` / `d_15f855.txt` / `ins.json`:
- `0x15f855` reads `scene+0x24` (the loader's "loaded" flag, mislabelled `map_mode` by readers.py because the offset collides) and writes `scene+0x28` (mislabelled `simple_mode`). These are scene-struct fields, not PPS reads [V static]; correction to field_readers.json's TBT1 `map_mode`/`simple_mode` rows.
- Stock path A `0x15eddf`: needs `navi_condition == 2`; **turn mode only when `navi_guide_state` is 3 or 4** (1 and 2 draw nothing; 0/5+ go to the road-shield/map branch at `0x15f30b`). Then `navi_update_flag == 0` clears the cached image path (`0x300fc60`), `!= 0` continues; `navi_guide_icon == 1` + non-empty `navi_imagepath` (ctx+0x4c0) + strcmp change -> strcpy + `0x164809(scene, texid 3, path)`. Text: strings at ctx+0x1c0 / 0x2c0 / 0x3c0 (by the 0x100 string layout after `navi_road_name` at 0xc0: [I] `navi_guide_point_name`, `navi_exit_num`, `navi_distance`), unit glyph from `navi_dist_unit` 0..4.
- AA/CP path C `0x15f4f4`: `*_guide_update_flag == 1`, `*_next_turn_info_icon_flag == 1` + non-empty `navi_imagepath` -> texture load; distance-unit jump table 0..4.
- `--probe-meter` reports `GR86_GL_COMPRESSED format=9278 supported=0 width=2048 height=2048` and `64x128`: the Mesa 9.1.2 SVGA3D driver rejects ETC2 (0x9278) textures [V guest]. [I] Scene textures stored as ETC2 are missing, which may explain icons/images that never appear.

### 4.3 TBT/nav attempts (level = meter, provenance [V local] + mock [I])

| shot | fields (beyond base) | gen/slot | sha256[:16] | nonblack | opened result |
|---|---|---|---|---|---|
| n01-tbt-control | base_type 7, navi_condition 2, dest 0, aa/cp status 0, guide_state 3, icon 1, type 1, shield 1, dist_unit 1, distance 0.3, point/road Main St, exit 12, imagepath `/etc/images/startup_image.png`, update_flag 1 | 426/1 | c455fd540fd12ed6 | 113 | only "mi" (distance-unit glyph) left of centre; no image, no text |
| n02-tbt-stock-reset | same, update_flag 0 | 447/0 | 76295683fe633e29 | 0 | black |
| n03-tbt-stock | imagepath `/tmp/naviImage0.png`, update_flag 1 | 464/1 | c455fd540fd12ed6 | 113 | "mi" only (same frame as control) |
| n06-tbt-stock-state4 | guide_state 4, imagepath naviImage1 (path change) | 563/1 | c455fd540fd12ed6 | 113 | "mi" only |
| n07-tbt-stock-map | guide_state 0, shield 1, imagepath naviImage2 | 583/0 | 76295683fe633e29 | 0 | black |
| n04-tbt-aa | aa_connection 1, aa_status 1, aa_update 1, aa_icon_flag 1, aa distance 500, unit 1, road Main St, cp_status 0, imagepath naviImage1 | 547/0 | 76295683fe633e29 | 0 | black (read-back confirms every aa_* value) |
| n05-tbt-cp | aa_status 0, cp_connection 1, cp_status 1, cp_update 1, cp_icon_flag 1, cp distance 500, unit 1, imagepath naviImage0 | 526/0 | 76295683fe633e29 | 0 | black |
| n08-nav-popup | base_type 6 page, interrupt 0 -> 2 s -> 132 + guide_state 3, icon 1, type 1, dist_unit 1, distance 0.3, road/point Main St, imagepath naviImage0, update 1 | 611/1 | 8ab70883c5266730 | 113 | "mi" only, lower (y≈195) than the TBT1 page |

- **[GAP] TBT arrow/map image and distance/road text.** Fields tried: above; images staged with matching cksum; imagepath alternated `/etc/images/startup_image.png` -> naviImage0 -> naviImage1 -> naviImage2 to force the strcmp reload. Readers/cmps: 0x15eea6/0x15eeb5 (state 3/4), 0x15eec8 (update != 0), 0x15eef5 (icon == 1), 0x15ef04 (imagepath non-empty), 0x15f104 (unit 0..4, the only element drawn). AA/CP path C draws nothing at all, not even the unit. MIDDraw log lines (`RMtexture_get_bitmap NULL`, `RMreference_get_texture_by_number NULL`) could **not** be read: the persistent probe rejects `--command`, so `slog2info`/`sloginfo` are unavailable; the strings exist in MIDDraw [V static]. Candidate causes [I]: (1) PPS string fields do not reach MIDDraw's ctx (no string field has changed any frame, see 4.4/4.5); (2) ETC2 scene textures unsupported (4.2), so texid 1/3 slots are missing; (3) the image loader expects a different format than PNG.
- **TBT1 render class [V meter]:** base_type 7 + guide_state 3/4 + update_flag 1 + dist_unit 1 -> "mi" glyph (sha c455fd54). Recorded as `tbt-stock` in cluster-page.ps1.

### 4.4 AUDIO metadata (level = meter)

| shot | fields (beyond base_type 8) | gen/slot | sha256[:16] | nonblack | opened result |
|---|---|---|---|---|---|
| n10-audio-fm-meta | 0x4015, fmfrequency 93300, fmradiostatus 2, fmhdradioon 1, hdfmsettingstatus 1, stationnameradio KQED (size 4), songnameradio Hotel California (size 16) | 635/0 | ba6b4a614a8b7e46 | 1124 | "FM 1" / "Seeking..." |
| n11-audio-fm-meta-st0 | same, fmradiostatus 0 | 689/1 | a24973ac9ab9429b | 1649 | "FM 1" / "93.30MHz": byte-identical to b0 audio-fm, names not shown |
| n13-audio-fm-meta-st3 | same, fmradiostatus 3 | 725/0 | feb70c6e5b286fd1 | 1150 | "FM 1" / "Scanning..." |
| n12-audio-am-meta | 0x4016, amfrequency 1010, amradiostatus 2, stationnameradio KQED (4) | 668/0 | 046e888c9dbb2f73 | 1044 | "AM" / "Seeking..." |
| n14-audio-bt-meta | 0x4009, btconnectstate 2, appledevicestate 0, btatracktitlevalid 1, btaartistnamevalid 1, btatrackinfosupportstatus 1, btaplaysupportstatus 1, btaplaystate 1, btastreamingstate 1, tracktitlebta, artistnamebta | 749/1 | 8e294e942d1ff563 | 377 | BT icon only (b0 "No Device Connected" gone), no title/artist |
| n15-audio-usb-meta | 0x4004, carplayconnectstate 0, usbconnectstate 2, usbloadingstate 0, usbdevicestate 3, usbplaymode 0, rootusbvideo 0, usbaudiofilevalid/trackvalid/artistvalid 1, tracknameusbaudio, artistnameusbaudio | 766/0 | f068ebb443a11ce9 | 1388 | USB icon, "Not Available" |
| n16-audio-carplay-meta | 0x4024, carplayconnectstate 1, cpaastatus 2, carplaytitlenamevalid/artistnamevalid 1, tracktitlecarplay, artistnamecarplay | 781/1 | 7aaefa82347c2b48 | 1338 | CarPlay icon only, no text |
| n17-audio-aa-meta | 0x4023, androidautoconnectstate 3, cpaastatus 1, androidautotitlenamevalid/artistnamevalid 1, tracktitleandroidauto, artistnameandroidauto | 807/0 | 359d0fbe014b885e | 717 | Android Auto chevron icon only (first AA AUDIO frame) |
| n18-audio-ipod-meta | 0x4006, cpaastatus 0, carplayconnectstate 0, ipodconnectstate 2, ipoderrorstate 0, ipoddevicestate 1, ipodplaystate 1, ipodtracktitlevalid/artistnamevalid 1, tracktitleipod, artistnameipod | 822/1 | 379f77059f71ccde | 1394 | iPod/phone icon, "Not Available" |
| n19-audio-aux-meta | 0x400b, auxconnectstate 2 | 859/0 | 6ab168d6305f2d07 | 1706 | AUX plug icon, "AUX Connected" (b0: crossed icon "AUX Disconnected") |

- [V meter] New states: fmradiostatus 2 "Seeking...", 3 "Scanning..."; amradiostatus 2 "Seeking..."; auxconnectstate 2 "AUX Connected"; BT/CarPlay/AA connected -> icon only; USB/iPod with these gates -> "Not Available".
- FM vs car [physical device] CAPTURE-RESULTS-2026-12-21: car `UsbRadio_FmFrequency 93300` = emulator "93.30MHz" (n11, b0 audio-fm) [V meter]; car FMInfo `RStatus(2)` would map to "Seeking..." here, but the car cluster was not photographed in that state, so the RStatus->fmradiostatus mapping is [I]. Car StationName/SongTitle were empty; mocked here and not drawn.
- **[GAP] track/station/artist text for every source.** Gate fields set per field_readers.json cmps (above); no string field changed any frame (n11 == b0 sha). Readers for the strings themselves were not located (`radiostationnamesize`/`radiosongnamesize` reads at 0x15b6ab/0x15b75a are untested size gates; [I] size may need to be in another unit). Same suspected cause as 4.3 (1). USB "Not Available"/iPod "Not Available" mean a gate is still unmet (USB: usbplaymode cmp 7, usbdevicestate 3/4 tried 3 only; iPod: ipoddevicestate) [GAP].

### 4.5 Popups (level = meter)

| shot | fields | gen/slot | sha256[:16] | nonblack | opened result |
|---|---|---|---|---|---|
| n20-volume-icon2 | int 0 -> 2 s -> 130, volume_icon 2, mute 2, value 13 | 876/1 | 3250bc294996162a | 2494 | speaker "13", bar 1/3, **bell** icon |
| n22-volume-icon3 | icon 3, value 13 | 914/0 | 725b00c74af23ba8 | 2284 | "13", phone with left arrow |
| n21-volume-icon4 | icon 4, value 19 | 891/1 | 8e96b350d4be2a69 | 2393 | "19", bar 1/2, phone with sound waves |
| n22-volume-icon5 | icon 5, value 13 | 928/0 | 05173f9ab29043aa | 2627 | "13", envelope with down arrow |
| n22-volume-icon6 | icon 6, value 13 | 943/1 | e45f6d670d8e7785 | 2745 | "13", speech bubble |
| n22-volume-icon7 | icon 7, value 13 | 961/1 | 3312afe0c21db53d | 2241 | "13", speaking-face (voice) icon |
| n30-phone-named-s2d1 | int 0 -> 2 s -> 128, phonestatus 1, telby 1, telfirstname Alex, tellastname Smith, telphonenumber 5551234, telcallStatus 2, telcallerdisplay 1, tellabel 1 | 1000/1 | e0ac0af46ab63b15 | 1517 | green outgoing-call icon "Calling..." / "Unknown" |
| n31-phone-named-s3d0 | telcallStatus 3, callerdisplay 0, label 0 | 1014/0 | 2e5843025efa67d0 | 881 | "Calling..." only |
| n32-phone-named-s4d2 | telcallStatus 4, callerdisplay 2, label 2 | 1032/0 | ee271e437a67ed6e | 1891 | blue incoming icon "Incoming Call" / "Blocked" |
| n33-phone-named-s4d3 | phonestatus 1, telcallStatus 4, callerdisplay 3, label 1 | 1120/0 | 29f3ea0406747355 | 1254 | "Incoming Call" only |
| n34-phone-named-s5d4 | telcallStatus 5, callerdisplay 4, label 3 | 1073/1 | a68714c4271eca8f | 1373 | phone-with-waves icon "Call in Progress" |
| n35-phone-carplay | phonestatus 2, carplaytelcallstatus 4, carplaytellabel 1 (+ unverified names carplaytelname/carplaytelnumber) | 1093/1 | 29f3ea0406747355 | 1254 | "Incoming Call" only (same frame as n33) |

- [V static] `0x15765f`: phonestatus 1 -> telcallStatus (ctx+0xb98; 11 = keep previous; 2..10 stored), telcallerdisplay (0xb9c), strings ctx+0xba8/0xca8/0xda8, tellabel (0xba0); phonestatus 2 -> carplaytelcallstatus (0xea8), carplaytellabel (0xeac), strings 0xeb0/0xfb0; then a table walk at `0x23e240` (12-byte rows, -1 terminated).
- [V meter] telcallStatus 2/3 "Calling...", 4 "Incoming Call", 5 "Call in Progress"; telcallerdisplay 1 "Unknown", 2 "Blocked", 0/3/4 no second line. volume_icon 2..7 icon kinds above (semantic names [I]); car VolDisp_Popup IconKind 1 [physical device] = the b0 note icon.
- **[GAP] caller name/number.** telfirstname/tellastname/telphonenumber set and read back; never drawn (callerdisplay 0..4 tried). Same string-field cause as 4.3 (1) [I].
- VR 1/2 regression: unchanged from b0 (not re-shot; `vr`/`vr-listening` pages untouched).

### 4.6 Switcher

`cluster-page.ps1` gained 25 pages (43 total, `-List` offline OK): `tbt-stock`, `nav-popup` (both stage `/tmp/naviImage0.png` via `work\stage_file.py` when the `stage_b64 sum` check fails), `audio-fm-meta`, `audio-fm-seeking`, `audio-fm-scanning`, `audio-am-seeking`, `audio-bt-meta`, `audio-usb-meta`, `audio-carplay-meta`, `audio-aa-meta`, `audio-ipod-meta`, `audio-aux-connected`, `volume-icon2..7`, `phone-calling-unknown`, `phone-calling`, `phone-incoming-blocked`, `phone-incoming`, `phone-in-progress`, `phone-carplay-incoming`. Items are the n-shot items above. Switcher run results: see 4.7.

### 4.7 Switcher run v2 and renderer degradation [GAP]

`cluster-page.ps1 <page> -Shot v2-<page>` (one `powershell -File` per page, detached; `work\v2.log`) on b0-4 at 23:04-23:08, session uptime about 35 min. All PNGs opened.

| shot | gen/slot | sha256[:16] | nonblack | opened result |
|---|---|---|---|---|
| v2-tbt-stock | 1233/1 | 7a573e0554002fc2 | 49 | only the top half of the "mi" glyph (clipped/partial frame); staging precondition found `/tmp/naviImage0.png` present (no re-stage) |
| v2-nav-popup | 1254/1 | 76295683fe633e29 | 0 | black |
| v2-audio-fm-scanning | 1271/0 | 76295683fe633e29 | 0 | black (n13 drew "Scanning...") |
| v2-audio-aux-connected | 1289/0 | 76295683fe633e29 | 0 | black (n19 drew "AUX Connected") |
| v2-volume-icon6 | 1307/1 | 76295683fe633e29 | 0 | black |
| v2-phone-in-progress | 1326/1 | 44ba061b2a8e8b3d | 3906 | white horizontal bars at the top, nothing else |
| v2-audio-fm | 1344/0 | 3eee1d11ed190892 | 3906 | white bars at the top (regression page, b0 drew "93.30MHz") |
| v2-compass-check | 1389/0 | 76295683fe633e29 | 0 | black (regression page; read-back base_type 6, screen_status 1, interrupt 0) |
| v2-compass-recover | 1410/0 | 76295683fe633e29 | 0 | black after clearing navi_guide_state/update_flag/icon/imagepath |

- [V meter] MIDDraw output degraded during this run: frames kept advancing (gen 1233 -> 1410), but from about gen 1240 every page, including the b0 regression pages, drew black or white bars. The same items had rendered correctly in the n-series minutes earlier.
- [GAP] Cause not found. The v2 run was the first time the switcher sent the full `tbt-stock`/`nav-popup` item sets (TBT1 with `navi_imagepath` non-empty, then interrupt 132 with the image path) back to back. [I] Candidates: a texture load from `navi_imagepath` into a missing (ETC2) texid corrupting GL state, or uptime-related degradation. Test on a fresh boot: run the regression pages first, then `tbt-stock` alone, then a regression page.
- Session b0-4 was stopped with `--stop` at 23:10 (state `stopped`); foreign QEMU PIDs 11788/24584 untouched, `podman ps` empty.
- Because of the degradation, the switcher-run check of the remaining new pages (`audio-*-meta`, `volume-icon2..5/7`, `phone-*`) is not done; their items are identical to the n-shots that rendered. **Update (FEAT-003, 6.2/6.3):** those pages were later run through the switcher on r1 and matched their n-shots; the degradation reproduced without TBT and follows session uptime [I], so the TBT texture candidate above is unlikely.

## 5. FEAT-003: vehicle data, telltales, EyeSight, warnings, DMS, modes (2026-12-21, working boot c1)

Boot c1: `qnx-serial-rpc.40a17150c9094d8fa9cd2c87f65e9b50`, launched 23:12 (`GR86_SESSION_SEC=3600`), ready 23:16 first try, stopped with `--stop` after the work below (state `stopped`). Following the FEAT-002 advice, the first shot was the regression page `compass` (c1-compass, bfff45e0 = b0, window = frame disk). No TBT page was driven on c1 and no degradation was seen (gen 36 -> 562, every frame as expected). Every `evidence\c1-*.png` was opened. Mock values: speed 65 mph / 35 [CAN 0x139 community-Turbo], odo 12345 [0x68D km x10 community-Turbo], RPM 3000 and rev-zone [CAN 0x040 bytes 2-3 LE mask 0x3fff; bench threshold 6000, 2000-7400 community-Turbo vm-emulation], TPMS 35/35/34/36 psi with `tpms_unit` 0 (EN_SetTpms PSI/KPA [community-Turbo], index meaning [I]), colours EN_ColorTire 1 GREEN / 3 YELLOW [community-Turbo]; trip/range/consumption/fuel/temperature segment numbers are plausible inventions [I].

### 5.1 Static split of the vehicle/status fields [V static]

- `work\field_readers.json`: **no vehicle, telltale, EyeSight, warning, TPMS, trip, DMS or mode field has a located reader** in a loaded-scene draw function. The two apparent exceptions are false positives: the `speed_limit` and `hdl_sup` hits in `0x157c55` (VR popup) are `mov dword ptr [rax + 0x40/0x34], ...` stores into a scene object passed in `rcx`, whose offsets collide with the PPS struct offsets (`emu-meter-pages\work\dis.py 0x157c55 120`). Listings kept: `work\d_1584f4.txt` (page selector), `work\d_156bd9.txt` (popup frame).
- Whole-binary `[reg+disp]` scan (`work\fullscan.py`; all 400,298 instructions of `emu-meter-pages\work\ins.json`, not only draw functions, displacement >= 0x100): `tt_*` (0xadc..0xb70), `odo_val` 0xa94, `trip_val` 0xa98, `dmspd_val` 0xa28, `tpms_fl_va` 0x10b8, `dms_status` 0x10d0, `eyesight_sup` 0x9ec, `sft_disp` 0xaa8, `gsi_sup` 0xab4, `cstm_metunit` 0xa68, `transparency_type` 0x3598, `warn_interdsp08_15` 0xa24, `info_type` 0xa74: **0 hits**. `warn_interdsp00_07` 0xa20 and `tpms_sup` 0x9e8: one hit each in `0x18f668`, [I] an offset collision in an unrelated struct. `interrupt_id` 0xa70: 7 hits, all in the page selector `0x1584f4`; `display_num` 0xa78: `0x156bd9` (popup frame) and `0x1584f4`.
- Caveat proven live: static absence is not proof. `met_ign`, `powermode_type` and `dest_vehicle` also have no located reader (offsets < 0x100 are not scanned), yet all three change the frame (5.4). So every group got a live negative shot.
- **Interrupt table [V static]:** `0x1584f4` passes `interrupt_id` to `0x156b62`, which walks a 4-row table at `0x2ffa020` (104-byte rows): 128 phone, 129 VR, 130 volume, 132 nav, each scene 5 INFORM with a draw function (0x15765f, 0x157c55, 0x157dc7, 0x1570bc). Any other non-zero id returns the fallback row `0x2ffa1c0`: id -1, **scene 10 WARNING**, draw pointer 0. This is the only located path into the WARNING scene and explains the "no caller fetches scene 10" gap in 1.3.

### 5.2 Vehicle groups, negative shots (level = meter)

Each group was written on top of the compass page (`c1-compass`, bfff45e0, nonblack 3570) and read back with `--probe-meter-fields` before the shot. Values stayed in PPS for the following shots.

| shot | fields + values | read-back | sha256[:16] | opened result |
|---|---|---|---|---|
| c1-g-gauges | dmspd_val 65, tt_revredzone_sts 1, gsi_sup 1, gsi_up 1, gsi_down 0, sft_disp 3, manual_sw_sts 1, mission_type 1, speed_limit 65, speed_limit_icon_type 1, tachorev_val 3000, amspd_val 65 (MeterCore-only names) | dmspd_val 65 | bfff45e0039b30f9 | compass unchanged |
| c1-g-trip | odo_val 12345, odo_fail 0, trip_val 123, trip_disp_type_select_ab 1, rng_val 280, instcnsp_val 30, aven_tripa_val 28, aven_tripb_val 27, fuelseg_val 8, tempseg_val 4, temp_icon 1, otemp_disp_sts 1, ignondist_val 42, ignontm_hour/min 1/5 | odo 12345, trip 123 | bfff45e0039b30f9 | unchanged |
| c1-g-tpms | tpms_sup 1, tpmsdisp_sup 1, tpms_state 1, tpms_unit 0, tpms_fl/fr/rl/rr_va 35/35/34/36, tpms_val_color 1, tpms_front_tire_color 1, tpms_rear_tire_color 3, tt_tpms_sts 1 | all tpms_* as set | bfff45e0039b30f9 | unchanged |
| c1-g-telltales | all 53 `tt_*` = 1 (two writes, 445 + 486 chars; list in `work\tt_items.txt`) | tt_lobeam/turn_l/chkeng/dbelt/tracmode = 1 | bfff45e0039b30f9 | unchanged |
| c1-g-eyesight | eyesight_sup 1, eyesight_area_type 1, eyesight_wrn_disp 1, eye_sight_wrn_disp 1, eyesight_draw01 1, eye_cru_main/set_lamp 1, eye_info_set_spd 65, eye_acc_mode 1, eye_set_dist 3, eye_lane_l/r 1 (+colors 1), eye_target_car 1, eye_ind_vehicle 1, eye_follow_forward 1, eye_flag321_screen 1; DMS: dms_status 1, dms_user_id 1, dms_user_icon 1, dms_user_name Alex, tt_dmsact_sts 1 | dms_status 1 | bfff45e0039b30f9 | unchanged |
| c1-g-warn-bit0 | warn_interdsp00_07 1, warn_interdsp08_15 0 | – | bfff45e0039b30f9 | unchanged |
| c1-g-warn-all | warn_interdsp00_07 255, warn_interdsp08_15 255 (every bit) | – | bfff45e0039b30f9 | unchanged |
| c1-g-all-on-audio-fm | all of the above still set, page audio-fm | – | a24973ac9ab9429b | "FM 1 / 93.30MHz" = b0 audio-fm |

- [V meter] None of these fields changes the BASIC or AUDIO frame. With the static result (5.1), the tach, speed, gear, odometer, trip, fuel, temperature, TPMS, telltale, EyeSight and DMS content is **not drawn by HU MIDDraw** in this build. [I] These elements are drawn by the meter ECU itself, which receives them over CAN; the HU's 272x480 MIDDraw surface is the centre info pane (compass, audio, nav, popups). Single-bit warning shots beyond bit 0 were skipped because setting all 16 bits changed nothing.
- RPM: no PPS field in MIDDraw (MeterCore has `tachorev_val`, which MIDDraw does not register; writing it changed nothing). [GAP: tach drawn by the meter ECU; mock source CAN 0x040 bytes 2-3 LE & 0x3fff, community-Turbo].

### 5.3 WARNING scene (level = meter)

| shot | fields | sha256[:16] | nonblack | opened result |
|---|---|---|---|---|
| c1-g-interrupt131 | interrupt 0 -> 2 s -> 131, warn_interdsp00_07 1 | 934afe1cf263c6dc | 8518 | red rounded frame over the top half, amber warning triangle with "!" in the centre, no text |
| c1-g-interrupt131-nowarn | interrupt 0 -> 2 s -> 131, warn bits 0 | 934afe1cf263c6dc | 8518 | same frame |
| c1-g-interrupt200 | interrupt 0 -> 2 s -> 200 | 934afe1cf263c6dc | 8518 | same frame |

- [V meter] Any unregistered `interrupt_id` shows the generic WARNING scene; the warn bits do not change it. This matches the fallback row (5.1). Added as page `warning` (`interrupt_id:n:131`). [GAP] Specific warning texts/icons: the fallback row has no draw function, so the warning content (DRUF, ADAS, door/fuel messages) is not selected by any PPS field found; [I] it comes from MeterCom messages (SEND_DRUF* MET ids 24-29).

### 5.4 Mode and brightness variants (level = meter)

| shot | fields (on compass unless noted) | sha256[:16] | opened result |
|---|---|---|---|
| c1-m-misc | map_mode 1, simple_mode 2, transparency_type 1, ilm_aidm 1, cstm_metunit 2, cstm_lang 1, datetime_format 1, hour 23, minute 30, dest_vehicle 1 | bfff45e0039b30f9 | compass unchanged |
| c1-m-simple3 | simple_mode 3, map_mode 0 | bfff45e0039b30f9 | unchanged |
| c1-m-screen0 | simple_mode 0, transparency 0, ilm_aidm 0, cstm_metunit 0, **screen_status 0** | bfff45e0039b30f9 | unchanged (screen_status 0 does not blank) |
| c1-m-ign0 | screen_status 1, **met_ign 0** | 76295683fe633e29 | black (nonblack 0) |
| c1-m-power2 | met_ign 1, **powermode_type 2** | 76295683fe633e29 | black |
| c1-m-power1 | **powermode_type 1** | 76295683fe633e29 | black |
| c1-m-power0 | powermode_type 0 | bfff45e0039b30f9 | compass back |
| c1-m-display2-volume | interrupt 0 -> 130, volume 13, mute 2, icon 1, **display_num 2** | d7a253d849042ffe | volume popup "13" = b0 `volume` |
| c1-m-display1-volume | same, display_num 1 | d7a253d849042ffe | same |
| c1-next1 | audio-fm page with **dest_vehicle 1** left over from c1-m-misc | cb26d06e3c530026 | "FM 1" and "93.3MHz" on one line (no second decimal) |
| c1-m-destveh0 | audio-fm, dest_vehicle 0 | a24973ac9ab9429b | "FM 1" / "93.30MHz" (= b0) |
| c1-m-destveh2 | dest_vehicle 2 | d7b45b3d6e3042d0 | "FM" and "93.3" on one line, no band number, no unit |
| c1-m-destveh3 | dest_vehicle 3 | d7b45b3d6e3042d0 | same as 2 |

- [V meter] `met_ign 0` and `powermode_type` 1/2 blank the cluster pane; `screen_status 0` does not. `dest_vehicle` (vehicle destination/region) changes the FM layout: 0 = "FM 1 / 93.30MHz" (the default, and the car's US unit shows the same frequency [physical device: UsbRadio_FmFrequency 93300]), 1 = "93.3MHz" inline, 2/3 = "FM 93.3". [I] dest_vehicle codes are regions; which code the TG1CMM US car publishes is [GAP] (the car capture did not log it). Pages `audio-fm-dest1`/`audio-fm-dest2` added; `$main` now ends in `dest_vehicle:n:0` so base pages do not inherit it (this leak is what produced c1-next1).
- [V meter] No visible effect: map_mode, simple_mode 2/3, transparency_type, ilm_aidm (day/night candidate [I]), cstm_metunit (CSTM_UNIT KML/LKM/USA/ENG [community-Turbo]), cstm_lang, datetime_*, display_num 1/2 on the volume popup. [GAP] Brightness/day-night: no PPS field found that changes the frame. [I] display_num selects a layout in `0x156bd9` (`cmp 2` at 0x156e13) that the volume popup does not use.

### 5.5 Switch / MID navigation [V static unless noted]

- **Ids 1-4** (`SEND_CSTM_UNIT`, `SEND_XMODE_SW`, `SEND_ISS_SW`, `SEND_VDC_SW`): not in the MET dispatch table (1.1), so MeterCore never receives them as MET messages. [I] They are HU->meter setting messages: the unit setting and the X-MODE/ISS/VDC switch settings, matching MeterService's `Iss/Vdc/XMode switch ON/OFF(%d)` logs and the metersvc `Set*SWInfoOps` ops [community-Turbo]. They are not MID page switches.
- **D_METMID_RECV** (`work\metrecv.py` -> `work\metrecv.txt`): `0x10d636` is called from the MeterCore `metctrl_thread` (`0x10b96a`, log "MS2 metctrl_thread start."; correction to 1.1: `0x10b8f5` is that thread's init helper, not the caller of the receive). The thread loops every 20 ms (`0x4e20` us, "metctrl: laptime=%dusec over %dms!") and calls `devctl(fd@0x327140, 0xc0080602, buf, 0x198)`; on success it copies an 8-byte header and 0x190 (400) payload bytes, then calls `0x10a553` (MET repro / "DTC B Code set/clear" / "Black screen POWER= %d" handling), `0x118e81` (a 965-instruction frame parser that memcpy's and sub-dispatches) and `0x10d42a` (devctl reply). It counts `rcvOK/rcvNG` ("metctrl: health_chk"). No PPS field name or SEND_* string is referenced in these functions, so what the meter sends back (including any switch event) is [GAP: 400-byte payload layout undecoded].
- CANMID_UART and devc-uartmid contain no switch strings; the 2026-12-21 car capture saw only CANMiddle counters advance when the steering switches were pressed [physical device]; 68RG `qemu_uartmid.py` models only EXFM boot frames [community-68RG]. MeterCore-only names `upsw_sts`, `downsw_sts`, `isetsw_sts`, `sisw_sts` are switch-state candidates [I]; MIDDraw does not register them.
- **No PPS-level page selector beyond base_type/interrupt_id exists in MIDDraw**, so up/down/left/right/select/back cannot be mapped to a native MID action. **[GAP] physical steering-switch wire format:** the switch frames ride UART -> CANMiddle -> MeterCore's devctl channel in QNX; the format is undecoded and the emulator has no peer on that channel. Needed: raised DLT on CAN/2AAC during switch presses, or a QNX shell on the car to read the devctl payload.
- **PPS page-cycle (stand-in), verified on c1** with `cluster-page.ps1 -Next/-Prev -Shot` (index reset to 0 = compass first; all opened):

| step | page | shot | sha256[:16] | opened result |
|---|---|---|---|---|
| -Next | audio-fm | c1-cyc-next1 | a24973ac9ab9429b | "FM 1 / 93.30MHz" |
| -Next | audio-am | c1-cyc-next2 | d3131dc16b544da4 | "AM" |
| -Next | audio-bt | c1-cyc-next3 | 58b3495714c55c5f | BT icon "No Device Connected" |
| -Prev | audio-am | c1-cyc-prev1 | d3131dc16b544da4 | "AM" (index 2 in `work\page-cycle.json`); first grab hit the intermittent podman read failure, re-grabbed with `grab.py c1-cyc-prev1 -` |

### 5.6 Control-panel Steering Wheel section (Stage 2 hand-off)

Not implemented in this stage. Six buttons, each a single `powershell -NoProfile -File "<task>\cluster-page.ps1" ...` call against the newest ready control dir:

| button | command today | what it does today | after the real switch path is decoded |
|---|---|---|---|
| Up | `cluster-page.ps1 -Prev` | previous page in `$cycle` (compass, audio-fm/am/bt/usb/aux/carplay) | send the decoded MID "up" frame into the CANMiddle/devctl path (or the decoded PPS/MET field) and let MeterCore/MIDDraw choose the page |
| Down | `cluster-page.ps1 -Next` | next page in `$cycle` | decoded MID "down" frame |
| Left | `cluster-page.ps1 -Prev` (same as Up; MIDDraw has one page axis) | previous page | decoded "left" (likely a different MID screen group on the car [I]) |
| Right | `cluster-page.ps1 -Next` | next page | decoded "right" |
| Select | `cluster-page.ps1 volume` (shows the INFORM popup) or no-op | there is no select action in MIDDraw's PPS model | decoded "enter/OK" frame (e.g. trip reset, settings entry) |
| Back | `cluster-page.ps1 clear` | `interrupt_id:n:0`, dismisses a popup back to the base page | decoded "back" frame |

The panel should show the current page from `work\page-cycle.json`. Once the switch payload is known, only the command column changes; the button set stays.

### 5.7 Car-capture comparison (field level) [physical device vs V meter]

Source: `emu-meter-pages\CAPTURE-RESULTS-2026-12-21.md` (TG1CMM160-980, raised log level, 2026-12-21).

| car (HU log) | PPS field (emulator) | emulator value | emulator frame | match |
|---|---|---|---|---|
| VolDisp_Popup Index 13 | volume_value | 13 | b0 `volume`: speaker "13", bar 1/3 | [V] value; car cluster frame not photographed |
| VolDisp_Popup IconKind 1 | volume_icon | 1 | music-note icon | [V] value |
| VolDisp_Popup OnsKind 2 | volume_mute | 2 | level shown (0 = "Mute OFF", 1 = "Mute ON") | [V] value |
| ModeID 0x4015 (FM) | audiosource | 16405 | "FM 1" | [V] |
| UsbRadio_FmFrequency 93300 | fmfrequency | 93300 | "93.30MHz" (dest_vehicle 0) | [V] value; layout depends on dest_vehicle (5.4) |
| FMInfo RStatus 2 | fmradiostatus | 2 | "Seeking..." | [I] mapping |
| StationName / SongTitle empty | stationnameradio / songnameradio | mocked KQED / Hotel California | not drawn | car also empty; [GAP] drawing |
| steering switch presses | – | – | – | only CANMiddle counters advanced [physical device]; [GAP] |

### 5.8 Hardware-bound and unresolved [GAP] list

1. Tach/RPM, analog speed, gear, odometer, trip, fuel, temperature, TPMS, telltales: drawn by the meter ECU, not HU MIDDraw (5.1, 5.2). Live CAN (0x040, 0x139, 0x68D) has no emulator source.
2. TPMS pressures: CAN 0x6E2 is not in the HU RX set [community-Turbo]; the PPS fields exist but nothing draws them.
3. EyeSight / DMS / IND / SET / TOP scenes: never loaded at init (1.3); eye_*/dms_* writes change nothing (5.2).
4. Specific warning content: only the generic WARNING frame is reachable (5.3).
5. Steering-wheel switch wire format and MID navigation (5.5).
6. D_METMID_RECV 400-byte payload layout (5.5).
7. TBT arrow/map/distance/road text; AA/CP path C black (4.3).
8. AUDIO track/station/artist text and phone caller name/number: no PPS string field changes a frame (4.4, 4.5). RF station data needs a real tuner.
9. Paired-phone navigation (CarPlay/AA nav data) needs a phone.
10. Brightness/day-night: no PPS field found (5.4).
11. dest_vehicle code used by the US car (5.4).
12. Renderer degradation after about 35-40 min of session uptime (4.7 and 6.3). Root cause unknown. A separate early failure (boot x1, 7.2): the guest lost `/pps` and `/dev/mqueue` at guest t≈316 s. Root cause unknown.
13. Intermittent podman frame-disk read failures in `grab.py` (about 1 in 8 shots on r1); re-shoot singly.

### 5.9 Switcher changes (FEAT-003)

`cluster-page.ps1` now has 49 pages (`-List` offline OK). New: `warning`, `mode-ign-off`, `mode-power-acc`, `vehicle-mock` (grounded mock state, renders the plain compass because MIDDraw ignores it), `audio-fm-dest1`, `audio-fm-dest2`. Reset fixes for state leaks seen on c1/r1: `$main` adds `dest_vehicle:n:0`; `audio-am` adds `amradiostatus:n:0`; `audio-bt`/`-usb`/`-aux`/`-carplay` reset their connection state (and `cpaastatus`); `phone` sets the fresh-boot values `telcallStatus 1`, `telcallerdisplay 1`, `tellabel 4`.
- **[V meter] Duplicate keys in one write:** when a key appears twice in one `--meter-set` write, PPS keeps the last value (read-back), but MIDDraw drew the **first** one (r1: `audio-fm-dest1` built as `...dest_vehicle:n:0;...;dest_vehicle:n:1` drew the dest 0 frame, and `mode-ign-off` with `met_ign:n:1;...;met_ign:n:0` drew the compass). Pages now override prefix values in place (`-replace`), and a check over all 49 page strings finds no repeated key.

## 6. Final regression (fresh default boot r1, 2026-12-21 23:34 – 2026-12-22 00:21)

Stopped c1 with `--stop` (state `stopped`, `podman ps` empty, no `tmp\qemu_slot.lock`), launched `py -3.12 -B firmware_vm.py cluster` from `emulation\linux-hmi`, detached, with only `GR86_SESSION_SEC=3600` set. Ready 23:37, first try. Control dir `tmp\qnx-serial-rpc.70468c597a0d48d596cbb67d19d637d3`; QEMU window "QEMU (GR86 A14 Home (QNX + Linux))" and the "GR86 Digital Cluster" window visible. Foreign QEMU PIDs 11788/24584 untouched.

### 6.1 Checks

| check | result | level |
|---|---|---|
| default compass launch (before any PPS write) | `native-meter.ppm` (window) sha256 `cebf8c1c494eb090`, frame disk `cebf8c1c494eb090` (gen 17 slot 0, nonblack 579), `evidence\r-default.png` opened: red arrow with "– –", no ring, no letters. Equal to the emu-meter-pages reference. The stale-reader fix did not change the window sha here: at gen 17 the window and the live slot hold the same frame; the old reader would also have matched because the first frame is always read. **PASS** | meter |
| root SSH 127.0.0.1:5657 (key `local-data\ssh-pkg-68rg\build\gr86_ssh_key`) | `id -un` = `root`, `naviservice` present (`work\r-ssh.txt`). **PASS** | guest |
| Home | `navigation\state` = home; `evidence\r-hu-home.png` (PrintWindow of the QEMU window, opened): Radio, Media, Phone, Apps, Settings, Maintenance, clock 4:38 AM, OUT TEMP. **PASS** | compositor |
| panel Dealer | `panel\tap` = `DEALER` (atomic rename, panel state `ready` first) -> `navigation\state` = dealer; `r-hu-dealer.png` (opened): "Dealership Mode" with Connection, Function Check, System Information, Vehicle Signal, Diagnostics Recorder. **PASS** | compositor |
| panel Back | `navigation\tap` = `DEALER_EXIT` -> state home; `r-hu-back.png` (opened): Home with six tiles, clock 4:39 AM. **PASS** | compositor |
| unit tests | `emulation\linux-hmi`: `py -3.12 -B -m unittest test_native_meter` -> Ran 4 tests, OK. Staged runtime: `test_serial_rpc_encoding.py` -> `GR86_SERIAL_RPC_ENCODING_OK`; `py_compile` of the persistent probe rc 0. **PASS** | host |
| meter-page.ps1 pages | all 19 meter-page.ps1 pages are ported unchanged in name and frame into cluster-page.ps1 (FEAT-001, b0 shas == emu-meter-pages); run here through `cluster-page.ps1 -All` (6.2) instead of a second pass of meter-page.ps1. **PASS** for the 19 classes (rows marked `mp` below) | meter |
| cluster-page.ps1 -All -Prefix r- | 49 pages, see 6.2. **PASS** for 45 pages on the clean frame; 4 pages (compass-east, audio-usb, audio-aux, phone) only with the 6.3 noise on their last re-shoot, upper content correct. Earlier r- shots of audio-usb, audio-aux and phone (from the first -All pass) are clean and = b0 | meter |
| page cycle -Next x3, -Prev | on c1 (5.5): audio-fm, audio-am, audio-bt, then audio-am. **PASS** | meter |

### 6.2 `cluster-page.ps1 -All -Prefix r-` (23:38-00:00, plus single re-shoots)

`work\r-all.log`; re-shoots `work\r-redo.ps1`/`r-redo2.ps1` (one `-File` per page, then `grab.py` if the shot failed). 10 pages failed the podman frame-disk read in -All (compass-east, audio-fm-92.9, audio-bt, volume-muteoff, audio-aa-meta, volume-icon2, volume-icon6, phone-calling-unknown, phone-incoming-blocked, phone-carplay-incoming) and were re-shot. Every `evidence\r-*.png` listed was opened. `mp` = also a meter-page.ps1 page.

| page | sha256[:16] | = earlier frame | opened result |
|---|---|---|---|
| compass (mp) | bfff45e0039b30f9 | b0 | ring, N/E/S/W, red arrow |
| compass-east (mp) | bed8dea37f000107 | – | E top, red N left, S right, W bottom (= b0 layout); rows below about y=350 RGB noise (6.3) |
| audio-fm (mp) | a24973ac9ab9429b | b0 | "FM 1 / 93.30MHz" |
| audio-fm-dest1 | cb26d06e3c530026 | c1-next1 | "FM 1 93.3MHz" inline (after the in-place override fix) |
| audio-fm-dest2 | d7b45b3d6e3042d0 | c1-m-destveh2 | "FM 93.3" |
| audio-fm-92.9 (mp) | 085a552d3c939b1d | b0 | "FM 1 / 92.90MHz" |
| audio-am (mp) | d3131dc16b544da4 | b0 | "AM" |
| audio-bt (mp) | 58b3495714c55c5f | b0 | BT icon "No Device Connected" (first redo shot was 8e294e94, icon only, leaked btconnectstate 2 -> reset added) |
| audio-usb (mp) | 1d2b8639c4adaef8 (-All) | b0 | USB icon "No Device Connected"; later re-shots ab15eebb / 3e8324c2 noisy (6.3) |
| audio-aux (mp) | 5b42fc3fd05cda68 (-All) | b0 | crossed AUX icon "AUX Disconnected"; re-shot 7bf7974f noisy |
| audio-carplay (mp) | 3effef50751b3349 | b0 | CarPlay icon "No Device Connected" |
| volume (mp) | d7a253d849042ffe | b0 | "13", bar 1/3, note |
| volume-low (mp) | cfb3e49117e8b8f0 | b0 | "0", empty bar |
| volume-high (mp) | 691c7b5de835138d | b0 | "19", bar 1/2 |
| volume-max (mp) | fb6c85a805e0ab8a | b0 | "38", full bar (first -All frame bc40609c differed; the re-shot equals b0) |
| volume-muteoff (mp) | e07fac460098f9b0 | b0 | "Mute OFF" |
| volume-mute (mp) | f527004b01f1dce1 | b0 | "Mute ON" |
| vr (mp) | b45c77e04bb968ac | b0 | "Thinking. Please wait a moment..." |
| vr-listening (mp) | 028744f7cd77292b | b0 | "Please wait a moment..." + speaking face (first -All frame ba2e3b03 differed while the window already showed 028744f7; [I] captured mid-animation) |
| phone (mp) | e7acfaf0ab9b19e0 (-All) | b0 | "Unknown"; re-shot after the reset change 6819a3c5 noisy (upper "Unknown" correct) |
| tbt-stock | c455fd540fd12ed6 | n03 | "mi" only; precondition re-staged `/tmp/naviImage0.png` STAGE_OK cksum 4003443446 size 814 |
| nav-popup | 8ab70883c5266730 | n08 | "mi" only, lower |
| audio-fm-meta | a24973ac9ab9429b | n11 | "FM 1 / 93.30MHz" |
| audio-fm-seeking | ba6b4a614a8b7e46 | n10 | "Seeking..." |
| audio-fm-scanning | feb70c6e5b286fd1 | n13 | "Scanning..." |
| audio-am-seeking | 046e888c9dbb2f73 | n12 | "AM / Seeking..." |
| audio-bt-meta | 8e294e942d1ff563 | n14 | BT icon only |
| audio-usb-meta | f068ebb443a11ce9 | n15 | USB "Not Available" |
| audio-carplay-meta | 7aaefa82347c2b48 | n16 | CarPlay icon only |
| audio-aa-meta | 359d0fbe014b885e | n17 | Android Auto chevron |
| audio-ipod-meta | 379f77059f71ccde | n18 | iPod "Not Available" |
| audio-aux-connected | 6ab168d6305f2d07 | n19 | "AUX Connected" |
| volume-icon2..7 | 3250bc29 / 725b00c7 / 8e96b350 / 05173f9a / e45f6d67 / 3312afe0 | n20-n22 | bell / phone+arrow / phone+waves ("19") / envelope / speech bubble / speaking face |
| phone-calling-unknown | e0ac0af46ab63b15 | n30 | "Calling..." / "Unknown" |
| phone-calling | 2e5843025efa67d0 | n31 | "Calling..." |
| phone-incoming-blocked | ee271e437a67ed6e | n32 | "Incoming Call" / "Blocked" |
| phone-incoming | 29f3ea0406747355 | n33 | "Incoming Call" |
| phone-in-progress | a68714c4271eca8f | n34 | "Call in Progress" |
| phone-carplay-incoming | 7969505450f96b57 | – (n35 29f3ea04) | "Incoming Call" / "Unknown": differs from n35 ([I] depends on the phone state left by the previous page) |
| warning | 934afe1cf263c6dc | c1-g-interrupt131 | red frame + amber triangle |
| mode-ign-off | 76295683fe633e29 | c1-m-ign0 | black (after the override fix; the -All frame was the compass) |
| mode-power-acc | 76295683fe633e29 | c1-m-power1 | black |
| vehicle-mock | bfff45e0039b30f9 | compass | plain compass (mocks not drawn) |
| clear | 59b6dd387cd938c9 | compass-east | returned to the last base page (heading 90 left by compass-east) |

Window sha == frame-disk sha on every non-black shot; on black shots the window keeps the previous drawn slot by design.

### 6.3 Renderer degradation reproduced without TBT [V meter]

- r1: from about 00:10 (session uptime about 36 min), some frames have their lower rows filled with red/blue/green pixel noise while the upper content is correct: `r-compass-east` (noise below y≈350), `r-audio-usb`, `r-audio-aux`, `r-phone` (below y≈235), `r2-audio-usb` at 00:19 (noise from y≈105, text overwritten). Clean frames still came in between (audio-fm-92.9, volume-icon6, audio-fm-dest2, audio-am, audio-bt, audio-carplay at 00:11-00:17).
- c1 ran 23:16-23:47 (under 35 min uptime) with no degradation. b0-4 degraded at about 35 min (4.7).
- [I] So the degradation follows session uptime (about 35-40 min), not the TBT image path: on r1, tbt-stock/nav-popup ran at about 23:48 and the next 25 pages were clean. Cause [GAP] (candidates: frame-disk slot not fully rewritten as MIDDraw slows, GL memory exhaustion in the Mesa 9.1.2 SVGA3D guest). Workaround: keep a capture session under about 30 min of uptime, or restart.
- `r2-compass-east` failed the frame-disk read 3 times and has no PNG.

### 6.4 Emulator state

**Stopped.** r1 was stopped with `--stop` at 00:21 (session.json `stopped`), because its renderer had degraded (6.3). `podman ps` is empty; only foreign QEMU PIDs 11788/24584 are running (untouched). c1 was stopped at 23:47. No git commit or push; HEAD `d908b65`. The source-kit's two pre-existing modified files (`a14_controls.py`, `probe_qnx_vmvga_emmc_es1370_busproxy_persistent.py`, last written 2026-12-20) and the hu-dump originals were not touched.

## 7. Cross-FEAT integration verification (2026-12-22 00:25 – 01:04)

### 7.1 Offline checks (host)

| check | result |
|---|---|
| `emulation\linux-hmi`: `py -3.12 -B -m unittest test_native_meter` | Ran 4 tests, OK. **PASS** |
| staged `tools\graphics`: `py -3.12 -B test_serial_rpc_encoding.py` | `GR86_SERIAL_RPC_ENCODING_OK`. **PASS** |
| staged `tools\graphics`: `py -3.12 -B -m py_compile probe_qnx_vmvga_emmc_es1370_busproxy_persistent.py` | rc 0. **PASS** |
| `cluster-page.ps1 -List` | 49 pages, the same set as 5.9. **PASS** |
| evidence.md cross-references | every cited `evidence\*.png` and `work\*` artifact exists (`r2-compass-east` has no PNG, as stated in 6.3) |

Pre-flight: no staged QEMU (only foreign PIDs 11788/24584, untouched), `podman ps` empty, no `tmp\qemu_slot.lock`.

### 7.2 Boot x1 (`qnx-serial-rpc.a145414f5d304dd2b0a36cca4eb2f4f1`): guest lost /pps [GAP]

- Launched 00:26 detached (`GR86_SESSION_SEC=3600`, no `-Headless`), ready 00:29 first try. `cluster-page.ps1 -All -Prefix x-` (`work\x-all-x1.log`) drew compass, compass-east (frame-disk slot black at gen 38 while the window held the correct 59b6dd38 frame), audio-fm, dest1, dest2, 92.9, am and bt correctly [V meter].
- From audio-usb on, every write failed with `sh: cannot create /pps/pps_meter: No such file or directory` and every field read-back was empty, so the following x1 shots all repeat the BT frame 58b34957 (opened). x1 shots were overwritten by x2.
- [V guest] QNX serial log (`tmp\qnx-linux-vmvga-runs\qnx-linux-vmvga._rgtyh99\...\serial.log`): `GR86_TRACE_PATH` shows `/pps` and `/dev/mqueue` errno 0 at t=129 s and errno 2 (ENOENT) at t=316 s, with `/data` and `/dev/MeterCom` errno 3. Guest free RAM rose by about 15 MB between t=313 and t=321 (1,449,656 -> 1,465,024 KiB), so [I] the PPS and mqueue resource managers exited. Later a `Memory fault` of the `gr86-late-servi...` adapter script was logged. The session then stopped (`host-qmp-quit`, session.json `stopped` 00:37:53). Writes before t=316 were ordinary `echo ... >> /pps/pps_meter` appends, the same as on every earlier boot. Cause [GAP]; not reproduced on x2.
- **Switcher seam fixed:** `cluster-page.ps1` gave no sign that the write had failed and shot the previous page. `Set-Page` now prints `WARNING: meter-set for '<page>' failed (rc N); a shot shows the previous page` when `gr86_serial_rpc.py` exits non-zero. Pages, items and the success path are unchanged.

### 7.3 Boot x2 (`qnx-serial-rpc.52e1cd8dfbde40249605ea9ad8d9d205`): `cluster-page.ps1 -All -Prefix x-`

Launched 00:39 the same way, ready 00:44 first try. `-All` ran 00:44-01:01 (`work\x-all.log`), at guest uptime of about 4 to 21 min, so it finished before the 35-min degradation window. tbt-stock's precondition re-staged `/tmp/naviImage0.png` (STAGE_OK cksum 4003443446 size 814). Four pages failed the podman frame-disk read 3x (audio-am-seeking, audio-aux-connected, volume-icon3, volume-icon6) and were re-shot singly (`work\x-redo.ps1`, `work\x-redo.log`). One write (`phone-calling-unknown`) raised the new warning because the host hit `PermissionError` reading the RPC response JSON. The PPS write itself landed, and the frame equals n30. Comparison: `work\x-compare.ps1` against `work\x-expected.json` (r1/b0/n/c1 reference shas). **Every `evidence\x-*.png` was opened.**

| result | pages |
|---|---|
| sha == reference (48) | compass, compass-east, audio-fm, audio-fm-dest1/-dest2/-92.9, audio-am, audio-bt, audio-usb, audio-aux, audio-carplay, volume, volume-low/-high/-max/-muteoff/-mute, vr, vr-listening, phone, tbt-stock ("mi"), nav-popup ("mi" lower), audio-fm-meta/-seeking/-scanning, audio-am-seeking, audio-bt/-usb/-carplay/-aa/-ipod-meta, audio-aux-connected, volume-icon2..7, phone-calling-unknown, phone-calling, phone-incoming-blocked, phone-incoming, phone-in-progress, phone-carplay-incoming (7969505450f96b57 = r1), warning (934afe1c), mode-ign-off and mode-power-acc (black), vehicle-mock (= compass) |
| state-dependent (1) | `clear` -> bfff45e0 (compass at heading 0). `clear` returns to the last base page; on x2 that is vehicle-mock (compass, heading 0), on r1 it was 59b6dd38. Correct in both runs [V meter] |

- Window sha == frame-disk sha on every non-black shot; on the two black mode pages the window keeps the previous drawn slot by design (2, RendererFramesTest).
- No renderer noise (6.3) on any x2 frame.
- Emulator state: x2 **stopped** with `--stop` at 01:03 (session.json `stopped`); `podman ps` empty; only foreign QEMU PIDs 11788/24584 remain (untouched). No git commit or push by this task. HEAD is now `38ac7ea` (Michael Roller, 12-22 00:33, `investigate-sapconfig-mib-gate` + `wireless-carplay`, another workstream; it touches none of this task's files). source-kit and hu-dump originals untouched.

### 7.4 Seams checked between FEATs

- Corrections kept with their claims: 1.1 (D_METMID_RECV caller -> 5.5), 1.3 (TBT1 map_mode/simple_mode -> 4.2; WARNING scene -> 5.1), 2 (19 -> 49 pages), 4.7 (switcher check of the new pages and the degradation cause -> 6.2/6.3).
- Master table rows were added for brightness/day-night, the steering-switch wire format, the car comparison, the GAP list and regression, so each PROOF-OF-DONE item has a row: BASIC, TBT/nav, every AUDIO source with metadata (FM, AM, BT, USB, AUX, CarPlay, AA, iPod), gauges/RPM/speed/gear, temps, TPMS, trip/fuel/odo, telltales, EyeSight/DMS, warnings, mode/brightness, popups (volume, VR, phone, nav 132), switch findings, car comparison, GAP list and regression.

## Master table

| page/element | PPS fields+values | MET id/SEND_* | MIDDraw reader | provenance | check level | screenshot | status |
|---|---|---|---|---|---|---|---|
| TBT1 distance unit | base_type 7, navi_condition 2, guide_state 3/4, update 1, dist_unit 1 | 43 REPLY_GET_NEXT_GUIDANCE_INFO [I] | 0x15eddf / 0x15f104 | [V local] | meter | n03-tbt-stock | [V] "mi" only |
| TBT1 arrow / map / distance / road | + icon 1, imagepath /tmp/naviImage0-2.png, distance, names | 43, 76 SOCKET_SEND_NAVI_IMAGE_UPDATE [I] | 0x15eef5, 0x15ef04, 0x164809 texid 3 | [V local] + [community-Turbo] path naming | meter | n01..n07 | [GAP] |
| TBT1 AA / CP path C | aa_/cp_navi_* (4.3) | 44 / 45 [I] | 0x15f4f4 | [V local] | meter | n04, n05 | [GAP] black |
| Nav interrupt 132 | interrupt 132 + navi_* | – | 0x1570bc | [V local] | meter | n08-nav-popup | [V] "mi" only; arrow [GAP] |
| AUDIO FM seeking/scanning | fmradiostatus 2/3 | – | 0x15b345 / 0x15b43d | [V local], car RStatus [physical device] | meter | n10, n13 | [V] |
| AUDIO AM seeking | amradiostatus 2 | – | 0x15ade1 / 0x15ae85 | [V local] | meter | n12 | [V] |
| AUDIO BT / CarPlay / AA connected | 4.4 | – | 0x159c9d / 0x15bbe1 / 0x15ba0d | [V local] | meter | n14, n16, n17 | [V] icon; text [GAP] |
| AUDIO USB / iPod | 4.4 | – | 0x15a6dd / 0x1599dd | [V local] | meter | n15, n18 | [V] "Not Available"; text [GAP] |
| AUDIO AUX connected | auxconnectstate 2 | – | 0x159f6d / 0x159fbd | [V local] | meter | n19 | [V] |
| AUDIO track/station text | stationnameradio, songnameradio, tracktitle*, artistname* | – | not located | mock [I] | meter | n10-n18 | [GAP] |
| Volume popup icon kinds | volume_icon 2..7, mute 2 | – | 0x157dc7 | [V local], car IconKind 1 [physical device] | meter | n20-n22 | [V] |
| Phone call states | telcallStatus 2..5, telcallerdisplay 0..4 | – | 0x15765f / 0x1576e1 / 0x15771d | [V local] | meter | n30-n34 | [V] |
| Phone CarPlay | phonestatus 2, carplaytelcallstatus 4 | – | 0x15765f / 0x157763 | [V local] | meter | n35 | [V] |
| Phone caller name/number | telfirstname, tellastname, telphonenumber | – | strings ctx+0xba8.. | mock [I] | meter | n30-n34 | [GAP] |
| BASIC compass heading | base_type 6, navi_condition 2, navi_vehicle_direction 0/90, positon_valid 1 | 18 SEND_CURRENT_VEHICLE_POSITION [I] | BASIC 0x15e724 (navi_condition cmp 2) | [V local] | meter | b0-compass, b0-compass-east, r-compass | [V] |
| BASIC default launch | none (naviservice publishes navi_condition 4) | 13 SEND_NAVIGATION_CONDITION [I] | 0x15e724 | [V local] | meter | r-default | [V] arrow + "– –", no ring (cebf8c1c) |
| AUDIO FM frequency | audiosource 16405, fmfrequency 93300/92900 | 49 SEND_FM_FREQUENCY [I] | 0x15b345 | [V local], car 93300 [physical device] | meter | b0-audio-fm, b0-audio-fm-92.9 | [V] "93.30MHz" |
| AUDIO FM region layout | dest_vehicle 0/1/2/3 | – | not located (offset < 0x100 unscanned) | [V local] | meter | c1-m-destveh0/2/3, c1-next1 | [V] 3 layouts |
| AUDIO AM | 16406, amfrequency 1010 | 46 SEND_AM_FREQUENCY [I] | 0x15ade1 | [V local] | meter | b0-audio-am | [V] "AM"; frequency [GAP] |
| AUDIO BT / USB / AUX / CarPlay idle | 16393 / 16388 / 16395 / 16420 | – | 0x159c9d / 0x15a6dd / 0x159f6d / 0x15bbe1 | [V local] | meter | b0-audio-bt/usb/aux/carplay | [V] "No Device Connected" / "AUX Disconnected" |
| Volume level / mute | interrupt 130, volume_value 0/13/19/38, volume_mute 0/1/2 | 87 SEND_VOLUME_DISPLAY [I] | 0x157dc7 (cmp 0x26) | [V local], car Index 13/OnsKind 2 [physical device] | meter | b0-volume* | [V] |
| VR popup | interrupt 129, vr_change_icon 1/2 | 77 SEND_VR_DISPLAY / 78 SEND_VR_CHANGE_ICON [I] | 0x157c55 | [V local] | meter | b0-vr, b0-vr-listening | [V] |
| Phone popup base | interrupt 128, phonestatus 1, telby 1 | 66 SEND_TELEPHONESERVICE_CALL_STATUS [I] | 0x15765f | [V local] | meter | b0-phone | [V] "Unknown" |
| WARNING scene (generic) | interrupt_id any id not in 128/129/130/132 (131, 200) | – | fallback row 0x2ffa1c0, scene 10, draw 0 | [V local] | meter | c1-g-interrupt131(-nowarn), c1-g-interrupt200, r-warning | [V] red frame + amber triangle |
| Warning bits | warn_interdsp00_07 / 08_15 1, 255 | 25 SEND_DRUFLAWARNINFO etc. [I] | none | [V local] | meter | c1-g-warn-bit0, c1-g-warn-all | [GAP] no change |
| Speed / gear / RPM / shift | dmspd_val 65, sft_disp 3, gsi_*, tachorev_val 3000, tt_revredzone_sts 1 | – | none (whole-binary scan) | [community-Turbo] CAN 0x139/0x040 mocks | meter | c1-g-gauges | [GAP] meter ECU |
| Trip / odo / fuel / temps | odo 12345, trip 123, rng 280, instcnsp 30, aven 28/27, fuelseg 8, tempseg 4, temp_icon 1, otemp 1 | – | none | [community-Turbo] 0x68D + [I] | meter | c1-g-trip | [GAP] meter ECU |
| TPMS | tpms_sup 1, pressures 35/35/34/36, unit 0, colours 1/3 | – | none | [community-Turbo] EN_SetTpms/EN_ColorTire | meter | c1-g-tpms | [GAP] |
| Telltales | all 53 tt_* = 1 | – | none | [V local] | meter | c1-g-telltales | [GAP] meter ECU |
| EyeSight / DMS | eyesight_*, eye_* (16 fields), dms_* | 88, 89, 91-93 SEND_DMS_INFO_* [I] | scenes 2/3 never loaded | [V local] | meter | c1-g-eyesight | [GAP] |
| Ignition / power mode | met_ign 0, powermode_type 1/2 | – | not located | [V local] | meter | c1-m-ign0, c1-m-power1/2, r-mode-ign-off, r-mode-power-acc | [V] black |
| screen_status / map / simple / transparency / ilm / units / lang / time | 5.4 | – | none or scene-struct collisions | [V local] | meter | c1-m-misc, c1-m-simple3, c1-m-screen0 | [GAP] no change |
| display_num | 1/2 with volume popup | – | 0x156bd9 cmp 2 | [V local] | meter | c1-m-display1/2-volume | [GAP] no change on volume |
| MID page navigation | -Next/-Prev over base pages | ids 1-4 HU->meter settings [I] | – | [V local] | meter | c1-cyc-next1..3, c1-cyc-prev1 | [V] PPS stand-in; switch path [GAP] |
| Brightness / day-night | ilm_aidm 0/1, transparency_type 0/1, screen_status 0/1 | – | none located | [V local] | meter | c1-m-misc, c1-m-screen0 | [GAP] no field changes the frame (5.4) |
| Steering-switch wire format | – (UART -> CANMiddle -> MeterCore devctl 0xc0080602) | D_METMID_RECV 0x10d636, 400-B payload | – | [V static], car counters [physical device], [community-68RG] | physical (counters only) | – | [GAP] (5.5) |
| Car-capture comparison | volume Index/IconKind/OnsKind, ModeID 0x4015, FmFrequency 93300, empty StationName/SongTitle | – | – | [physical device] vs [V meter] | meter + physical (HU log) | b0-volume, b0-audio-fm, n10 | [V] field values; car cluster not photographed (5.7) |
| GAP list | 5.8 (13 items) | – | – | – | – | – | see 5.8 |
| Regression | default compass, root SSH, Home/Dealer/Back, unit tests, every page | – | – | [V local] | guest / compositor / meter / host | r-*, x-* | [V] PASS (6.1, 7) |
