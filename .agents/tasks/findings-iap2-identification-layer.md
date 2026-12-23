# Finding: the wireless CarPlay gate is the iAP2 identification layer, not BT EIR/SDP

Source: complete review of `hp3721/68RG` branch `wireless-carplay-emulator` (only other branch
besides `main`; single commit `5c0c574f`), all files under
`headunit-emu/patches/carplay-session/` and `headunit-emu/patches/carplay-production/`, read
2026-12-22. Corroborated against `catplay-labs/catplay@master` (`bluetooth/`, unchanged since
first release except rustfmt) and the project's own dump RE
(`.agents/tasks/investigate-firmware-wirelesscarplay-strings/report.md`).

Tags: [V] verified from cited source, [I] inference.

## The mechanism (as implemented by 68RG for THIS unit's A14 stack)

Wireless CarPlay on this head unit is enabled by **replacing the accessory's iAP2
identification/registration record at discovery time** — not by any BT discovery-layer
(EIR/SDP/CoD) change. The 68RG production hook (`carplay-production/player.c`,
`exports.map`) is an LD_PRELOAD shim that:

1. Interposes on the **stock library function `iAP2ServiceDeviceDiscovered`** (the call the
   A14 iAP2 client stack makes to register an accessory with `iap2_service`). Exports only
   that one symbol; everything else stays local.
2. Resolves the real function via `dlsym(RTLD_NEXT)` and passes the stock record through
   unchanged when a readiness check fails — stock behavior is the default, failure-safe.
3. When ready, routes the record through `cp_register_via()` (`carplay-session/registration.c`),
   which — only if `ap_supported && callbacks_installed && wifi_reply_supported` are all
   true — sends an **extended** registration instead of stock.

The extended registration (`carplay-session/identification.c`) adds, to the stock record:

- A **`WirelessCarPlayTransportComponent`** built with the stock library's own
  `iAP2CalcLengthiAP2WirelessCarPlayTransportComponent` — [V] this exact function exists,
  live and dormant, in the GR86's production `libipod-iap2-session.so` (confirmed by
  `investigate-firmware-wirelesscarplay-strings/report.md` Q5; the whole component family
  including `iAP2FillMsgBufiAP2WirelessCarPlayTransportComponent`,
  `sendWirelessCarPlayTransport`/`recvWirelessCarPlayTransport`, and the `0x5702`/`0x5703`
  pair is present in the live binaries).
- A **Bluetooth transport component with a NEW, reserved identifier** (the "wireless_id"),
  validated against the A14 registration's dual Bluetooth fields (legacy `+0x90`, modern
  `+0x108`; the service IPC sender reads the modern one). Must not collide with the existing
  BT identifier.
- **Message-ID list extensions**: `0x5703` added to sent-messages, `0x5702`, `0x4e0d`,
  `0x4e0e` added to received-messages (`cp_with_setup_messages`). `0x4e0d`/`0x4e0e` are the
  WirelessCarPlayUpdate status messages — `phone.c` handler slot `[23]` decodes them
  (`0`=disabled → CP_DENIED, `1`=enabled → CP_PHONE_ENABLED).

The credential flow after identification: phone sends `0x5702`
RequestAccessoryWiFiConfigurationInformation → accessory answers `0x5703` built with
`iAP2FillMsgBufiAP2AccessoryWiFiConfigurationInformationParameter`
(`carplay-session/wifi.c`; also confirmed present live in GR86 binaries) carrying
SSID/passphrase/WPA2/channel → phone joins the AP → Bonjour `_airplay._tcp` / AirPlay
session (milestones in `CARPLAY.md`).

## Why this supersedes tonight's EIR/SDP shim work

- The crash-fixed `gr86_wiap_shim.so` (EIR/SDP registration via `libwcm.so`'s
  `CsrBtCmSdsRegisterReqExtSend`) targeted the **BT discovery layer**. Tonight's live test:
  registration posted via live CM qid, `proc_tel` stable ~30+ min through pairing + audio +
  CarPlay-discovery attempts — and the car still never appeared under iOS CarPlay discovery.
