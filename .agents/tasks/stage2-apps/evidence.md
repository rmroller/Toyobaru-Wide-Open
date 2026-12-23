# Stage 2 apps: evidence

## Phase 1: hardcoded emulator path fixes (2026-12-22)

Result: **[V] compositor+meter.** A clean `py -3.12 -B firmware_vm.py cluster` from `DEST\headunit-emu\linux-hmi` (no `--package`, no wrapper) boots the paired A14 to the Home UI, the GR86 Digital Cluster and the GR86 Controls panel. No live process, launch file or per-boot artifact references `Toyobaru-Open-Headunit`. SOURCE was not read, edited or renamed by this step (DEST = `D:\Downloads\Kiro WorkSpaces\Toyobaru-Wide-Open`).

### Finding the migration report missed [V local]

`runtime\tools\graphics\prepare_stock_linux_pair_disks.sh:96` is **not** rebuild-only. `run_qnx_vmvga_emmc_dualpair.ps1:346` runs it on every boot, and it copies `vdd`/`vde`/`vdg` (the hu-dump `/data`, `/pdm`, `/sdc` partitions) from `dump_disks`. That variable pointed at `/mnt/d/.../Toyobaru-Open-Headunit/local-data/emu-from-hu-dump/staging`, which still exists. So the migration's "boot from DEST" read those 3 disks from SOURCE. Once SOURCE is deleted the copy would silently fall back to blank volumes. The `.wide-open.sh` copy the migration made was never called.

### Files changed (in place, no copies)

| File (DEST-relative) | Line | Before → after |
|---|---|---|
| `local-files\local-data\emulation\paired-a14\runtime\tools\graphics\prepare_stock_linux_pair_disks.sh` | 96 | absolute SOURCE WSL path → `"$root_dir/../../../emu-from-hu-dump/staging"` (relative to the runtime, resolves to `local-files\local-data\emu-from-hu-dump\staging`) |
| `headunit-emu\linux-hmi\firmware_vm.py` | 217 | `--package` default `local-data/emulation/paired-a14/runtime` → `local-files/local-data/emulation/paired-a14/runtime` |
| `headunit-emu\linux-hmi\Start-Headunit.ps1` | 8 | `..\..\local-data\emulation\linux-hmi` → `..\..\local-files\local-data\emulation\linux-hmi` |
| `.agents\tasks\emu-cluster-1to1\cluster-page.ps1` | 10 | `$repo\local-data\...\runtime` → `$repo\local-files\local-data\...\runtime` |
| `.agents\tasks\emu-cluster-1to1\work\drive_rpc.py` | 3 | same layout fix |
| `.agents\tasks\emu-cluster-1to1\work\metcore.py` | 13 | same layout fix (MeterCore path; target exists in DEST) |
| `.agents\tasks\emu-cluster-1to1\work\readers.py` | 12 | same layout fix (MIDDraw path) |
| `headunit-emu\paired-a14\Launch GR86 Emulator with Cluster.lnk` | args / wd | `...\Toyobaru-Open-Headunit\emulation\paired-a14\Start-HeadunitWithCluster.ps1` → `...\Toyobaru-Wide-Open\headunit-emu\paired-a14\Start-HeadunitWithCluster.ps1` (rewritten via `WScript.Shell`) |

New helper files in this task dir: `shot-windows.ps1` (PrintWindow capture of GR86/QEMU windows, DPI-aware), `p1-verify.ps1` (post-boot checks). `p1-grep-pre.txt` holds the pre-fix grep.

Not changed: `panel.json` / `projection.json` / `runtime.local.json` (relative paths and SHA-256 pins only), `start_a14_home.ps1`, `run_pair_whpx.py`, `run_qnx_vmvga_emmc_dualpair.ps1` (derive paths from `$PSScriptRoot` / package at run time), `native_meter.py`, both `A14Panel.cs` copies (no hits). No junction is needed: the dualpair launcher's path check (`run_qnx_vmvga_emmc_dualpair.ps1:126`) allows spaces. The migration's `*.WideOpen.ps1` wrappers, `(Wide-Open).lnk` and `prepare_stock_linux_pair_disks.wide-open.sh` are now redundant but were left (no deletes). `prepare_stock_linux_pair_disks.sh` hash changes from `17C92533…` (already off-manifest before this step, see migration report); `SHA256SUMS` is not read at boot.

### Commands run and results

1. Pre-fix grep (`p1-grep-pre.txt`): `Select-String -SimpleMatch 'Toyobaru-Open-Headunit'` plus a `local-data[\\/]`-without-`local-files` layout pattern over `headunit-emu`, runtime `tools` + `tmp\a14-home`, and `.agents\tasks\emu-cluster-1to1`. 159 hits; the active-path ones are the 8 rows above.
2. Pre-flight 02:09: the migration's own session (launcher PID 40496, QEMU 45728, meter 41152, panel 17836, control dir `qnx-serial-rpc.33dee1df…`) was still running with SOURCE-copied disks. Stopped it with the supported path: `py -3.12 -B gr86_serial_rpc.py --control-dir <that dir> --stop` → rc 0, `session.json` `stopped`, lock released by the launcher, `podman ps` empty. Foreign QEMU 11788/24584 and foreign Robocopy 5544 untouched. No `qemu_slot.lock` deleted by hand.
3. Boot 02:10:39: `Start-Process py -3.12 -B firmware_vm.py cluster` from `headunit-emu\linux-hmi`, `GR86_SESSION_SEC=1800`, stdout → `p1-boot-stdout.log` (stderr `p1-boot-stderr.log` empty). Windows visible, not `-Headless`. Stdout reached `GR86_DUALPAIR_WHPX_READY=1`, `GR86_WHPX_LINUX_LINK=connected`, `GR86_WHPX_QMP_READY=1`, `GR86_WHPX_PANEL_STARTED=1`; `firstMeterDrawing` and `ocpbridge_i2c_done` reached; `session.json` `ready / shell_ready`. Disk dir `tmp\stock-linux-pair.xwYXqb11`, control dir `tmp\qnx-serial-rpc.92c420442bc740a1883c5a1742336fd8`.
4. Disk provenance: `block-map.txt` says `hu-dump-2026-12-20 per-launch copies replace fresh blanks: vdd vde vdg`. SHA-256 prefixes match `local-files\local-data\emu-from-hu-dump\staging`: vdd `DEF92B3A8A0A4E01`, vde `ED51F053B74A8058`, vdg `13B9091770E09A42`. `root-backing.txt` backs onto `.../Toyobaru-Wide-Open/.../stock-linux-pair.DMPvda01/root-air-transmitter.img`. No file in the new disk dir contains `Toyobaru-Open-Headunit`.
5. `p1-verify.ps1` → `p1-verify.txt` (02:17):
   - No process other than foreign Robocopy 5544 has `Toyobaru-Open-Headunit` in its command line. DEST processes: meter python 460, QEMU 44596 (`runtime\tools\qemu-win\runtime\qemu-system-x86_64.exe`), A14Panel 17124, launcher python 54552, wsl 27772/50304, all `old-path-in-cmdline=False`. Container `gr86-whpx-c47875916b42473c86a6aa3633b44980`.
   - Active-tree grep (1,061 files: `headunit-emu\linux-hmi`, `headunit-emu\paired-a14`, runtime `tools`, runtime `tmp\a14-home`, `cluster-page.ps1`, `emu-cluster-1to1\work`): the only `Toyobaru-Open-Headunit` hits are historical files listed below.
   - Both shortcuts point into DEST.
   - `py -3.12 -B -m unittest test_native_meter` → 4 tests OK, rc 0. `py_compile firmware_vm.py` rc 0. `wsl sh -n prepare_stock_linux_pair_disks.sh` rc 0. `cluster-page.ps1 -List` → 49 pages.
6. Live runtime check of the path fix: `py_compile metcore.py readers.py drive_rpc.py` rc 0. `cluster-page.ps1 audio-fm` against the DEST emulator → `METER_SET_OK`, rc 0 (`p1-clusterpage.txt`). The cluster then drew `FM 1  93.30MHz`.

### Screenshots (opened and checked)

- `D:\Downloads\Kiro WorkSpaces\Toyobaru-Wide-Open\.agents\tasks\stage2-apps\screens\p1-QEMU-GR86-A14-Home-QNX-Linux.png`: Home UI, 7:15 AM, OUT TEMP `--- °F`, Radio/Media/Phone/Apps/Settings/Maintenance tiles.
- `D:\Downloads\Kiro WorkSpaces\Toyobaru-Wide-Open\.agents\tasks\stage2-apps\screens\p1-GR86-Digital-Cluster.png`: boot-default meter page (red nav arrow, two white markers), title `GR86 Digital Cluster`.
- `D:\Downloads\Kiro WorkSpaces\Toyobaru-Wide-Open\.agents\tasks\stage2-apps\screens\p1-GR86-Controls.png`: GR86 Controls panel (Home, Back, Phone, Apps, Radio, Media, Settings, Vol -/Push/Vol +, Tune -/Push/Tune +, Seek -/+, Dealer, Factory). It has no Steering Wheel section yet; Phase 2 adds that.
- `D:\Downloads\Kiro WorkSpaces\Toyobaru-Wide-Open\.agents\tasks\stage2-apps\screens\p1-after-audiofm-GR86-Digital-Cluster.png`: AUDIO page `FM 1 93.30MHz` after `cluster-page.ps1 audio-fm`.
- The cluster PNGs are 720×1298 with a white area right of and below the 288×519 content. The Tk meter window is not DPI-aware, so PrintWindow fills only its unscaled area. The content itself is complete.

### Intentionally left historical references (not on the launch path)

