# GR86 A14 emulator handoff

Start here on the receiving PC. This source kit targets the TG1CMM A14 QNX and Linux pair. The QNX guest uses the patched VMVGA build in a Linux container. The Linux guest uses Windows Hypervisor Platform (WHPX). A separate Windows panel sends input to the virtual board.

The ZIP contains source, tests, patches, build instructions and integrity hashes. Supply your own unchanged A14 archive and any licensed development inputs required by [the image guide](images/README.md). Build QEMU locally using [the QEMU guide](qemu/README.md). No compiled QEMU, full checkout, firmware payload, VM disk, personal profile, run history or phone material is supplied. Keep all locally generated profiles, guest data, logs and credentials on the receiving PC. Use only simulated disks and virtual links.

## Instructions for the receiving agent

Verify the extraction, check both build guides for prerequisites, build and pin the two hosts, then prepare the projection profile. Run `-CheckOnly` before the first visible Home session. Record the exact step and the first failing check if you cannot continue. Keep archive verification, compilation, guest boot and optional media results separate in your report.

### Validated on the build PC

Both patched QEMU hosts compiled from source. A clean local trial rebuilt the guest disks, SDK helper, display, telephone and receiver profiles and official NTFS fixture. The headless WHPX guest rendered stock Home at 800 × 480. Panel input opened Dealership Mode. Tablet input opened Software Update. Both read-only volumes mounted, all six release files passed readback, and the factory service read the manifest. The emulated vehicle supplied zero-valued assembly data and the updater reported no match. No installation was performed.

One earlier build stalled before `firstMeterDrawing`. The successful run included the same window-buffer observer as the reference setup. A single successful boot cannot establish the reason for that stall. The runtime Dockerfile passed a fresh build check. The live trial used an existing local runtime image. This has not been tested on a second PC or in a car. See [AGENTS.md](AGENTS.md) for ownership and evidence rules.

