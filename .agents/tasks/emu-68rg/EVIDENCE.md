# emu-68rg — 68RG emulator build + A14 firmware run evidence

Task: build the GR86 head-unit emulator from the 68RG reference repo (podman in
WSL, never Docker) and demonstrate it running the user's local A14 firmware to a
meaningful milestone. Raw logs: `.agents/tasks/emu-68rg/logs/` (captures) and
`local-data/emu-68rg/` (staging copy, rehearsal tree, full transcripts).

**Result: DONE.** The 68RG QNX-host QEMU built from the pristine reference
snapshot under podman in WSL, then booted the user's A14 firmware (official
`bzImage` + `Linux_rfs.img`, mounted read-only) and reached every named
milestone:

1. `bash qemu/runtime.sh` (podman-backed) → **`QNX host loader and DXVK
   dependencies verified`**, exit 0.
2. Verified US-build activation recipe → **soft_vup Active bitmask `0x07`**
   (`bitmask aeacf6: 07000000`, stable across polls 2–6).
3. Update-media detection → **systemd-udevd running** (pid 620,
   `--children-max=11`), `TAGS=:systemd:`, OEM `dir_name=usb-sda1-2-2-1`,
   read-only vfat mount at `/media/usb-sda1-2-2-1`, `/tmp/usb_path` populated.
4. QNX-peer boundary confirmed: verchk RPC ids 302/311 sent and acknowledged
   locally, `REPLY_RECEIVED False` (expected — no QNX side in the minimal VM;
   matches the documented boundary, not a package rejection).

Environment: Windows 11 host, WSL Ubuntu 22.04 (root), podman 3.4.4, 16 cores,
15 GB RAM. Docker absent (user constraint: podman only). No git commits
anywhere; all outputs uncommitted. `D:\Downloads\Kiro WorkSpaces\GR86` treated
read-only throughout (verified by post-run hashes below). The user's foreign v3
QEMU instance (ports 4464/4465) was left running untouched; this run used
4484/4485 and no host port forwards.

## Build basis

- Source: pristine snapshot `.agents/tasks/build-from-68rg/reference/68rg`
  (hp3721/68RG main zip, 368 files) copied to
  `local-data/emu-68rg/staging/68rg` (robocopy exit 1 = success).
- Sole source adaptation: `headunit-emu/qemu/runtime.sh` lines 25/26/30
  `docker` → `podman` (inspect/build/run; flags unchanged). Same adaptation the
  prior run verified in `build-from-68rg/68rg-retriage.md`.
- Build host: WSL native ext4 at `/root/emu-68rg/headunit-emu` (prior run
  verified `git apply` silently skips patches on drvfs mounts, and
  `qemu/sources.py` patches the QEMU tree, so the build must run on a native
  filesystem). Only artifacts/transcripts came back into the workspace.

## QEMU build (qnx-host) — exact commands

```bash
# script: local-data/emu-68rg/reports/qemu-build.sh
cd /root/emu-68rg/headunit-emu
mkdir -p tmp
export TMPDIR="$PWD/tmp" PYTHONDONTWRITEBYTECODE=1
python3 -m pip install --no-cache-dir --target "$PWD/tmp/qemu-py" \
  'setuptools==81.0.0' 'wheel==0.46.3' 'tomli==2.4.0' 'packaging==26.0'
export PYTHONPATH="$PWD/tmp/qemu-py"
python3 -B qemu/sources.py qnx-host
JOBS=$(nproc) bash qemu/build-host.sh
bash qemu/runtime.sh        # podman-backed loader + DXVK check
sha256sum tmp/gr86-emmc-batch/pc-vtd-spi/qemu-system-x86_64-vmvga-*-pc-vtd-spi
```

Launched detached (the Windows host kills foreground commands at ~2–3 min):

```powershell
Start-Process wsl.exe -ArgumentList '-d','Ubuntu','--','bash','/root/emu-68rg/qemu-build.sh' `
  -RedirectStandardOutput local-data\emu-68rg\reports\qnx-host-build.txt `
  -RedirectStandardError  local-data\emu-68rg\reports\qnx-host-build.err
```

