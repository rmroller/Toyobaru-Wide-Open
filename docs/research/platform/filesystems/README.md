# Firmware filesystems

The US A14 release contains Linux, QNX and hypervisor components. A complete device backup would also need unit-specific data and partition contents absent from the release.

## Package components

| Component | Content | Conf |
|---|---|---|
| `NAVIQRFS/QNX_rfs.img` | 600 MB QNX6 filesystem (superblock magic `22 11 19 68`; mounted read-only at runtime via `mount -tqnx6`). Plaintext. | [V] |
| `NAVILRFS/Linux_rfs.img` | 3.5 GB ext4, 17,960 files / 1,446 dirs, mountable. Plaintext. The entire IVI Linux: systemd, CarPlay/Android Auto services, Gracenote, Intel MediaSDK, lighttpd, connman, Python, etc. | [V] |
| `NAVIHVOS/` | Hypervisor `hvImage_abl_emmc.img` (ext4, 32 MB), x86 `bzImage`, `linux.config_1..6`, mount scripts, `hmvup.sh`, detached `*.sign` + `HASHLISTEX.DAT`. | [V] |

## Partition assignments

Partition map (from hypervisor `linux.config_1`) [V]: `hda6`/`hda7` = QNX rootfs 1/2 (qnx6); `hda11`/`hda12` = Linux rootfs 1/2 (A/B); `hda13` gracenote; `hda14` app data; `hda15` backup; `hda16` logging; `hda18` "Secure data". A/B slots for both OSes = seamless update design.

## QNX6 and its embedded IFS images

- [V] QNX6 rootfs walked with a minimal read-only qnx6 reader (`tools/firmware/qnx/qnx6.py`). Superblock: magic `0x68191122`, blocksize 4096, 153,596 blocks (≈600 MB), 19,200 inodes but only ~31 used, volume built 2024-06-04, QNX rootfs version `TG1CMX160-801` (QNX side is tag "CMX" vs the Linux/package "CMM").
- [V] The qnx6 partition is a thin staging/boot fs; the real QNX OS ships as QNX IFS images (all carry startup sig `0x00ff7eeb` + `imagefs`), extracted to `local-data/firmware/us/a14/extracted/qnx/`. Loose dirs (`accounts/`, `root/`, `var/*`, `ram/*`, `var/chroot/sshd`) are runtime mount points; QNX also has its own chrooted sshd.
- [V] All three QNX images are QNX compressed boot images: 256-byte uncompressed `startup_header`, then (after any uncompressed startup code, length `startup_size`) a stream of `[u16 BE complen][codec block → ≤64 KiB]` expanding to `[startup + imagefs]`. `tools/firmware/qnx/dumpifs.py` parses the resulting uncompressed `imagefs` (image_header + image_dirent). Every image decompressed to its exact `imagefs_size`.
- [V] Decompressors built: LZO via `lzallright` (Rust-backed, pip; `tools/firmware/qnx/qnx_decompress.py`) for basefs/early; UCL-NRV2B pure-Python decoder `tools/firmware/qnx/ucl_full.py` (byte-MSB bit reader) for FHI-sd. (Earlier offline blocker — no LZO/UCL decompressor available offline, `python-lzo` without a Python 3.14/Windows wheel and no build toolchain, UCL with no Python lib; a hand-written LZO1X decoder was judged a silent-corruption risk and not shipped — resolved by the above; QNX `dumpifs` remains the canonical byte-exact cross-check.)

| Image | Size | Compression (flags1) | Machine | Uncompressed imagefs | Content | Conf |
|---|---|---|---|---|---|---|
| `basefs.ifs` | 31 MB | LZO (0x08) | — | 110,221,188 | Main QNX Neutrino IVI + vehicle OS | [V] |
| `early.ifs` | 25 MB | LZO (0x08) | — | 52,543,720 | Early service-platform / instrument cluster | [V] |
| `dos/FHI-sd.ifs` | 20 MB | UCL (0x0d) | x86-64 (0x3e), QNX SDP 7.0 | 53,209,732 | Engineering/service SD image | [V] |
| `linux.pat` | 32 MB | — | — | — | Linux-side blob staged on the QNX partition | [V] |

## Early and main QNX services

[V] `MIDDraw` (48 MB meter renderer), `MeterCore`, `PDMD`, `devc-metermid`, `devc-i2cmid`, `gviftxInit` (GVIF display serializer to the TFT gauge), `ham` (High Availability Manager), `libcanrcv`, `libFactoryDataReset`, `libPersonalize`. QNX EFS version tag present.

### 6.3 basefs.ifs → main QNX IVI + vehicle OS (468 files, `local-data/firmware/us/a14/extracted/qnx_fs/basefs`)

All [V]:

- Microkernel `procnto` (`ProcntoBoot`); framework `service_manager`/`service_bus`/`bus_proxy`; display `windowrouter`/`WindowProxy` + `libwaltham` (remote-Wayland — shares the GVT-g GPU with the Linux guest).
- Subaru STARLINK: `libStarlinksvcontainer.so`.
- Phone projection: `libCarPlayServices`, `libAndroidAutoServices`, `libCarLifeApi`, `libWeLinkApi`, `libMirrorService`, `libSmartphoneService`, `libIpodSvc`.
- Media/radio: `libDabSvc`, `libDtvSvc`, `libSdarsSvc` (SiriusXM), `libUsRadioSvc`, `libDeckSvc`, `libNaviService` (5.2 MB), `libTelephoneService`, `libMessageService`; `dabsvc`/`usradiosvc`.
- Camera/ADAS: `cam`, `cameraservice` (rear-view camera `_S_CAMERA_STATUS`, `[DU][Camera]`), `libCameraService`, `libCapturingService`, `libadv7280m-capture-decoder` (ADV7280M analog video decoder), `libcapture-videosource-GmslDeserializer` (GMSL camera link), `hdcpm`/`libhdcplib` (HDCP), `SVGVideo`, `etc/vcapture/svg_video_device_config.xml`, plus RAB (reverse auto-brake) / BSM (blind-spot) caution PNGs in ~30 languages.
- Vehicle: `CANMID_UART`, CAN gateway (`/dev/can` + `/dev/can6`, `CANLIB`), `libVehicleCustomization` (reverse buzzer, CAN vehicle params), `vehicle_customizer`, `libVehicleInformationService`, `libVehicleParameter`, `LocSNS` (location/sensors), `acn` (Automatic Crash Notification / eCall).
- Diag: `diag_service`, `diagcoreservice`/`libDiagCoreService` (UDS, `DiagCode`), `DiagRecorder`.
- Audio: `SubAudioManager`, `libAudioManagerRouting`, `RoutingAdapterAMP`, `beep`, `routingadapter`.
- Update: `qnx_soft_vup` + `libQMVUPServices` (QNX-side version-up, mirrors Linux `soft_vup`).
- Other strings: `base/etc/pdm/*`, `etc/prcm*`. Build workspace `MR3_2404_…_qnx_{repro,LocSNS,diag_du}_XM_build`.
- Security posture: ships the PF packet filter (`etc/pf.conf`, `etc/pf.os`), `qnx_network_setup.sh`; no sshd, no passwd/shadow, no keys in the production image — the QNX production domain is markedly more locked down than the Linux guest. Branding: SUBARU UI fonts + boot-animation `.pkm` frames.
