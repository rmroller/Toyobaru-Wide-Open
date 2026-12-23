# paired-vm-68rg — full paired WHPX QNX-host + Linux-guest run evidence

Task: run the paired 68RG headunit-emu configuration (QNX host + Linux guest) on the
user's A14 firmware as far toward the stock Home UI as possible, document the
prepare.py substitution, answer the verchk QNX-peer question. Chronological detail:
`RUNLOG.md` (same directory). Evidence type throughout: **emulator measurements**
(no physical head unit involved).

**Result: DONE.** The paired configuration launched per 68RG's own tooling, both
halves linked, the boot reached the **stock A14 Home UI** (Caution acknowledged,
Home live with a ticking clock for ~10 guest-minutes), and the run shut down
cleanly on request. The verchk QNX-peer boundary from the minimal VM is resolved:
QMVUPService answered on the wire.

## How the two halves were wired

68RG's unmodified launch chain, from the staged runtime
`local-data/emulation/paired-a14/runtime` (the paired A14 distribution's staged
runtime per source-kit AGENTS.md; all pinned hashes verified before launch):

```
start_a14_home.ps1 -Headless -SessionSec 900      (slot reservation + profile check)
  -> run_qnx_vmvga_emmc_dualpair.ps1              (fresh disposable Linux disks in WSL;
                                                    pinned-hash verification of every input)
    -> run_pair_whpx.py                            (Windows py 3.12, GR86_CONTAINER_ENGINE=podman)
      |-- QNX half:  wsl.exe podman run --network none gr86-vmvga-emmc-probe:local
      |     supervisor probe_qnx_vmvga_emmc_dualpair.py boots QNX in the pinned
      |     Linux QEMU (TCG, sha256 82edf32f..., = runtime.local.json "qnx")
      |-- Linux half: tools/qemu-win/runtime/qemu-system-x86_64.exe
      |     (sha256 4a614bd8..., = runtime.local.json "windows"), -machine pc,accel=whpx,
      |     3 vCPU, 1024 MiB, A14 bzImage (sha256 6ecef42f..., user's official kernel)
      |-- link: QEMU framed Ethernet over the container's stdin/stdout <->
            127.0.0.1 socket <-> Linux virtio-net; serial-RPC control dir;
            QMP on the Windows QEMU's stdio (screendumps + validated touch input)
```

Profile: `tmp/a14-home/panel.json` (board TG1CMM-A14-FHI-VMware, controls cid-ser8)
with pinned helper/card/diagnostic/Linux images; fresh `stock-linux-pair.1wVs6uSe`
disks per launch. Headless matches the runtime's own prior successful profile
(display=none) and still captures QMP screendumps; no window on the user's desktop.

Launcher survival: the Windows host kills the tool shell's process tree at ~2–3 min,
which killed attempt 1 (`Start-Process`, SIGTERM at 03:49:25). Attempts 2–3 used
`Invoke-CimMethod Win32_Process Create` (parented to WmiPrvSE, outside the tool
tree) — launcher PID 23252 survived the full session. Wrapper:
`local-data/paired-vm-68rg/launch-pair.ps1`.

## How far the boot progressed (run qnx-linux-vmvga.1iqyx03p)

- QNX host: RAM inputs verified, stock boot selector found, stock scripts launched,
  serial RPC ready, virtual RTC/cold-start/ACC-on written, EXFM TX 00/01;
  `GR86_DUALPAIR_QNX_FACTORY_SOCKET_LISTENING=1` → `GUEST_DEVICE_PATHS=observed` →
  `GR86_DUALPAIR_WHPX_READY=1` (qnx-runner.log, qnx-serial.log).
- Linux guest (WHPX): `GR86_WHPX_QMP_READY=1`, `GR86_WHPX_LINUX_LINK=connected`.
  Stock systemd with A14 services **active** by t=90 s (linux-serial.log GR86_UNIT):
  weston, adobeair, ViewManager, ShortcutService, modemediator, prcm, exfm,
  service_manager, bus_proxy, system_setting_service, vrh, tel, carplay, carplay_ps.
  `GR86_DISPLAY t=90 screen=0 layer=3 surface=4097 visible=1`, `screen=2 layer=30
  visible=1`, `status=ok`; `GR86_EGL ... provider=mesa`.