Transcript: `logs/qnx-host-build.txt` (copy) / `local-data/emu-68rg/reports/`
(original). Key output:

```
[1912/1912] Linking target qemu-system-x86_64
Using existing local image gr86-vmvga-emmc-probe:local
QNX host loader and DXVK dependencies verified
4338e982d1b935e01c20ce1a5ac6d2e7cca006d33305c19b0b249be99610748e  tmp/gr86-emmc-batch/pc-vtd-spi/qemu-system-x86_64-vmvga-uart5aee-5ac0-5abc-tx-readback-emmc-batch-classified-handshake-irq-madt-pc-vtd-spi
BUILD_ALL_DONE
```

- Built artifact sha256:
  **`4338e982d1b935e01c20ce1a5ac6d2e7cca006d33305c19b0b249be99610748e`**
  (differs from the prior run's `58a74038…` only because build paths are
  embedded; same pinned QEMU 11.1.1 + qnx-host patch set).
- Device/backend capability check of the built binary (container, `--network
  none`): `qemu-xhci`, `usb-storage`, `usb-net`, `virtio-blk-pci` present;
  netdev backends: socket/stream/dgram/hubport/tap/passt/l2tpv3/bridge/
  vhost-user/vhost-vdpa (no `user` — `--disable-slirp`, confirmed in the meson
  log). Log: `local-data/emu-68rg/reports/check-qemu-caps.sh` output in
  terminal; QEMU emulator version 11.1.1.

## Rehearsal — exact commands

VM launch (`local-data/emu-68rg/rehearsal/start-vm-podman.sh`, detached via
Start-Process): the built QEMU inside its 68RG runtime image
`localhost/gr86-vmvga-emmc-probe:local`:

```bash
podman run --rm --name gr86-emu68rg-rehearsal --network host \
  --cap-drop ALL --security-opt no-new-privileges \
  --env LD_LIBRARY_PATH=/opt/gr86lib --env TMPDIR=/var/tmp --tmpfs /var/tmp:rw,size=6g \
  -v $BIN:/opt/qemu:ro -v $LIBS:/opt/gr86lib:ro \
  -v $HB/tmp/qemu-vmvga-emmc-src/qemu-lf/pc-bios:/opt/pcbios:ro \
  -v "$FW":/fw:ro -v "$STICK":/sticks/stick.img:ro -v "$WORK":/work \
  localhost/gr86-vmvga-emmc-probe:local \
  /opt/qemu -L /opt/pcbios -machine q35 -accel tcg -cpu max -m 3072 \
  -kernel /fw/NAVIHVOS/bzImage \
  -append 'root=/dev/vda rw console=ttyS0 panic=-1 init=/bin/sh' \
  -drive file=/fw/NAVILRFS/Linux_rfs.img,format=raw,if=virtio,snapshot=on \
  -drive file=/sticks/stick.img,format=raw,if=none,id=stick,snapshot=on \
  -device qemu-xhci -device usb-storage,id=stick0,drive=stick \
  -netdev socket,id=n0,mcast=230.0.0.1:1234 \
  -chardev socket,id=mon0,host=127.0.0.1,port=4485,server=on,wait=off,logfile=/work/logs/monitor-B.log -monitor chardev:mon0 \
  -chardev socket,id=ser0,host=127.0.0.1,port=4484,server=on,wait=off,logfile=/work/logs/serial-B.log -serial chardev:ser0 \
  -display none -D /work/logs/qemu-B.log
```

