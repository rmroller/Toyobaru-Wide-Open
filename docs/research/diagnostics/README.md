# Diagnostic captures and DLT

The December 19 physical export contains Linux and QNX records. Preserve the build, timestamp and emitting process when correlating events. The [installed-version matrix](../../reference/firmware/versions.md) contains the unit’s software readout.

## Display geometry and restart before export

At 09:39:47 the HMI initialized a 1600 × 480 window. At 09:40:05 Weston showed visible surface 4097 with a 1600 × 480 source and destination on layer 3. Weston also listed logical outputs `HDMI-A-1` at 1600 × 480, `HDMI-A-2` at 1920 × 1080 and a transmitter output at 1600 × 480. These records establish the compositor geometry. The physical pixel dimensions of the dashboard panel remain unverified. HMI window (local evidence `local-data/diagnostics/CP1CCU_DREC/20261219094211/linux/DN_HMIFW.tar.gz`) · Weston display state, DN_WESTON.1546 (local evidence `local-data/diagnostics/CP1CCU_DREC/20261219094211/linux/DN_WESTON.tar.gz`)

The emulator routes the left 800 × 480 region of that same surface to its display and adds a separate 240-pixel control panel. The earlier capture review described a two-vCPU, 2,048 MiB bench. The copied Linux HMI launcher now supplies three vCPUs and 1,536 MiB, as used in the later [bench measurements](../emulator-results/linux-hmi/README.md). The car’s Linux guest brought up three CPUs and reported approximately 1,536 MiB at boot. The fixture and car also use different grade and car-type values, although both car types select Director’s four-column home layout. Emulator display and vehicle profile · Windows VM launch parameters · Physical guest boot (local evidence `local-data/diagnostics/CP1CCU_DREC/20261219094211/linux/DN_DMESG.tar.gz`)

The Linux guest restarted shortly before the flash drive appeared. At 09:38:31 the resource monitor reported nine minutes of uptime. Linux logged services stopping at 09:38:33, and 14 QNX applications returned `PDM_OK` while finalizing at 09:38:36. At 09:40:06 Linux reported zero minutes of uptime. This records an orderly stop of several services before the next boot. The initiating event is unknown. Linux uptime, DN_RESOURCE.18027 (local evidence `local-data/diagnostics/CP1CCU_DREC/20261219094211/linux/DN_RESOURCE.tar.gz`) · Kernel service events (local evidence `local-data/diagnostics/CP1CCU_DREC/20261219094211/linux/DN_DMESG.tar.gz`) · QNX finalization, DN_PDM.816 (local evidence `local-data/diagnostics/CP1CCU_DREC/20261219094211/qnx/DN_PDM.tar.gz`)

## Retained crashes

The later export contains nine Linux core dumps. The ELF process notes identify the processes below. Signal numbers come from the filenames.

| Date range, UTC | Count | Process | Signal |
|---|---:|---|---|
| May 25, 2026 | 1 | `weston-simple-abort` | 6, SIGABRT |
| June 29 through July 5, 2026 | 7 | `androidauto_ps` · filenames name `GalReceiverThre` | 6, SIGABRT |
| August 11, 2026 | 1 | `proc_tel` | 11, SIGSEGV |

The exception handler independently records all seven Android Auto aborts in the `GalReceiverThre` thread, five on June 29 and one each on July 2 and July 5. The handler reported no system restart configured for these events. The projection-service and kernel histories contain no records within two minutes of those seven exceptions, so the capture cannot identify a triggering phone, cable or USB event. Exception handler, DN_EXCHND.2–.4 (local evidence `local-data/diagnostics/CP1CCU_DREC/20261219094211/linux/DN_EXCHND.tar.gz`) · Projection history (local evidence `local-data/diagnostics/CP1CCU_DREC/20261219094211/linux/DN_CPAA.tar.gz`) · Linux crash inventory

The exception handler retained 12 events in total. The additional three were `SIGSEGV` in AIRPlayer’s `RecvBus` thread on February 27, March 9 and May 12 **2025**. The nine available core dumps are all from 2026. Exception handler, DN_EXCHND.1 (local evidence `local-data/diagnostics/CP1CCU_DREC/20261219094211/linux/DN_EXCHND.tar.gz`)

## 1. Log routing (where each stack logs)

Verified from `/etc/dlt_logstorage.conf` of the rootfs **[V-conf]**:

- `[FILTER56] ContextName=2IPD → File=DN_IPOD` — appid `DIPD`, ctx `2IPD` = **ipod_ps**
  (`/usr/bin/ipod_ps`, the only binary with "DIPD"/"2IPD"). This is the only iPod file of the DREC.
- `[FILTER68/69] SESS, LINK, AUTN, TRNS, INTF, USBG… → File=DN_ADIT_SPI` — the contexts registered
  by `libipod-iap2-dlt_logging.so` ("Session Layer logging"=SESS, "Link Layer logging"=LINK,
  "Auth logging"=AUTN…). **The iAP2 stack texts go here** (Received iAP2Start…,
  Invalid…ProtocolIdentifier, Re-sending SYN…).
- `[FILTER77/78] 2IWC/2IWL → DN_IAPW`.

