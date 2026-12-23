# Implementation Plan: emu-cluster-1to1 (Stage 1, cluster 1:1)

Repo: `D:\Downloads\Kiro WorkSpaces\Toyobaru-Open-Headunit` (work in place, no worktree). NO git commits or pushes in any repo. Never touch `local-data\hu-dump-2026-12-20\` originals. Emulator only (QNX serial RPC + `127.0.0.1:5657`); never 192.168.3.55. Podman only. Never `-Headless`. Never touch foreign QEMU PIDs 11788/24584.

FEAT artifacts for the decomposed workflow: `.agents\tasks\emu-cluster-1to1\task-cluster-1to1\` (`task.json`, `context.json`, `features\FEAT-001..003.json`). This file is the same plan in one list and is the fallback if the tail is not replaced.

Tags used in every output: `[V]` read/observed, `[I]` inferred, `[GAP]` unresolved; check level guest / compositor / meter / physical; provenance `[community-Turbo]`, `[community-68RG]`, `[V local]`, `[physical device]`.

## Grounding found during planning (do not re-derive)

- **TBT1 black, likely cause [I, V static]:** TBT1 draw `0x15f855` skips everything unless the TBT1 scene ref (`0x163880(8)`) has `+0x24 == 1`. That flag is set only by the scene loader `0x163d12` (write at `0x163ec5`). The init routine calls it for scenes 10 WARNING, 5 INFORM, 1 BASIC, 8 TBT1, 0 AUDIO and 11 DIAG only (calls at `0x163b4a..0x163b8b`). So DMS(2), EYESIGHT(3), IND(4), SET(7) and TOP(9) are never loaded [V static], and TBT1 is loaded. The TBT1 paths then load images from the `navi_imagepath` string (`ctx+0x4c0` = `0x39e1200` = PPS `navi_imagepath`) into texid 1/3 (stock path A `0x15eddf`) or texid 3 (AA/CP path C `0x15f4f4`) [community-Turbo round 5/6, offsets match local `pps_table.json`]. No staged image means nothing to draw, which fits the all-black frames. Next experiment: stage a decodable PNG in QNX and set `navi_imagepath`.
- **Binary staging into QNX exists:** `probe_qnx_vmvga_emmc_es1370_serialrpc.py` has `base64_echo_commands(data, file)` + `posix_cksum(data)`, and the guest has `/dev/shmem/loaderfat/adapter/uudecode` (line ~270/325). `gr86_serial_rpc.py --command "<one line ≤4096>"` runs a QNX shell line.
- **Local field vocabulary:** `emu-meter-pages\work\pps_table.json` (401 entries `[entry_vaddr, name, type, str_dst, int_dst]`; main struct 0x39e0d40). It has `tt_*` (49), `eye_*`/`eyesight_*`, `tpms_*`, `tempseg_val`, `temp_icon`, `fuelseg_val`, `odo_val`, `trip_val`, `rng_val`, `dmspd_val`, `speed_limit*`, `gsi_up/down/sup`, `sft_disp`, `manual_sw_sts`, `mission_type`, `ilm_aidm`, `transparency_type`, `warn_interdsp00_07/08_15`, per-source `tracktitle*/artistname*/...valid`, `telcallStatus`/`telcallerdisplay`/`tellabel` (camelCase). It has NO tach/RPM, analog speed or gear-position field (only `tt_revredzone_sts`, `gsi_*`, `sft_disp`, `manual_sw_sts`, `dmspd_val`). Tach/speed needles are probably drawn by the meter ECU, not by HU MIDDraw [I]. Record that as a GAP unless the reader scan shows otherwise.
- **Local MeterCore** `local-data\firmware\us\a14\extracted\qnx_fs\early\usr\bin\MeterCore` is 189,736 B, the same size as the community `MeterCore_g86.bin`. The dispatch table at `0x327760` can be reproduced locally. MeterCore strings include `D_METMID_RECV ret=%d` (a meter→HU receive path), `SEND_ISS_SW/VDC_SW/XMODE_SW`, `manual_sw_sts`, `mud_sand_sw_sts`, `snow_dirt_sw_sts`, `x_sw_accept_state`, `trip_disp_type_select_ab`. `CANMID_UART` has no switch strings. `MeterService` has `Iss/Vdc/XMode switch ON/OFF(%d)`.
- **Stale reader:** `emulation\linux-hmi\native_meter.py` `RendererFrames.read()` re-reads only when `slot != self.slot or generation != self.generation + 1`.
- **Staged-runtime grammar:** `local-data\emulation\paired-a14\runtime\tools\graphics\probe_qnx_vmvga_emmc_es1370_busproxy_persistent.py` lines ~242–256. `meter_fields` uses `[a-z][a-z0-9_]*`; `meter_set` uses `[a-z][a-z0-9_]*:(?:n:-?[0-9]+|s:/?[A-Za-z0-9._/-]*)`. The same item regex appears again at ~1008 for `GR86_METER_EXTRA_PPS`.
- **68RG** `headunit-emu/` is the upstream of the local `emulation\paired-a14\source-kit` (same AGENTS.md, VIRTUAL.md, `tools/graphics/stock_boot_adapter/{qemu_uartmid.py,uartmid_peer.py,CANMID_UART}`). It has no cluster/MET docs. Its README says the commercial product can "draw to 480x272 canvas" on the cluster [community-68RG]. `qemu_uartmid.py` models only the 5aee EXFM/PRCM boot frames, not MID switches.

## Ordered items

- [ ] 1. **Scaffold the Stage-1 task folder and capture tooling.** Create `evidence\` and `work\`. Copy `grab.py`, `slotdump.py`, `ppm2png.py` and `drive_rpc.py` from `emu-meter-pages\work\` into `emu-cluster-1to1\work\`. The relative paths resolve unchanged: `grab.py` writes to `work.parent/"evidence"`, and `drive_rpc.py` uses `parents[4]` = repo. Extend `drive_rpc.FIELDS` with the fields the later items read back.
      Files: `.agents\tasks\emu-cluster-1to1\work\{grab,slotdump,ppm2png,drive_rpc}.py`
      Verify: `py -3.12 -B -c "import ast,sys;[ast.parse(open(f).read()) for f in sys.argv[1:]]" work\grab.py work\drive_rpc.py work\slotdump.py work\ppm2png.py` exits 0.

- [ ] 2. **Harvest the community data as reference snapshots.** Write `work\community\turbo-cluster.md` with a digest of the 114-row MET table, the drawing-surfaces vocabulary, the nav chain, the CAN decodes and the vm-emulation notes. Write `work\community\68rg.md` with the README facts and the `headunit-emu` tree mapping. Record URLs, fetch date and tree SHAs (Turbo `334f243f…`, 68RG `d8004fc1…`). These are data only: never execute their scripts and never add remotes.
      Files: `work\community\turbo-cluster.md`, `work\community\68rg.md`
      Verify: both files exist with provenance headers. Each row carries `[community-Turbo]` or `[community-68RG]`.

- [ ] 3. **Reproduce and reconcile the MET table locally (static, archive level).** Use the `.kiro\.venv` python (pyelftools + capstone). Dump local MeterCore `0x327760` (16-B `{int id; pad; handler*}` until id 0x7a) to `work\met_dispatch.json` and diff it against the community table. Map the name lookup chain (`SEND_*` strings), and xref `D_METMID_RECV` plus the `SEND_CSTM_UNIT/XMODE_SW/ISS_SW/VDC_SW` (ids 1–4) handling. Extract MeterCore's PPS encode field strings and diff them with the MIDDraw 401 names into `work\field_reconcile.json` (in both / MeterCore only / MIDDraw only). Script: `work\metcore.py`.
      Files: `work\metcore.py`, `work\met_dispatch.json`, `work\field_reconcile.json`
      Verify: `& "D:\Downloads\Kiro WorkSpaces\.kiro\.venv\Scripts\python.exe" work\metcore.py` prints 110 table entries with ids 5..117, sentinel 0x7a. Every row matching the community table is tagged `[V local]` and mismatches are listed.

- [ ] 4. **MIDDraw field→reader→scene map (static).** Extend the `emu-meter-pages\work\xref.py` approach in a new `work\readers.py`: reuse `emu-meter-pages\work\ins.json`, take RIP-relative hits on each field's int/str dst, and take `[reg+disp]` hits where `disp == dst − 0x39e0d40`. Report the latter only inside the known draw functions: AUDIO 0x15cb08, BASIC 0x15e724, TBT1 0x15f855/0x15eddf/0x15f4f4, INFORM 0x15765f/0x157c55/0x157dc7/0x1570bc, DIAG 0x15683c, and the WARNING scene caller found from the `0x163880(10)` callers. Output: `work\field_readers.json`, `{field: [{fn, scene, addr, cmp_values}]}`. Record the scene-load finding (`0x163b4a..0x163b8b`, loader `0x163d12`, flag write `0x163ec5`). For each AUDIO source handler (switch 0x15cb74–0x15ccbb), list the metadata/valid/size fields it compares and with what constant.
      Files: `work\readers.py`, `work\field_readers.json`
      Verify: `readers.py` runs. Its output re-finds the known readers (navi_condition cmp 2 in BASIC, volume_value cmp 0x26, aa_navi_guide_status at 0x15f95c) as a self-check.

- [ ] 5. **Fix the stale cluster-window reader (low risk) and add a unit test.** In `RendererFrames.read()`, run the candidate-slot read on every new generation: drop the `if slot != self.slot or generation != self.generation + 1:` condition and keep the body. Add a `RendererFramesTest` to `test_native_meter.py` using an in-memory disk (`io.BytesIO`). It writes gen1/slot0 frame A, then gen2/slot0 frame B, and asserts that the second read returns B. It also asserts the existing black-buffer fallback: with the current slot black and the other slot drawn, the read returns the drawn one.
      Files: `emulation\linux-hmi\native_meter.py`, `emulation\linux-hmi\test_native_meter.py`
      Verify: `py -3.12 -B -m unittest test_native_meter` from `emulation\linux-hmi` → 3+ tests OK. Before the change, 2 tests pass, confirmed during planning.

- [ ] 6. **Widen the staged-runtime PPS grammar minimally and add file staging.** In the staged runtime probe only (git-ignored; leave `source-kit` alone):
      - `meter_fields` name list: `[A-Za-z][A-Za-z0-9_]*`.
      - `meter_set` item: `[A-Za-z][A-Za-z0-9_]*:(?:n:-?[0-9]+|s:/?[A-Za-z0-9 ._/-]*)` (camelCase names, and space in string values for road and station names; still no `'`, `\`, `;`, newline).
      - Apply the same change to the `GR86_METER_EXTRA_PPS` regex for consistency.
      Add host helper `work\stage_file.py <local> <qnx-path>`. It imports `base64_echo_commands` and `posix_cksum` from the staged `probe_qnx_vmvga_emmc_es1370_serialrpc.py`, sends each batch via `gr86_serial_rpc.py --command`, then runs `/dev/shmem/loaderfat/adapter/uudecode -o <qnx-path> <b64>; cksum <qnx-path>` and compares the result. Fallback if uudecode is absent: chunked `printf` octal appends. QNX target paths must match `/tmp/[A-Za-z0-9._-]+`.
      Files: `local-data\emulation\paired-a14\runtime\tools\graphics\probe_qnx_vmvga_emmc_es1370_busproxy_persistent.py`, `work\stage_file.py`
      Verify: `py -3.12 -B test_serial_rpc_encoding.py` prints `GR86_SERIAL_RPC_ENCODING_OK`, and `py -3.12 -B -m py_compile probe_qnx_vmvga_emmc_es1370_busproxy_persistent.py` (both from the staged `tools\graphics`) exits 0. The live check runs in item 8.

