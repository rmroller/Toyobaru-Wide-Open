# 68RG triage re-verification (FEAT-001)

Scope: claims about https://github.com/hp3721/68RG re-checked against the actual snapshot at
`.agents/tasks/build-from-68rg/reference/68rg` (main-branch zip, 368 files, read-only).
All adaptations happen in the working copy `local-data/build-from-68rg/emu/work/headunit-emu`
(junction `C:\68RG`). Evidence type: archive inspection, unless noted otherwise.

## Verified claims

1. **"build_rootssh.py incompatible with our required output" — VERIFIED, with precision.**
   `root-ssh/firmware-patch-ssh/build_rootssh.py` rebuilds a package preserving every section
   of its input. The official US pkg (parsed with 68RG's own `parse_header` during planning)
   has three sections `NAVIQRFS`+`NAVILRFS`+`NAVIHVOS`, all at `TG1CMM160-980`, so 68RG emits
   a 3-group package; the modeled US updater requires the two-group `NAVIHVOS`+`NAVILRFS`
   shape (GR86 `findings.md:596`, prior on-unit "unsuccessful" with a wrong shape).
   `bump_version()` increments trailing digits (`TG1CMM160-980`→`TG1CMM160-981`); the required
   candidate is `TG1CMM161-980` (clears the `strncmp` bytes `[6:13]` last-7-chars gate against
   installed `TG1CMM160-770`). `_linux_path()` asserts drive `C:` and no spaces; this workspace
   is `D:\` with spaces. Its sshd payload sets `PermitRootLogin yes`,
   `PasswordAuthentication yes`, `PermitEmptyPasswords yes`.
   (Adapted in FEAT-002 tooling, not in FEAT-001.)

2. **"3-group layout" — VERIFIED** as stated above: official package is 3-section; the
   required custom shape is 2-group.

3. **Firewall/libiptc analysis — VERIFIED informative.**
   `root-ssh/firmware-patch-ssh/README.md` documents `libiptc-so_set_replace.blob` runtime
   policy reloads and the 15 s re-insert loop (`payload/gr86-ssh-firewall.sh`, all-interface
   ACCEPT for TCP 5657 + ICMP).

4. **No WiFi station support — VERIFIED GAP.** 68RG ships no WiFi configuration at all (its
   author's unit reached the LAN by an undocumented path). Station mode must be added as a
   FEAT-002 adaptation using the stock CSR WEXT stack (`unifi_sdio.ko`,
   `wpa_supplicant -D wext`, `eth_wifi` via `70-wifi-net.rules`; evidence extracted from the
   official rootfs). [GAP] stock-driver station association on hardware stays unverified until
   measured; never a reason to ship AP mode.

5. **Docker assumption — VERIFIED.** Live container-binary invocations in the emulator tree:
   - `headunit-emu/qemu/runtime.sh:25,26,30` (`docker image inspect` / `docker build` /
     `docker run` for the QNX-host loader check)
   - `headunit-emu/images/prepare.py:166` (tool check requires `docker`)
   - `headunit-emu/images/board.py:124` (`docker run` of the QNX SDK image; called by
     `prepare.py` via `board.build`)
   - `headunit-emu/tools/graphics/stage_a14_panel.sh:17` and
     `tools/graphics/stage_stock_boot_trace.sh:89` (`docker run`; not on the FEAT-001 path —
     neither is invoked by `prepare.py`'s stage chain or by the Home launcher)
   - `headunit-emu/tools/graphics/run_pair_whpx.py:831,1015` (Windows-side
     `subprocess.Popen(["docker","run",...])` + `docker stop` for the QNX container during a
     paired run; reached only in item 7's emulator run)
   Remaining `docker` matches are variable/parameter names, comments and docstrings.
   Docker Desktop is absent on this machine; podman 3.4.4 is present in WSL Ubuntu 22.04
   (user constraint: podman only, never install/invoke Docker).

## Claims NOT confirmed

6. **"HV-lab flags" — NOT CONFIRMED as stated.** 68RG contains no HV-lab packaging flags.
   Hypervisor references are emulator guest-device models (`qemu/windows-hydra.patch`
   Apollo Lake north GPIO, `qemu/qnx-host.patch`, `images/stock.py` hvImage geometry checks).
   The package path never touches NAVIHVOS content; signed members stay byte-identical
   either way.

## Podman adaptation log (working copy only)

All edits in `local-data/build-from-68rg/emu/work/headunit-emu` (= `C:\68RG`); the reference
snapshot is untouched. Format: file:line before → after.

1. `qemu/runtime.sh:25` `docker image inspect` → `podman image inspect`
2. `qemu/runtime.sh:26` `docker build --tag "$tag" -` → `podman build --tag "$tag" -`
3. `qemu/runtime.sh:30` `docker run --rm --network none ...` → `podman run ...` (flags
   unchanged; podman 3.4.4 accepts `--rm --network none --read-only --cap-drop ALL
   --security-opt no-new-privileges --env -v`)
4. `images/prepare.py:166` tool check `'docker'` → `'podman'`
5. `images/board.py:124` `run('docker', 'run', '--rm', '--pull', 'never', ...)` →
   `run('podman', ...)` (flags unchanged; podman 3.4.4 supports `--pull never`, `--tmpfs`,
   `--read-only`, `--cap-drop ALL`, `--security-opt=no-new-privileges`)

Environment notes (no file changes): podman short-name resolution to docker.io works
non-interactively on this WSL (`podman pull debian:trixie-slim` exit 0), so
`qemu/runtime.Dockerfile`'s `FROM debian:trixie-slim` needs no edit. The SDK image is pulled
fully-qualified (`docker.io/cerroy/qnx700:1.0`); `prepare.py` is run with
`GR86_QNX_SDK_IMAGE=docker.io/cerroy/qnx700:1.0` so the `--pull never` container run resolves
the local tag without prompting.

Not adapted here (not on the FEAT-001 build path): `tools/graphics/stage_a14_panel.sh:17`,
`tools/graphics/stage_stock_boot_trace.sh:89`. Windows-side run-path invocations
(`tools/graphics/run_pair_whpx.py:831,1015` and the `docker ps` in
`tools/graphics/a14_setup_slot.ps1`) would be adapted at plan item 7; item 7 never launched
(see blockers below), so they remain unmodified.

## Newly discovered environment/tooling facts (FEAT-001 execution)

7. **git apply is broken on this WSL2 drvfs mount — VERIFIED by minimal repro.**
   `git apply` of any new-file patch onto a tree under `/mnt/c` or `/mnt/d` prints
   `Skipped patch '<file>'` for every entry and exits 0 without writing anything; the same
   commands on native ext4 work (repro script: `tmp/test-apply2.sh` in the working copy;
   transcript `local-data/build-from-68rg/reports/poll.txt` era). Consequence:
   `qemu/sources.py` exports (which patch QEMU) must run on a native WSL filesystem.
   Adaptation: exports + QNX-host build + `runtime.sh` ran in native `/root/gr86-native/headunit-emu`
   (WSL home, per parent's allowed approach); verified artifacts were copied back into the
   workspace `tmp/` (`gr86-emmc-batch/`, `qemu-vmvga-emmc-runtime/`, `vmvga-runtime-20261217/`,
   `qemu-hydra-src/qemu-lf` + `source.ready`; copy hash record `tmp/qnx-host-copied.sha256`).

8. **Junction + Python `resolve()` — VERIFIED incompatibility, adapted.**
   `C:\68RG` as a junction to the workspace works for bash/MSYS/podman, but:
   (a) in WSL the junction appears as a symlink, so `Path(__file__).resolve()` yields the
   spaced physical path and `images/prepare.py`'s space-free ROOT regex rejects it;
   (b) MSYS2 bash resolves junctions when setting the Win32 cwd, so every native Python
   child inherits the spaced physical cwd — `os.path.abspath` cannot recover the junction
   path, and `windows_build.py`'s "no spaces in workspace" check fires.
   Adaptation (working copy only, junction per parent's allowed approach
   `C:\68rg-junc -> <workspace>\local-data\build-from-68rg\emu\work\headunit-emu`):
   - `tools/graphics/portable/build_windows.sh`: export `GR86_ROOT_WINDOWS="$(cygpath -m "$root")"`.
   - `tools/graphics/portable/windows_build.py`: ROOT/HERE taken from `GR86_ROOT_WINDOWS`
     when set (fallback = original `__file__` resolution); `clean()` accepts both the
     junction basis and its resolved target; `install()` passes `copy.resolve()` to
     `whpx_runtime.inventory` (whpx_runtime uses its own resolved ROOT basis throughout
     and needed no change). `pin_runtime.py` and `sdio_lab/whpx_runtime.py` are
     internally consistent under the junction and are unmodified.
   A brief attempt to run from a real `C:\68RG` directory was reverted at the parent's
   direction (all work products stay in the workspace); `C:\68RG` was deleted and only the
   `C:\68rg-junc` junction remains.

9. **`images/prepare.py` cannot run at 68RG HEAD — upstream source gap [BLOCKER].**
   `prepare.py` line 20 imports `tools/graphics/prepare_qnx_base_card.py`, whose line 26
   imports `prepare_qnx_update_card` — a module that exists neither in the reference zip
   snapshot nor upstream (verified: GitHub tree listing, blob 404, and the single-commit
   repo history has no such path). The repo's only commit is "Initial Commit"
   (71ef6e1, 2026-12-20). The missing module supplies the QNX6/card primitives and pinned
   constants (`OLD_PARTS`, `GENERIC`, `SELECTOR1_SHA256`, `PORTABLE_SOURCE_SHA256`,
   `RAM_STORE`, `_crc`, `_dirent`, `_partitions`, `_selector`, ...). Without it
   `prepare.py` dies at import time (transcript:
   `local-data/build-from-68rg/reports/guest-inputs-build.txt`), so guest inputs
   (plan item 6) and the emulator run (plan item 7) are blocked at the source level,
   independent of podman/WHPX. Reimplementing the module is possible in principle (QNX6
   layout is verifiable against the stock `QNX_rfs.img`) but is a product decision, not an
   adaptation; reported via send_message warning.

10. **Foreign QEMU processes on the host [single-operator rule].**
    At the item-7 pre-launch check, two `qemu-system-x86_64.exe` processes from
    `C:\Program Files\qemu\` were running (PIDs 11788, 24584; details in
    `local-data/build-from-68rg/reports/foreign-qemu.txt`). No workspace slot lock, no
    podman containers, no WSL QEMU. Per 68RG AGENTS.md these are a foreign reservation;
    they were not touched and the launcher was not started.
