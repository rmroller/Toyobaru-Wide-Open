# Rebuilding private A14 inputs

Use 64-bit Ubuntu 22.04 in WSL, the tools listed in [README.md](../README.md) and [the QEMU build guide](../qemu/README.md), and Docker Desktop with Linux containers and WSL integration. Allow at least 70 GiB of working space for two source builds and the projection profile. Additional profiles create more private disk copies. The official USB builder uses a 16 GiB memory-backed volume and stages one file at a time. The validation machine had 31 GiB available to WSL.

## What you supply

1. An original unmodified TG1CMM A14 release ZIP. The checked archive has size 3,252,581,307 bytes and SHA-256 `bc4ddee1bff7a37d3a8d1c6ce2fb754bb2eea20ad7e15ffc59f5bcf32a3058aa`. [inputs.json](inputs.json) describes the six inputs extracted from its TG1CMM package. The six top-level USB files are a separate set in [the media manifest](../analysis/graphics/a14-stock-usb-hashes.json).
2. A locally authorized QNX SDP 7.0 development container. It needs `/opt/qnx700/qnxsdp-env.sh`, the QNX x86-64 target, `qcc` and `q++`, Screen, VMware graphics and audio drivers. Select the local image using `--sdk-image` or `GR86_QNX_SDK_IMAGE`. The default is the name of the image used during development. The script passes `--pull never` and disables the build container's network. Do not put credentials, an SDK image or license files in this source kit. A 7.1 SDK has not been validated against these inputs.
3. Network access on the build host for [OpenWFD headers](https://github.com/Robin329/OpenWFD/tree/511d94802d64c5159e9d1f9e2ba709e946ad4a61), the verified Debian user-space packages and the software codec build. Use `--local-openwfd /path/to/mirror` to supply a Git mirror instead.

## Commands in WSL

Change directory explicitly. The following example assumes the owner's ZIP is in `US/`. The file may also stay elsewhere and be supplied by an absolute WSL path.

```bash
cd /mnt/c/GR86
export PYTHONDONTWRITEBYTECODE=1
release=US/rb_update_2025_GR86_HU_A_14.zip
python3 -B images/prepare.py --zip "$release" --stock-only
python3 -B images/prepare.py --zip "$release" --profile projection
```

The first command is optional. It checks the complete archive digest, member geometry and every extracted file digest. The second command creates all required guest inputs for `-ProjectionLink` and the shared switch panel. Use `--profile panel` for a separate display-focused image. Launch that variant without `-ProjectionLink`. Use [the optional USB and virtual profiles](../README.md#6-test-usb) after the projection build.

### How the reconstruction works

- [stock.py](stock.py) reads the original files without mounting them. It extracts the stock Linux root, kernel, QNX root and both selector scripts. It reads the raw FHI loader from QNX6 and parses the hypervisor image through the declared IPK length. The original image trees stay local.
- [board.py](board.py) selects the stock files by digest and offset, takes matching drivers from the local SDK, compiles the display, control and service adapters in an isolated container, and reads back each file on the 128 MiB helper. [helper.json](helper.json) distinguishes firmware offsets, SDK dependencies, included source, derived configs and local build results. SDK and firmware input mismatches stop the build. Locally compiled hashes are reported separately because the compiler can change the output.
- [prepare_qnx_base_card.py](../tools/graphics/prepare_qnx_base_card.py) generates the filesystem layout, disk ID, timestamps and QNX6 volume IDs from emulator constants. Its 1 GiB output starts with a clean A14 bank. The USB profile builds its own 2 GiB RAM card, with separate 600 MiB QNX banks and the original root selector files. Linux uses two independent 3,500 MiB snapshot overlays in that profile.
- [prepare.py](prepare.py) builds a disposable systemd diagnostic root, stages the virtual display and observers, and selects the original AIR/Weston path with an 800 × 480 local view. The host adapters stand in for specific missing devices. The paired environment is not a bit-for-bit boot of the physical hypervisor.

### Resume and failure handling

Private stage records are under `tmp/a14-home/stages/`. Repeating the same build verifies the recorded output digests before reuse. The scripts refuse changed inputs and an active emulator reservation. After changing source, compiler, SDK or release, use a new extraction to avoid stale artifacts. The compiler and per-stage logs may contain local paths. Supply only the error category and failed stage when asking for help.

Neither profile writes to the source ZIP or creates an installable vehicle update. Temporary snapshots provide reproducible tests. Their contents disappear at shutdown. The second virtual USB is a read-only marker disk. A stock mirror completion on the emulator does not demonstrate backup export, rollback, acceptance of a reduced update tree, or applicability to a particular vehicle.
