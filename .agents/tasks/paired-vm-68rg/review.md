# paired-vm-68rg — reviewer verdict

Reviewed the coder's RUNLOG.md / EVIDENCE.md against the raw captures. I did not
re-run the emulator; I re-hashed pinned inputs, scanned the pcaps for the claimed
byte patterns, read the serial/status logs, and viewed the screenshots.

## Claims vs. captures

1. **Paired configuration launched per 68RG tooling — BACKED.**
   `.agents/tasks/paired-vm-68rg/logs/pair-launch.out` records the full milestone
   chain: slot reserved, `GR86_DUALPAIR_QNX_FACTORY_SOCKET_LISTENING=1`,
   `GUEST_DEVICE_PATHS=observed`, `GR86_DUALPAIR_WHPX_READY=1`,
   `GR86_WHPX_QMP_READY=1`, `GR86_WHPX_LINUX_LINK=connected`, run dir
   `qnx-linux-vmvga.1iqyx03p`. The wrapper
   `local-data/paired-vm-68rg/launch-pair.ps1` invokes the staged 68RG runtime's
   own `start_a14_home.ps1` with `GR86_CONTAINER_ENGINE=podman`. `run-info.json`
   shows `whpx_linux: true`, `unix_link: true`; `whpx-profile.json` shows
   `display: none`, 3 CPUs, 1024 MiB, matching the report's wiring description.
   I re-hashed the pinned Windows QEMU exe: `4A614BD8…91F1C` matches the RUNLOG
   pin; `run-info.json`'s `qemu_sha256 82edf32f…` matches the QNX-side pin.

2. **Both halves linked — BACKED.** pair-launch.out `PASSIVE_LINK` shows
   `arp_both=1`, busproxy SYN/SYNACK/data, air and exfm traffic in both
   directions; `PASSIVE_TCP qnx=71454 linux=71460`. linux-link.pcap
   (6,877,340 B) and qnx-link.pcap (6,876,100 B) exist and match the stated sizes.

3. **Boot reached the stock A14 Home UI — BACKED.**
   `linux-serial.log`: all named A14 services (weston, adobeair, ViewManager,
   ShortcutService, modemediator, prcm, exfm, service_manager, bus_proxy,
   system_setting_service, tel, carplay, carplay_ps) `state=active` at t=60 and
   t=90; `GR86_DISPLAY t=90 screen=0 layer=3 surface=4097 visible=1`,
   `screen=2 layer=30 visible=1`, `status=ok`; EGL `provider=mesa`.
   I viewed the screenshots: `linux-vga-00.png` is the stock CAUTION screen
   ("I Agree"); `linux-vga-02/03/05/08.png` are the stock HOME screen
   (Radio/Media/Phone/Apps/Settings/Maintenance/Add Shortcut) with the clock
   progressing 9:06 → 9:08 → 9:11 AM, matching the claimed live-boot progression.
   `linux-vga.jsonl` timestamps (39 s … 596 s) match the report.
   Clean shutdown is backed: `linux-qemu-shutdown.json` (`quit_reply=ok`,
   `exit_code=0`, `result=0`, `reader_drained=true`), `qnx-runner-exit.txt`=0,
   `linux-qemu-exit.txt`=0, "Released A14 Home reservation." in the transcript.

4. **prepare.py substitution documented — BACKED.**
   EVIDENCE.md documents the blocker, the substituted module, and three
   consistency proofs. I verified: the module
   `emulation/paired-a14/source-kit/tools/graphics/prepare_qnx_update_card.py`
   hashes to `66DA55D6…1FA9`, byte-identical to the staged copy; the transcript
   `logs/prepare-substitution.out` shows `IMPORT_OK`, "Release ZIP SHA-256
   matched", 26 `Verified` slice lines (counted), and "Stock A14 boot inputs
   verified."; the staged tree's `__pycache__` contains
   `prepare_qnx_update_card.cpython-310.pyc` (LastWriteTime 2026-12-20 04:21,
   in-window), proving the substituted module actually loaded. The carved
   `tmp/gr86-kernel` re-hashes to `6ECEF42F…61FA`, the digest claimed for the
   running guest's kernel. The card-hash value `3317bd62…37ce` is present in
   both the module source (`SOURCE_SHA256`/`PORTABLE_SOURCE_SHA256`) and the
   runtime's `panel.json` card pin, as claimed.
   Minor observation (not blocking): the `--check` run's own stdout is not in a
   transcript, but its reported output is the module's pinned constant, which I
   verified directly at both ends; the import and stock-input stages — the parts
   the substitution had to unblock — are captured.