Driver (`local-data/emu-68rg/rehearsal/drive-rehearsal.sh`, detached; tools in
`local-data/emu-68rg/rehearsal/tools/`): wait for the serial shell, monitor
`device_add usb-net,id=net0,netdev=n0`, then the in-guest sequence —
proc/sysfs/tmpfs/mqueue setup, `service_bus.ko` + USB/storage/cdc_ether
modules, `systemd-udevd --daemon --children-max=11` + block trigger, **`ip
link set lo up` first** then `172.16.21.2/32` lo alias + `10.0.2.15/24` on
usb0, serial base64 transfer of the in-guest tools (md5-verified, matches v4
values), `slc_emulator.py 200100000000000000 3600` (listens 0.0.0.0:54534),
`bus_proxy` (v4 args), `service_manager`, `connectmanager_ps`, **`exfm 64 18
128 4 32 5`** (production args), `prcm`, `msoc_ver=TG1CMM160-770`, `soft_vup`
as ivilinux, then the bitmask poll, the udev/media probe, two RPC probes and a
monitor `quit`.

## Observed evidence (emulator measurements)

Guest identity (`logs/serial-B.log`): `Linux version 4.9.52-i915-gvt_qnx-
gbee1507 (ivilinux@hcuuser-VirtualBox) (gcc version 6.2.0 ...) #1 SMP PREEMPT`
with command line `root=/dev/vda rw console=ttyS0 panic=-1 init=/bin/sh` — the
A14 firmware's own kernel and rootfs, unmodified.

Activation (`logs/05-stack.out`, `logs/07-activation.out`):

```
[08:34:05] SLC emulator listening on 0.0.0.0:54534 frame=200100000000000000 interval=3600.0s
[08:34:07] CONN from ('172.16.21.2', 49184)
[08:34:07] SENT frame #0: 200100000000000000
[08:34:07] RECV 11 bytes: 0000000000000000004012
...
--- poll 1 --- bitmask aeacf6: 00000000
--- poll 2 --- bitmask aeacf6: 07000000   (stable through poll 6)
```

Media probe (`logs/08-media-probe.out`):

```
620 /lib/systemd/systemd-udevd --daemon --children-max=11
DEVNAME=/dev/sda1
TAGS=:systemd:
dir_name=usb-sda1-2-2-1
/dev/sda1 on /media/usb-sda1-2-2-1 type vfat (ro,relatime,gid=7000,...)
/tmp/usb_path -> /media/usb-sda1-2-2-1
```

RPC boundary (`logs/09-rpc.out`, `logs/10-rpc3.out`): `SEND (0, 0)` then
`REPLY_RECEIVED False` for both `Mvup_req_soft_ver_chkOps` funckind 1 and 3.