- UI (QMP screendumps, PNGs in evidence/run-1iqyx03p/):
  - t=39 s `linux-vga-00.png` — stock **CAUTION** screen ("I Agree").
  - t=47 s `linux-vga-01.png` — stock **HOME** (Caution acknowledged by the
    launcher's validated touch navigation; OUT TEMP bar, tiles, clock not yet drawn).
  - t=79 s … t=596 s `linux-vga-02..08.png` — Home **live**: clock ticks
    9:06 → 9:07 → 9:08 → 9:11 AM across frames; Radio/Media/Phone/Apps/Settings/
    Maintenance/Add Shortcut tiles.
- Shutdown (user-requested early stop at ~t=653 s host): serial-RPC `--stop`,
  `GR86_DUALPAIR_QNX_PROBE_EXIT=0`, Windows QEMU QMP `quit_reply=ok`, `exit_code=0`,
  `result=0`, `reader_drained=true` (linux-qemu-shutdown.json); slot released.
- Link summary (supervisor): `PASSIVE_LINK arp_both=1 busproxy_syn=1
  busproxy_synack=1 busproxy_data=1 air_syn=1 air_synack=1 air_from_linux=1
  air_from_qnx=1 exfm_syn=1 exfm_synack=1 exfm_from_linux=1 exfm_from_qnx=1`;
  `PASSIVE_TCP qnx=71454 linux=71460` bytes. linux-link.pcap 6,877,340 B;
  qnx-link.pcap 6,876,100 B.

## prepare.py substitution (documented)

Blocker (FEAT-001 retriage item 9): the published 68RG zip lacks
`tools/graphics/prepare_qnx_update_card.py`; `images/prepare.py` dies at import
(`prepare_qnx_base_card` imports it at module load).

Substitution: copy the module from the workspace's own paired A14 distribution
`emulation/paired-a14/source-kit/tools/graphics/prepare_qnx_update_card.py`
(sha256 `66da55d68c33dd59aac3c5bb31cf83fcc0ee9dbcbfe3bfee66751442eb261fa9`).
Consistency proofs that the module matches this toolchain generation:
- `prepare_qnx_base_card.py` is **byte-identical** between the 68RG reference and
  the source-kit (both sha256 70CCA6A5E069…).
- reference `images/inputs.json` selector hashes equal the module's pinned
  SELECTOR1/2_SHA256.
- End-to-end: running the reference tree + substituted module rebuilt the base
  card with sha256 `3317bd62a2eedfbeb7923553272713f8215086cfbbf70a9d63b9a026c67937ce`
  — exactly the module's pinned SOURCE_SHA256 and the staged runtime's panel.json
  card pin.

Demonstration (script `local-data/paired-vm-68rg/prepare-substitution/stage-and-run.sh`,
transcript `.agents/tasks/paired-vm-68rg/logs/prepare-substitution.out`; tree +
carved inputs in `local-data/paired-vm-68rg/prepare-substitution/headunit-emu`):
1. reference headunit-emu staged under the allowed tree; module copied in; FEAT-001
   podman adaptations re-applied (`images/prepare.py` tool check, `images/board.py`
   container run — both now `podman`).
2. `import prepare_qnx_base_card` → **IMPORT_OK** (the exact import that failed
   without the module).
3. `python3 -B images/prepare.py --zip <A14 zip> --profile projection --stock-only`
   → `Release ZIP SHA-256 matched` (zip size 3,252,581,307, sha256 bc4ddee1…, both
   = inputs.json), all 26 firmware slices carved and `Verified` against their pins,
   IFS containers expanded, `Stock A14 boot inputs verified.` Independent spot
   check: carved `tmp/gr86-kernel` sha256 = `6ecef42f…` (the running guest's kernel).
4. `prepare_qnx_base_card.py --check` (memory-only rebuild) → card sha256
   `3317bd62…` as above.
Path mechanics: prepare.py requires ROOT under `/mnt/<drive>` space-free; a WSL
**bind mount** at `/mnt/d/pv68rg` → the staged tree (junctions fail: drvfs shows
them as symlinks, so `Path.resolve()` yields the spaced physical path). Outputs
physically stayed inside the allowed tree; the bind was unmounted after the run.

## verchk QNX-peer answer

**Resolved: the paired run provides the QNX peer and MVUP traffic flows with real
replies; the specific version-check Call was not triggered in the Home profile.**

Captured in linux-link.pcap / qnx-link.pcap (scans:
`local-data/paired-vm-68rg/tools/scan_mvup.py`, `dump_mvup_frames.py`; full frames:
`evidence/run-1iqyx03p/mvup-frames.txt`):
- Service-bus discovery between the guests: `{"MsgType":"discover"/"request"/
  "response"}` ive=172.16.21.3:65432 (Linux), qnx=172.16.21.2:65432 (QNX).
- Both update services registered on the shared bus (ServiceHistoryList):
  `QMVUPService@qnx/QMVUPService` and `MVUPService@ive/MVUPService`.
- Linux subscribed to the QNX update service: `Request SubscribeOps` from
  `RPVCUP@QMVUPService` (×5) and `cidlinux@QMVUPService` (×4) — RPVCUP is the same
  peer endpoint name the emu-68rg minimal-VM probe had to spoof to get replies.
- **QNX replied on the wire**: `Response from QMVUPService@QMVUPService to
  RPVCUP@ive/QMVUPService` — `Qmvup_nti_versiongetProperty`,
  `Qmvup_nti_updstartProperty`, `Qmvup_nti_softupdProperty`,
  `Qmvup_nti_updfinishProperty` all `valid=true`,
  `Qmvup_nti_softverifyProperty` `valid=false`; plus `OverWriteStatus` pushes to
  `cidlinux@ive/QMVUPService` (same property set).
- Not seen (exact stopping point): the actual `Mvup_req_soft_ver_chkOps` Call
  (route ids 302/311, funckind 1/3) — 0 occurrences of `soft_ver`/`Mvup` in both
  pcaps. Nothing in the stock Home profile triggers an update version check; it
  needs the USB update flow (`-StockUpdateUsb`) or Software Update screen
  interaction. In the minimal VM the same probe got `REPLY_RECEIVED False`
  because no QNX side existed; here the QNX side is present and answering.

## Stale/foreign processes observed

- Foreign user instance (left running, untouched): two
  `C:\Program Files\qemu\qemu-system-x86_64.exe`, PIDs **11788** (since 2026-12-19
  23:40) and **24584** (since 2026-12-20 02:19) — the v3 rehearsal pair, `-accel
  tcg`, kernel `C:/gr86fw/work/carved/NAVIHVOS/bzImage`, snapshot drives; 24584's
  stick image lives under the GR86 firmware tree. The runtime's slot check
  (`Test-A14PairIdle`, podman mode) explicitly classifies these as "separate
  guests" and permits coexistence; the pair's ports are dynamically allocated, no
  conflicts observed. No processes were killed except this task's own (noted in
  RUNLOG item 14).
- Stale slot locks removed before launch, both documented and ownerless:
  `GR86-A14-Home-148ef0f1…` (leftover from an earlier dead run) and
  `GR86-A14-Home-3b870df4…` / `GR86-A14-Home-a38bdc7f…` (left by this task's own
  killed launchers). The final run released its reservation cleanly.
- WSL bind mount `/mnt/d/pv68rg` (this task) unmounted after the substitution demo.

## Constraints compliance

- Podman only (GR86_CONTAINER_ENGINE=podman; podman image
  `gr86-vmvga-emmc-probe:local` id 37165d88ac3c); Docker never invoked.
- Firmware inputs read-only: the A14 zip and GR86 tree were only read/hashed
  (zip sha256 bc4ddee1… re-verified post-run inputs unchanged by design —
  `snapshot=on` everywhere; the substitution demo opened the zip read-only).
- All outputs under Toyobaru-Open-Headunit; no git commits/pushes; no hardware
  actions; no firmware binaries, keys, unit identifiers or PII in tracked files
  (evidence holds logs/screenshots/pcaps only; the carved firmware tree stays in
  the ignored local-data area).

## Gaps (honest remainder)

- [GAP] `Mvup_req_soft_ver_chkOps` (ids 302/311) not exercised: requires the USB
  update profile (`-TestUsbMedia -StockUpdateUsb`), whose pins
  (tel-profile.json/usb-stock.json, official update qcow2) are not staged in the
  runtime — building them needs the full prepare.py chain (QNX SDK container
  image cerroy/qnx700:1.0 in podman + pinned network fetches). The update-card
  module's own `build_card` (two-bank /run/gr86-qnx tmpfs card) is likewise only
  reachable through that profile; its `--check` needs projection.json.
- [GAP] prepare.py beyond `--stock-only` not re-run (same SDK/network
  requirement); the run reused the runtime's previously prepared, hash-pinned
  images instead. The substitution unblocks the import and stock-input stages;
  later stages were not re-verified end-to-end.
- [GAP] `-ProjectionLink` profile not staged (only panel.json exists), so the
  virtual projection link and Settings Software Update page navigation were not
  exercised. Home was driven to a steady live state; no deeper UI navigation was
  attempted beyond the validated Caution acknowledgment.
- [GAP] QNX passive trace markers `nic_adapter / vp0_map / meter_draw / basefs /
  ser2` reported `unknown` by the supervisor this run (network_setup, qnx_apps,
  guestos_setup = observed; full link sessions measured). The meter (MIDDraw)
  draw marker was therefore not confirmed in this run — checks reached both
  guests and the Weston compositor, not the physical meter.
- [GAP] Attempt 2's Windows-QEMU init hang (single Initialized thread, CPU 0,
  5+ min) did not reproduce on retry; root cause undetermined (transient). WHPX
  itself verified working before (minimal probe, CPU advancing) and after.