5. **verchk QNX-peer question answered — BACKED, with captured traffic and an
   exact stopping point.** My own scan of linux-link.pcap found: `discover` ×6,
   `ServiceHistoryList` ×448, `SubscribeOps` ×719, `QMVUPService@qnx` ×15,
   `MVUPService@ive` ×25 — registration and discovery present as claimed. The
   specific subscription counts match exactly: `RPVCUP@QMVUPService` ×5,
   `cidlinux@QMVUPService` ×4. `mvup-frames.txt` holds the QNX-side `Response`
   frames (versionget/updstart/softupd/updfinish `valid=true`, softverify
   `valid=false`) and `OverWriteStatus` pushes. The claimed stopping point is
   confirmed by absence: `soft_ver` ×0 and `Mvup_req` ×0 in BOTH pcaps (I
   scanned both). RPVCUP being the peer name the minimal-VM probe had to spoof
   is consistent with the recorded emu-68rg history.

6. **Gap list honest — BACKED.** Each gap traces to a capture:
   `stock_update_usb: false` in run-info.json and no USB pins staged (soft-ver-chk
   gap); `projection_link: false`/`settings: "off"` in whpx-profile.json
   (projection/Settings gap); pair-launch.out's
   `GR86_DUALPAIR_PASSIVE_QNX nic_adapter=unknown vp0_map=unknown
   meter_draw=unknown basefs=unknown ser2=unknown` matches the passive-marker gap
   verbatim; the attempt-2 init hang and early stop are in RUNLOG with exit
   records. Nothing is claimed to work that the captures do not show.

7. **Required self-review step — PRESENT** (EVIDENCE.md "Self-review" section,
   with the specific checks performed).

## Constraints

- **Podman only — HELD.** Zero `docker` matches across all task logs, evidence
  logs and status JSONs; wrapper sets `GR86_CONTAINER_ENGINE=podman`; the
  substitution demo's sed adaptations convert the staged copy's docker calls to
  podman (visible in `stage-and-run.sh` and transcript line 1).
- **Firmware read-only — HELD.** I re-hashed
  `GR86/gr86-headunit-firmware/rb_update_2025_GR86_HU_A_14.zip`:
  `BC4DDEE1…058AA`, unchanged and equal to `images/inputs.json`. All run inputs
  used `snapshot=on`/fresh disposable disks per run-info and the launch chain.
- **Writes confined to the allowed tree — HELD.** The WSL bind mount
  `/mnt/d/pv68rg` pointed into `local-data/paired-vm-68rg/`; I verified it is no
  longer a mountpoint (unmounted as claimed). The staged tree, carved inputs,
  evidence and logs all live under Toyobaru-Open-Headunit.
- **No git commits/pushes — HELD for this task.** Reflog's last commit is
  2026-12-20 01:35:29 (the earlier import); this task's window began ~03:46.
  `git status` shows only untracked paths (`.agents/`, `reference/68rg/`,
  `build-ssh-package-v3/`).
- **Foreign processes noted, not killed — HELD.** PIDs 11788 and 24584
  (`C:\Program Files\qemu\qemu-system-x86_64.exe`) are still running now. The
  only kills were this task's own wedged attempt-2 processes, disclosed in
  RUNLOG item 14; the ownerless slot-lock removals are disclosed in items 8
  and the EVIDENCE "Stale/foreign processes" section.
- **No firmware binaries/keys/identifiers in tracked files — HELD.** Raw
  captures (pcaps, carved tree, screenshots) live in `/local-data/`, which is
  git-ignored (`.gitignore:1`); `.agents/` is untracked; the tracked tree
  received no additions.

## Verdict

All done-criteria are backed by captures; constraints held; the gap list names
what does not run and papers over nothing. **APPROVED.**