Driver transcript: `logs/driver.out`; per-phase captures `logs/01..10-*.out`;
xfer log `logs/xfer.out` (all guest tool md5s match the v4 rehearsal's values).

## Firmware inputs — identity and post-run integrity (archive inspection)

| Input | Size | SHA-256 | State |
|---|---|---|---|
| `GR86/.../work/carved/NAVIHVOS/bzImage` | 6,485,424 | `6ECEF42F51F5D72C5D6866051A0A093543BC9AA04D2953619C7E50CBE78E61FA` | mounted ro |
| `GR86/.../work/carved/NAVILRFS/Linux_rfs.img` | 3,670,016,000 | `C65A522E3DA7C5FC62E150CBEC83E3F2A51BA82932A7E310A0CAFCCA5E4A7F78` | ro + `snapshot=on`; matches the recorded official carved-rootfs hash |
| `GR86/.../vm-rehearsal-v3/work/vm/stickV2A.img` | 6,442,450,944 | `E36A5BC99C143B4CEC465BEACA58D6BA96FC2BD13F3C5CB75D079CDB6D300FF9` | ro + `snapshot=on`; matches the v4 pre-run record |

All three re-hashed after the run: byte-identical, nothing under the GR86 tree
modified.

## Adaptations vs the v4 rehearsal recipe (all documented, none guest-visible)

1. **`--disable-slirp`** (68RG QEMU configure): slirp `-netdev user,hostfwd=…`
   replaced by `-netdev socket,mcast=230.0.0.1:1234` (needs no peer). bus_proxy
   keeps its v4 args; in v4 the QNX-side fake bus was down the entire run
   (`fakebus-A.err`), so the effective state (NIC up, no QNX bus peer) is
   identical — and activation still reached `0x07`.
2. **Ports** 4484/4485 (v3 foreign instance owns 4464/4465; v4 used
   4474/4475). No host port forwards (v4's tcp/udp forwards fed the dead fake
   bus; not needed).
3. **BIOS path**: the 68RG install ships only the executable, so `-L
   /opt/pcbios` mounts the build tree's `pc-bios/` (contains `bios-256k.bin`)
   into the container. First launch attempt failed with `could not load PC
   BIOS 'bios-256k.bin'`; fixed by this mount.
4. QEMU runs in the 68RG runtime image with `--network host` (serial/monitor
   on 127.0.0.1) instead of runtime.sh's `--network none` loader check;
   `--cap-drop ALL` and `no-new-privileges` kept.
5. Host-side tooling copied from the v4 rehearsal with ports parameterized via
   env (`GR86_SERIAL_PORT`/`GR86_MONITOR_PORT`); guest-side tools byte-identical
   (md5s match v4).

## 68RG vs 2023-unit firmware compatibility

- 68RG was built on a USDM 2024 GR86; the user's unit is a USDM 2023 GR86
  (installed TG1CMM160-770, official A14 base TG1CMM160-980). The A14 update is
  the same distribution 68RG's image manifests pin; the rehearsal boots that
  exact A14 kernel/rootfs and emulates the user's installed version string
  (`msoc_ver=TG1CMM160-770`) per the verified US-build recipe. No
  firmware-revision incompatibility observed: every OEM binary used
  (service_manager, connectmanager_ps, exfm, prcm, soft_vup, systemd-udevd and
  the OEM udev rules) ran from the user's own A14 images.
- The published 68RG zip is missing `tools/graphics/prepare_qnx_update_card.py`
  (upstream packaging gap; verified against the GitHub tree by the prior run).
  It blocks only `images/prepare.py` (the full paired-emulator guest-input
  build), not the QEMU build or this rehearsal. The workspace's
  `emulation/paired-a14/source-kit` contains the module.

## Gaps (honest remainder)

- [GAP] Full paired emulator (QNX guest + Linux Home UI over WHPX with
  `start_a14_home.ps1`) not run in this task: the Windows WHPX host build was
  not rebuilt here, WHPX availability is unverified, and the user's v3 QEMU
  instance is still running. The demonstrated milestone is the Linux-side
  minimal-VM recipe named in the brief.
- [GAP] `images/prepare.py` guest-input build not run (needs the missing
  module; import from the source-kit would be the adaptation — a choice left
  to the paired-emulator workflow).
- [GAP] `REPLY_RECEIVED False` on both verchk RPCs is the documented QNX-peer
  boundary: update eligibility/installation cannot be evaluated without the
  QNX side. A detected manifest does not prove a matching assembly.
- [GAP] The socket-mcast NIC provides link/carrier only; no QNX-side service
  bus was connected (same effective state as v4, where fake_bus was down).
- [GAP] TCG-only run; no KVM/WHPX acceleration measurements.

## Code-quality review note (workspace AGENTS.md)

Changes made: one 3-line `docker`→`podman` substitution in the staged
`runtime.sh`; new host tooling under `local-data/emu-68rg/rehearsal/tools/`
(port-parameterized copies of v4's `vm_console.py`/`xfer_to_guest.py`, new
65-line `monitor.py`, new `wait_boot.py`) and two driver scripts. Review:
(1) `vm_console.py`/`xfer_to_guest.py` duplicate the port constant — a shared
`gr86_net.py` would remove it, but keeping them drop-in compatible with v4 was
preferred (evidence continuity); (2) `drive-rehearsal.sh` embeds in-guest
command text with intentional `|| true`-free semantics — marker-based
verification happens in `vm_console.py`, so silent guest failures surface as
`[MARKER NOT SEEN]` in the per-phase logs rather than aborting the sequence;
(3) no magic numbers added beyond the documented ports (4484/4485, chosen to
avoid the live v3 instance); (4) the `$VC`-variable quoting bug found during
the first run was fixed by a bash function — worth keeping in mind for any
path-with-spaces tooling in this workspace. No dead code, no unused imports.