ipod_ps **text logging is disabled** by default: `/usr/etc/tel/ipod/ipod_ps.config` has
`<loglevel>0</loglevel>` ("1:output other: do not output"), which turns off `ipod_log_output()`
(347 call-sites with FILE/func/line/fmt). That is why DN_IPOD only contains binary events **[V-conf + V-bytes]**.

## 2. Where the broker texts live (static catalog)

There is **no static "NN→text" table** in .data/.rodata of any stack binary: the broker texts are
passed **inline** as `fmt` in calls to `iPodDltLog()` (C stack) and `dlt_user_log_write_string()`
(iap2_service, C++) **[V-conf + V-bytes]**. Strings with file offset (`strings -a -t x`):

| Text | Binary | off |
|---|---|---|
| `Application(%d)(%s) registered for EAP identifier (%d) first time` / `… Added to list` | `/bin/iap2_service` | 0x28998 / 0x289e0 |
| `EAPSessionIdentifier(%u) not found for deviceId(%u)` | iap2_service | 0x28890 |
| `Device(%d) stopped EAP identifier for session(%u)` / `Device(%d) starts EAP identifier(%d) session(%u)` | iap2_service | 0x28858 / 0x28a28 |
| `sendEAPSessionMessageToApplication iap2Device:%p sessionId:%u data:%p length=%u` | iap2_service | 0x273f8 |
| `Received iAP2StartExternalAccessoryProtocolSession Message from Device, Msg ID:%X…` | `libipod-iap2-session.so` | 0x5ec30 |
| `Invalid iAP2ExternalAccesoryProtocolIdentifier:%d DevID:%p` | libipod-iap2-session.so | 0x5a478 |
| `%s:%d Received Invalid Packet (control=0x%x seq=%u …)` | `libipod-iap2-linklayer.so` | 0x102f8 |
| `kiAP2LinkEventWaitACKTimeout: Re-sending SYN Packet` | libipod-iap2-linklayer.so | 0x109d0 |

Logging routes **[V-bytes]**:
- C stack (`libipod-iap2-session/linklayer`): `iPodDltLog()` / `iPodDltConvertAndLog()`
  (`libipod-dlt_logging.so`, header `"%s:%d:%s:"` = FILE:line:func) → dlt contexts registered by
  `iAP2RegisterCtxtWithDLT()` with ids **INTF/SESS/LINK/TRNS/USBS/USBG/AUTN/…**.
- C++ broker (`iap2_service`, namespace `adit::iap2service::Core`): `dlt_context_disp` /
  `dlt_context_iap2` + `dlt_user_log_write_*` directly.

## 3. DN_IPOD record format

These are DLT protocol v1 storage records with standard verbose arguments. The apparent "9-byte appid" field is
actually **APID(4)=`DIPD` + CTID(4)=`2IPD` + 1 byte** that is the start of the payload
(`0x43` = typeinfo UINT32 little-endian). Payload =
`[ti 0x43][pid u32le][×5 args RAWD: ti 0x00000400 + u16 len + data]` =
`(b0=0x06, LK, ev, u16, blob)` — the exact sequence of `AudioLogOutBin()` (ipod_ps@0x563fb0).
The original corpus study reported 41,893 of 41,895 IPOD records with an exact argument-boundary match. That count belongs to the study decoder. The EU capture was unavailable for replay with the current repository parser. The current parser follows declared record lengths and exposes APID, CTID and the extended header message-info byte (MSIN, historically named `fmt`).

- **LK** (byte) ∈ {0x01, 0x02, 0x10…0x1E} = `MMLogConfig/LK0xNN` keys of
  `/usr/etc/tel/ipod/ipod_ps.config` (all set to `1` = enabled) **[V-conf]**.
- **ev** (byte) + **u16** + **blob** = event parameters.

### Event catalog (LK, ev) observed in the corpus [V-parser]

| (LK, ev) | Global counts | Semantics (by content) |
|---|---|---|
| (0x11, 0x24) | 4,608+ | Apple USB detection: blob `09 02 0000f0 "05ac\0" "12a8\0"` (VID:PID) |
| (0x11, 0x27) | — | device-info: `05ac,12a8,hw:1,0` (USB+ALSA) |
| (0x11, 0x13ce) | — | identification: blob ends in `"iPhone\0"` |
| (0x11, 0x23/0x26/0x61) | thousands | USB state events (`xx 020000f0` TLV) |
| (0x1a, 0x50/0x143) | 1,912+ | ALSA: `hw:1,0`, stream params (`07 e0 ff…`) |
| (0x16, 0x23) | hundreds | playback/iAP2 TLVs (`xx 020000f0 …`) |
| (0x12, 0xa3) | 9,961 | periodic/heartbeat (`0306400000`) |
| (0x15, 0xa2/0x61/0x26) | ~2,000 | list/DB (CListCache-adjacent) |

The 26 static call-sites of `AudioLogOutBin` in ipod_ps (all `AFW::CListCache*`, LK=0xE5) are the
ListCache path; the hot (LK,ev) of the corpus come from the in-process subsystems of ipod_ps
(NEEDED: libIpodSvcsvcontainer, libipod-iap2-session/interface, libEventManager…) **[INFERRED]**.

Use the [DLT parser](../../tools/diagnostics/dlt/dlt_parser.py) on a local export. The raw physical export is under local-data/diagnostics/CP1CCU_DREC/20261219094211/.
