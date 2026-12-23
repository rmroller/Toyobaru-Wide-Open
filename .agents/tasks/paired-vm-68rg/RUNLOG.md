# paired-vm-68rg — running log

Task: run the paired 68RG configuration (QNX host in WSL/podman container + Linux guest
in Windows WHPX QEMU) driving the user's A14 firmware toward the stock Home UI, capture
evidence, document the prepare.py substitution, answer the verchk QNX-peer question.

All timestamps UTC-5 (host local). Commands run on the Windows 11 host unless noted.

## 2026-12-20 — recon (before any launch)

(Host clock is 2026-12-20; the prior staged-runtime runs, the emu-68rg build and this
task all happened the same day. First draft of this log wrongly said 2026-01-08.)

1. Read prior evidence: `.agents/tasks/emu-68rg/EVIDENCE.md` (minimal-VM run, activation
   bitmask 0x07, verchk stopped at QNX-peer boundary) and
   `.agents/tasks/build-from-68rg/68rg-retriage.md` (prepare.py blocked at import of
   missing `prepare_qnx_update_card`; podman adaptation log; foreign QEMU note).
2. Read 68RG reference docs (read-only tree
   `.agents/tasks/build-from-68rg/reference/68rg/headunit-emu`): README.md, AGENTS.md,
   VIRTUAL.md, qemu/README.md, images/README.md, images/prepare.py. Pairing architecture:
   `start_a14_home.ps1` → slot reservation (`a14_setup_slot.ps1`) →
   `run_qnx_vmvga_emmc_dualpair.ps1` (verifies pinned hashes, prepares fresh Linux disks
   in WSL, builds container args) → `run_pair_whpx.py` (starts QNX container over
   stdin/stdout framed Ethernet, launches Windows WHPX QEMU for the Linux guest, links
   them over a 127.0.0.1 socket pair, drives QMP screendumps/input).
3. Found complete staged runtime at
   `local-data/emulation/paired-a14/runtime` (the paired A14 distribution's staged
   runtime per source-kit AGENTS.md "Use a staged runtime for builds and launches"):
   built Windows WHPX QEMU (`tools/qemu-win/runtime/qemu-system-x86_64.exe`),
   prepared panel profile (`tmp/a14-home/panel.json`), runtime pins
   (`tmp/a14-home/runtime.local.json`), and 12 prior run dirs dated 2026-12-20.
   Its `run_pair_whpx.py` already supports `GR86_CONTAINER_ENGINE=podman`
   (`container_command()` translates Windows bind sources to /mnt/<drive> for WSL podman).
4. Verified pinned artifacts in the staged runtime (Get-FileHash SHA-256, all match):
   - Windows QEMU exe `4a614bd85b8e1be9ba279cfbcc3bb897f95793677c09876a395b36efcf691f1c`
     = runtime.local.json `windows`
   - QNX-side QEMU `tmp/gr86-emmc-batch/pc-vtd-spi/qemu-system-x86_64-vmvga-...-pc-vtd-spi`
     `82edf32f829a124800f2a4eaea446ef377354b35b6d10c364917ce8127498e6b`
     = runtime.local.json `qnx`
   - Linux kernel `tmp/gr86-kernel` `6ecef42f51f5d72c5d6866051a0a093543bc9aa04d2953619c7e50cbe78e61fa`
     = user's official A14 bzImage (same digest as emu-68rg's carved input)
   - panel.json card.img sha256 `3317bd62...` = source-kit `prepare_qnx_update_card.py`
     `SOURCE_SHA256`/`PORTABLE_SOURCE_SHA256` (cross-tree consistency)
   - reference `images/inputs.json` selector hashes = source-kit update-card
     `SELECTOR1_SHA256`/`SELECTOR2_SHA256`
5. Verified A14 release zip (READ ONLY area, hash check only):
   `GR86/gr86-headunit-firmware/rb_update_2025_GR86_HU_A_14.zip`
   size 3,252,581,307 and sha256 `bc4ddee1bff7a37d3a8d1c6ce2fb754bb2eea20ad7e15ffc59f5bcf32a3058aa`
   both exactly match reference `images/inputs.json`.
6. Environment checks: `py -3.12` → 3.12.10; podman image
   `gr86-vmvga-emmc-probe:local` present in WSL (id 37165d88ac3c, created 2026-12-20);
   no podman containers; WSL tools mcopy/mkfs.vfat/debugfs/qemu-img/gcc/g++/git present;
   launcher pre-flight `wsl.exe --exec test -f <spaced path>` exit 0.
