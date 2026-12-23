# Paired QNX and Linux A14 emulator

The [source kit](source-kit/README.md) builds a QNX VMVGA guest and a Windows WHPX Linux guest. Its internal directory layout and SHA-256 manifest are part of the distribution. The kit has its own [agent instructions](source-kit/AGENTS.md) and [virtual test guide](source-kit/VIRTUAL.md).

## Open the head unit and cluster

Double-click **Launch GR86 Emulator with Cluster.lnk** in this directory. The PowerShell entry point is [Start-HeadunitWithCluster.ps1](Start-HeadunitWithCluster.ps1). Run it with `-CheckOnly` to verify the pinned guest images or `-Package` to select another prepared runtime.

This workstation has the paired runtime under `local-data/emulation/paired-a14/runtime` in the repository. It includes both QEMU builds, their libraries and ROMs, the kernel, QNX images, and the prepared Linux and card images. Each launch creates fresh guest disks there. The installed host dependencies are Windows WHPX, Python 3.12 with Tk, and the WSL distro named `Ubuntu` with Podman, qemu-img and e2fsprogs. To restore the saved Podman runtime offline, run this from the repository root in Ubuntu:

```sh
podman load -i local-data/emulation/paired-a14/gr86-vmvga-emmc-probe.oci.tar
```

**GR86 Controls** opens beside the center display. It has Home, Back, Phone, Apps, Radio, Media and Settings, plus Dealer menu and Factory menu. Use **−** and **+** or the mouse wheel to turn Power / Volume and Tune / Scroll. Hold **Push**, **Seek down** or **Seek up** with the left mouse button to keep that switch down in the guest. The knobs and Seek switches become available when the QNX panel helper is ready. The two menu buttons send the stock service-menu button sequences.

The cluster shortcut starts a parked, ignition-on bench. After the initial black frame, the factory QNX renderer opens its navigation information page with a stationary heading. The window shows the time until the first complete frame. The center display opens after its QNX services are ready. To reproduce the accessory-power baseline, set `$env:GR86_PARKED_METER_INPUTS = '0'` before running the PowerShell entry point.

The emulator supplies the ignition and page selection. Its graphics adapter converts the original ETC2 artwork for the VMware ES2 driver. The cluster UART still has no meter ECU peer. The full speedometer, tachometer and telltales have not been reproduced.

For a black meter, use the session directory printed after `GR86_SERIAL_RPC_CONTROL_DIR=`. Once Linux Home appears, these read-only checks report the original renderer's buffer and scene state, then the handshake stages recorded in the guest meter log. Run them from the prepared runtime directory in PowerShell.

```powershell
$session = Read-Host 'Paste the session directory'
$python = uv python find 3.12
& $python -B tools/graphics/gr86_serial_rpc.py --control-dir $session --probe-meter
& $python -B tools/graphics/gr86_serial_rpc.py --control-dir $session --probe-meter-link
```

The [integration patch](../linux-hmi/a14-digital-cluster.patch) applies to a working copy of the source kit. The source kit's build guide uses a short path for a fresh build. The [SDK container definition](sdk/Dockerfile) and [SDK file inventory](sdk/qnx700_tree.txt) are included.

Run the following from `emulation/paired-a14/source-kit/` to check the distribution. The tests use additional host tools including GCC.

```sh
python -B verify.py
python -B verify.py --test
```