For the latest software-update experiment, use `--model-fixture --qnx-events` on the **first** image build as described below. The optional model is a [public GR86 receiver revision](https://ahparts.com/buy-used/2023-toyota-gr86-radio-receiver-w-display-assy-86201cc660/624418-1). It supplies a product number to the empty simulated board. The stock manifest reader received that number and the earlier assembly error disappeared. This does not confirm a version offer. In the blank-board control the Linux and QNX component finish messages preceded a failed configuration switch. Scene 806 remained visible after reopening Software Update. Treat the per-disk and QNX event counters as experimental. No vehicle deployment or physical access tooling is included.

## 1. Verify the extraction

Use an empty local NTFS folder such as `C:\GR86`, with a short ASCII path containing no spaces, commas, redirects or junctions. Preserve filenames, case and LF line endings. Work from that root in PowerShell. In WSL, explicitly change to the same directory, for example `cd /mnt/c/GR86`. Check `pwd -P` before building images. The path must use the mounted drive, since a directory inherited from Docker can resolve to a temporary mount.

Use 64-bit Windows, x64 CPython 3.12 with the `py` launcher and .NET Framework 4.x with the 64-bit C# compiler. Start with the offline checks before supplying any private files.

```powershell
py -3.12 -B verify.py --test
```

The verifier checks `SHA256SUMS` and parses every bundled Python file. Tests use local fixtures. Platform-specific tests, optional controller dependencies and tests requiring local images can be skipped. A missing or changed listed file is a reason to re-extract. The manifest checks transfer integrity. Use a separately supplied archive digest to confirm the origin.

## 2. Prepare the host

Enable virtualization and Windows Hypervisor Platform. Use WSL 2 with x86-64 Ubuntu 22.04 named `Ubuntu` and Docker Desktop in Linux containers mode with WSL integration. Ensure the workspace drive is accessible in both. Plan for tens of GiB of free disk space for the builds, original archive and disposable root copies. Leave additional RAM for both guests. The stock USB build also uses a sparse 16 GiB memory file and holds one archive member in memory at a time.

Install the following in Ubuntu, plus the build requirements from the two linked guides.

```bash
sudo apt-get update
sudo apt-get install -y build-essential binutils git curl ca-certificates pkg-config \
    python3 python3-venv tar xz-utils dpkg-dev e2fsprogs fdisk qemu-utils \
    libwayland-dev libwayland-bin wayland-protocols libxkbcommon-dev \
    ntfs-3g ntfs-3g-dev mtools dosfstools
python3 -B verify.py --test
```

The source integrity checks and unit tests work offline. Initial builds need access to the pinned upstream sources, Debian archives and container inputs unless you have already cached them.

## 3. Rebuild both QEMU hosts

Follow [qemu/README.md](qemu/README.md) for the exact commits, patches, VMVGA dependencies and container. Follow [the Windows build guide](tools/graphics/portable/WINDOWS.md) for the native WHPX executable and runtime. Both patch sets have before-and-after checks. Keep the two source trees separate. Use the SHA-256 values from the reviewed builds in this PowerShell command, replacing both placeholders. If the QEMU guide already ran this step, a matching repeat is safe.

```powershell
py -3.12 -B tools/graphics/portable/pin_runtime.py --qnx-sha256 '<QNX_BUILD_SHA256>' --windows-sha256 '<WINDOWS_BUILD_SHA256>'
```

The helper rehashes the installed binaries and writes `tmp/a14-home/runtime.local.json`. It refuses to overwrite a different pair. WHPX and Docker availability still require a separate launch check.

## 4. Build the private guest inputs

Follow [images/README.md](images/README.md) for the local QNX 7.0 SDK container and OpenWFD headers. A convenient archive location also used by the optional stock-media builder is `US/rb_update_2025_GR86_HU_A_14.zip`. The expected archive digest and member set are in `analysis/graphics/a14-stock-usb-hashes.json`. Keep the ZIP intact. Use `--stock-only` for an initial extraction check. The full build requires an available local SDK image. Pass `--sdk-image` if its local name differs from the default.

```bash
python3 -B images/prepare.py --zip US/rb_update_2025_GR86_HU_A_14.zip --profile projection
```

To reproduce the model-specific update trial instead, use the following command in a fresh extraction after building both hosts. Keep the same options on resume. The first command above remains the empty-board control.

```bash
python3 -B images/prepare.py --zip US/rb_update_2025_GR86_HU_A_14.zip --profile projection --model-fixture --qnx-events
```

The builder records its completed stages under `tmp/a14-home/stages`. Repeating the same command checks completed stages and resumes the remaining ones. Paths and hashes are local, so move the source handoff before generating these inputs.

The projection profile includes the touch display and switch panel. It also supports isolated controller, receiver and USB tests. Its staging uses `tools/graphics/portable/prepare_graphics.py` to verify selected A14 libraries, derive Mesa from the pinned Debian Stretch archive and build the software H.264 libraries locally. The codec check inspects SONAMEs and glibc symbol versions. Local build hashes stay with the new machine. An alternative `--profile panel` creates the simpler panel profile. Use its launcher without `-ProjectionLink`.

## 5. Verify Home, then launch

Run one command at a time. Let each finish before using the next. From the project root in PowerShell, check the staged profile and then start a bounded visible session.

```powershell
$homeScript = '.\tools\graphics\start_a14_home.ps1'
& $homeScript -ProjectionLink -CheckOnly
& $homeScript -ProjectionLink -SessionSec 900
```

`-CheckOnly` validates the selected local image chain without reserving the emulator or booting either guest. It does not test the hypervisor, launch Docker or validate every optional drive. With the visible pair, wait for the 800 x 480 Home view. Use the mouse as the tablet. Home uses the emulated front-panel switch. Contextual shortcuts such as Media, Apps and Settings require the matching A14 screen. A missing phone or empty media list can be normal on an isolated boot.

During a run, note the output values `GR86_DUALPAIR_LINUX_DISKS` and `GR86_SERIAL_RPC_CONTROL_DIR`. They identify the disposable disks and the active control folder. To end a ready session early from a second PowerShell, use the exact control directory from that run.

```powershell
py -3.12 -B tools/graphics/gr86_serial_rpc.py --control-dir '<CONTROL_DIR>' --stop
```

Wait for the owner process to report release. The launcher reserves `tmp/qemu_slot.lock`. If release fails, check Windows processes, Docker and WSL for an active guest or controller before recovery. Keep the lock while any owner is active. Never build an image on top of a running profile.

## 6. Test USB

First test the small synthetic media fixtures. They require the projection profile and no owner archive beyond the image build.

```powershell
& $homeScript -ProjectionLink -TestUsbMedia -CheckOnly
& $homeScript -ProjectionLink -TestUsbMedia -SessionSec 300
```

For the optional official media test, start with the projection profile and an idle emulator. Use [VIRTUAL.md](VIRTUAL.md) for additional receiver and controller tests. Stage the telephone and receiver once per projection build. Skip those two shell commands if the matching profiles already exist. The USB helper hashes all three roots, compares the receiver's embedded snapshot to the staged source and checks the two USB observers and serial summary. It records `usb-stock.json` against the receiver without creating a fourth Linux root.

```bash
bash tools/graphics/stock_systemd_adapter/stage_telephone.sh
bash tools/graphics/stock_systemd_adapter/stage_receiver.sh
python3 -B tools/graphics/portable/usb_observer.py
python3 -B tools/graphics/prepare_qnx_update_card.py --check
mkdir -p tmp/usb-stock-tools
gcc -O2 -Wall -Wextra tools/graphics/a14_ntfs_stream.c -o tmp/usb-stock-tools/stream -lntfs-3g
python3 -B tools/graphics/build_a14_stock_usb.py
```

The stock drive builder verifies the unchanged official ZIP and its members. It creates `tmp/usb-stock-tools/a14-official-update.qcow2` once. The launch attaches that virtual disk read-only alongside the second fixture. The QNX bank model uses a fresh RAM card and guest writes are temporary.

```powershell
& $homeScript -ProjectionLink -TestUsbMedia -StockUpdateUsb -CheckOnly
& $homeScript -ProjectionLink -TestUsbMedia -StockUpdateUsb -SessionSec 1500
```

For unattended observation add `-Headless`. In this mode `stock-usb-io.jsonl` contains cumulative QEMU block counters. Empty counters are unknown. `--qnx-events` enables a guest-local filter that emits only fixed event categories in the QNX serial log. Monitor `GR86_TRACE_STC` for board setup and `GR86_HOME_DLT` for the QNX service events. A worker failure or configuration-switch error takes precedence over individual mirror finish messages. The observer does not confirm an installation.

The time limit bounds the session. Use guest events to judge readiness. For a different archive location, give `build_a14_stock_usb.py` the same `--zip` path as `images/prepare.py`. Once built, `build_a14_stock_usb.py --verify-only` verifies the existing image. During the run, open **Dealer → Software Update** on the emulated unit. Record the screen and stop before confirming an installation. The initial status can persist after the guest finishes mirroring. Leave the page and check it again.

Once stopped, use the exact Linux disk directory printed by that session. The report replays the filesystem journal on a private RAM copy and prints counters and flags. A detected manifest alone does not prove a matching assembly, update progress or completion.

```bash
python3 -B tools/graphics/a14_usb_update_report.py --journal-only tmp/stock-linux-pair.XXXXXXXX/vdf.img
```

Replace `XXXXXXXX` with the run suffix. For an already prepared stopped-run `usb-log-copy.img` in the same directory, pass that filename and omit `--journal-only`.

## 7. Preserve retained Linux files locally

In Ubuntu with both guests stopped, replace `XXXXXXXX` with the real run suffix. Choose a fresh eight-character alphanumeric restore suffix. Keep the original root backing file and its exact local path. The tool verifies the eight archive entries against the source digests, then verifies each restored file and checks the backing reference.

```bash
mkdir -p tmp/usb-stock-tools
python3 -B tools/graphics/a14_emulator_backup.py --backup tmp/stock-linux-pair.XXXXXXXX --archive tmp/usb-stock-tools/private-run.zip
python3 -B tools/graphics/a14_emulator_backup.py --restore --archive tmp/usb-stock-tools/private-run.zip --destination tmp/stock-linux-pair.restore1
```

This archive is private and machine-dependent. It excludes RAM, the QNX card, the USB drives and transient Windows root snapshots. In the update profile the two live root banks use temporary snapshots, so the retained `vdb.img` is unused. These files cannot restore the full running session or the physical vehicle. Do not distribute the archive.

## When a check fails

* A failed source hash means the named bytes changed. Check the extraction tool, line endings and supplied version before rebuilding.
* A stale base, observer or runtime pin means the local build chain differs. Keep each previous build together. Reconstruct from the first changed input in a new extraction and rerun the checks.
* Missing compiler, Wayland, NTFS or QEMU tools indicate an incomplete build host. Use the Windows compiler for the panel and Ubuntu tools for the guest libraries.
* A failed launch with valid inputs still requires checking Docker's Linux image and bind mounts, the Ubuntu drive mapping, WHPX availability, the two runtime builds and RAM limits. Do not assume a successful offline suite proves a working cold boot.

For a handoff to another agent, share this source ZIP and its archive digest. Keep `US/`, `tmp/`, generated runtimes, test results and any licensed dependencies local.
