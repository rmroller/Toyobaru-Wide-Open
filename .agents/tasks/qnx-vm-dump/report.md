# QNX VM dump + extraction (from hu-dump-2026-12-20)

Status: COMPLETE for the QNX system images. All three IFS images fully decompressed and extracted; boot chain decoded; live-access path identified.

## Architecture (confirmed)
- SoC: Intel Atom A3940 (Apollo Lake, x86-64). Hypervisor: **QNX Hypervisor** (NAVIHVOS group payload `hvImage_abl_emmc.img`, 32 MB, in the US A14 firmware carve at `local-files\local-data\firmware\us\a14\carved\NAVIHVOS\`).
- Guest 1: Linux IVI (kernel `4.9.52-i915-gvt_qnx`, virtio vd*, no MTD) — the system we already had root SSH on.
- Guest 2: **QNX Neutrino 7.0 GA x86-64** (its startup banner literally says "on QNX Hypervisor Virtual Machine").
- Graphics shared via Intel GVT-g: QNX guest runs `drm-intel-gvtg -f HDMI-A-1:e -f HDMI-A-2:e`; Linux kernel has the gvt_qnx patches.
- Inter-VM network: Linux guest = 172.16.21.3, QNX guest = 172.16.21.2, QNX default route via .3.

## vdi = the QNX guest's root disk
- vdi (600 MB, dumped 2026-12-20) is what the QNX guest mounts as `/` (`devb-virtio` -> `/dev/hd0`, `mount -tqnx6 -r /dev/hd0 /`).
- Filesystem: **QNX6 Power-Safe**, block 4096, superblocks at raw 0x2000 (serial 3, active) and 0x257ff000 (serial 2). Block n -> raw n*4096+0x2000 for data blocks.
- Root dir: `.boot` (31,270,588 B, contiguous blocks 0x4c7..0x2299), `basefs.ifs` (33,554,432 B, blocks 0x229a..0x4299), plus `linux.pat` and `apps` mount-point dirs.
- `.boot` file = [one sector-map block][LZO virtual IFS at +0x1000]; the raw IFS images also sit at fixed raw offsets for the IPL/hypervisor:
  - `qnx.boot.ifs` @ raw 0x4ca000 (virtual IFS, LZO chunks, imagefs 110 MB)
  - `qnx.bootimage.real.ifs` @ raw 0x42ac200 (real boot IFS, UCL chunks, machine=x86-64, startup-apic + procnto, imagefs 53 MB)
  - `qnx.image3.ifs` @ raw 0x55de000 (virtual IFS, LZO chunks, imagefs 52 MB)

## Container/compression formats
- startup_header (QNX `sys/startup.h`): sig 0x00FF7EEB; `flags1 & 0x1c` selects compression: 0x04=ZLIB, 0x08=LZO, 0x0c=UCL. Our real image = 0x0d -> UCL; the two virtual images = 0x08 -> LZO.
- Compressed region after `startup_size` = chunks: `[u16 BE len][chunk]*` until len==0; each chunk independently decompressed (<=64 KB out).
- imagefs (openqnx `sys/image.h`): header `"imagefs"` + flags(0x04=INO_BITS) + image_size + hdr_dir_size + dir_offset(0x5c) + ...; dirents from dir_offset: `[u16 size][u16 extattr][u32 ino][u32 mode][u32 gid][u32 uid][u32 mtime]` + typedata + path. File offsets are relative to the imagefs header.
- Reference tooling built (zig cc): `chunks.exe` (UCL n2b_d.c + lzo-2.10 lzo1x) in `local-files\local-data\qnx-extract\`, with `qnx_ifs_extract.py`/`parse_dirs.py` (Python imagefs walker).

## Extraction results (in `local-files\local-data\qnx-extract\`)
- `extract-real\` (234 files, 50 MB): the QNX OS boot fs — `proc/boot/procnto-smp-instr` (946 KB kernel), `startup-apic` (in image), libc.so.4, `proc/boot/startup-script` (fully recovered), sshd + host keys, pci + intel-drm graphics libs, io-pkt, devb-virtio, qconn.
- `extract-boot\` (468 files, 104 MB): QNX middleware/userland — Apollo Lake capture/camera (libcapture-board-apollo-lake-fhi, GmslDeserializer, adv7280m decoder), waltham compositor, PRCM, DLT, AnimationManager, kns_qnxinport, usr/etc/cam/DesignData PNG assets.
- `extract-image3\` (39 files, 50 MB): cluster/meter personality — `usr/bin/MIDDraw` (48 MB HMI), MeterCore, PDMD, PFS, devc-i2cmid, devc-metermid, gpioUtil, gviftxInit, ham, tmd, slm-config-i2c.xml.
- `qnx.basefs.ifs`: [~1.2 MB header region][LZ4 frame @0x12f000, 4 MB blocks][ff padding]. Reference LZ4F (zig-built lz4-1.10.0) decodes **92,274,688 B** (`basefs.full.out`, ~88 MB used) = **Adobe AIR captive-runtime HMI package** mounted at /base. Extracted 19 SWFs to `basefs-swfs\`: main app **Director20FHI.swf** (14.7 MB, v21 — "app:/Director20FHI.swf"), a 3.5 MB SWF (v14), 17 small module SWFs (the 9 "CWS" hits are false positives — 'CWS' byte string, zlib-fail). XMP metadata: ActionScript Compiler 2.0.0 build 353981. ANE extensions at /usr/etc/hmi_contents/extdir/: SystemdAdapter, PIIAdapter, SoftwareKeyBoard(+HanWang), CommandExecution, DltLog, Backup + /usr/etc/adobeair/lib/extensions/Stage3DUtilsExtension.ane. Native libs: libhmidltlog/libhmipii/libbackup/libCommandExecution/libclockgettime/libHMIsvcontainer.so. Config: /adobeair/etc/telemetry.cfg. Note: earlier "93 MB from Python LZ4" beyond ~0x5800000 was desync garbage — the reference decode is the accurate one; the frame's last block(s) run into the container's ff padding (decode stops with a tail error after all real content).

## QNX boot chain (decoded from proc/boot/startup-script)
pci-server -> random/slogger2 -> drm-intel-gvtg (HDMI-A-1/2) -> io-pkt-v6-hc -> devb-virtio -> virtio-net (`vt0 172.16.21.2/24`, default via 172.16.21.3) -> inetd -> ntpd -> **sshd** -> screen -> **mount -tqnx6 -r /dev/hd0 /** -> /base/scripts/qnx_setup.sh (via detectAndRunAddSetup.sh; PATH includes /base/usr/bin -> basefs.ifs mounts at /base) -> **qconn** -> sh.

## Live access path (next car session)
- QNX guest runs **sshd** (PermitRootLogin yes) at **172.16.21.2:22**, reachable from the Linux guest (172.16.21.3 = our existing root SSH). Root password is a traditional DES crypt hash (DES is 8-char-limited and crackable offline); hash redacted from this report, see local copy.
- `qconn` also runs (default port 8000, no auth) — the Momentics IDE agent.
- So a live QNX shell does not need any new exploit: Linux guest -> ssh/qconn to 172.16.21.2.

## Loose ends
- `hvImage_abl_emmc.img` (32 MB QNX Hypervisor image) not yet analyzed — contains the VM/device config for both guests.
- Ghidra 12.2 at `local-files\local-data\tools\ghidra_12.2_PUBLIC` works headless with `jdk-25.0.5.1+2` (requires JDK 25+, NOT 21; both JDKs under tools\). RE candidates: procnto-smp-instr, MIDDraw, MeterCore, the .ane native libs.
- basefs.ifs fully decoded (see its section above); remaining: full container index RE if file-level extraction of the ANE native libs is wanted (the .so payloads are embedded in basefs.full.out with the string/index region around 0x1c7000-0x210000).
