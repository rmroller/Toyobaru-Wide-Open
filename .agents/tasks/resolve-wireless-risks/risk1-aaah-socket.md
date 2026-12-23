# Risk 1 — `/tmp/AAAH` socket server owner

**Verdict: RESOLVED** — the iAP2-over-BT Unix socket is created and served by `libaaam.so`
(`RfcomGw_socketcom_init`: `socket(AF_UNIX, SOCK_STREAM)` → `bind` → `listen(backlog=20)`), driven by
`proc_tel`, the only binary in the rootfs that links it. **Correction to the plan report:** the socket path
is `/tmp/AAAM_plugin_sock`, not `/tmp/AAAH`; the "/tmp/AAAH" reading was a string-extraction artifact over
`movabs` immediates in the client libraries (see below). [V]

Basis: sha256-verified dump `local-data/hu-dump-2026-12-20` (rootfs.tar.gz sha256 B00662E36D…, unit gr-mrb-64,
US 2023 GR86, TG1CMM160-980 image); static analysis of extracted members under
`local-data/wireless-plan-extract/` (pyelftools 0.33 + capstone 5.x) plus full-archive byte scans of all
21,012 rootfs members (`scan_aaah.py`/`scan_aaah2.py`/`extract_aaam.py`, kept in the local-data area). No
hardware touched. Analysis date 2026-12-21. Tags: [V] verified from dump, [I] inferred, [GAP] unknown.
Offsets below are file offsets unless a prelinked vaddr is shown.

## The server: `libaaam.so`, the RFCOMM↔socket iAP2 gateway [V]

Member `./usr/lib64/libaaam.so`, 111,432 bytes, sha256
`26071F406DF3C25D7C2AD10E61DD15807BC50A55F930F112D75B6A9E0D5831AC`. Its `RfcomGw_socketcom_*` group is the
server side of the socket the iAP2 BT plugin connects to:

| Step | Evidence in `libaaam.so` |
|---|---|
| Path string | `/tmp/AAAM_plugin_sock` at 0x15561, next to log tags `socketcom_open` (0x15552), `Socket Listen Complete` (0x15577), `Socket Listen Error` |
| Server function | `RfcomGw_socketcom_init` (exported; vaddr 0x3027c10fc0, size 0x23f) |
| `socket(AF_UNIX=1, SOCK_STREAM=1, 0)` | call at 0x3027c1102a |
| sockaddr_un build | 0x3027c110c5–0x11100: `sun_family=1`, `strncpy(sun_path, "/tmp/AAAM_plugin_sock", 0x16)` |
| `bind(fd, sa, 0x6e)` | call at 0x3027c11116 |
| `listen(fd, 0x14)` | call at 0x3027c1119e, then logs `Socket Listen Complete` (0x3027c111d8) |
| Imports | `socket`, `bind`, `listen`, `accept`, `select`, `setsockopt`, `ioctl`, `unlink` (server set; no `connect`) |

The library is the complete gateway between the phone's RFCOMM channel and the local iAP2 consumers:

- Socket side: `RfcomGw_socketcom_init/read/write/clear/getproperty/terminate`,
  `RfcomGw_socketmng_init/main/stathread`, `RfcomGw_cb_socketrecv`.
- RFCOMM side: `RfcomGw_asynccom_*` (conrq/send/recv/discon, bdaddr/state handling), `RfcomGw_cb_asyncconn`,
  `RfcomGw_cb_asyncrecv`, importing the `WCP_asc_*` async-serial primitives (`lstn/acpt/conn/recv/send/
  creh/desh/disc`) and `WCP_npa_get_bt_device_name` — supplied by `proc_tel`'s other BT module libraries.
  The `WCP_` prefix (Wireless CarPlay) matches the plan's `libiapad` wireless-handoff callbacks.
- iAP2 session glue: `Aaam_iap_*`/`Aaam_ipod_*`/`Aaam_idev_*` (DeviceDetection, RequestAppLaunch,
  NotifyConnectionStatus, GetAppleDevID, GetAuthStatus), importing `IAPAD_Init`, `IAPAD_SendToApp`,
  `IAPAD_SetDeviceDetection`, `IAPAD_iAP2RequestAppLaunch`, … from `libiapad.so`.
- Entry points `aaam_main`, `aaam_event`, `aaam_active/suspend/reactive`, mirroring the other BT module
  tasks (`btam_main`, `btmm_main`, …).

## The owner: `proc_tel` [V]

