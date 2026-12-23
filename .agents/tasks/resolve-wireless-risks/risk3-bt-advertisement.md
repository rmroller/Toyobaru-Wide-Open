# Risk 3 — BT advertisement / Apple service records

**Verdict: RESOLVED — the production BT advertisement does NOT carry the Apple iAP2 SDP records an
iPhone needs to offer wireless CarPlay.** The answer to the risk question is negative, established
statically: the production SDP server set compiled into the CSR stack (`libwcm.so`) contains only the
standard phone/audio profiles, the Apple accessory-side "Wireless iAP v2" UUID
(`2d8d2466-e14d-451c-88bc-7301abea291a`) exists nowhere in the production image (whole-rootfs byte
scan: only in the factory test library, which is dead in production), and the production iAP-over-BT
module runs in the client direction (it pages the phone and connects to the *phone's* iAP service).
Consequence for the plan: the BlueZ co-agent in step 8 is not a fallback but a **required** component.
The exact record the co-agent must serve is recoverable verbatim from the stock test library, and the
new SDP bench proves the stock BlueZ 5.41 userspace accepts and serves it to a peer. [V]

Unit: gr-mrb-64, US 2023 GR86, SSH-enabled TG1CMM160-980 A14 image (installed string TG1CMM160-770, see
`reference/firmware/versions.md`). Basis: sha256-verified dump `local-data/hu-dump-2026-12-20`
(rootfs.tar.gz sha256 B00662E36D…), working extracts in `local-data/wireless-plan-extract/` (incl.
`rootfs-extras/`), full-tar byte scans of rootfs.tar.gz, and the btvirt BlueZ bench
(`emulation/experiments/wireless-carplay/run_sdp_bench.py`). Analysis date 2026-12-20; no hardware
touched. Tags: [V] verified, [I] inferred, [GAP] unknown.

Resolves risk 3 "BT advertisement / Apple service records [GAP]" in
`.agents/tasks/plan-wireless-carplay-androidauto/report.md`.

## 1 — Where the production advertisement lives [V]

The production BT stack is the CSR host-side library set inside `proc_tel`, not BlueZ and not any
Apple/Denso iAP2 plugin:

- `proc_tel` (running, PID 1671) NEEDED-links the Denso/CSR BT stack: `libwcm.so`, `libwccm.so`,
  `libbtam.so`, `libbtmm.so`, `libbtms.so`, `libbtads.so`, `libbtavm.so`, `libsppif.so` (DT_NEEDED
  dump). `libwcm.so` is the CSR host stack: it exports the full `CsrBt*` API including the SD
  (service discovery) server side — `CsrBtSdRegisterServiceRecordReq*`, `CsrBtSdUnregisterServiceRecordReq*`,
  `store_service_record_handle`, `CsrBtSdRegisterDiServiceRecordV13`, `CsrBtAvrcpSdpGenerateServiceRecord`
  (libwcm.so 0x6f09a–0x81782) — plus the EIR builder `CsrBtCmEirAddServiceRecord` / `CsrBtCmEirInitData`
  (0x71db2–0x71e9d) and the HCI shim to the chip (`CsrBtHcishimAclDataReq`, `CsrHciAclDataReqHandler`).
- The dump's `usr/lib64/libwcm.so` sha256 `66A79069DB2E…B9C` and `libwccm.so` sha256
  `0E67E6943A6E…784C` are byte-identical to the libraries the paired-A14 source kit pins for its
  stock-BT observer (`emulation/paired-a14/source-kit/.../observe/sdp-counts.sh`), so prior emulator
  observations of the stock BT stack apply to the dump without qualification.
- No production binary links BlueZ: no `bluetoothd` in production, no HCI device on the Linux guest
  (plan Q4). **Correction to plan Q1:** the plan says `iap2_service` "links `libbluetooth.so.3`" —
  its DT_NEEDED list contains no such entry (the string `libbluetooth` appears at file offset
  0x26857, i.e. a runtime/dlopen or debug reference, not a link dependency). The only image member
  that DT_NEEDED-links `libbluetooth.so.3` is the factory test library
  `lib64/libcarplay-test-iap2-session.so`.
- No SDP server code or record material exists anywhere else in the Linux guest: string/byte scans of
  `proc_tel`, `iap2_service`, `btaudio_ps`, `a2dpplayer_ps`, `connectmanager_ps`, `ipod_ps`,
  `carplay_ps`, `libiapad.so`, `libCarPlayServicesvcontainer.so`, `libBTAudioSvcsvcontainer.so`, the
  iAP2 plugins, and the live `proc_tel` core dump (`log/pat/core8-1578-11-…-proc_tel.gz`) find zero
  SDP/synergy-profile record content; `/etc` holds only the unused BlueZ `input.conf`/`network.conf`;
  `/data/tel` holds only Wi-Fi trim config and the paired-device DB `sc_db.db`.

## 2 — The production SDP record set contains no Apple record [V]

Walking the SDP data-element streams embedded in `libwcm.so` (anchor: attribute `0x0001`
ServiceClassIDList) yields the complete static server record set — 16 records, all standard
profiles, no 128-bit UUIDs anywhere:

| Record @file offset | ServiceClassIDList | Protocol | Name attr |
|---|---|---|---|
| 0x555bf8 | PnPInformation 0x1200 | — | — |
| 0x5732c0 / 0x573300 | HDP 0x1304 / 0x1303 | L2CAP PSM 0x19 | — |
| 0x573340 / 0x573380 | AudioSink 0x110b / AudioSource 0x110a | L2CAP/AVDTP | — |
| 0x573480 / 0x5734c0 | AVRCP target/controller (patched at runtime) | L2CAP PSM 0x17 | — |
| 0x57bf40 | Headset 0x1108 | RFCOMM | "Headset" |
| 0x57bfa0 | HandsfreeAudioGateway 0x111e | RFCOMM | "Hands-Free unit" |
| 0x57c8a0 | MAP 0x1133 | RFCOMM+OBEX | "MAP MNS-name" |
| 0x57cac0 | OPP 0x1105 | RFCOMM+OBEX | "OPP" |
| 0x57cd40 | PBAP client 0x112e | — | "Phonebook Access PCE" |
| 0x57d2c0 / 0x57d340 / 0x57d3c0 | NAP 0x1116 / GN 0x1117 / PANU 0x1115 | BNEP | "BCHS" |
| 0x57da20 | SerialPort 0x1101 | RFCOMM (channel patched at runtime) | empty |

There is no "Wireless iAP" record, no Apple 128-bit UUID, and no 16-bit `0xFECA`/`0xFECB` UUID
(no tagged occurrences `\x19\xfe\xca`/`\x19\xfe\xcb` in any production binary or the proc_tel core;
the raw-byte hits that exist are x86 jump-table noise or unrelated data). Because
`CsrBtCmEirAddServiceRecord` builds the EIR from the registered record set, the inquiry-response
advertisement carries the same standard set. [I for the EIR composition, V for the record set]

Residual bound: a CSR chip *could* in principle hold chip-static records that no host component
references; the BT subsystem's applied chip config in the dump (`/data/tel/CSR_4422666C_subsys1_config3.hcf`)
is 22 bytes and contains no records, and all host-visible provisioning flows through the `CsrBtSd*`
API above. If any Apple record existed chip-side, an iPhone would offer wireless CarPlay on the stock
unit today, contradicting the unit's wired-only shipping behavior. A one-command hardware check
(`sdptool browse <hu>` from a laptop, no changes to the unit) bounds this residual if ever desired.
[I]

## 3 — The production iAP-over-BT module runs in the client direction [V]

`libwcm.so` contains a complete iAP module (`WCM_IAP_Init/Handler` 0x5fa28–0x5fa54,
`wcm_iap_Req_Iap_Connect` 0x676c3, `wcm_iap_Req_Iap_Send_Data`, `wcm_iap_Spp_Connect_Ind`,
`wcm_iap_Spp_Data_Ind`, timeouts for paging/connect). Its service UUID is the symbol `iap_uuid`
(addr 0x3017053a40, file offset 0x653a40) holding
`00000000-deca-fade-deca-deafdecacafe` — the **phone-side** iAP service the accessory searches for
and connects to (log strings: `Req_Iap_Connect 2/Page start`, `64/Page start` 0x55b300–0x55b320 —
the HU pages the phone). This matches the independent note in the source kit's SDP peer
(`emulation/paired-a14/source-kit/.../radio_peer/bench_sdp.py`): "A14 looks for this service on the
phone. The reverse direction uses a different UUID."

Wireless CarPlay setup needs the **reverse direction**: the iPhone finds an Apple service record on
the *accessory* and initiates the iAP2 session. The production stack has the SPP accept plumbing
(`wcm_iap_Spp_Connect_Ind`, generic SerialPort record at 0x57da20) but no Apple-UUID record for the
phone to find — so nothing tells an iPhone this HU speaks iAP2/wireless CarPlay. The rest of the
iAP2-over-BT path is complete on the Linux side: the RFCOMM↔socket gateway is `libaaam.so` inside
`proc_tel` (`/tmp/AAAM_plugin_sock`), consumed by the iAP2 BT plugin in `iap2_service`, with the
Wi-Fi handoff callbacks in `libiapad` — all established by sibling finding
`.agents/tasks/resolve-wireless-risks/risk1-aaah-socket.md` (which also corrects the plan's
"/tmp/AAAH" reading: the client libraries' `movabs` immediates build `/tmp/AAAM_plugin_sock`, and a
whole-rootfs byte scan finds no other `/tmp/AAA*` path). The iAP2 payload entry points
(`recvBluetoothTransport` in `iap2_service`) are present as the plan recorded; what is missing is
only the discovery record that would make an iPhone use this path.

## 4 — Where the Apple record actually is: the dead factory path [V]

The exact record an iPhone needs is present in the stock image, compiled into the factory
wireless-CarPlay test tooling that production never runs:

- `lib64/libcarplay-test-iap2-session.so` (DT_NEEDED `libbluetooth.so.3`, `libdbus-1.so.3`)
  implements the BlueZ-based flow: D-Bus `org.bluez.Profile1` object `/org/bluez/iapbt` registered
  via `org.bluez.ProfileManager1.RegisterProfile` with a `ServiceRecord` XML template (file offsets
  0x17370–0x182f8): ServiceClassIDList = `<uuid value="%s" />`, ProtocolDescriptorList =
  L2CAP + RFCOMM `<uint8 value="0x%02x" />`, BrowseGroupList 0x1002, language base, ServiceAvailability
  0xff, BluetoothProfileDescriptorList SerialPort 0x1101 v1.0, ServiceName **"Wireless iAP"** (0x1827e).
  The UUID string `2d8d2466-e14d-451c-88bc-7301abea291a` sits at 0x18348.
- Whole-rootfs scan for that UUID (raw both byte orders + dashed string): the only hit in the entire
  image is this test library. The phone-side DECA-FADE UUID appears only in `libwcm.so` (production,
  §3), `usr/lib64/libptest.so` (CSR production-test lib), and `usr/bin/sdptool` (BlueZ's own
  profile table). [V]
- Why it never fires in production: the flow needs `bluetoothd` (`org.bluez`), and the stock image
  has no `bluetooth.service` and never starts `bluetoothd` (plan Q4); the factory trigger
  `carplay-smoketest -wl` calls `systemctl start cplay-hostapd` + `bluetooth.service`, both dead on
  this build (plan Q2). [V]

## 5 — Bench: the stock record registers and serves on the stock BlueZ [V]

New additive bench `emulation/experiments/wireless-carplay/run_sdp_bench.py` (guest:
`start_sdp.sh` / `start_sdp_guest.sh` / `verify_sdp_record.py`; no existing bench file modified in
behavior — `run_sdp_bench.py` reuses the cached radio runtime/kernel exactly as `radio_bench.py`
does). The bench boots the btvirt pair + the stock v14 userspace (stock `bluetoothd` 5.41 on a
private bus), registers the §4 record verbatim (UUID slot = 2d8d2466…, channel slot = 18, matching
the existing handoff bench), pairs the two controllers with the existing `pair_radio.py` agent,
and runs `sdptool browse` from the peer controller.

Result (`local-data/wireless-plan-extract/sdp-bench-host.log` + preserved guest log
`sdp-bench-guest.log`): `radio verified BlueZ pairing on both simulated controllers`,
`radio verified stock iAP2 SDP record registers on stock BlueZ and browses from the peer`,
`GR86_SDP_RECORD_VERIFIED`, `SDP_BENCH_EXIT=0`. The peer browse returns the record with the Apple
UUID in the ServiceClassIDList, "Wireless iAP" service name, and RFCOMM channel 18 — i.e. the plan
step-8 BlueZ co-agent can carry the Apple record with zero changes to the stock BlueZ build.

## 6 — Consequences and residual gaps

- Plan step 8 (BT discovery + credential handoff): the BlueZ co-agent is **mandatory**, not a
  fallback. It must (a) run `bluetoothd` alongside `proc_tel` (plan's co-driving caveat stands —
  the bench uses virtual controllers; co-driving the CSR link from BlueZ while `proc_tel` owns
  ttyS1 remains unproven [GAP, unchanged]), and (b) register the §4 record (verbatim template +
  UUID + chosen RFCOMM channel). The iAP2 payload destination on the Linux side is settled
  (`proc_tel`'s libaaam gateway → `/tmp/AAAM_plugin_sock` → `iap2_service`, per risk 1); how the
  co-agent's accepted RFCOMM connection joins that path (relay shim vs CSR co-drive) is wiring,
  not discovery, and is tracked under plan step 8. [V for the requirement, GAP for the wiring]
- The 2.4 GHz / coexistence / auth risks are unaffected; risk 3 only settles discovery.
- Bounded residual [I]: chip-static SDP records cannot be enumerated from the dump (§2); the
  negative answer rests on the complete host-side record set + the absence of the Apple UUID from
  every production component + the unit's wired-only shipping behavior.

## 7 — Evidence index

| Claim | Artifact | Reference |
|---|---|---|
| Production BT stack = CSR host libs in proc_tel | `rootfs/usr/bin/proc_tel` DT_NEEDED; `rootfs/usr/lib64/libwcm.so` sha256 66A79069DB2E…B9C (= source-kit pin), `libwccm.so` sha256 0E67E6943A6E…784C (= pin) | §1 |
| Complete production SDP record set (16 records, no Apple) | `rootfs/usr/lib64/libwcm.so` records at 0x555bf8, 0x5732c0–0x57da20; parser `wireless-plan-extract/wcm_records.py` | §2 table |
| iAP client direction + phone-side UUID | `libwcm.so` `iap_uuid` @0x653a40 (DECA-FADE…CAFE), `wcm_iap_Req_Iap_Connect` strings 0x55b275–0x55b888; source-kit note `radio_peer/bench_sdp.py` | §3 |
| Apple wireless-iAP UUID only in factory test lib | full-rootfs scan `wireless-plan-extract/scan_tar_uuids.out.txt`; test lib record XML 0x17370–0x182f8, name 0x1827e, UUID 0x18348, `/org/bluez/iapbt`, `RegisterProfile` | §4 |
| iAP2-over-BT gateway owner | sibling finding `.agents/tasks/resolve-wireless-risks/risk1-aaah-socket.md`: `libaaam.so` in `proc_tel` serves `/tmp/AAAM_plugin_sock` (disassembly-verified); client libs build the path from immediates (0x26e1/0x2711) | §3 |
| No SDP material in production daemons/cores | `wireless-plan-extract/{sdp_scan,bt_stack_scan,bt_adv_scan2,denso_bt_scan,aaah_scan}.out.txt`; `etc.tar.gz.list.txt` | §1 |
| iap2_service does not link libbluetooth (correction) | `rootfs/bin/iap2_service` DT_NEEDED dump (`needed_scan.py`); string at 0x26857 | §1 |
| Fallback record serves on stock BlueZ | bench `run_sdp_bench.py`; logs `wireless-plan-extract/sdp-bench-host.log`, `sdp-bench-guest.log` (GR86_SDP_RECORD_VERIFIED) | §5 |