- [ ] 7. **Create the superseding switcher `cluster-page.ps1`.** Port every `meter-page.ps1` page unchanged, with the same param style and ordered hashtable, the same control-dir discovery and the interrupt 0→N edge rule. Add `-Shot <name>` (via `work\grab.py`), `-All [-Prefix]` (cycle every page with a shot each, for regression), and `-Next/-Prev` (page-cycle over a `$cycle` list with state in `work\page-cycle.json`). That emulates MID page navigation at PPS level until a real switch path is found. Leave `meter-page.ps1` untouched; it stays a regression target.
      Files: `.agents\tasks\emu-cluster-1to1\cluster-page.ps1`
      Verify: `powershell -NoProfile -File cluster-page.ps1 -List` lists the ported pages without an emulator running.

- [ ] 8. **Boot and baseline (first emulator run).** Pre-flight: no staged-runtime `qemu-system-x86_64.exe`, `wsl podman ps` empty, and handle a stale `tmp\qemu_slot.lock` per the brief. Launch `$env:GR86_SESSION_SEC=3600; py -3.12 -B firmware_vm.py cluster` from `emulation\linux-hmi`, detached, and poll for `session.json` state `ready` (retry the early-QNX hang up to 4x). Then:
      - Run `cluster-page.ps1 -All -Prefix b0-` and open every PNG.
      - Confirm the stale-reader fix: the window `native-meter.ppm` sha equals the frame-disk sha after each page.
      - Confirm the widened grammar: `--meter-set "telcallStatus:n:1"` → `METER_SET_OK`, and `--probe-meter-fields "telcallStatus"` reads it back.
      - Confirm file staging: `stage_file.py` a 1-KB test file to `/tmp/gr86-stage-test.bin` with a matching cksum.
      Files: `evidence\b0-*.png`, `evidence.md`
      Verify: all ported pages render with the same classes as emu-meter-pages (compass sha `bfff45e0…`, FM 89.90 `c42de825…`). Window and frame-disk agree.