- `proc_tel` (member `./usr/bin/proc_tel`, sha256
  `F30B33FE51AC6F6517FD8A258BAD76AE5C724CBCE978B867A092D623BAD37AD0`) has DT_NEEDED `libaaam.so` and
  undefined dynsyms `aaam_main`, `aaam_event` (alongside `btads/btam/btmm/btms/btavm_main/event`). It calls
  the gateway's entry point like any other BT module task.
- Full-archive link scan (all 21,012 rootfs members, `extract_aaam.py`): `proc_tel` is the **only** ELF with
  a `libaaam.so` reference. All other hits are package/linker metadata (`etc/ld.so.cache`,
  `etc/prelink.cache`, `var/lib/rpm/*`) or runtime logs (below).
- Runtime presence: `proc_tel` runs as PID 1671 (`inventory/ps_aux.txt`, started by `tel.service` →
  `start_tel_service.sh`, User=ivilinux). `libaaam.so` was mapped inside `proc_tel` on the unit: the
  retained crash capture `./log/pat/core8-1578-11-1786414969-proc_tel.gz` lists it in the NT_FILE filename
  table (offsets 0xe5f5–0xe621, again at 0x2a7119bb…), and the on-unit logs `./log/errmem/errmem.bin` and
  `./log/dlt/DN_EXCHND.5.dlt` each record `/usr/lib64/libaaam.so` in a process map.

## The clients (unchanged from the plan, path corrected) [V]

- `libipod-bt-com.so` (sha256 `56E0FAF1…`): `Rfcom_socketClient_Open` builds the path on the stack from
  immediates — `movabs 0x4141412f706d742f` ("/tmp/AAA", vaddr 0x302f80270f), `movabs
  0x6e6967756c705f4d` ("M_plugin", 0x302f802719), dword "_soc" (0x302f802732), word "k" (0x302f80273b) →
  sun_path `/tmp/AAAM_plugin_sock`; `socket(AF_UNIX, SOCK_STREAM)` at 0x302f802757, `connect(len 0x6e)` at
  0x302f802788. Imports only `socket` + `connect` — pure client. Same immediates in
  `libipod-iap2_bluetooth_plugin.so` (0x26d7/0x26e1).
- Client consumers: `libipod-trans.so` and `bin/iPodPlayerCore.out` (DT_NEEDED `libipod-bt-com.so`), plus
  `iap2_service`, which loads `libipod-iap2_bluetooth_plugin.so` (plan report Q1).

## Correction preserved: `/tmp/AAAH` → `/tmp/AAAM_plugin_sock` [V]

The plan report (Q4) names the socket `/tmp/AAAH`. No binary in the full rootfs contains a `/tmp/AAAH`
path: the only `/tmp/AAA*` byte hits in all 21,012 members are the two client libraries, where string
extraction merged the 8-byte immediate `/tmp/AAA` with the next instruction's REX.W prefix (0x48 = 'H'),
printing `/tmp/AAAH` (libipod-bt-com.so 0x2711, plugin 0x26e1). The only genuine path string anywhere is
`/tmp/AAAM_plugin_sock` in `libaaam.so`, and both client libraries construct exactly that 21-byte path
(0x16 with NUL, matching the server's `strncpy` length). The plan's wording should read
"`libipod-iap2_bluetooth_plugin.so`/`libipod-bt-com.so` are RFCOMM-socket clients of
`/tmp/AAAM_plugin_sock`, served by `libaaam.so` inside `proc_tel`."

## Residual items

- Whether the listening socket exists at all times or only after the first BT-iAP2 event is not observable
  in this dump: the inventory has no `/tmp` or Unix-socket listing, and the retained `proc_tel` crash
  capture does not contain the path string — inconclusive either way, since the sockaddr_un is a transient
  stack buffer. Trigger condition of `RfcomGw_socketcom_init` within `aaam_main`: [I] at module start;
  confirm on the bench with `ls /tmp` or `ss -x` over the existing root SSH. [GAP → bench, non-blocking]
- Plan impact: the wireless-CarPlay BT handoff channel terminates in `proc_tel`'s aaam gateway, which
  bridges RFCOMM (`WCP_asc_*`) to the socket consumed by the `iap2_service` plugin set. The
  `RequestAccessoryWiFiConfigurationInformation` answer (plan step 8) must therefore be produced on the
  `proc_tel`/`libiapad` side — exactly where the plan already expected it. The prime suspect is confirmed.