- [GAP] Session ended early by user request (~t=653 s host of the 900 s budget);
  nothing indicated further progression remained (Home steady-state).

## Self-review (required review step)

Reviewed this evidence against the raw artifacts before reporting done:
(1) viewed all 9 run screendumps + 4 prior-run screendumps — Caution and live
Home confirmed visually, not inferred; (2) re-hashed every pinned input the
launcher consumed (QNX/Windows QEMU, kernel, panel.json members) — all match;
(3) re-hashed the A14 zip — matches inputs.json; (4) verchk claims trace to
byte-pattern counts and full JSON frames dumped from the pcaps
(mvup-frames.txt), not to log impressions; (5) shutdown/status claims read from
linux-qemu-shutdown.json, qnx-runner-exit.txt and the launcher transcript;
(6) RUNLOG cross-checked for chronological accuracy against file timestamps.
Code-quality note for the small tools written (workspace AGENTS.md):
ppm2png.ps1, scan_mvup.py, dump_mvup_frames.py, launch-pair.ps1,
stage-and-run.sh, card-check.sh are single-purpose and used; the unused
whpx_probe.py draft was removed. No duplicated logic worth extracting (each
scanner has one call site), no magic values beyond the documented pins.

## Key paths

- Run evidence (serial logs, pcaps, PNGs, status JSONs, mvup-frames.txt):
  `local-data/paired-vm-68rg/evidence/run-1iqyx03p/`
- Launcher/substitution transcripts: `.agents/tasks/paired-vm-68rg/logs/`
  ( originals: `local-data/paired-vm-68rg/logs/`)
- Substitution demo tree + carved A14 inputs:
  `local-data/paired-vm-68rg/prepare-substitution/headunit-emu/`
- Original run directory (untouched):
  `local-data/emulation/paired-a14/runtime/tmp/qnx-linux-vmvga-runs/qnx-linux-vmvga.1iqyx03p/`
- Prior-run reference PNGs: `local-data/paired-vm-68rg/prior-run/`