- [ ] 9. **TBT1 / navigation page.** Needs items 4, 6 and 8.
      (a) Generate realistic mock PNGs on the host with Pillow (`.kiro\.venv`): a right-turn arrow 256x256 and a simple road-map tile at 1024x1024 or 512x512 (dark background, road lines, position chevron). Save them to `work\nav\`. Stage them with `stage_file.py` to `/tmp/naviImage0.png` and `/tmp/naviImage1.png`. Also try the existing `/etc/images/startup_image.png` as a no-staging control.
      (b) Drive stock path A: `base_type 7; navi_condition 2; navi_guide_state 1; navi_guide_icon 1; navi_guide_type 1; navi_road_shield_icon 1; navi_update_flag 1; navi_dist_unit 1; navi_distance:s:0.3; navi_road_name:s:Main St; navi_imagepath:s:/tmp/naviImage0.png`. Toggle `navi_update_flag` 0→1 so the strcmp cache reloads.
      (c) Drive the AA path C: `aa_navi_guide_status 1; aa_navi_connection_state 1; aa_navi_guide_update_flag 1; aa_navi_guide_next_turn_info_icon_flag 1; ..._distance:s:500; ..._distance_unit 1; ..._road_name:s:Main St` + `navi_imagepath`.
      (d) Drive the CP path: `cp_navi_guide_status 1; cp_navi_connection_state 1` + the cp set.
      (e) Re-test nav interrupt 132 with the image staged and `dest 0/1`.
      Use `--probe-meter` and the QNX slog/console for `RMreference_get_texture_by_number NULL`/`RMtexture_get_bitmap NULL`. Open every shot. Add the pages that render to `cluster-page.ps1` (`tbt-stock`, `tbt-aa`, `tbt-cp`, `nav-popup`). If TBT1 stays black after image + fields, record the precise [GAP] with the fields tried, the loader evidence and the log lines.
      Files: `work\nav\*.png`, `work\navgen.py`, `cluster-page.ps1`, `evidence\n*-*.png`, `evidence.md`
      Verify: an opened screenshot shows non-black TBT content (frame-disk nonblack_px > 0, distinct sha), or the GAP is written with evidence.

- [ ] 10. **AUDIO metadata per source.** Needs items 4, 6 and 8. Use item 4's per-handler field list and set the valid/size/state gates plus realistic mock text:
      - FM: `stationnameradio`/`songnameradio` + `radiostationnamesize`/`radiosongnamesize` = byte length, `fmhdradioon`/`hdfmsettingstatus`/`fmradiostatus` per the cmp constants. The car showed `FMInfo HdRadio(1) Mode(2) RStatus(2) Select(1)` [physical device].
      - AM, BT (`btconnectstate`, `btatracktitlevalid`, `tracktitlebta`, `artistnamebta`, `btaplaystate`), USB (`usbconnectstate`, `usbdevicestate`, `usbaudiotrackvalid`, `tracknameusbaudio`, `artistnameusbaudio`), CarPlay (`carplayconnectstate`, `carplaytitlenamevalid`, `tracktitlecarplay`, `artistnamecarplay`), AUX (`auxconnectstate`), plus Android Auto (0x4023) and iPod (0x4006) if their handlers draw.
      Mock text (no apostrophes): station `KQED`, song `Hotel California`, artist `Eagles`. Add pages `audio-<src>-meta`. Compare the FM page to CAPTURE-RESULTS field-level (93300 → 93.3 MHz; StationName/SongTitle empty on the car).
      Files: `cluster-page.ps1`, `evidence\a*-*.png`, `evidence.md`
      Verify: each source has an opened shot with metadata text, or a per-source GAP naming the gate that blocked it.

- [ ] 11. **Popups enrichment.** Volume: sweep `volume_mute` 2 with `volume_value` 0/13/19/38 and `volume_icon` 1..7. The car sent Index 13, IconKind 1, OnsKind 2 [physical device]. Check whether a level number/bar appears and record it. Phone: with camelCase now settable, drive `telcallStatus`, `tellabel` and `telcallerdisplay` (per the 0x15765f cmps from item 4) with `telfirstname:s:Alex; tellastname:s:Smith; telphonenumber:s:5551234`, and the `carplaytel*` set. VR: keep 1/2. Add the pages that work.
      Files: `cluster-page.ps1`, `evidence\i*-*.png`, `evidence.md`
      Verify: opened shots. The phone popup shows a caller name, or a GAP names the missing gate.

- [ ] 12. **Vehicle data, gauges and status (per page, sweep-and-observe).** Use item 4's readers. Drive only fields MIDDraw actually reads; fields with no reader get a static [GAP] row and no emulator run. Realistic mocks:
      - Speed `dmspd_val` 0/35/65 (CAN 0x139 [community-Turbo E]). Odo `odo_val` 12345 (0x68D km×10).
      - `trip_val` 123, `trip_disp_type_select_ab` 0/1, `rng_val` 280, `instcnsp_val`, `aven_tripa_val`/`avsp_tripa_val`, `fuelseg_val` 0..max.
      - `tempseg_val`/`temp_icon`, `otemp_disp_sts`.
      - TPMS: `tpms_fl/fr/rl/rr_va` 35/35/34/36, with `tpms_sup 1`, `tpmsdisp_sup`, `tpms_state`, `tpms_unit` (PSI/KPA enum index [I]) and `tpms_*_color` (EN_ColorTire NONE..YELLOW_FLASH [community-Turbo]).
      - `speed_limit` 65 + `speed_limit_icon_type`, `gsi_up/down` with `gsi_sup 1`, `sft_disp`/`manual_sw_sts` for gear, `tt_revredzone_sts` (bench rev threshold 6000, accepted range 2000–7400 [community-Turbo]).
      - RPM: no PPS field. Record the CAN 0x040 bytes 2–3 LE mask 0x3fff decode as the mock source, and file a [GAP] unless a reader is found.
      - `tt_*` telltales one at a time (1, then 2 if cmp shows it), `eye_*`/`eyesight_*` with `eyesight_sup 1`, `warn_interdsp00_07`/`08_15` bits (WARNING scene 10 is loaded), DMS fields.
      - Mode/brightness: `map_mode`, `simple_mode` 2/3, `screen_status` 0/1, `transparency_type`, `ilm_aidm`, `display_num 2`, `midnew`, `cstm_metunit` 0..3 (CSTM_UNIT KML/LKM/USA/ENG), `cstm_lang`, `datetime_*`, `dest`/`dest_vehicle`.
      Shoot and open each change. Add every page that renders visibly to `cluster-page.ps1` (`gauges-*`, `tpms`, `temps`, `trip`, `telltale-*`, `eyesight-*`, `warning-*`, `mode-*`). Items in never-loaded scenes (EYESIGHT/IND/DMS/TOP/SET) get the static scene-load [GAP] plus one confirming negative shot.
      Files: `cluster-page.ps1`, `evidence\v*-*.png`, `evidence.md`
      Verify: every master-table row has an opened shot or a [GAP] with static and/or negative-shot evidence.

- [ ] 13. **Switch / MID navigation findings and page-cycle.** From items 3 and 4:
      - Write up what ids 1–4 carry: HU→meter switch *settings*, ISS/VDC/XMODE ON/OFF, CSTM_UNIT.
      - Write up what `D_METMID_RECV` does in MeterCore. Decompile the caller and look for a PPS field or `SEND_*` it emits, for example a page/display request back to MIDDraw.
      - Record that `CANMID_UART`/`devc-uartmid` hold no switch strings and that the 2026-12-21 car capture saw only CANMiddle counters advance [physical device].
      - Record that 68RG `qemu_uartmid.py` models only EXFM boot frames [community-68RG].
      If a PPS-level page selector exists (base_type/interrupt/display_num), map up/down/left/right/select/back to `cluster-page.ps1 -Next/-Prev/...` and verify by a shot sequence. Otherwise write the precise [GAP]: real switch frames ride UART→CANMiddle on QNX, with no decoded wire format, no emulator peer, and no on-car capture at raised DLT level. Write a "Control-panel Steering Wheel section (for Stage 2)" note with the six buttons and the exact command each should invoke today.
      Files: `cluster-page.ps1`, `evidence.md`
      Verify: `cluster-page.ps1 -Next` (x3) then `-Prev` produce opened shots in cycle order, and the findings section is present with tags.

- [ ] 14. **Compile evidence, car comparison, GAP list and final regression.** In `evidence.md`, finish:
      - the master table: page/element | fields/ids/values | MET id/SEND_* | MIDDraw reader | provenance | check level | screenshot;
      - the car-capture comparison (volume Index→volume_value, FM ModeID 0x4015 + 93300, empty StationName/SongTitle) at field level;
      - the hardware-bound [GAP] list.
      Final regression on a fresh default boot (no env overrides except `GR86_SESSION_SEC`):
      - default compass launch;
      - `meter-page.ps1` every page and `cluster-page.ps1 -All`, all shots opened;
      - root SSH 127.0.0.1:5657 `id -un`;
      - Home/Dealer/Back as in emu-meter-pages step 5;
      - `py -3.12 -B -m unittest test_native_meter`;
      - `test_serial_rpc_encoding.py`.
      State whether the emulator is left running (control dir, auto-stop time) or stopped with `--stop`.
      Files: `evidence.md`
      Verify: every regression check is recorded PASS/FAIL with level. `git status` shows no commits (HEAD still `d0a6d22` unless the user committed).

## Digest

- `emulation\linux-hmi\native_meter.py`, `class RendererFrames.read(self)`. Block: `if generation == self.generation: return ...` then `if slot != self.slot or generation != self.generation + 1:` → candidate loop `for candidate in (slot, slot ^ 1)` → RGB flip → `self.frame = NATIVE_HEADER + rgb`, then `self.generation, self.slot, self.updated = ...`. Covered by `test_native_meter.py` (2 tests today: `test_monitor_disconnect_is_normal_only_after_session_stop`, `test_only_complete_meter_frames_are_published`; neither covers RendererFrames). Verified: `py -3.12 -B -m unittest test_native_meter` → `Ran 2 tests ... OK`. The file is already `M` in git from an earlier task; edit on top of it.
- Staged `local-data\emulation\paired-a14\runtime\tools\graphics\probe_qnx_vmvga_emmc_es1370_busproxy_persistent.py`, function that builds probe commands. `if kind == "meter_fields":` regex `r"[a-z][a-z0-9_]*(?:\|[a-z][a-z0-9_]*){0,40}"`; `if kind == "meter_set":` item regex `r"[a-z][a-z0-9_]*:(?:n:-?[0-9]+|s:/?[A-Za-z0-9._/-]*)"`, which returns `"echo '" + "\\n".join(items) + "' >> /pps/pps_meter && echo METER_SET_OK"`. The same regex is in the `GR86_METER_EXTRA_PPS` block (~line 1008). Changes load only after an emulator restart. Covered by `test_serial_rpc_encoding.py` (prints `GR86_SERIAL_RPC_ENCODING_OK`, verified today) for the transfer helpers only; the grammar has no unit test, so the live check is item 8.
- Staged `probe_qnx_vmvga_emmc_es1370_serialrpc.py`: `base64_echo_commands(data, encoded_file)` (begin-base64 600, 60-char lines, ≤1800-char batches) and `posix_cksum(data)`. Guest decode: `/dev/shmem/loaderfat/adapter/uudecode -o <tmp> <b64>; cksum <tmp>`. Reused read-only by `work\stage_file.py`.
- `gr86_serial_rpc.py` (staged): `--command` (one line ≤4096), `--meter-set`, `--probe-meter`, `--probe-meter-fields`, `--stop`, `--control-dir` (must be under runtime `tmp`). No change planned.
- `.agents\tasks\emu-meter-pages\meter-page.ps1`: ordered `$pages` hashtable, `$parked/$main/$compass/$audio/$vol/$fm/$fmReset` prefixes, control dir = newest `tmp\qnx-serial-rpc.*` with `session.json`, interrupt pages clear first with a 2 s wait, `-Shot` → `work\grab.py <name> - 4`. Ported into `cluster-page.ps1`; the original is not modified.
- `emu-meter-pages\work\grab.py`/`drive_rpc.py`/`slotdump.py`/`ppm2png.py`: frame-disk capture via `wsl podman exec <first box> python3 -` reading `/tmp/gr86-meter-frame.img`. Copied into the new `work\`.
- `emu-meter-pages\work\xref.py` and `ins.json` (capstone listing 0x100000–0x240000 of MIDDraw, 15 MB) are the base for `readers.py`. Must run with `D:\Downloads\Kiro WorkSpaces\.kiro\.venv\Scripts\python.exe` (system py 3.12 has no capstone; the venv has capstone, pyelftools and Pillow 13.0.0).