- The 68RG production code contains **no EIR/SDP/CoD mechanism at all**. Its entire
  enablement is the identification-layer injection above, driven over the **existing,
  already-working iAP2-over-Bluetooth session** (the client-direction channel `proc_tel`'s
  BT stack already establishes — the same channel this project's FEAT-003/risk1 work mapped:
  `libaaam` gateway, `/tmp/AAAM_plugin_sock`).
- [I] Conclusion: iOS's CarPlay-offer decision for this class of head unit is gated on the
  iAP2 **identification content** (WirelessCarPlayTransportComponent + wireless message-ID
  declarations), matching the MHI2/VW analogue (`enableWirelessCarPlayFeatures` flag model)
  from the earlier desk research. Whether an EIR UUID also matters (for pre-connection
  "Available Cars" listing, as catplay's BlueZ-side model implies) is unresolved — but the
  EIR path is at minimum **not sufficient**, and 68RG gets working wireless CarPlay on this
  hardware without touching it.

## Architectural advantages of the identification-layer approach

- **Synchronous function interposition** in a client library — no async CSR message system,
  no retained-pointer ownership model. The crash class that killed `proc_tel` tonight
  (stack-buffer-lifetime across async hops) does not apply.
- **Different target process**: the interposer lives in the iAP2 *client* process (the
  carplayd/player-side consumer of `/tmp/iAP2_Server`), not in `proc_tel`. A failure cannot
  take down the BT audio/handsfree stack.
- **Failure-safe by construction**: any failed readiness check or construction error falls
  back to the unmodified stock registration (`cp_register_via`'s `CP_REGISTRATION_STOCK`
  path), and `player.c` comments forbid a second send after a partial extended submission.

## What the project already has vs. what is missing

Already built and verified:
- AP bring-up payload (steps 1–7): CSR SoftAP `AP_CFG` validation, dhcpd, firewall re-apply,
  Bonjour `wlan0` naming — bench-proven (`wireless-ap-bringup` task, review APPROVED).
- The `0x5703` answerer (`gr86_ap_answerer` + `gr86_ap_profile_push`), bench-verified
  (`GR86_ANSWERER_VERIFIED`), sourced from the AP profile.
- The MFi/auth chain (risk6) and pair-setup/pair-verify bench (step 9 benches).

Missing (the new work this finding defines):
1. An LD_PRELOAD shim (same proven vehicle) interposing on `iAP2ServiceDeviceDiscovered`
   in the correct production process, porting `cp_with_wireless_setup`/`identification.c`
   against the **stock** `libipod-iap2-session.so` ABI (the 68RG sources are written for
   this exact A14 ABI and include `_Static_assert` layout guards usable directly).
2. The readiness adapter (`gr86_owner_registration`'s `gr86_read_registration_readiness`):
   AP-start availability, answerer-callbacks-installed, wifi-reply availability, and a
   chosen free `wireless_id`. In 68RG this is a lab-private stub
   (`owner_capability.c` is `__attribute__((weak))`, with `owner_disabled.c` linked in
   production) — it must be implemented for the real unit.
3. The `0x5702`-handler wiring: how the incoming WiFi-config request reaches the existing
   `gr86_ap_answerer` (the 68RG `phone.c`/`session.c` callback model vs. the project's
   current AAAM-gateway answerer design — needs a binding decision).

## Open questions for the implementation pass

1. Which stock process actually calls `iAP2ServiceDeviceDiscovered` on this unit
   (carplayd, iPodPlayerCore, or an iap2 client of `/tmp/iAP2_Server`) — resolve from dump
   RE of the iAP2 client libraries before choosing the LD_PRELOAD target process/service.
2. Whether the phone-facing trigger for "Available Cars" listing vs. "connected accessory
   offers CarPlay" differs; the 68RG flow assumes the phone is already BT-connected
   (audio), then the extended identification triggers the CarPlay offer.
3. Whether the EIR work has any residual role at all (catplay's BlueZ model uses it for
   pre-connection discovery). Keep the installed `gr86_wiap_shim.so` result as data; do not
   extend it until the identification-layer path is tested.