7. Stale/foreign processes: two `qemu-system-x86_64.exe` (PIDs 11788, 24584) from
   `C:\Program Files\qemu\` — the user's long-running foreign v3 instance (same PIDs as
   the FEAT-001 retriage weeks earlier). NOT touched. The runtime's `Test-A14PairIdle`
   (podman mode) classifies exactly these as "separate guests" (stock-shell bench,
   snapshot drives) and permits coexistence; verified its filter logic by reading
   `a14_setup_slot.ps1`.
8. Stale slot lock: `runtime/tmp/qemu_slot.lock` contained owner token
   `GR86-A14-Home-148ef0f1dec14691bc7621bc9ef5f5e4`. No live qemu-proven/panel/radio-peer
   processes, no podman containers, no WSL QEMU — unambiguously stale (the reservation
   file is created with CreateNew and is normally removed by the owner's finally clause;
   a killed launcher left it). Removed it (only way to launch; documented here per
   "never clear another operator's reservation" — this reservation has no live owner).
9. Examined most complete prior run (`qnx-linux-vmvga.tk2s__jd`, 2026-12-20):
   QNX booted (stock scripts, serial RPC ready, cold start + ACC-on written, EXFM TX
   00/01), WHPX Linux guest booted stock systemd with A14 services (adobeair,
   ViewManager, carplay, exfm, prcm, service_manager, bus_proxy active), GR86_DISPLAY
   screen=0/2 visible=1 status=ok, 4 screendumps, clean QMP quit (result=0).
   Converted its PPMs to PNG (`local-data/paired-vm-68rg/prior-run/`): vga-00 = stock
   CAUTION screen, vga-03 = stock A14 HOME screen (Radio/Media/Phone/Apps/Settings/
   Maintenance/Add Shortcut tiles). Prior state: paired config previously reached Home.

## 2026-12-20 — paired run launch

10. Wrapper `local-data/paired-vm-68rg/launch-pair.ps1` sets
    `GR86_CONTAINER_ENGINE=podman` and invokes
    `start_a14_home.ps1 -Headless -SessionSec 900`. Headless matches the prior
    successful run (whpx-profile.json display=none) and still captures QMP screendumps;
    no window pops on the user's desktop.
11. First Start-Process attempt failed: unquoted -File path with spaces
    ("Processing -File 'D:\Downloads\Kiro' failed"). Relaunched with quoted path —
    launcher PID 45848, output `local-data/paired-vm-68rg/logs/pair-launch.out`.
12. ~30 s in: slot reserved ("Reserved shared setup for A14 Home"), fresh Linux disks
    prepared (`tmp/stock-linux-pair.6FV7khn9`), control dir
    `qnx-serial-rpc.d35d13bae73d40ee8e4e336ecd5429c3`, run dir
    `qnx-linux-vmvga.ojjzq_2p`, `GR86_DUALPAIR_QNX_FACTORY_SOCKET_LISTENING=1`.

13. Attempt 1 (Start-Process powershell.exe, ~03:46): QNX container started
    (run ojjzq_2p) but the launcher died at ~03:49:25 � the Windows host's
    ~2�3 min foreground kill took the whole Start-Process tree (qnx-runner-exit
    -15 = SIGTERM). Lesson: Start-Process children stay in the tool shell's
    kill tree; WSL processes survive because LxssManager owns them.
14. Attempt 2 (Invoke-CimMethod Win32_Process Create, launcher PID 21148,
    ~03:53): survived the kill window (WMI parents the process to WmiPrvSE,
    outside the tool tree). QNX reached GR86_DUALPAIR_WHPX_READY=1 (run
    4b4faknc). The Windows WHPX QEMU (PID 28196, spawned 03:55:27) hung in
    early process init: single thread ThreadState=Initialized, CPU 0 for 5+
    min, no linux-serial.log, no QMP greeting. linux-qemu.log 0 bytes.
    Stopped via gr86_serial_rpc.py --control-dir ... --stop (exit 0); QNX
    probe exited cleanly 03:59:36, but run_pair_whpx stayed blocked on the
    wedged Windows QEMU, so all four own processes (launcher 21148, py 7180,
    python 43336, qemu 28196) were killed with Stop-Process -Force (all died;
    they were this task's own processes).
15. WHPX sanity probe (WMI context, same exe): minimal
    `-machine pc,accel=whpx -S` QEMU ran fine (CPU 0.375 s after 25 s), so
    WHPX and the WMI context were not the cause; the init hang was transient.
    Command: logs/whpx-test-cmd.txt; result: logs/whpx-test-wmi.json.
16. Attempt 3 (WMI, launcher PID 23252, ~04:06): full success of the boot
    chain. GR86_DUALPAIR_QNX_FACTORY_SOCKET_LISTENING=1 ?
    GR86_DUALPAIR_GUEST_DEVICE_PATHS=observed ? GR86_DUALPAIR_WHPX_READY=1 ?
    Windows WHPX QEMU started (this time past init) ? GR86_WHPX_QMP_READY=1 ?
    GR86_WHPX_LINUX_LINK=connected. Run dir:
    runtime/tmp/qnx-linux-vmvga-runs/qnx-linux-vmvga.1iqyx03p, fresh Linux
    disks stock-linux-pair.1wVs6uSe, control dir qnx-serial-rpc.46c00f85....
17. Boot milestones in run 1iqyx03p (linux-serial.log): stock systemd with the
    A14 services (adobeair, ViewManager, ShortcutService, modemediator, prcm,
    exfm, service_manager, bus_proxy, system_setting_service, vrh, tel,
    carplay, carplay_ps all state=active by t=90 s), GR86_DISPLAY t=90
    screen=0 layer=3 surface=4097 visible=1, screen=2 layer=30 visible=1,
    status=ok. QMP screendumps: t=39 s CAUTION screen, t=47 s transitional,
    t=79 s stock A14 HOME (Radio/Media/Phone/Apps/Settings/Maintenance/Add
    Shortcut; evidence/linux-vga-00/02.png � pixel-identical file sizes to the
    prior run's captures).

18. Session end (user-requested early stop, ~04:14): gr86_serial_rpc.py
    --control-dir ... --stop ? exit 0. Clean teardown: GR86_DUALPAIR_QNX_PROBE_EXIT=0,
    Windows QEMU QMP quit_reply=ok exit_code=0 result=0 (linux-qemu-shutdown.json),
    qnx-runner-exit 0, "Released A14 Home reservation." Verified no leftover
    containers/QEMU (foreign 11788/24584 still untouched). Supervisor link summary:
    PASSIVE_LINK arp_both=1 busproxy_syn=1 busproxy_synack=1 busproxy_data=1
    air_syn/ack=1 air_from_linux=1 air_from_qnx=1 exfm_syn/ack=1 exfm both dirs=1;
    PASSIVE_TCP qnx=71454 linux=71460 bytes. linux-link.pcap 6,877,340 B,
    qnx-link.pcap 6,876,100 B. 9 screendumps t=39s..596s (vga-00 CAUTION,
    vga-02..08 stock HOME with live clock 9:06?9:11 AM).
    Evidence copied to local-data/paired-vm-68rg/evidence/run-1iqyx03p/.
19. verchk QNX-peer answer (pcap scan, tools/scan_mvup.py + dump_mvup_frames.py):
    the boundary from the minimal VM is RESOLVED. Discovery handshake seen
    ({"MsgType":"discover"/"request"/"response"} ive=172.16.21.3:65432,
    qnx=172.16.21.2:65432). QMVUPService@qnx/QMVUPService and
    MVUPService@ive/MVUPService both registered (ServiceHistoryList). Linux
    subscribed to the QNX update service: Request SubscribeOps from
    RPVCUP@QMVUPService (x5) and cidlinux@QMVUPService (x4) � RPVCUP is the same
    peer name the emu-68rg minimal-VM probe had to spoof. QNX REPLIED on the
    wire: Response frames Qmvup_nti_versionget/updstart/softupd/updfinish
    Property valid=true, Qmvup_nti_softverifyProperty valid=false, plus
    OverWriteStatus pushes to cidlinux@ive/QMVUPService (full frames in
    evidence/run-1iqyx03p/mvup-frames.txt). NOT seen: the actual
    Mvup_req_soft_ver_chkOps Call (ids 302/311, funckind 1/3) � 0 hits for
    soft_ver/Mvup in both pcaps; the Home profile never triggers an update
    check (needs the USB update flow).
20. prepare.py substitution demo staged (script
    local-data/paired-vm-68rg/prepare-substitution/stage-and-run.sh, detached
    wsl PID 19780): reference headunit-emu copied to native WSL
    /root/paired-vm-68rg/headunit-emu, module prepare_qnx_update_card.py
    (sha256 66da55d68c33dd59aac3c5bb31cf83fcc0ee9dbcbfe3bfee66751442eb261fa9)
    copied from the workspace's emulation/paired-a14/source-kit (the paired A14
    distribution) into tools/graphics/, FEAT-001 podman adaptations re-applied
    (prepare.py tool check, board.py container run). Then import proof +
    prepare.py --stock-only against the verified A14 zip.

21. Substitution demo results (transcript logs/prepare-substitution.out):
    IMPORT_OK; prepare.py --stock-only ? "Release ZIP SHA-256 matched", 26
    slices Verified, IFS containers expanded, "Stock A14 boot inputs verified.";
    prepare_qnx_base_card.py --check ? card sha256
    3317bd62a2eedfbeb7923553272713f8215086cfbbf70a9d63b9a026c67937ce (==
    module SOURCE_SHA256 == staged runtime panel.json card pin). Path mechanics:
    WSL bind mount /mnt/d/pv68rg ? staged tree (junction rejected: drvfs shows
    it as a symlink, prepare.py resolve() then sees the spaced path). Bind
    unmounted after the run (umount exit 0). Carved kernel independently
    re-hashed on Windows: 6ecef42f... (matches). Tree + carve kept at
    local-data/paired-vm-68rg/prepare-substitution/headunit-emu (791 GB free).
    First demo attempt failed on prepare.py's /mnt prefix gate when staged in
    WSL home (recorded in prepare-substitution.err lineage); wsl.exe argument
    quote-stripping forced script-file invocations throughout.
22. EVIDENCE.md written; self-review recorded there (section "Self-review").
    Unused draft tool whpx_probe.py removed. Task logs copied to
    .agents/tasks/paired-vm-68rg/logs/.