- `.agents\tasks\emu-cluster-1to1\work\r-redo.ps1`, `r-redo2.ps1`: one-off Stage-1 batch re-shoot scripts that call cluster-page by absolute SOURCE path. Logs of past runs. Use `cluster-page.ps1` directly instead.
- `work\boot1..6.out`, `x-boot.out.txt`, `x2-boot.out.txt`, `x-all.err.log`, `nav-stage.err`, `r-redo.log`, `r-redo2.log`: past-run logs.
- `work\met_dispatch.json`, `work\field_reconcile.json`: generated analysis records that cite the old `local-data\firmware\...` relative path as provenance.
- `emu-cluster-1to1\plan.md`, `review.md`, `review.json`, `task-cluster-1to1\context.json`, `features\FEAT-00{1,2,3}.json`: Stage-1 task records.
- Staged runtime `tmp\`: 102 old `stock-linux-pair.*\root.qcow2` overlays with SOURCE backing files, plus their `root-backing.txt` and `weston-air-sha256.txt`, 82 `linux-qemu.log`, and `stock-boot-trace.nxZNegkf\cid-test`. The launcher never reopens them (`run_pair_whpx.py:110` makes a new COW root per boot). Rebase an old overlay before opening it by hand.
- Research/experiment tooling outside the boot chain with stale `<repo>\local-data` layout paths: `headunit-emu\experiments\wireless-carplay\*.py` and `experiments\usb-network\test_usb_nic.py`, `headunit-emu\tools\firmware\**\*.py`, and `headunit-emu\tools\graphics\cluster-textures\extract_textures.py`. They fail fast on a missing path; they do not read SOURCE.

### State left

The emulator from step 3 is still running and visible: QEMU 44596, meter 460, panel 17124, session `GR86_SESSION_SEC=1800` from 02:10. Its cluster is on the `audio-fm` page. Stop it with `gr86_serial_rpc.py --control-dir ...\tmp\qnx-serial-rpc.92c420442bc740a1883c5a1742336fd8 --stop`. Nothing committed or pushed.

## Phase 2: meter-panel Steering Wheel controls (2026-12-22)

Result: **[V] compositor+meter, emulator stand-in.** The GR86 Controls window now has a "Steering Wheel" section with Up, Down, Left, Right, Select and Back. It is still one plain, separate box (373×901 px at this DPI, every control fully visible). A press from the panel changes the cluster. The buttons drive the Stage-1 PPS page switcher, **not** the real switch protocol. The panel says so on screen: "Emulator stand-in: cycles cluster pages over PPS, not the real switch protocol."

### Why a stand-in [V static], [physical device], [community-68RG]

From `emu-cluster-1to1\evidence.md` 5.5/5.6: the real steering-switch frames travel UART -> CANMiddle -> MeterCore `devctl 0xc0080602` (D_METMID_RECV `0x10d636`) inside QNX. The wire format is undecoded, and the emulator has no peer on that channel. The 2026-12-21 car capture saw only CANMiddle counters move. 68RG `qemu_uartmid.py` models only EXFM boot frames. Off-table ids 1-4 (`SEND_CSTM_UNIT`, `SEND_XMODE_SW`, `SEND_ISS_SW`, `SEND_VDC_SW`) are HU->meter *setting* messages and are not in the MET dispatch table, so they are not a navigation path. MIDDraw has no PPS page selector beyond `base_type`/`interrupt_id`. [GAP] The real switch path is still open. When it is decoded, only the action column below changes.

### Button mapping (the 5.6 hand-off table, implemented)

| Button | Runs | Cluster effect |
|---|---|---|
| Up, Left | `cluster-page.ps1 -Prev -ControlDir <panel session>` | previous page in `$cycle` (compass, audio-fm, audio-am, audio-bt, audio-usb, audio-aux, audio-carplay) |
| Down, Right | `cluster-page.ps1 -Next -ControlDir <panel session>` | next page in `$cycle` |
| Select | `cluster-page.ps1 volume ...` | INFORM volume popup (`interrupt_id 130`, level 13). MIDDraw has no real "select" action. |
| Back | `cluster-page.ps1 clear ...` | `interrupt_id 0`, dismisses the popup |

Up/Left and Down/Right do the same thing because MIDDraw has one page axis [I]. Each press starts one hidden `powershell -NoProfile -ExecutionPolicy Bypass -File cluster-page.ps1` child. The six buttons are disabled until it exits, so presses cannot overlap. A status line then shows `Cluster: <page>` (read from `work\page-cycle.json`), `Cluster: volume popup`, `Cluster: popup cleared`, or `<button>: failed (rc N)`. The buttons work even when the faceplate capability is not `A`, because they use the meter RPC and not the faceplate. If `cluster-page.ps1` is missing (for example, a source-kit-only checkout), the six buttons are disabled and the status line says so.

### Files changed

| File (DEST-relative) | Change |
|---|---|
| `local-files\local-data\emulation\paired-a14\runtime\tools\graphics\A14Panel.cs` (the copy `a14_controls.py:25` compiles each boot) | Added the `SteeringWheel()` section (caption, stand-in note, 3-column D-pad, status line) after Dealer/Factory, plus `Wheel`/`WheelDone`/`WheelKey`/`Caption`. `RefreshState` polls `WheelDone()`. `ClusterPage` is a path relative to the runtime working directory, `..\..\..\..\..\.agents\tasks\emu-cluster-1to1\cluster-page.ps1`. 13,462 B -> 17,317 B, SHA-256 `817A67FAC3D5E3B2…`. |
| `headunit-emu\paired-a14\source-kit\tools\graphics\A14Panel.cs` | Synced to be byte-identical with the runtime copy (`817A67FAC3D5E3B2…`). **Note:** before this step it was the older, untracked 68RG upstream panel (7,731 B, `CFF7EB2EC8C063C3…`, no Vol/Tune/Seek), not the file the emulator builds. That exact file survives unchanged in 6 places, for example `docs\reference\68rg\hp3721-68RG-71ef6e1\headunit-emu\tools\graphics\A14Panel.cs`. `runtime\SHA256SUMS:65` still pins `cff7eb2e…`; it was already off-manifest and is not read at boot (Phase 1). |
| `.agents\tasks\emu-cluster-1to1\cluster-page.ps1` | New optional `-ControlDir <dir>` parameter that pins one session (the panel passes its own). Without it, the old "newest control dir with session.json" choice is unchanged. `-List` still prints 49 pages. |
| new: `.agents\tasks\stage2-apps\p2-press.ps1` | Test driver. It finds a Steering Wheel button by UIA (searching only after the "Steering Wheel" caption, because the faceplate also has a Back), posts `BM_CLICK` to that button's HWND (the same WinForms Click handler as a mouse press), waits for the status line, waits 12 s, then runs `shot-windows.ps1`. |

### Commands run and results

1. Build: `csc.exe /nologo /target:winexe /optimize+ /codepage:65001 /reference:System.Windows.Forms.dll /reference:System.Drawing.dll /out:p2-build\A14Panel.exe <runtime>\tools\graphics\A14Panel.cs` -> rc 0, no warnings (`p2-build.txt`). These are the same flags `a14_controls.py` uses. The launcher then rebuilt the file itself at boot: `tmp\qnx-linux-vmvga-runs\qnx-linux-vmvga.bnpi5xt3\A14Panel.exe` is 20,480 B, the same size as `p2-build\A14Panel.exe` (the old exe was 16,896 B).
2. `cluster-page.ps1`: PowerShell parser reports 0 errors; `-List` prints 49 pages.
3. Stopped the Phase-1 session: `gr86_serial_rpc.py --control-dir ...\qnx-serial-rpc.92c420442bc740a1883c5a1742336fd8 --stop` -> rc 0, `session.json` `stopped`, its QEMU and panel exited, `qemu_slot.lock` absent. Foreign QEMU 11788/24584 untouched.
4. Boot 02:22:57: `Start-Process py -3.12 -B firmware_vm.py cluster` from `headunit-emu\linux-hmi`, `GR86_SESSION_SEC=3600`, visible (not `-Headless`). Logs: `p2-boot-stdout.log` (`GR86_WHPX_PANEL_STARTED=1`) and `p2-boot-stderr.log` (empty). Control dir `tmp\qnx-serial-rpc.9f91fcdeafb14159bc256ab364b431f7`, `session.json` `ready / shell_ready`. QEMU 54840, panel 44868, meter 35184.
5. Button presses: sequence log `p2-press-seq.txt`. Cluster frame SHA-256 prefixes (PrintWindow PNG):

| Step | Panel status after | `page-cycle.json` | Cluster frame | What the screenshot shows (opened) |
|---|---|---|---|---|
| before | `Cluster: audio-carplay` | audio-carplay (6) | `2AE3E0B2794A9B1F` | CarPlay icon, "No Device Connected" |
| Down | `Cluster: compass` (4 s) | compass (0) | `02986D593BE3C5F4` | compass ring with N/E/S/W and red arrow |
| Select | `Cluster: volume popup` (6 s) | compass (0) | `C0705C8D87D0C3A4` | volume popup: speaker icon, "13", cyan bar, note icon |
| Back | `Cluster: popup cleared` (3 s) | compass (0) | `02986D593BE3C5F4` | compass again (same hash as after Down) |
| Up | `Cluster: audio-carplay` (3 s) | audio-carplay (6) | `2AE3E0B2794A9B1F` | "No Device Connected" (same hash as before) |
| Right | `Cluster: compass` (4 s) | compass (0) | `02986D593BE3C5F4` | compass |
| Left | `Cluster: audio-carplay` (3 s) | audio-carplay (6) | `2AE3E0B2794A9B1F` | "No Device Connected" |

   Every hash matches the page that button should produce, and identical pages give identical hashes.
6. Measurement notes:
   - The cluster window repaints several seconds after `gr86_serial_rpc` returns. A first run with a 2 s wait captured the *previous* press's page on every step, so `p2-press.ps1` now waits 12 s. Only the 12 s run is in the table.
   - A first attempt with synthetic `SetCursorPos`/`mouse_event` clicks did not register while the desktop cursor was being moved. During that time the panel also showed presses this step did not make: a `Left: sending...`, and `page-cycle.json` went from audio-am (2) to compass (0) to audio-carplay (6). [I] Someone at the desktop used the new buttons. The final run uses `BM_CLICK` and leaves the cursor alone.

### Screenshots (opened and checked)

- Panel with the new section: `D:\Downloads\Kiro WorkSpaces\Toyobaru-Wide-Open\.agents\tasks\stage2-apps\screens\p2-boot-GR86-Controls.png` (373×901, status `Cluster: (no press yet)`). After presses: `p2-after-up-GR86-Controls.png` (status `Cluster: audio-carplay`).
- Cluster before/after: `screens\p2-before-GR86-Digital-Cluster.png` (CarPlay "No Device Connected") -> `p2-after-down-GR86-Digital-Cluster.png` (compass) -> `p2-after-select-...` (volume 13 popup) -> `p2-after-back-...` (compass) -> `p2-after-up-...`, `p2-after-right-...`, `p2-after-left-...`. Matching `QEMU` and `Controls` shots exist for every step.
- The cluster PNGs have the same white margin as in Phase 1 (the Tk window is not DPI-aware). The 288×519 content is complete.

### Limits

- [GAP] This is not the real switch protocol (see above). Left/Right have no separate MID screen group in the stand-in.
- Select maps to the volume popup only because MIDDraw's PPS model has no select/enter action. The real "enter/OK" behavior (for example, trip reset or a settings entry) is unknown.
- The six-button section is in the panel the emulator builds. The source-kit copy is now the same file.

### State left

The emulator from step 4 is still running and visible: QEMU 54840, panel 44868, meter 35184, `GR86_SESSION_SEC=3600` from 02:22. The cluster is on audio-carplay. Stop it with `gr86_serial_rpc.py --control-dir ...\tmp\qnx-serial-rpc.9f91fcdeafb14159bc256ab364b431f7 --stop`. Nothing committed or pushed.

## Phase 3: Stage 2 apps, FEAT-001 (harness, HOME, Radio, Media) (2026-12-22)

Screens are `.agents\tasks\stage2-apps\screens\<name>-QEMU-GR86-A14-Home-QNX-Linux.png` unless noted. Every PNG named below was opened and checked. Step logs are `work\<name>.txt`.

### Harness [V guest]

- **Mock**: `headunit-emu\paired-a14\stage2-mocks\guest\a14_mock.py` (+ `mock_radio.py`, `mock_media.py`, `launch.py`, `make_media.py`, `stations.json`, `media.json`). It is a Python 3.5 port of Turbo `firmware-hmi.py`/`offline_audio.py` [community-Turbo]. `--features director,radio,media,audioapp`. The Director client (`GR86Stage2`) is always on. Control is the UNIX datagram socket `/tmp/gr86-mock/ctl`, and the log is `/tmp/gr86-mock/mock.log` (`REGISTERED <lib>`, `READY features=...`, `KEY`, `MODE ... ok`).
- **Host scripts**: `Start-Stage2Mocks.ps1 -Features ... | -Stop`, `Send-MockKey.ps1 <KEY>` (HOME, RADIO, FM, AM, MEDIA, USB, BT, IPOD, AUX, SETTINGS, APPS, PHONE, DEALER, FACTORY, SOUND, TUNEUP/DOWN, SEEKUP/DOWN, PRESET1..6, NEXT, PREV, PLAY, PAUSE, `MODE:VIEW_MODE_*`, QUIT), `Tap.ps1 <x> <y>`, and `guest_ssh.py` (run/push/pull). The SSH key is `local-files\local-data\ssh-pkg-68rg\build\gr86_ssh_key`.
- Guest facts found while building it [V guest]:
  - `/tmp` is mounted `noexec` (dlopen of `service-listener.so` failed with "failed to map segment"). `Start-Stage2Mocks.ps1` mounts a private 8 MiB tmpfs at `/tmp/gr86-mock`.
  - The guest Python has no `json` or `py_compile` module. Fixtures are read with `ast.literal_eval`, and syntax is checked with builtin `compile()` (`PY_COMPILE_OK`). This replaces the FEAT's `python3 -m py_compile` verification.
  - `libstdc++.so.6` does not export `basic_string` `C1Ev`, which Turbo's port calls. `Strings` writes the 32-byte SSO layout directly, with heap storage from `_Znwm`/`_ZdlPv`.
  - Stock HMI env: the mock is started with the environ of `audioapp_ps`, or `ipod_ps` when audioapp is replaced.
- **Agent-side quirk [V local]**: running `ssh` (from PowerShell `Start-Process` or Python) in the foreground of the agent shell kills that shell. All guest and live steps therefore run in hidden child PowerShells: `p3-bg.ps1`, `p3-step.ps1`, `p3-run*.ps1`, `p3-reboot.ps1`, `p3-home-probe.ps1`, `p3-press.ps1`.
- **View modes [V guest]**: these are the names of `/usr/etc/hmi_contents/VIEW_MODE_*.swf` (66 names, `work\p3-probe-vm3.txt`). Settings is `VIEW_MODE_SETTING`.
- **Verification**: `Start-Stage2Mocks.ps1 -Features director` printed `READY` (`work\p3-mock-director.txt`).
  - `Send-MockKey SETTINGS` gave `p3-key-settings2`: the Settings General tab (Clock, Driver Profiles, Display, Wi-Fi, Reminder Screen), nav state `general-top`.
  - `Send-MockKey HOME` then gave `p3-key-home`: the Home grid of six tiles.
  - `APPS` gave `p3-key-apps`: the Apps modal with Travel Link, Apple CarPlay and Android Auto, all dimmed.
  - [I] The very first `SETTINGS` after registration (`p3-key-settings`) returned `ok` but the screen stayed on Home. Every later request worked.

### Ownership rule results [V guest] (`work\p3-probe-owners.txt`, `objdump -T /usr/bin/<bin>`)

| Service | Server ctor imported by | Unit | Action when mocked |
|---|---|---|---|
| UsRadioSvc | `radio_ps` | radio.service | stopped (`OWNER_STOPPED`) |
| SolidMVSvc | `solidmv_ps` | solidmv.service | stopped |
| AudioAppsvc | `audioapp_ps` | audioapp.service | stopped (feature `audioapp` only) |
| BTAudioSvc | `btaudio_ps` | btaudio.service | not mocked |
| IpodSvc | `ipod_ps` | ipod.service | not mocked |

`radiopreset_ps` imports no radio server ctor and keeps running. `-Stop` kills the mock and `systemctl start`s every unit listed in `/tmp/gr86-mock/stopped-units`. This was seen working: `RESTARTED radio.service`, `RESTARTED solidmv.service` in `work\p3-mock-start5.txt`.

### Offsets [V guest]

Member offsets come from `<S>ServiceC1Ev` disassembly (`lea N(%rbx)` before each member `C1Ev`). They were extracted by `work\derive_offsets.py`, and the tables are in `work\bins\gr86-abi\*.offsets.txt`. Field layouts come from the `usradiosvc_s::*::encode_*` / `solidmvsvc_s::*::encode_*` JSON encoders (`work\encdis.py`, `work\bins\enc-radio*.txt`, `work\p3-probe-enc3.txt`).

- **Turbo offsets reproduced exactly** [community-Turbo confirmed V guest]:
  - UsRadioSvc: 0xf80 FMFrequency, 0x1118/0x10e8 FM/AM StationListStatus, 0x638/0x698/0x578/0x5d8 Create/Cancel lists.
  - SolidMVSvc: 0x2d8/0x308/0x398/0x3c8, 0x518, 0x548, 0x6c8, 0x6f8, 0x770, 0x788, 0x7a0, 0x7b8, 0x7d0, 0x830, 0x848, 0x8a8, 0x8d8.
  - AudioAppsvc: 0x158 `_SetSWButtonTouchInfo`.
- **New, used by the mock (UsRadioSvc)**:
  - 0xf50 AMFrequency(u32)
  - 0xf68 PresetListInfoNotify
  - 0xfe0 StationName
  - 0x1010 SongTitle, 0x1028 Artist, 0x1040 AlbumTitle, 0x1058 Genre
  - 0x10a0 ProgramService
  - 0x1100 AMFrequencyList(vector, u8 total, u8 index)
  - 0x1148 FMFrequencyList(vector, u8, u8, PTYGenreType)
  - 0x1358 AvaliableStationListData(Status)
  - Listeners: 0x158 TuneUp, 0x188 TuneDown, 0x1e8 SeekUp, 0x218 SeekDown, 0x248 StopSeek, 0x278 CancelSeek, 0x3f8 Scan, 0x428 StopScan (with `Reply(id, u8 0)`), 0x5a8/0x668 Refresh lists, 0x608/0x6f8 Get AM/FM list data, 0xb18 FMStationListSelect.
- **Layouts**:
  - `_StringInfo` = string@0, u8 size@0x20.
  - `_StationListInfo` (0x50) = name@0, logo@0x20, u32 freq@0x40, u8 multicast@0x44, int genre@0x48, int rds_genre@0x4c.
  - `_StationName` (0x68) = u8 number@0, u8 index@1, strings@8/0x28/0x48.
  - `_PresetListInfo` = u16 waveband@0, u8 state@2, u8 bank@3, 6×{u8 band, u32 freq}@4 step 8, 6×`_StationName`@0x38 step 0x68.
  - `_StationListStatus` = int state@0, u8 percent@4.
  - `_FMInfo` (0x50) and `_AMInfo` (0x20): fields are in `bins\enc-radio.txt.fields.txt`.
  - SolidMV `_FileInfo` is identical to Turbo's layout.
- [I] Enum values are inferred, not derived: list state 3 = done, waveband FM 1 / AM 0, Status 1. BTAudioSvc (38 members) and IpodSvc (64 members) tables are derived but not used.

### Baseline (stock paths, before fixes; boot 2, control `qnx-serial-rpc.a23be0ad...`)

| Screen | Result | Evidence (opened) |
|---|---|---|
| Home tile grid | PASS | `p3-base-mediatile`: Radio, Media, Phone, Apps, Settings, Maintenance |
| Panel Home from Settings | **FAIL** | `p3-base-panelhome`: still Settings General after the panel `HOME` was consumed (`panel/state consumed`, nav `general-top`) |
| Radio tile (QMP tap 130,141) | **FAIL** | `work\p3-base-radiotile.txt`: nav stays `home` |
| Media tile (309,141) | **FAIL** | `p3-base-mediatile`: Home unchanged |
| Panel Radio / Panel Media | **FAIL** | same path as the tiles (`A14Panel.Press` = panel HOME + navigation tile tap) |
| FM via Director, stock radio_ps | partial | `p3-mock-radiokey`: FM/AM/SiriusXM tabs, no frequency, presets 1 FM 100.9, 2 FM 103.3, 3 FM 104.1, 4 SXM Holly, 5 SXM Hits 1, 6 SXM Lithium (the real unit's stock presets [V local]) |
| USB via Director, stock solidmv_ps | partial | `p3-mock-mediakey`: "No Device Connected", Browse/Repeat/Shuffle dimmed |

### HOME [V compositor]

- **Diagnosis** (`work\p3-home-probe.txt`, boot 3):
  - `ButtonPublisherForFHI` threads 1, 3 and 4 are REPLY-blocked (on pids 1908807, 6 and 2588772).
  - `ButtonDispatcher` thread 1 is **DEAD**, with threads 2 to 6 alive.
  - The panel press is consumed (`panel/state consumed`, capabilities `A`), but Home does not appear.
  - [I] The press is lost inside the QNX switch path (FHI publisher to dispatcher), not in the host wiring.
  - **[qnx-decompile] seam**: replace the fallback once ButtonDispatcher's dead main thread and the FHI Home path are decoded.
- **Fix (fallback)**: `A14Panel.cs` `Press("HOME")` still sends the stock panel `HOME` first. Then `MockHome()` spawns hidden `Send-MockKey.ps1 HOME`, but only when `.agents\tasks\stage2-apps\work\mock-running` exists. `Start-Stage2Mocks.ps1` writes that file after READY and deletes it on start/`-Stop`. On a default boot without the marker, nothing extra runs. If the marker is stale, `Send-MockKey` exits 3 (`MOCK_NOT_RUNNING`).
- **Build**: csc (context.json flags) to `p3-build\A14Panel.exe` gave rc 0 (`p3-build\build.txt`). The runtime and source-kit copies are byte-identical: SHA-256 `BCA69EFD78F51C79AEADDB77CE861E24F44FD40F86C95F33ECF406B5E7CE8FE4`, 18,533 B. The launcher recompiled it at boots 3 and 4.
- **Verify** (boot 3, panel Home clicked by `p3-press.ps1` BM_CLICK, mock log shows `KEY HOME` / `MODE VIEW_MODE_HOME ok` about 1 s later):

| From | Before | After panel Home |
|---|---|---|
| Settings | nav `general-top` (`p3-r4-settings`) | nav `home` (`p3-home-from-settings`) PASS |
| Apps | nav `apps` (`p3-r4-apps`) | nav `home` (`p3-home-from-apps`) PASS |
| Maintenance | `p3-r4-maint` (opened): Maintenance editor grid, Engine Oil/Tires/Oil Filter/Maintenance Schedule, Reset | nav `home` (`p3-home-from-maint`) PASS |
| Dealer | `p3-r4-dealer` (opened): Dealership Mode list, Connection/Function Check/System Information/Vehicle Signal/Diagnostics Recorder | `p3-home-from-dealer` (opened): Home grid PASS |

### Radio [V compositor]

`stations.json` is fixture data: 12 FM stations (200 kHz spacing) and 8 AM stations (10 kHz), each with call sign, PS name and genre, plus RDS song/artist/album. FM presets 1 to 3 = 100.9/103.3/104.1 are the real unit's presets [V local]. Real presets 4 to 6 are SXM and cannot be carried by UsRadioSvc. The stock preset bar (radiopreset_ps) keeps showing the real six.

| Screen | Result | Evidence (opened) |
|---|---|---|
| FM main (Director) | PASS | `p3-radio-fm`: **100.9 / KDFC** (mock), real presets bar |
| Radio tile opens FM | PASS with `audioapp` | `p3-radio-tile` (boot 3, features incl. audioapp): FM 100.9 KDFC. Without audioapp, `p3-r4-radiotile` still FAIL, nav `home` |
| Seek up | PASS | `p3-radio-seekup`: **103.3 / KOIT** (log `radio tuned FM 103300 KOIT`) |
| Tune up | PASS | `p3-radio-stationlist` boot-3 frame (opened): 103.5, no station name (off-list frequency) |
| AM main | PASS | `p3-radio-am`: AM tab, **680** |
| FM Station List | PASS (frequencies) | `p3-radio-stationlist` (boot 4): Station List modal, All/Genres/Update, rows 88.5, 89.3, 91.1, 93.7 from `FMFrequencyList`. [GAP] PS names are not shown on the rows |
| AM Station List | PASS (frequencies) | `p3-radio-am-list`: 610, 680 (current, highlighted), 740, 810 |
| Presets | stock | presets bar on every FM/AM shot. The mock's `PresetListInfoNotify` is published (no FAILED in log) but the bar keeps the radiopreset_ps values [I] |
| Sound (Tune hold) | PASS via `SOUND` key | `p3-radio-sound`: Sound Customization, Equalizer/Balance-Fader, Bass/Mid/Treble at center, Reset. The physical Tune-hold path was not exercised |
| Scan | PASS (iteration 2) | There is no separate Seek/Scan screen: Scan is a button on the FM main screen. `p3c2-scan` (opened): FM 104.1 COUNTRY with Scan/Replay/Station List/HD Radio OFF; mock.log `radio request scan 0`, then one station every 5 s (103.3 KOIT ... 100.3 KBLX, `work\p3c2-log.txt`). The earlier `p3-radio-scan` tap hit the open Station List modal |
| Cluster `cluster-page.ps1 audio-fm` | PASS | `work\p3-clusterpage-audiofm.txt`: `METER_SET_OK`, rc 0; `-List` = 49 lines. The cluster PNG taken immediately after (opened) still shows the previous frame (repaint lag, Phase 2 note) |

### Media [V compositor]

`media.json` holds 8 fixture tracks across 3 albums. `make_media.py` writes 2 s sine WAVs to tmpfs `/media/usb-gr86mock/<album>/NN Title.wav` (16 MiB). Playback is a timer, because the emulator has no audio sink.

| Screen | Result | Evidence (opened) |
|---|---|---|
| USB now playing (Director MEDIA) | PASS | `p3-media-play`: **Midnight Drive / The Boxer Four / Touge Sessions**, 1/8, 0:08, -3:26, pause icon |
| Play time advancing | PASS | `p3-media-play` 0:08 then `p3-media-usb2` **0:14** (-3:20) |
| NEXT | PASS | `p3-media-next`: **Redline Sunset**, 2/8, -2:59 |
| Media tile opens USB | PASS with `audioapp` | `p3-media-tile`: Midnight Drive 1/8, 0:00, play icon |
| Browse to Songs | PASS | `p3-media-browse`: Songs list, Midnight Drive (current), Redline Sunset, Hairpin, Coastal Highway, Long Way Home. The Folders/Artists/Albums categories are dimmed [GAP]: the mock answers only kind 5 (songs) |
| Song select | PASS (iteration 2) | Browse > Songs > tap "Coastal Highway" (450,270): log `media request select (5, 4)`, `media track 4 Coastal Highway`; `p3c2-mu-sel` (opened): Coastal Highway / Nora Vale / Open Road playing 0:07, then 0:27 |
| BT Audio | [GAP] stock | `p3-media-bt`: "No Device Connected", Add Device/Browse/Repeat/Shuffle dimmed (BTAudioSvc offsets derived, not mocked) |
| iPod | [GAP] stock | `p3-media-ipod`: "No Device Connected" |
| AUX | stock | `p3-media-aux`: AUX tab, unplugged-jack icon |

### Input [V compositor]

- [GAP] The evdev reader probe was not run. Planning had already found no touch/tablet evdev node (only `key_service_input`, `rel_service_input0..6`).
- `Tap.ps1` instead writes `TAP:x,y` to the session's `navigation\tap`. `a14_controls.Navigation.observe` (runtime and source-kit copies are byte-identical, SHA-256 `91D8D952...786A`, py_compile OK) accepts it only as `^TAP:\d{1,3},\d{1,3}$` within 0..799 x 0..479, and QMP taps it. The new screens are not yet cataloged in `identify()`/`TARGETS` [GAP]. FEAT-002+ can add them using the coordinates above (Station List 707,277; Scan/Browse 701,171).

### Commands and checks

- `py -3.12 -B -m unittest test_native_meter`: 4 tests OK (`work\p3-unittest.txt`).
- `py -3.12 -m py_compile firmware_vm.py`: rc 0.
- csc A14Panel: rc 0.
- Guest `compile()` check: `PY_COMPILE_OK`.
- `Start-Stage2Mocks.ps1 -Features director,radio,media[,audioapp]`: READY with `REGISTERED` for every library (`work\p3-mock-radio-media.txt`, `p3-mock-start5.txt`, `p3-mock-start7.txt`).
- `cluster-page.ps1 audio-fm`: METER_SET_OK.

### Incidents

- `GR86_SESSION_SEC=5400` was rejected ("SessionSec must be 60..3600"), so the boots use 3600.
- At 04:11:47 every host `python.exe` was restarted. The Kiro jedi servers were recreated, and `firmware_vm`/`native_meter`/`run_pair_whpx` (and the unrelated `fake_bus.py`) died. Recovery:
  - QNX stopped with `gr86_serial_rpc --stop` (state stopped).
  - My orphan QEMU 46996 (parent gone, started 03:58:42 by boot 3) was stopped.
  - `qemu_slot.lock` opened with FileShare.None succeeded, meaning no live owner, so it was removed.
  - Boot 4 followed (`work\p3-supervisor-loss.txt`).
  - QEMU 11788/24584 were untouched.
- `p3-reboot.ps1` tried to `--stop` a stale old dir `qnx-serial-rpc.f8baf27...` whose session.json still said ready. It timed out harmlessly.

### State left

- Boot 4 is running and visible: control `tmp\qnx-serial-rpc.5c24d250eda94df0b82ae340ee2d6c93`, Linux QEMU started 04:22.
- The mock is running with `director,radio,media,audioapp`. radio/solidmv/audioapp units are stopped in the guest; `-Stop` restores them. `work\mock-running` is present.
- Screen: Home.
- Nothing committed or pushed. SOURCE (`Toyobaru-Open-Headunit`) and `hu-dump-2026-12-20` were not modified.

## Phase 3: Stage 2 apps, FEAT-002 (Phone, Apps) (2026-12-22)
Same session as FEAT-001: boot 4, control `tmp\qnx-serial-rpc.5c24d250eda94df0b82ae340ee2d6c93`, Linux QEMU 36708. Steps were driven by `p3-f2-a..e.ps1` (via `p3-step.ps1`) and `p3-guest.ps1` (guest stdin scripts), all from hidden child PowerShells. Screens are in `screens\`, logs in `work\`.

### Phone [V compositor] (stops at step b, [GAP])
- **Stock Phone screen.** Opening Phone from the Home tile (navigation `PHONE`) gives **"Phone is initializing... Please wait."** over the Recents/Favorites/Phonebook tab strip. Add Device is lit and Keypad is greyed out. This is not the "No Device Connected / Do you want to add a device?" prompt (`phone-add`) that the plan expected.
  - `p3-phone-add-QEMU-*.png` (opened): the initializing modal, guest clock 9:32. `navigation\state` is `other`.
  - `p3-phone-wait-QEMU-*.png` (opened): after `Tap 215,292` the modal is unchanged (9:33). The Add Device wait dialog was not reached.
  - `p3-phone-open2b-QEMU-*.png` (opened): reopened and waited 19 s. The modal is still initializing (9:34).
  - `p3-phone-keypad-*.png`, `p3-phone-keypad2-*.png` and `p3-phone-adddev-*.png` (opened): about 20-30 s after opening, the HMI returns to the Home grid by itself. Taps on Keypad (605,454) and Add Device (176,454) land on Home. **Keypad digits [GAP]**: Keypad is disabled while the phone is initializing.
- **Root cause [V guest].** The stock owner is `proc_tel` (pid 1385, unit `tel.service`, started by `/usr/bin/start_tel_service.sh`). `tel.service` has `After=`/`Wants=` on `hydra_core_load`, `hydra_proxy_load`, `hydra_sdio_load`, `sdio_load` and `sdio_uif_load`, i.e. the CSR hydra Bluetooth chip. `/sys/class/bluetooth` does not exist, and `proc_tel` strings include "wait for module initialize". The phone stack therefore never leaves initializing. This is the same missing piece as the [community-68RG] hydra/virtual-controller route, which is not staged in DEST (`work\p3-f2-probe4.txt`).
- **Ownership [V guest]** (`work\p3-f2-probe2.txt`, `p3-f2-probe3.txt`). `objdump -T /usr/bin/proc_tel` has 0 `nativesc` imports because it dlopens its service libraries. `/proc/<pid>/maps` shows it loads `libTelephoneService`, `libConnectionService`, `libTelApplicationLauncherService`, `libCarPlayService` and `libAndroidAutoService`. `connectmanager_ps` imports no Tel/Connection server class. The other mappers are clients: carplay_ps and androidauto_ps import `...ServiceUserC1Ev` for Telephone/Connection/TelApplicationLauncher. `tel.service` has no reverse dependencies (`work\p3-f2-probe5.txt`). Start-Stage2Mocks.ps1 now accepts `/proc/<pid>/maps` as ownership proof when objdump shows nothing.
- **Library digests [V guest].** libConnectionService `e290c6ba...d119`, libTelApplicationLauncherService `cfada9ed...b5b`, libTelephoneService `a5020297...d36d`.
- **Offsets derived** (`work\bins\gr86-abi2\*.offsets.txt`, from `<S>ServiceC1Ev` via `derive_offsets.py`):
  - TelApplicationLauncher (9 members): 0x0c8 DeliverTelStSwExt_Notification, 0x0e0 LaunchPhoneApp_Instruct, 0x110 UsePhoneState_Notification, 0x128 MakeCallByNumberAutoJudge_Instruct, 0x158 ProcTelState_Notification (enum ProcTelState), 0x170 CallTrigger_Notification, 0x188 ViewStatus_Set, 0x1b8 PhoneScreenLaunch_Instruct (matches [community-Turbo] 0x1b8), 0x1e8 ScreenProhibitByAndroidAuto_Notification.
  - ConnectionService (127 members), including 0x0c8 BluetoothComponentInformation_N, 0x170 PairedBtDeviceInformation_N, 0x188 PairedBtDeviceStatus_N, 0x260 NumberOfRegisteredBtDeviceList_N, 0x338 RegisteredBtDeviceInformation_N, 0x668 LocalBtDeviceInformation_N, 0x680 LocalBtDeviceState_N, 0x6f8 LocalBtDevicePower_N, 0x998 AppleDeviceConnect_N.
  - TelephoneService (177 members), including 0x248 PhoneSelection_N, 0x290 NumberOfPhoneList_N, 0x338 PhoneInformation_N, 0x380 PhoneState_N, 0x3c8 CallStatus_N, 0x3e0 ActiveCallInformation_N, 0x428 BatteryLevel_N, 0x440 SignalQuality_N, 0x6f8 IncomingCallAnnouncement_N, 0x1148 NumberOfPhonebookList_N, 0x1160 PhonebookList_Query, 0x13b8 NumberOfCallHistoryList_N, 0x13d0 CallHistoryList_Query.
- **Mock `phone` feature [V guest].** `guest\mock_phone.py` stops `tel.service`, serves TelApplicationLauncherService, maps PhoneScreenLaunch kind 0 to `VIEW_MODE_HF`, and publishes ProcTelState through keys `PROCTEL0..9` (`work\p3-mock-start-f2a.txt`: `OWNER_STOPPED phone proc_tel tel.service`, REGISTERED, READY).
  - The Phone tile now reaches the mock: `phone PhoneScreenLaunch kind=0` is logged on every tile tap.
  - ProcTelState 0, 1, 2, 3 and 4 each published `ok`. After each one, Home followed by Phone still shows the initializing modal: `p3-phone-mock-none-QEMU-*.png` (9:39) and `p3-phone-pt4-QEMU-*.png` (9:41), both opened. ProcTelState is therefore not what drives the modal [I].
- **[GAP] first underivable step: (b).** The modal depends on TelephoneService/ConnectionService state (candidates: PhoneState_N 0x380, LocalBtDeviceState_N 0x680, LocalBtDevicePower_N 0x6f8, BluetoothComponentInformation_N 0x0c8). Their payloads are `_..._Notification_t` structs whose layouts need the `connectionservice_s`/`telephoneservice_s` `encode_*` disassembly. They were not derived in this FEAT, and publishing a guessed layout risks the mock dereferencing garbage string pointers. As a result, steps (c) and (d) were not reached: paired device `GR86 Bench Phone`, contacts, recents, and incoming/active/ended call states. `guest\phone.json` holds the fixture (device 02:00:00:86:00:01, battery 4/5, signal 3/5, 10 contacts 555-0101..0110, 5 recents) for that step and is not consumed yet. Also [GAP]: the real HFP/BlueZ link and the call audio path (hydra build, `hydra.json` and `tel-profile.json` are not staged).
- **Side effect.** While `phone` runs, `proc_tel` is down, so ConnectionService (Wi-Fi/BT settings) has no server. Do not combine `phone` with FEAT-003 Settings checks.

### Apps [V compositor]
- `p3-apps-grid-QEMU-*.png` (opened): the Apps modal with a red close X and three tiles, Travel Link (SXM car), Apple CarPlay and Android Auto, **all rendered dimmed/disabled**. `navigation\state` is `apps`; the existing hash matches.
- `p3-apps-travellink-*.png` and `p3-apps-travellink2-*.png` (opened): after the `TRAVEL_LINK` tap (130,175), 12 s and 22 s later, the grid is unchanged. The disabled tile does nothing.
- `p3-apps-carplay-QEMU-*.png` (opened): the `CARPLAY` tap (311,175) leaves the grid. The screen is the Home grid (9:42) and the state is `home`. No CarPlay "connect your phone" flow appears. The `ANDROID_AUTO` request then arrived on Home, where it is not a target, so nothing happened.
- [I] The tiles are disabled because the phone/connection stack (`proc_tel`, which owns ConnectionService and so AppleDeviceConnect_N 0x998) never becomes ready. carplay_ps (CarPlayService server) and androidauto_ps (AndroidAutoService server) are clients of it and were left running.
- **[GAP] apps mock.** It needs the ConnectionService `_AppleDeviceConnect_Notification_t` and AndroidAuto status layouts (same `encode_*` derivation as Phone b), plus a live ConnectionService server, so no `apps` feature was added. Projection video stays [GAP] (CARPLAY.md lab out of scope).
- **[GAP] a14_controls.** No new screen became interactive, so `identify()`/`TARGETS` are unchanged. The initializing modal could only be hashed from a raw QMP PPM frame, not from PrintWindow PNGs.

### Commands and checks
- `py -3.12 -B -m unittest test_native_meter` (from `headunit-emu\linux-hmi`): Ran 4, OK, rc 0 (`work\p3-f2-unittest.txt`).
- Guest syntax check: `PY_COMPILE_OK` in both mock starts, which run the builtin `compile()` over `/tmp/gr86-mock/*.py` including `a14_mock.py` and `mock_phone.py`. The guest Python 3.5 has no `py_compile` module (FEAT-001).
- Live: `Start-Stage2Mocks.ps1 -Features director,radio,media,audioapp,phone` printed READY (`work\p3-mock-start-f2a.txt`). `apps` is not a feature (see the [GAP] above), so the plan's `...,phone,apps` line was run without `apps`.
- `a14_controls.py` was not changed, so no py_compile was needed. A14Panel.cs was not changed.

### Files changed (uncommitted)
- New: `headunit-emu\paired-a14\stage2-mocks\guest\mock_phone.py` and `guest\phone.json`.
- Edited: `guest\a14_mock.py` (`phone` feature, PHONE_LAUNCHER, PROCTEL key routing) and `Start-Stage2Mocks.ps1` (owners table gains the service library plus a `/proc/<pid>/maps` ownership fallback; `phone` = proc_tel/tel.service).
- Task helpers: `.agents\tasks\stage2-apps\p3-f2-a..e.ps1`, `p3-guest.ps1`, `work\p3-f2-probe*.sh`, `work\bins\gr86-abi2\`.

### State left
- Boot 4 is still running and visible (control `qnx-serial-rpc.5c24d250...`).
- The mock was restarted **without** `phone`: `director,radio,media,audioapp` (`work\p3-mock-restore-f2.txt`: `RESTARTED tel.service`, READY). `work\mock-running` is present.
- Screen: Home (`p3-f2-final-home-QEMU-*.png`, opened, 9:43).
- QEMU 11788/24584 untouched. Nothing committed. SOURCE and `hu-dump-2026-12-20` were not modified.

## Phase 3: Stage 2 apps, FEAT-003 (Settings, Maintenance) (2026-12-22)
Boot 5 (fresh, `p3-reboot.ps1 -N 5`, 04:51; control dir `tmp\qnx-serial-rpc.a89eab5c11b24e1f9df5af54d0978642`, session.json ready 04:54, GR86_SESSION_SEC=3600 so it expires about 05:51). Mock: `Start-Stage2Mocks.ps1 -Features director,radio,media,audioapp,wifi` -> READY (`work\p3-mock-f3b.txt`). No phone feature: it and wifi both stop tel.service, and FEAT-002 phone showed no device. Input: `Tap.ps1` through the batch driver `p3-f3.ps1` (taps + screenshot + copy of the live QMP PPM to `work\ppm\<step>.ppm`). Review sheets: `p3-montage.ps1` crops the guest area of each QEMU capture (16,122, 2x) to 800x480 tiles. Every sheet listed below was opened and is described. Coordinates are guest 800x480.

### Wi-Fi mock [V guest, V compositor] [community-Turbo port + V local derivation]
- Ownership: proc_tel (tel.service) loads libConnectionServicesvcontainer.so (maps check, as FEAT-002). `OWNER_STOPPED wifi proc_tel tel.service`; `-Stop` restarts it.
- Power / scan / count / saved: Turbo `WifiClientSettings` offsets 0xed8, 0xea8, 0x9e0, 0xa70, 0xb00, 0xf08, report 0xa58 (`guest\mock_wifi.py`). Per-boot memory only (Turbo stored to /data).
- New, derived on this guest from `connectionservice_s::WiFiAPList_QueryOps::encode_WiFiAPList_t` / `encode_WiFiAPList_Notification_t` / `WiFiAPInformation_QueryOps::encode_WiFiAPInformation_Notification_t` disassembly with the rodata key names resolved (`work\bins\gr86-abi3\*.ann.txt`):
  - `_WiFiAPList_Query` op 0xaa0 (GetDeviceID, GetSortingOrder, GetStartListID, GetEndListID). Reply `_WiFiAPList_Notification_t` 0x28 B: 0x00 DeviceID u32, 0x04 SortingOrder, 0x08 NumberOfElements, 0x10 std::vector Array.
  - `_WiFiAPList_t` 0x50 B (loop stride `add $0x50`): 0x00 ListID, 0x04 DeviceID, 0x08 SSID std::string, 0x28 MACAddress vector<u8>, 0x40 Security, 0x44 SignalStrength int8, 0x45 Channel u8, 0x48 Relationship.
  - `_WiFiAPInformation_Notification_t` 0x78 B: 0x00 DeviceID, 0x08 SSID, 0x28 MAC, 0x40 Security, 0x44 Authentication, 0x48 Encryption, 0x50 NetworkKey string, 0x70 SignalStrength int8, 0x71 Channel, 0x74 Relationship. Wired to op 0xad0, never requested by the HMI in this run.
- Log evidence: `wifi request count 0x11000001 [2]`, `wifi request list 0x11000001 [2, 1, 5]`, `wifi list reply True` (`work\p3-f3-log2.txt`).
- Fixture `guest\wifi.json`: 5 fake networks (Hachiroku Garage, Boxer-4 Guest, TrackDay-Paddock, Cafe Redline, FA24 Tuning Shop).

### Settings
Tab strip: General, Sound, Phone, then via the right arrow Phone, Radio, Car. General has 14 rows over 3 pages (down arrow 750,441).

| Tab > submenu > option | Screenshot (sheet) | Result |
|---|---|---|
| General list, page 1 (Clock, Driver Profiles, Display, Wi-Fi, Reminder Screen) | p3-set-general (full window) | PASS. Wi-Fi status icon shown in header |
| General > Clock (Time Setting, Clock Format 12H/24H) | p3-set-m1 | PASS |
| Clock > Time Setting (Sync With Phone greyed, Manual, date 12/22/2026, time 09:58 AM, OK greyed) | p3-set-m1, p3-set-m2 | [GAP] hour-up tap leaves 09; every field and OK render dimmed. Likely needs the clock-service manual-adjust state (Turbo BenchClock ClockService); not mocked |
| Clock > Clock Format 24H, close, reopen | p3-set-m3 | PASS: 24H stays selected after reopen, header clock shows 10:00 without AM; set back to 12H |
| General > Driver Profiles | p3-set-m4 (p3-set-drvprof) | [GAP] tap does nothing; row stays on the General list |
| General > Display (Display Off, Brightness Dial toggle, Brightness/Contrast) | p3-set-m4 | PASS |
| Display > Brightness Dial off, close, reopen | p3-set-m5 | PASS: stays off after reopen; set back on |
| Display > Brightness/Contrast (Brightness 6 dimmed while the dial is on, Contrast 6, Default) | p3-set-m5 | PASS |
| Brightness/Contrast > Contrast 9, Back, reopen | p3-set-m6 | PASS: 9 persists; Default returns it to 6 |
| Display > Display Off prompt ("Would you like to turn the Display off? ... press and hold the volume knob", OK/Cancel) | p3-set-m6 | PASS. The next tap turned the display off (black, p3-set-m6b); a touch brought back only the status bar and the HOME key restored Home (p3-set-m7) |
| General > Wi-Fi (Wi-Fi on [mock], Connected to <None>, Available, WPS, Registered) | p3-set-m8 | PASS, power from the mock |
| Wi-Fi > Available, before the list layout was derived | p3-set-m9 | "Searching networks. Please wait..." with count 0 (Turbo behaviour) |
| Wi-Fi > Available Wi-Fi Networks with the list mock | p3-set-m10 | PASS: Hachiroku Garage, Boxer-4 Guest, TrackDay-Paddock, Cafe Redline with lock and 4/3/3/2-bar signal icons, Add button. Security 0 still shows a lock, so the open-network enum value is not 0 [I]. 5th row is below the fold; the down arrow did not scroll (p3-set-m11) |
| Available > Hachiroku Garage (network detail) | p3-set-m11 | Reaches "Connecting to Network / Attempting to connect. Please wait..." with a spinner. [GAP] ConnectWiFiAP_SubmitOrder (0xc08) and its Report are not served, so it never connects |
| Wi-Fi > Wi-Fi Protected Setup (PIN Setup, Push Button Setup) | p3-set-m9 | PASS (not started: no AP) |
| Wi-Fi > Registered Wi-Fi Networks | p3c2-m19 (iteration 2) | Opened with a settled screen: the tap reaches the mock (`wifi request saved 0x11000001 [1]`), which answers 0 saved networks, and the HMI stays on Wi-Fi Settings. [GAP] mock: no saved-network fixture; the saved-list layout is not derived |
| Wi-Fi toggle off, then on | p3-set-m12 | PASS: off greys Available and WPS. Mock publishes power through 0xf08 |
| General > Reminder Screen (Maintenance, Birthday, Anniversary toggles, all off) | p3-set-m12 | PASS (viewed; no value change made) |
| General pages 2-3: Meter Screen (greyed), Language English, Home Screen Shortcuts toggle off, Birthday List, Anniversary List, Software Update, Factory Data Reset, System Information, Free/Open Source Software Information | p3-set-m12b | Listed. Meter Screen [GAP] disabled (parked/meter state). Iteration 2 opened the rest: Language (English selected, Français, Español; `p3c2-m3`), Home Screen Shortcuts on then off (`p3c2-m6`), Birthday List and Anniversary List ("No Current Birthdays/Anniversaries", Add; `p3c2-m6`, `p3c2-m7`): PASS |
| Software Update (Update, Automatically Check off, Automatically Download greyed, Default) | p3-set-m13 | PASS view only; nothing confirmed |
| Factory Data Reset | p3-set-m13 | [GAP] tap opened nothing within 7 s. Never confirmed |
| System Information popup "Software Version: TG1CMM161-980", OK | p3-set-m13 | PASS [V local]. Matches the Turbo pin family TG1CMM160/161 |
| Free/Open Source Software Information (denso.com/global/en/opensource/ivi/toyota/) | p3-set-m14 | PASS |
| Phone tab (Manage Devices, Phonebook/Recent Calls, Message, Change Device Name, Apple CarPlay, Android Auto) | p3c2-m8..m12 (iteration 2) | All 6 opened. Manage Devices "No registered devices available", Add; Phonebook/Recent Calls and Message rows dimmed; Change Device Name keyboard (0/16, nothing saved: one stray space was deleted, then BACK); Apple CarPlay Device List; Android Auto (Auto Show Connected Device on, Device List). Dimmed rows: [GAP] no BT phone |
| Radio tab (FM, AM, SiriusXM) | p3c2-m12, p3c2-m13 (iteration 2) | PASS: FM Settings (FM HD Radio off, Saved Bookmarks), AM Settings (AM HD Radio off, Saved Bookmarks, Seek Sensitivity), SiriusXM Settings (Tune Start on, Tune Scan, Sport Team Alert, Parental Control, Traffic & Weather Now) |
| Car tab | p3-set-m16 | [GAP] "The settings can be changed after ignition." Needs an IG-ON vehicle signal (QNX side) |
| Sound tab (Audio, Notification Volume -1, Beep Sound Setting on, Beep Sound Volume 19, Phone Ringtone Volume greyed, more) | p3-set-m16 | Listed |
| Sound > Audio Settings | p3-set-m16, p3c2-audio, p3c2-n-audio | [GAP] hardware: an empty "Audio Settings" panel (title and X only). Iteration 2 shows the mock is **not** the cause: the panel is equally empty with stock audioapp_ps running (`director,radio,media`, `p3c2-audio`) and with no mock at all (`p3c2-n-audio`, boot 9). The sound settings depend on the absent amplifier/DSP side. Sound Customization (EQ, Balance/Fader) via the Tune-hold mode still renders (`p3-radio-sound`) |

### Maintenance [V compositor]
| Editor | Before / after | Result |
|---|---|---|
| Maintenance top (4 tiles all `--/--/----`, `Last: ----- miles`, Reset) | p3-mnt-m1, p3-mnt-m6, p3-mnt-m8 | PASS |
| Engine Oil (Notification Date, Notification Distance (Remaining), Update) | p3-mnt-m4, p3-mnt-m6 | Opens |
| Engine Oil > Notification Date: empty, then 01/01/2018 after month/day/year up, Set. In `p3-mnt-m4` the frames named p3-mnt-tires and p3-mnt-tires-u3 show a second **Engine Oil** Notification Date attempt (`--/--/----`, then `01/01/----`), and p3-mnt-tires-set shows the Engine Oil list after Set; they are not Tires frames | p3-mnt-m2, p3-mnt-m3, p3-mnt-m4 | [GAP] the editor accepts the value, but after Set the Engine Oil row still shows `--/--/----` |
| Engine Oil > Notification Distance keypad: 500 typed, Set | p3-mnt-m5, p3-mnt-m6 | [GAP] after Set the row still shows `-----` |
| Tires, Oil Filter, Maintenance Schedule editors (same two rows + Update) | p3-mnt-m6, p3-mnt-m7 | **View only.** Each opens with the same empty values; no change-and-reopen was made, because the Engine Oil change already showed the store does not persist |
| Reset prompt "Reset Maintenance Settings / Are you sure ...", OK/Cancel | p3-mnt-m7 | PASS, Cancel pressed (p3-mnt-m8) |
- [GAP] Values do not persist. The bench has no service history, odometer or CAN vehicle data, and the maintenance store's backing service was not identified in this FEAT. Anything that needs real odometer/CAN data stays a [GAP].

### a14_controls identify()/TARGETS
- Runtime `a14_controls.py`: `SUBMENU_TITLES` (15 title-bar hashes at patch 280,45 240x45, checked before the close glyph) + TARGETS for wifi, wifi-available, wifi-wps, time-setting, bright-contrast, reminder, software-update, foss, audio-settings, engine-oil/tires/oil-filter/maint-schedule (shared MAINT_ITEM), notify-date, notify-distance. Hashes come from the copied PPM frames, which give the same values as the existing clock/display/maintenance entries (`work\p3-f3-hash.txt`). An offline `identify()` run over the saved frames returns the expected view for 19 of 20; `p3-set-home` gives phone-wait with home=False, which is existing behaviour because Home is detected by `home_settings_available`. Source-kit copy synced: both SHA-256 81843F6C2F4382C15074FF8C7D602544ADFE9A97EFB91F3C93312A285EA5A69A. Takes effect next boot.

### Commands and checks
- `py -3.12 -m py_compile ...runtime\tools\graphics\a14_controls.py` -> rc 0.
- Guest syntax check (builtin `compile()` over /tmp/gr86-mock/*.py, incl. a14_mock.py and mock_wifi.py; the guest has no py_compile module, per FEAT-001) -> PY_COMPILE_OK (`work\p3-mock-f3b.txt`).
- Live `Start-Stage2Mocks.ps1 -Features director,radio,media,audioapp,wifi` -> READY.
- `py -3.12 -B -m unittest test_native_meter` (headunit-emu\linux-hmi) -> Ran 4, OK.
- The default boot is unchanged: the mock is opt-in, and the a14_controls additions only add views and targets.

### Files changed (uncommitted)
New: `headunit-emu\paired-a14\stage2-mocks\guest\mock_wifi.py`, `guest\wifi.json`; `.agents\tasks\stage2-apps\p3-f3.ps1`, `p3-montage.ps1`, `work\p3-f3-*.sh|py|txt`, `work\ppm\`, `work\bins\gr86-abi3\`. Edited: `guest\a14_mock.py` (wifi feature), `Start-Stage2Mocks.ps1` (wifi owner), runtime + source-kit `a14_controls.py`.

### State left
Boot 5 running (QEMU, cluster and panel windows visible), mock running with director,radio,media,audioapp,wifi (tel.service, radio, solidmv and audioapp units stopped; `-Stop` restores them). Screen at Home. Clock 12H, Brightness Dial on, Contrast 6 (Default), Wi-Fi on. QEMU 11788/24584 untouched. Session expires about 05:51; the next FEAT needs a fresh boot.

## Phase 3: Stage 2 apps, FEAT-004 (Dealer, Factory, regression, consolidated gaps) (2026-12-22)
Boot 6 (05:35, control `tmp\qnx-serial-rpc.3d79ef413b854c398314797d708f39fa`, Linux QEMU 32400) with the mock `director` only (`work\p4-mock-start.txt`: `REGISTERED libDirectorServicesvcontainer.so`, `READY features=director`). No stock owner was stopped for this FEAT. Input: panel inbox `DEALER`/`FACTORY` (stock chord), then `Tap.ps1` via `p3-f3.ps1` batches `p4-b1..b10` (`work\p4-b*.done`). Every screenshot below was opened. The sheets are `screens\p4-dl-m*.png` / `p4-fa-m*.png` (guest area tiles of the `p4-*-QEMU-GR86-A14-Home-QNX-Linux.png` captures).

### Dealer [V compositor]
Top list (`p4-dealer-top`, full window, opened): Dealership Mode, house button, rows Connection, Function Check, System Information, Vehicle Signal, Diagnostics Recorder; scrolling (`p4-dl-m5`, `p4-dl-m6`) adds Settings and Software Update, 7 rows total, the down arrow greys out at the end. A nested `< BACK` returns to the **unscrolled** top list (`p4-dl-m7`, `p4-dl-m10`), so Settings/Software Update need 3x LIST_DOWN (725,403) each time.

| Screen | Sheet | Result |
|---|---|---|
| Connection | p4-dl-m1 | PASS. MIC OK, CAN OK, CID OK; AUX, USB1, USB2, Meter NG |
| Function Check | p4-dl-m1, m8 | PASS. Panel and Steering Switch, Touch Switch, Microphone, Navigation System Sensor |
| Panel and Steering Switch | p4-dl-m8 | PASS (view). Push Switch Check (Pressed SW, Result, Times Pressed) and Knob Switch Check fields empty. [GAP] no real panel/steering switch frames reach the HMI's diag path |
| Touch Switch | p4-dl-m12, m13 | Screen opens (grey "Touch Switch Screen", Points:0). [GAP] a QMP tap at 400,240 left Points:0 (the test counts pointer traces, not one click). Its BACK is at (87,32), not (87,65) |
| Microphone | p4-dl-m9 | PASS (view). Mic1/Mic2 Input Level meters empty. [GAP] no microphone capture device |
| Navigation System Sensor > System Sensors Check | p4-dl-m9, m12 | PASS (view). SPD Speed/Pulse Count, Gyro Raw Data/Offset/Relative Bearing all blank, Reset button. [GAP] no speed pulse/gyro input. Reset not pressed |
| System Information > Product Information | p4-dl-m2 | PASS. Connectivity ID `****`, Product Information `****` |
| System Information > Version Information | p4-dl-m2, m3 | PASS. MSOC TG1CMM161-980; V-CPU, SXM_SW, RAD_SW, CID, DSP_FW all `****` (scrolled to the end: DSP_FW is the last row). [GAP] V-CPU/SXM/radio/DSP firmware peers absent |
| Vehicle Signal | p4-dl-m4 | Screen shown with Batt Volt `0V`, IG, PKB, REV, Steering, Speed, ILL+, Bright blank. [GAP], see below |
| Diagnostics Recorder | p4-dl-m4, m7 | PASS (view). Begin Recording toggle shows ON (stock state, not touched); Export Data to USB and Clear Recorded Data greyed |
| Settings | p4-dl-m7, m10 | PASS. Memory Initialization, Camera Setting. Memory Initialization deliberately **not opened** (it erases settings) |
| Settings > Camera Setting | p4-dl-m11 | PASS (view). Single "Restore Default" row (not pressed). [GAP] no camera preview/no-signal screen exists in this menu |
| Software Update | p4-dl-m14 | PASS (view only). "Insert Update Media / Software has not been detected. Please make sure a USB device is connected." Back, nothing confirmed |
| Exit | p4-fa-m1 | `DEALER_EXIT` nav request returns to the Home grid |

**Vehicle Signal source** [V guest, V qnx]: `--probe-meter-pps-full` (`work\p4-qnx-ppsfull.txt`) lists 150 `/pps/pps_meter` fields; none is battery voltage, IG, PKB, REV, steering, speed, ILL+ or brightness (only `amspd_val`, `dmspd_val`, `cstm_shift` match loosely), so `/pps/pps_meter` is the QNX-to-cluster feed, not this screen's source. `--command` is refused by the serial RPC (`read-only diagnostic mode supports probe and stop`) and `--probe-path /pps` is refused (`path must be a QNX diagnostic endpoint`), so no wider PPS listing was possible without changing QNX tooling. Guest side (`work\p4-probe-diag*.txt`): `libDiagServicesvcontainer.so` server = `/usr/bin/du` (du.service, PID 1330; the only binary importing `DiagServiceServiceC1Ev`), whose properties are `DU_DiagONNti`, `DU_DiagMaskNti`, `DU_Phase4Request`, `DU_MemoryClearNti`, `DU_FuncSelectedNti`, `DU_DiagScreenMoveNti`, `DU_FuncExecResultNti`, `DU_FuncGrSelectedNti`, `DU_ChangeHisDataProgressNti`: no vehicle-signal property. `VehicleInformationService` exposes `_Ig`, `_IgCan`, `_VehicleSpeed`, `_NightMode`, `_DrivingStatus` (no battery, PKB, REV or steering), and no running Linux process serves it (all 9 mappers are clients: DiagRecorder, system_setting_, proc_tel, vrh, carplay_ps, MySubaruService, androidauto_ps, soft_vup, TRTLM_SLNKSMT). **[GAP] CAN/V-CPU link**: the values come over the absent V-CPU/CAN path. Partial IG/Speed could be served through VehicleInformationService (Turbo `_Ig` 0x140), but battery 14.1 V, PKB, REV and steering have no identified property, so no write was made. Zero-valued screen: `p4-dl-m4` / `p4-fa-m1`.

### Factory [V compositor]
Panel `FACTORY` opens Factory Mode on the Vehicle Signal tab (`p4-fa-m1`: same zero values as Dealer). Tab strip: Vehicle Signal, Camera Setting, Audio Check, then (right arrow 730,134) Microphone, Connection; 5 tabs (`p4-fa-m2`, `m3`).

| Tab / test | Sheet | Result |
|---|---|---|
| Vehicle Signal | p4-fa-m1 | Batt Volt 0V, other rows blank. [GAP] same CAN/V-CPU source |
| Camera Setting | p4-fa-m2 | Only "Restore Default" (not pressed). [GAP] no camera input; the menu has no preview or no-signal screen to show |
| Audio Check | p4-fa-m2, m4, m5 | Controls: MODE, SEEK DOWN, SEEK UP, AM/FM label, Speaker Output Freq up/down (value blank), Speaker Output Intensity up/down (0), Speaker Check ON. Pressed MODE, SEEK UP, Freq up, Intensity up, Speaker Check ON twice: no visible change (Freq stays blank, Intensity 0, no "OFF" state). [GAP] no amplifier peer; audible/PCM output unverifiable. Back end not identified |
| Microphone | p4-fa-m5 | Mic1/Mic2 meters empty. [GAP] no mic |
| Connection | p4-fa-m5 | MIC OK, CAN OK; AUX, USB1, USB2, Meter, CID, BT, Wi-Fi NG (Factory shows CID NG while Dealer showed CID OK) |
| Exit | p4-fa-m6 | FACTORY_EXIT (87,65) returns to the Home grid |

### a14_controls identify()/TARGETS
Runtime and source-kit `a14_controls.py` (byte-identical, SHA-256 `234C03DC1E9010B6308D37D3BCA252CDB025D5B38432682D70C82609294B3C19`): `SUBMENU_TITLES` gained 12 Dealer title hashes (same 280,45 240x45 patch): dealer-connection, dealer-function-check (stable over 7 frames), dealer-panel-switch, dealer-touch-switch (2), dealer-microphone, dealer-nav-sensor (2), dealer-sensors-check, product-info, dealer-vehicle-signal, dealer-diag-recorder (2), dealer-settings (3), dealer-camera. New `DEALER_SUB` = `SUB_BACK (87,65)`; dealer rows CONNECTION, FUNCTION_CHECK, VEHICLE_SIGNAL, DIAG_RECORDER, LIST_UP, LIST_DOWN; function-check rows; nav-sensor SENSORS_CHECK; dealer-settings CAMERA_SETTING (Memory Initialization deliberately not cataloged); touch-switch SUB_BACK (87,32); version-info LIST_UP/LIST_DOWN; factory VEHICLE_SIGNAL, TAB_LEFT, TAB_RIGHT. Offline `identify()` over the saved PPMs returns the expected view for each (`work\p4-identify.txt`). Limits: Dealer > Software Update shares the Settings `software-update` title hash, so it identifies as `software-update` (BACK 723,65 is wrong there; use 87,65 via Tap). Factory tabs share one header hash, so TARGETS assume the unscrolled strip.

### Regression (fresh default boot 7, no mocks)
1. Mocks stopped with `Start-Stage2Mocks.ps1 -Stop` (`work\p4-mock-stop2.txt`: `MOCK_STOPPED 3333`; `work\mock-running` gone). `p3-bg.ps1 -Stop` failed with "value of argument name is not valid" (`work\p4-mock-stop.txt`), so the script was run directly.
2. `p3-reboot.ps1 -N 7`: `gr86_serial_rpc.py --stop` rc 0 on boot 6, `qemu_slot.lock` released by the launcher, QEMU 11788/24584 untouched. Boot 06:05, `GR86_WHPX_PANEL_STARTED=1`, control `tmp\qnx-serial-rpc.ea383f86963f4d21963200fdbc3d0d96`, ready. It compiled and loaded the new a14_controls.py.
3. `p4-regress.ps1` (`work\p4-regress.txt`): default cluster `p4-reg-boot-GR86-Digital-Cluster.png` (opened: compass arrow with the two heading dashes, the Phase 2 default boot frame; pixel diff vs `p2-boot` = 13 px, all in the window-title text) and Home UI `p4-reg-boot-QEMU-...png` (opened: Home grid Radio, Media, Phone, Apps, Settings, Maintenance, OUT TEMP --- F, 11:10 AM). `cluster-page.ps1 -List` = **49**. `cluster-page.ps1 audio-fm` -> **METER_SET_OK**, rc 0 (cluster "FM1 93.30MHz").
4. Steering Wheel via `p2-press.ps1` (sheet `screens\p4-reg-cluster-sheet.png`, opened: FM1 93.30MHz, No Device Connected, compass, volume 13 popup with cyan bar, compass, No Device Connected, compass, No Device Connected):

| Press | Panel status | Frame (now) | Phase 2 frame | Pixel diff vs Phase 2 |
|---|---|---|---|---|
| Right (from audio-aux idx 5) | audio-carplay (5 s) | 1B6962149D73CF75 | 2AE3E0B2794A9B1F | 14 px, title text only |
| Down | compass (6 s) | 399F345044F3B7A3 | 02986D593BE3C5F4 | 14 px, title text only |
| Select | volume popup (8 s) | 49A0C7331B914FC9 | C0705C8D87D0C3A4 | 14 px, title text only |
| Back | popup cleared (3 s) | 399F345044F3B7A3 | 02986D593BE3C5F4 | = Down |
| Up | audio-carplay (5 s) | 1B6962149D73CF75 | 2AE3E0B2794A9B1F | 14 px, title text only |
| Right | compass (5 s) | 399F345044F3B7A3 | 02986D593BE3C5F4 | = Down |
| Left | audio-carplay (6 s) | 1B6962149D73CF75 | 2AE3E0B2794A9B1F | = Up |

Statuses and page transitions equal Phase 2. The whole-PNG SHA-256 differs from the Phase 2 numbers because 13-14 pixels of the "GR86 Digital Cl..." title-bar text render differently (`work\p4-pixdiff.py`, crop `screens\p4-reg-diff-compass.png`, opened); the cluster content is pixel-identical. Within this run each page keeps one hash.
5. `py -3.12 -B -m unittest test_native_meter`: Ran 4, OK, rc 0 (`work\p4-unittest.txt`). `py -3.12 -m py_compile a14_controls.py` rc 0.
6. csc (context.json line) -> rc 0 (`work\p4-csc.txt`); both A14Panel.cs copies SHA-256 `BCA69EFD78F51C79AEADDB77CE861E24F44FD40F86C95F33ECF406B5E7CE8FE4` (A14Panel.cs unchanged in FEAT-004).
7. `p1-verify.ps1` (output `work\p4-verify.txt`; Phase 1 `p1-verify.txt` restored): no process command line contains Toyobaru-Open-Headunit except the foreign Robocopy 5544 (same as Phase 1); all emulator processes `old-path-in-cmdline=False`; the active-path grep has 57 hits, all historical logs and one-off scripts in `emu-cluster-1to1\work` (Phase 1 had 59, a subset of the same files). py_compile firmware_vm.py rc 0, `sh -n` rc 0, cluster-page -List 49.
8. Git: FEAT-004 made no commit. HEAD is `e34e49c` (05:38, "fix: re-version GR86 CarPlay/SSH pkg to TG1CMM180-980") both at 06:05 and at the end. That commit and `c1d41cd` (04:56) were made during Phase 3 by the separate wireless-carplay/root-ssh work (files under `.agents\tasks\wireless-carplay-fw-rewrite` and `root-ssh\`), not by this FEAT. SOURCE (`Toyobaru-Open-Headunit`) and `hu-dump-2026-12-20` were not written.

### Consolidated [GAP] list (Phase 3)
Hardware-bound:
- RF tuner reception: no RF; Radio works only through the UsRadioSvc mock (frequency/name/lists faked).
- HFP/BlueZ link and call audio: proc_tel waits for the CSR hydra BT chip; the hydra QEMU build, `hydra.json` and `tel-profile.json` are not staged. Phone stops at "Phone is initializing"; no paired device, contacts, recents or call states.
- CarPlay/Android Auto projection video: tiles disabled; availability needs `_AppleDeviceConnect_Notification_t` + a ConnectionService server; video out of scope.
- Camera input: no camera; Dealer/Factory Camera Setting only offer Restore Default.
- CAN / V-CPU vehicle signals: Vehicle Signal (Dealer and Factory) shows Batt Volt 0V and blank IG/PKB/REV/Steering/Speed/ILL+/Bright; no writable PPS or Linux property found; V-CPU/SXM/RAD/DSP/CID versions `****`; Car tab needs IG-ON; Maintenance values do not persist (no odometer/service history); Meter Screen row disabled.
- Amplifier/speaker check: Factory Audio Check controls give no visible response; audible/PCM output unverifiable.
- Microphone: Dealer/Factory mic meters empty.
- Navigation sensors: speed pulse/gyro blank.
- Real steering-switch protocol: the panel Steering Wheel is a PPS page-cycle stand-in (UART -> CANMiddle -> MeterCore frames undecoded); Dealer Panel and Steering Switch check stays empty.
Per-app:
- HOME: panel Home relies on the marker-gated `Send-MockKey.ps1 HOME` fallback (QNX FHI/ButtonDispatcher path drops the press) until [qnx-decompile] lands.
- Radio: Station List rows show frequencies only (no PS names); presets 4-6 (SiriusXM on the real unit) not representable. (Scan works; there is no separate Seek/Scan screen.)
- Media: BT Audio and iPod stock-only (offsets derived, not mocked). Stock source tabs (Bluetooth -> USB) do not switch source on the emulator.
- Phone: Keypad disabled; `phone.json` unconsumed; TelephoneService/ConnectionService notification layouts not derived.
- Apps: Travel Link tap no change; CarPlay tap returns Home.
- Settings: Time Setting fields dimmed; Driver Profiles inert; Wi-Fi connect not served, 5th AP below fold; Registered Wi-Fi list has no saved-network fixture; Phone-tab rows dimmed without a BT phone; Factory Data Reset opened nothing (never confirmed); Sound > Audio Settings empty on the stock emulator too (amplifier/DSP, hardware).
- Dealer: Touch Switch test does not count QMP single taps; Memory Initialization not opened on purpose; Dealer Software Update collides with the Settings software-update hash.
- Factory: Audio Check back end not identified; tab TARGETS assume the unscrolled strip.
- Tooling: `p3-bg.ps1 -Stop` fails (argument binding); run `Start-Stage2Mocks.ps1 -Stop` directly. Serial RPC refuses `--command` in read-only mode.

### Files changed (uncommitted)
Edited: runtime + source-kit `tools\graphics\a14_controls.py` (Dealer/Factory views and targets). New: `.agents\tasks\stage2-apps\p4-qnx.ps1`, `p4-regress.ps1`, `work\p4-probe-diag*.sh`, `work\p4-hash.py`, `work\p4-pixdiff.py`, `work\p4-cluster-sheet.py`, `work\p4-*.txt`, `work\ppm\p4-*.ppm`, `screens\p4-*.png`. evidence.md (this section).

### State left
Boot 7 running and visible (QEMU 7332, panel A14Panel 13996, cluster window), default boot without mocks, control `tmp\qnx-serial-rpc.ea383f86963f4d21963200fdbc3d0d96` (started 06:05, GR86_SESSION_SEC=3600, expires about 07:05). Screen at Home; cluster on audio-carplay (page-cycle index 6). No stock unit stopped. QEMU 11788/24584 untouched.

## Phase 3: convergence, iteration 1 (cross-FEAT integration) (2026-12-22)
`phase3-review.md` did not exist, so this pass ran the cross-FEAT checks on the live boot 7 (control `tmp\qnx-serial-rpc.ea383f86963f4d21963200fdbc3d0d96`, QEMU 7332, A14Panel 13996, windows visible). QEMU 11788/24584 untouched; `tmp\qemu_slot.lock` not touched. No git commit.
### Commands and results
- `py -3.12 -B -m unittest test_native_meter` (from `headunit-emu\linux-hmi`): Ran 4 tests, OK, rc 0. [V]
- csc line from context.json -> `.agents\tasks\stage2-apps\p3-build\A14Panel.exe`: rc 0. Both A14Panel.cs copies SHA-256 `BCA69EFD...8FE4`; both a14_controls.py copies `234C03DC...3C19` (byte-identical). [V]
- `cluster-page.ps1 -List`: rc 0, 49 pages (compass ... clear). [V]
- `Start-Stage2Mocks.ps1 -Features director,radio,media,audioapp,phone,wifi` via `p3-bg.ps1` (`work\p3c-mock-all.txt`): PY_COMPILE_OK, owners radio/solidmv/audioapp/tel stopped, all six services REGISTERED, `wifi power 1 ok`, `READY features=audioapp,director,media,phone,radio,wifi`, rc 0. [V guest]
- Guest `python3 -m py_compile /tmp/gr86-mock/a14_mock.py` over an SSH stdin script (`work\p3c-pycompile.sh` -> `work\p3c-pycompile.txt`): `/usr/bin/python3: No module named py_compile`, rc 1 (Python 3.5.2; the guest stdlib has no py_compile, as FEAT-001 found). The equivalent builtin `compile()` over all seven `/tmp/gr86-mock/*.py` printed BUILTIN_COMPILE_OK. [V guest]
### Seams found and fixed
1. `p3-bg.ps1 -Stop` failed with `the value of argument "name" is not valid` (FEAT-004 tooling gap). Root cause [V local]: `$params = if (...) { @('-Stop') }` unrolls the one-element array to a string, and splatting a scalar string onto `powershell -File` mangles `-Stop` (reproduced with a throwaway param script: string splat fails, array splat and literal `-Stop` work). Fix: `$params = @(if ...)`. Rerun `p3-bg.ps1 -Name p3c-mock-stop -Stop`: `MOCK_STOPPED 11247`, RESTARTED radio/solidmv/audioapp/tel.service, rc 0, marker removed.
2. phone and wifi share the owner `proc_tel`/`tel.service`. When both run, the second feature printed a misleading `OWNER_NOT_proc_tel wifi` (proc_tel already stopped, so neither objdump nor /proc maps match). Start-Stage2Mocks.ps1 now checks `stopped-units` first and prints `OWNER_ALREADY_STOPPED <feature> <unit>`. Rerun with order `...,wifi,phone` (`work\p3c-mock-all2.txt`): `OWNER_STOPPED wifi proc_tel tel.service`, `OWNER_ALREADY_STOPPED phone tel.service`, READY with all six. -Stop still restarts tel.service once (stopped-units holds it once).
3. FEAT-002/003 said "never combine phone with wifi/Settings". With wifi also mocked, ConnectionService has a server, so the combination works: verified live below. The usage comment in Start-Stage2Mocks.ps1 now says all six features can run together.
### Live cross-FEAT run (all six features), screenshots opened
- `p3c-radio` (Key RADIO): FM tab, 100.9 KDFC, presets 1-3 FM 100.9/103.3/104.1, 4-6 SXM Holly/Hits 1/Lithium, Wi-Fi icon in status bar.
- `p3c-settings` (Key SETTINGS): Settings General tab, Clock/Driver Profiles/Display/Wi-Fi/Reminder Screen rows; navigation state general-top.
- `p3c-home` (panel Home button via p3-press): Home tile grid (Radio, Media, Phone, Apps, Settings, Maintenance). mock.log shows `KEY HOME` / `MODE VIEW_MODE_HOME ok` at the same second, so the A14Panel MockHome marker fallback fires with all features.
- `p3c-phone` (Key PHONE): `MODE VIEW_MODE_HF ok`; Phone screen with "Phone is initializing... Please wait." over Recents/Favorites/Phonebook, Add Device lit, Keypad greyed (same as FEAT-002, [GAP] unchanged).
- `p3c-home2` (panel Home): back at the Home grid.
- `p3c-media` (Key MEDIA): USB tab, "Midnight Drive / The Boxer Four / Touge Sessions", 1/8, 0:00 / -3:34, Browse/Repeat/Shuffle.
- After the restart: `p3c-wifi` (Key SETTINGS, then Tap 342,370 on the Wi-Fi row): Wi-Fi Settings modal, Wi-Fi toggle ON (mock power), Connected to: <None>, Available / Protected Setup / Registered rows; navigation state wifi. So Settings > Wi-Fi works while the phone mock owns TelApplicationLauncher.
- `p3c-home3` (panel Home): Home grid. Cluster window (`p3c-home3-GR86-Digital-Cluster.png`): audio-carplay page "No Device Connected", the page FEAT-004 left; the guest mocks do not drive the cluster (QNX PPS path) [I].
### Limits and notes
- [GAP] context.json/plan say `GR86_SESSION_SEC=5400`, but `start_a14_home.ps1` declares `[ValidateRange(60,3600)]` for `-SessionSec`. The env path (line 258) skips that check, and every FEAT booted with 3600. Not changed here: no reboot was needed this pass. Use 3600.
- Media opened at 0:00 with the play glyph showing. Play-time advance was verified in FEAT-001 and was not re-measured here.
- The marker `work\mock-running` survives a guest reboot. A stale marker only makes panel Home spawn `Send-MockKey.ps1 HOME`, which exits 3 (MOCK_NOT_RUNNING). It is harmless and left as is.
### Files changed (uncommitted)
`headunit-emu\paired-a14\stage2-mocks\Start-Stage2Mocks.ps1` (shared-owner check, usage comment), `.agents\tasks\stage2-apps\p3-bg.ps1` (array splat), evidence.md (this section), FEAT-004 findings note. New: `work\p3c-*.txt|sh`, `work\ppm\p3c-*.ppm`, `screens\p3c-*.png`, `p3-build\A14Panel.exe`.
### State left
Boot 7 running and visible, mock running with all six features (pid 14946; stopped units radio, solidmv, audioapp, tel; marker present), screen at Home. The session expires about 07:05.

## Phase 3: convergence, iteration 2 (phase3-review.md findings) (2026-12-22)
Input: `phase3-review.md` (NEEDS_CHANGES, 7 issues). Boots: boot 7 died at about 06:42 and my boot 8 (06:49, control `qnx-serial-rpc.d1b26cbb...`) at 06:59:49. Boot 9 (control `qnx-serial-rpc.09c95c8d79cb4dc8ab6d71ebe13b9ecc`, Linux QEMU 27160, A14Panel 29920, started 07:00:45) was started by a parallel agent (`work\p5-*`, workflow wf_978a9f8a82e23547). The orchestrator aborted that agent at 07:06, and from 07:10 I was the only operator. No git commit. QEMU 11788/24584 untouched. Sheets are `screens\p3c2-m*.png` (guest-area tiles); every PNG named here was opened.
### Findings and fixes
1. **Unopened screens.** Opened live: Language, Home Screen Shortcuts (on/off), Birthday List, Anniversary List, all 6 Phone-tab rows, the 3 Radio-tab rows, Registered Wi-Fi Networks and Media song select. The FEAT-001/003 tables above are updated. Radio "Seek/Scan screen" is reclassified: no such screen exists, and Scan runs on the FM main screen. The remaining [GAP]s are hardware or fixture limits (BT phone, saved Wi-Fi list).
2. **Audio Settings cause.** The panel is empty with `director,radio,media` while stock audioapp_ps runs (`p3c2-audio`, boot 8, `work\p3c2-mock-nr8.txt`). It is also empty with no mock at all (`p3c2-n-audio`, boot 9, after `-Stop`: `work\p3c2-mock-stop8.txt`). The audioapp mock is therefore not the cause. This is a stock-emulator/hardware [GAP] (amplifier/DSP), and no usage trade-off needs documenting.
3. **Repeat/Shuffle.** `guest\mock_media.py` ports Turbo `listen_setting` for SetRepeatMode 0x4b8 / SetRandomMode 0x4e8 (`Getmode`), publishes 0x7b8/0x7d0, and builds Turbo's play order: the current track first, the rest shuffled when Random is on. Repeat 1 replays the current track at its end. Live (`p3c2-m15`, `p3c2-m16`, `p3c2-m17`, boot 9, `director,radio,media,wifi`): Repeat taps logged `Repeat (2,)` then `(1,)`, and the button turned cyan. Shuffle logged `Random (1,)` with the cyan shuffle icon, and NEXT then jumped to the shuffled `track 5 Long Way Home`. The last two taps logged `Repeat (0,)` and `Random (0,)`, and both buttons returned to white.
4. **Stale `source`.** `mock_radio.py` (tune/seek/scan/station-select listeners) and `mock_media.py` (transport/browse/select listeners) set `ui_seen` on stock-UI requests. `a14_mock.py` then moves key routing to that source and logs `SOURCE <mode> from stock UI`. Mock-originated keys do not set the flag. Live: the stock-UI requests reach the flag paths (Repeat/Random/select above). On this emulator the stock source tabs do not switch source: Bluetooth -> USB tab tap gives no change in `p3c2-m14` and no request in the log. So the stale case from the review cannot be reproduced here, and no `SOURCE` line appeared [I].
5. **Failed start.** In `Start-Stage2Mocks.ps1`, if the `start` step throws, `$stopOld` runs as guest step `restore` (kills the half-started mock and restarts every unit in stopped-units), and then the error is rethrown. PowerShell parse: 0 errors. The success path is unchanged (READY in `work\p3c2-mock-nr8.txt`, `p3c2-mock-9.txt`). The failure path was not forced live.
6. **TAP guard.** Kept the parallel agent's `TAP_REFUSED` guard in both `a14_controls.py` copies (software-update, update-initializing, dealer-settings; writes `navigation\tap-refused`) and its `Tap.ps1` note. Seen live: during the collision, my taps on Software Update were refused (`tap-refused`: `TAP:716,297 software-update`), and the screen stayed unchanged with nothing confirmed (`p3c2-m1`, `p3c2-m2`). Leaving it uses the cataloged BACK (`Nav BACK` -> general).
7. **Maintenance labels.** The `p3-mnt-m4` frames named tires are relabelled in the table above as a second Engine Oil attempt. Tires, Oil Filter and Schedule are stated as view-only.
### Commands and results
- `py -3.12 -B -m unittest test_native_meter`: Ran 4, OK, rc 0. csc (context.json line) -> `p3-build\A14Panel.exe` rc 0. Both A14Panel.cs copies `BCA69EFD...8FE4`, and both a14_controls.py copies `44C612D6...28D3` (p5 guard). `cluster-page.ps1 -List`: 49, rc 0 (`work\p3c2-checks.txt`).
- Guest syntax: `PY_COMPILE_OK` (builtin compile(); the guest has no py_compile module) in `p3c2-mock-nr8.txt` and `p3c2-mock-9.txt` with the new code. `Start-Stage2Mocks.ps1 -Features director,radio,media,wifi`: all REGISTERED, READY.
- HEAD `96a0961` (07:05, TG1CMM181 package work by another task). `headunit-emu/paired-a14/stage2-mocks/` is untracked and nothing was committed.
### Incidents
- Boots 7 and 8 died within seconds of host `python.exe` restarts (06:42:24, 06:59:59), each right after I edited a `.py` file in DEST (`GR86_WHPX_WINDOW_EXIT=4294967295`) [I]. Do not edit `.py` files while a session runs.
- `qemu_slot.lock` (token ff8f...) removed at 06:49 only after FileShare.None open succeeded, no WSL distro was running and no emulator process existed (`work\p3c2-lock.txt`). `gr86_serial_rpc --stop` on the dead `ea383f86...` timed out; its session.json still says ready (stale `navigation\tap`), so ready-session pickers can choose it when it is newer.
- While the p5 agent ran, its taps interleaved with batch `p3c2-b4`. Change Device Name received one stray space, which was deleted before BACK, and nothing was saved (`p3c2-m10`, `p3c2-m11`).
### Files changed (uncommitted)
`headunit-emu\paired-a14\stage2-mocks\guest\mock_media.py`, `guest\mock_radio.py`, `guest\a14_mock.py`, `Start-Stage2Mocks.ps1`; evidence.md (this section and the table corrections above); FEAT-001/003 findings; `verdict.json`. New: `work\p3c2-*`, `screens\p3c2-*`. The p5 agent's `a14_controls.py` guard and `Tap.ps1` were kept as is.
### State left
Boot 9 running and visible. Mock running `director,radio,media,wifi` (radio, solidmv and tel units stopped; `-Stop` restores them; `work\mock-running` present). Screen at Home (`p3c2-final`, opened: six-tile grid, 12:29 PM, Wi-Fi icon). Repeat/Shuffle off, Shortcuts off, Language English.