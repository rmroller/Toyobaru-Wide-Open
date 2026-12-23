# Rebuilding the two QEMU hosts

Start in the extracted directory in Ubuntu WSL. Both builds use [QEMU v11.1.1](https://github.com/qemu/qemu/tree/c3d48b7d1e89604920e5b81b91140c2ad39a1943) at `c3d48b7d1e89604920e5b81b91140c2ad39a1943`. Each patch has its own clean base. Never apply both to the same directory.

| Role | Source before the patch | Patch and digest list |
| --- | --- | --- |
| Linux executable for the QNX host VM | QEMU plus the `hw/` tree from [qemus/qemu-vmvga](https://github.com/qemus/qemu-vmvga/tree/d5bb723f0f152440daf4e9dbc8c7568f6d40be4c) at `d5bb723f0f152440daf4e9dbc8c7568f6d40be4c` | [qnx-host.patch](qnx-host.patch) and [35 paths](qnx-host.json) |
| Windows WHPX executable for the Linux VM | Unmodified QEMU | [windows-hydra.patch](windows-hydra.patch) and [9 paths](windows-hydra.json) |

[sources.py](sources.py) fetches the named commits into private local Git storage. It exports the source with LF endings, checks the preimage of every change, runs `git apply --check`, applies the patch and checks the resulting files. The Git revisions of keycodemapdb, Berkeley SoftFloat, TestFloat and device tree compiler come from QEMU's pinned Meson wrap files. It also copies QEMU's Meson package files into the two Berkeley subprojects. The Windows build uses a system device tree library.

## Ubuntu host

Use the packages in [the main guide](../README.md), then run the following from the root. Ubuntu 22.04 needs Python TOML support. Keep compiler scratch files and the Python wheels inside the extraction.

```bash
cd /mnt/c/GR86
sudo apt-get install -y gcc g++ make cmake ninja-build pkg-config python3-pip \
    python3-venv libglib2.0-dev libpixman-1-dev libcapstone-dev libpng-dev \
    libudev-dev libzstd-dev zlib1g-dev liblzo2-2
mkdir -p tmp
export TMPDIR="$PWD/tmp" PYTHONDONTWRITEBYTECODE=1
python3 -m pip install --no-cache-dir --target "$PWD/tmp/qemu-py" \
    'setuptools==81.0.0' 'wheel==0.46.3' 'tomli==2.4.0' 'packaging==26.0'
export PYTHONPATH="$PWD/tmp/qemu-py"
python3 -B qemu/sources.py qnx-host
JOBS=6 bash qemu/build-host.sh
bash qemu/runtime.sh
```

Keep the executable SHA-256 printed by [build-host.sh](build-host.sh) for the Windows pin step. The script builds the x86-64 target with TCG and the A14 PCI, serial, I²C, SPI, eMMC, interrupt, ACPI and VMVGA models in a single Meson graph. It installs the executable under `tmp/gr86-emmc-batch/pc-vtd-spi/` and copies the Ubuntu 22.04 Capstone 4 runtime into `tmp/qemu-vmvga-emmc-runtime/`. Other distributions may produce an incompatible ABI.

[runtime.sh](runtime.sh) verifies the native [DXVK v2.7.1](https://github.com/doitsujin/dxvk/releases/tag/v2.7.1) archive, stages the 64-bit libraries and checks the executable's loader in Docker. It reuses `gr86-vmvga-emmc-probe:local` if installed. For a fresh tag it builds [runtime.Dockerfile](runtime.Dockerfile) with an empty build context. If the loader reports missing libraries, match the host dependencies and the container before booting.

## Windows host

Run `python3 -B qemu/sources.py windows-hydra` once in Ubuntu from the same folder. Follow [WINDOWS.md](../tools/graphics/portable/WINDOWS.md) in MSYS2 MINGW64 to compile WHPX, GTK and SLIRP, stage the runtime DLLs and print the second SHA-256. Record both local hashes using [the main guide](../README.md). The launcher verifies local manifests. Rebuilds on different toolchain revisions can change binary hashes.

## Recovery and provenance

The source exporter refuses to overwrite an existing export. A successful export has a `source.ready` file beside `qemu-lf/`. Rerun the build script directly after a compiler interruption. If a source fetch was incomplete, use a fresh extraction or preserve that failed export separately. `--local-qemu` accepts a Git repository with the corresponding Git repositories available under `subprojects/`. `--local-vmvga` accepts a Git mirror of the VMVGA project. Local mirrors are read via `git archive` at the named revisions.

QEMU and the added emulation code are subject to their respective upstream licenses. Review QEMU's [COPYING](https://github.com/qemu/qemu/blob/c3d48b7d1e89604920e5b81b91140c2ad39a1943/COPYING) and per-file notices before redistribution. The QEMU tree, DXVK package, Microsoft and QNX SDKs, compiled hosts and runtime DLLs are external build inputs or local results. This kit includes no redistribution license for third-party firmware.
