# Phase 1 review: hardcoded path fixes

Verdict: APPROVED. No blockers.

## Evidence checked

- `git status`: every Phase 1 file is untracked, so `git diff` is empty. I read each edited file directly instead.
- `prepare_stock_linux_pair_disks.sh:96` now sets `dump_disks="$root_dir/../../../emu-from-hu-dump/staging"`. `root_dir` (line 6) is the runtime dir, so the path resolves to `local-files\local-data\emu-from-hu-dump\staging`, which exists. The script is called on every boot from `run_qnx_vmvga_emmc_dualpair.ps1:346`, so this fix closes the real SOURCE dependency.
- `firmware_vm.py:217` defaults to `local-files/local-data/emulation/paired-a14/runtime`. `Start-Headunit.ps1:8` points at `local-files\local-data\emulation\linux-hmi`, and its `bench` exists. `cluster-page.ps1:10`, `drive_rpc.py:3`, `metcore.py:13` and `readers.py:12` use the `local-files` layout. `Start-HeadunitWithCluster.ps1` is relative and calls `firmware_vm.py cluster`.
- Both `.lnk` files resolve into DEST (`Start-HeadunitWithCluster.ps1` and `.WideOpen.ps1`).
- I grepped `headunit-emu\linux-hmi`, `headunit-emu\paired-a14`, runtime `tools`, runtime `tmp\a14-home`, runtime root files and `.agents\tasks\emu-cluster-1to1` for `Toyobaru-Open-Headunit`. Every text hit is on the coder's historical list: `plan.md`, `review.*`, `context.json`, `FEAT-*.json`, `boot*.out`, `x*-boot.out.txt`, `x-all.err.log`, `nav-stage.err`, `r-redo*.ps1/.log`. In launch-chain scripts and configs I found no `/mnt/<drive>/`, `Downloads` or `Kiro WorkSpaces` absolute paths and no `local-data` paths missing the `local-files` prefix. The only absolute path left is in the unused `prepare_stock_linux_pair_disks.wide-open.sh`, and it points at DEST.
- Boot evidence: `p1-boot-stdout.log` contains `GR86_DUALPAIR_WHPX_READY=1`, `GR86_WHPX_LINUX_LINK=connected` and `GR86_WHPX_PANEL_STARTED=1`. The boot's `block-map.txt` records hu-dump copies for vdd/vde/vdg, and `root-backing.txt` backs onto a DEST image.
- Screenshots opened: Home UI (QEMU `GR86 A14 Home`, tiles and clock), the `GR86 Digital Cluster` default page, the `GR86 Controls` panel, and the cluster showing `FM 1 93.30MHz` after `cluster-page.ps1 audio-fm`. All four match the evidence descriptions.
- Unit test, `py_compile`, `sh -n` and `cluster-page -List` results are recorded in evidence.md step 5.

## Non-blocking note

Stale `__pycache__\*.pyc` files under `headunit-emu\linux-hmi`, `paired-a14\source-kit\tools\graphics` and runtime `tools\graphics` embed the old path as compiled source filenames. These names only show up in tracebacks, and Python recompiles the files when the source changes, so they create no runtime dependency on SOURCE. The coder's historical-refs list does not mention them.
