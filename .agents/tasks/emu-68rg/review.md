# Review — emu-68rg (68RG emulator build + A14 firmware run)

Verdict: **APPROVED**. Reviewed EVIDENCE.md, all logs under `.agents/tasks/emu-68rg/logs/`, the FEAT-001 spec, the staged source tree, rehearsal scripts, and spot-checked firmware integrity. The claimed milestone is genuinely demonstrated and all hard constraints were respected.

## Milestone verification

1. **Build (podman, WSL, no Docker).** `logs/qnx-host-build.txt` shows `[1912/1912] Linking target qemu-system-x86_64`, `QNX host loader and DXVK dependencies verified`, artifact sha256 `4338e982d1b9...48e`, and `BUILD_ALL_DONE`. No `docker` invocation anywhere in the transcript. The staged tree (`local-data/emu-68rg/staging/68rg`) was compared against the pristine reference snapshot via `robocopy /L /E`: exactly one file differs (`qemu/runtime.sh`, 0 extras, 0 mismatches), and `git diff --no-index` confirms the difference is precisely the claimed 3-line `docker`→`podman` substitution at lines 25/26/30 with flags unchanged. Claim verified.

2. **Boot of the user's A14 firmware.** `logs/serial-B.log` line 1: `Linux version 4.9.52-i915-gvt_qnx-gbee1507 (ivilinux@hcuuser-VirtualBox) ... #1 SMP PREEMPT Mon Jun 26 21:41:18 JST 2023` with command line `root=/dev/vda rw console=ttyS0 panic=-1 init=/bin/sh` — the A14 kernel, matching the launch script's `-kernel /fw/NAVIHVOS/bzImage -append '...'`. Spot-check: sha256 of the actual `GR86/.../NAVIHVOS/bzImage` on disk is `6ECEF42F51F5D72C...E78E61FA`, byte-identical to the hash recorded in the EVIDENCE table.

3. **Activation bitmask 0x07.** `logs/05-stack.out`: SLC emulator listening on 0.0.0.0:54534, `CONN from ('172.16.21.2', 49184)`, frame `200100000000000000` sent, 11-byte reply received. `logs/07-activation.out`: `bitmask aeacf6: 00000000` at poll 1, `07000000` at poll 2, stable through poll 6, with slot states transitioning (slot0/2 → state 2, slot1 → state 8). `logs/06-prcm-softvup.out`: prcm created `/tmp/prcm/current_phase/1`, `msoc_ver=TG1CMM160-770` written, soft_vup running as ivilinux (pid 772). Consistent with the verified US-build recipe as described.

4. **Update-media detection with systemd-udevd.** `logs/03-udevd.out`: udevd 230 started with `--children-max=11`. `logs/02-modules.out`: the attached stick enumerated as `QEMU USB HARDDRIVE` → `sda1`. `logs/08-media-probe.out`: pid 620 `/lib/systemd/systemd-udevd --daemon --children-max=11`, udevadm shows `TAGS=:systemd:` and OEM `dir_name=usb-sda1-2-2-1`, `/dev/sda1 on /media/usb-sda1-2-2-1 type vfat (ro,...)`, `/tmp/usb_path` populated. Matches the claim exactly.

5. **QNX-peer boundary.** `logs/09-rpc.out` / `10-rpc3.out`: verchk RPC ids 302/311 (`Mvup_req_soft_ver_chkOps` funckind 1 and 3) transmitted, `REPLY_RECEIVED False`. EVIDENCE.md presents this as the documented no-QNX-peer boundary, not as a success it didn't earn — honest and consistent with the GAP list.

## Constraint verification

- **Podman only**: build transcript, staged `runtime.sh`, and `start-vm-podman.sh` all use podman; no docker invocation found in any evidence. ✓
- **Nothing outside the workspace**: all outputs are under `Toyobaru-Open-Headunit` (`.agents/`, `local-data/`). `C:\68RG` does not exist. `C:\68rg-junc` is a junction into the workspace created 12/20 3:15 AM during the earlier FEAT-001 phase; `68rg-retriage.md` lines 119-121 document that a real `C:\68RG` was reverted at the parent's direction and only the junction remains — an approved, documented adaptation predating this run (staging created 3:22 AM). No drive-E references in any script or log. ✓
- **GR86 read-only**: `Linux_rfs.img` LastWriteTime 10/22/2026 and `stickV2A.img` 12/19/2026 21:06 both predate the run window (12/20 03:32-03:38); bzImage hash matches the evidence table. Launch script mounts all firmware inputs `:ro` with `snapshot=on`. ✓
- **No git activity**: HEAD (`373da28`, 12/20 01:35) predates all run outputs (03:24-03:40); `git status` shows only untracked dirs (`.agents/`, `reference/68rg/`, `build-ssh-package-v3/`); `local-data/` is gitignored, so no firmware binaries, keys, identifiers, or PII are in tracked files. The tracked tree is unchanged. ✓
- **No firmware update package built**: nothing in the task dir or scripts builds update media; `build-ssh-package-v3/` timestamps (01:39 AM) predate this run and belong to earlier work. ✓
- **No hardware actions**: all evidence is emulator-local (serial/monitor sockets on 127.0.0.1). ✓

## Scope and gaps

The step brief defines done as build + demonstrable boot to a meaningful milestone (activation 0x07 and, if achievable, udevd media detection) — both achieved. FEAT-001's original full-paired-emulator criteria (WHPX build, pin_runtime.py, prepare.py, start_a14_home.ps1) are recorded as redefined by the split-task brief in FEAT-001's own findings field and as explicit [GAP]s in EVIDENCE.md, including the upstream-missing `prepare_qnx_update_card.py` and the TCG-only limitation. 68RG-vs-2023-firmware compatibility (msoc_ver emulation of TG1CMM160-770 on the A14 base) is documented with evidence type. Gap list is honest and matches the logs.

Minor observations (non-blocking): `logs/xfer.out` shows a first transfer round where the guest-side decode produced no files, followed by a retry whose md5s all match — the tools demonstrably ran afterward, and the log is supplied in full; EVIDENCE.md's summary describes only the final (correct) state. `logs/04-net.out` carries a benign IPv6 DAD warning consistent with the peer-less socket-mcast NIC.

No blockers. Approval criteria met.
