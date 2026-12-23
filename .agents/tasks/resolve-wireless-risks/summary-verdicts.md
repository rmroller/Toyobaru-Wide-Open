# Wireless risk investigations — summary verdicts

Consolidation of the six per-risk findings under `.agents/tasks/resolve-wireless-risks/`, closing the
[GAP] risks of `.agents/tasks/plan-wireless-carplay-androidauto/report.md` ("Risks and open gaps" plus
the Q4 BT-advertisement gap). Basis throughout: sha256-verified dump `local-data/hu-dump-2026-12-20`
(rootfs.tar.gz sha256 B00662E36D…, unit gr-mrb-64, US 2023 GR86, TG1CMM160-980 image). No hardware was
touched by any investigation; risk 5's hardware procedure is written only, not run. Tags: [V] verified,
[I] inferred, [GAP] unknown. Consolidation date 2026-12-22.

| # | Risk | Verdict |
|---|---|---|
| 1 | `/tmp/AAAH` socket server owner | RESOLVED (path corrected to `/tmp/AAAM_plugin_sock`) |
| 2 | Wireless CarPlay config keys | RESOLVED (cfg delta is one uncommented line) |
| 3 | BT advertisement / Apple service records | RESOLVED (negative answer: no Apple record in production) |
| 4 | Bonjour advertiser interface binding | RESOLVED (binds Any; mdnsd allowlist governs) |
| 5 | BT/AP coexistence | RESOLVED-WITH-PROCEDURE (runtime-only hardware test written, not run) |
| 6 | MFi authentication for wireless | RESOLVED (same auth chain as wired; nothing blocks) |

## Risk 1 — `/tmp/AAAH` socket server owner — RESOLVED

The iAP2-over-BT Unix socket is created and served by `libaaam.so` (`RfcomGw_socketcom_init`:
`socket(AF_UNIX, SOCK_STREAM)` → `bind` → `listen(20)`), driven by `proc_tel`, the only ELF in all
21,012 rootfs members that links it; the library was mapped inside `proc_tel` on the live unit
(retained crash capture + process maps). Preserved correction: the path is `/tmp/AAAM_plugin_sock`,
not `/tmp/AAAH` — the old reading was a string-extraction artifact merging a `movabs` immediate with
the next instruction's REX.W prefix (0x48='H') in the client libraries. Findings doc:
`risk1-aaah-socket.md` (server disassembly table, sha256 `26071F40…` for libaaam.so, client
immediate chain, correction section). Residual, non-blocking: when the listener first opens (module
start vs first BT event) is bench-confirmable over root SSH [GAP]. Plan implication: plan step 8's
handoff channel terminates in `proc_tel`'s aaam gateway (RFCOMM `WCP_asc_*` ↔ socket ↔ `iap2_service`
plugin set) — the prime suspect the plan assumed, now confirmed; the
`RequestAccessoryWiFiConfigurationInformation` answer must be produced on the `proc_tel`/`libiapad`
side.

## Risk 2 — Wireless CarPlay config keys — RESOLVED

Every cfg key read by `libcarplay-plugin-core.so` (9 unique keys via `AirPlayGetConfigCString`, all
`core-` prefixed) and `libcarplay-plugin.so` (~40 keys via `IConfiguration::GetItem/GetNumber`) is
enumerated with read-site vaddrs; none is a wireless transport, BT, or AP key. The entire wireless
cfg delta is uncommenting `extended-features-1 vocoderInfo`. Preserved correction:
`disableBluetooth`/`bluetoothIDs` are AirPlay session/control property names, never cfg keys; BT
identity comes from the iAP2/proc_tel side. Bench-verified on the byte-identical v14 libraries
(`run_cfg_trace.py`, log `cfgtrace-run13.log` sha256 549E203A90…): stock vs wireless cfg produce
identical key reads at server create/start. Findings doc: `risk2-wireless-config-keys.md` (key
tables, corrections, one-line cfg diff). Plan implication: plan step 7 shrinks to the single
uncomment; no emulator key-hunting remains. Residual: adapter-plugin key reads inside the `plugins-N`
libraries are statically attributed [I], and stock `carplayd` does not run standalone in the bench
guest (known boundary, outside the config path).

## Risk 3 — BT advertisement / Apple service records — RESOLVED (answer: absent)

The production BT advertisement does NOT carry the Apple iAP2 SDP record an iPhone needs to offer
wireless CarPlay. The production SDP server set compiled into the CSR host stack (`libwcm.so`, 16
records walked at offsets 0x555bf8–0x57da20) contains only standard phone/audio profiles; the Apple
"Wireless iAP" UUID `2d8d2466-…` exists nowhere in production (whole-rootfs scan: only in the dead
factory test library `libcarplay-test-iap2-session.so`); and the production iAP-over-BT module runs
in the client direction (`iap_uuid` = phone-side DECA-FADE UUID at 0x653a40 — the HU pages the
phone). The exact record the iPhone needs is recoverable verbatim from that test library (record XML
0x17370–0x182f8, name "Wireless iAP", UUID 0x18348), and the new btvirt bench proves stock BlueZ
5.41 accepts and serves it to a peer (`run_sdp_bench.py`, `GR86_SDP_RECORD_VERIFIED`). Preserved
correction: `iap2_service` does not DT_NEEDED-link `libbluetooth.so.3` (plan Q1) — the string is a
runtime/dlopen reference. Findings doc: `risk3-bt-advertisement.md` (record-set table, UUID scan,
bench logs, evidence index). Plan implication: the BlueZ co-agent in plan step 8 is **mandatory, not
a fallback**, and must register the recovered record; co-driving the CSR link from BlueZ while
`proc_tel` owns ttyS1 remains unproven [GAP, unchanged], and joining the co-agent's accepted RFCOMM
connection to the risk-1 gateway is open wiring [GAP] tracked under step 8.

## Risk 4 — Bonjour advertiser interface binding — RESOLVED

The stock `_airplay._tcp` advertiser registers with interfaceIndex 0
(kDNSServiceInterfaceIndexAny): `BonjourAdvertiserSetInterfaceName` has zero call sites in the image,
the sole `SetInterfaceIndex` writer is reachable only via an `interfaceName` server property that
nothing in the stock image sets, and the field defaults to 0. Interface selection happens entirely in
the Denso-patched `mdnsd`, which enforces `mdnsd.conf` (`allowed cplay* wlan*`) at interface
registration with a literal-prefix `*` matcher. Bench-verified end-to-end with the stock userspace
(`run_bonjour_bench.py`): no advertisement while the receiver NIC is `eth0`, `_airplay._tcp`
appears after renaming it `wlan0`, with zero advertiser configuration. Findings doc:
`risk4-bonjour-interface.md` (xref/disassembly chain, mdnsd decision logic, bench logs
`GR86_BONJOUR_INTERFACE_VERIFIED`). Plan implication: plan step 6's [GAP] closes — the only
requirement is step 3's `wlan*` rename, timed before `mdnsd` first registers the interface (this
mdnsd build neither re-runs the allowlist on rename nor sends prompt goodbyes; rename before bring-up
or restart mdnsd) [V, bench caveat]. `BonjourAdvertiserSetInterfaceName`/`interfaceName` never need
touching.

## Risk 5 — BT/AP coexistence — RESOLVED-WITH-PROCEDURE

Dump evidence refutes "fundamentally excluded": the stock BT/Wi-Fi exclusion is a module-reload
artifact of the kenpro factory test scripts (`check_unload` aborts while `proc_tel` holds hydra/PTAP
handles), not an RF or firmware prohibition — and the plan's AP path (`iwpriv sapconfig`/`sapstart`
on the loaded driver) needs none of the unload/reset steps that force the BT stack down. Coexistence
machinery exists at every layer: Unity-3e+ hardware-PTA PSKEYs and link-controller combo keys in the
maintenance app's template, SME CoexInfo PSIDs/MIB triggers, a shipped `CoexConfig` board-profile
default, and the driver's `UNIFI_CFG_PERIOD_TRAFFIC` iwpriv channel; STA-mode BT+Wi-Fi concurrency is
observed live in the dump inventory. What a static dump cannot show is firmware runtime behavior:
whether the patched WLAN firmware accepts the AP-role MLME start with the BT subsystem active, and
whether the production BT PS store carries the Unity-3e+ keys. Final closure therefore requires the
minimal runtime-only hardware test written in the findings doc §4 (Phase 0/A/B + teardown + abort
criteria + outcome mapping; no persistent writes, SSH path preserved, AP_CFG grammar re-verified
against the dump driver). **The procedure is written only and must not be run from this workflow.**
Findings doc: `risk5-bt-ap-coexistence.md` (layer table, live-concurrency evidence, test procedure,
evidence index). Plan implication: plan step 10 proceeds on the "keep `proc_tel` up" policy with a
defined discriminator — if `sapstart` fails only with BT up, the exclusion is software-gated and the
plan needs a BT-side workaround; if it fails regardless, the issue moves to plan step 2, not
coexistence.

## Risk 6 — MFi authentication for wireless — RESOLVED

The wireless pairing path (`/pair-setup`/`/pair-verify` → MFiSAP) needs exactly two auth-chip
primitives — the accessory MFi certificate and ECDSA signatures — and obtains them through the same
library chain as the wired path: core `MFiPlatform_*` imports → plugin exports →
`AuthenticationGetCertificate`/`AuthenticationGetSignatureData` in `libipod-auth.so` → I2C on
`/dev/i2c-1` (node present live). Every hop is call-verified by disassembly; the link closure from
`carplayd` to the chip is complete with no wireless-only dependency missing; chip access is
serialized by design (named semaphore `/iPodAuthSyncSem` + device `flock`), so wired and wireless
consumers coexist; and no cfg key gates pairing (`vocoderInfo` gates codec advertisement only).
Findings doc: `risk6-mfi-wireless-auth.md` (stage table, delegation-chain disassembly, evidence
artifacts). Plan implication: no auth work is needed for wireless beyond what wired already uses;
confirming the chip answers on this unit is a one-command check (`kns_appleic` selftest). Residuals
that do not change the verdict: an end-to-end iPhone pair-verify remains a bench rehearsal item
[GAP → bench, already plan validation step 8], MFiSAP entry is via function pointers [I], and chip
timing under wired+wireless contention is unmeasured [GAP → bench, worst case a retried pair-verify].

## Net effect on the wireless CarPlay plan

- Steps 1–7 (AP string, SoftAP bring-up, naming, DHCP, firewall, Bonjour, cfg) now have no open
  [GAP] in dump-analyzable territory: config is one line (risk 2), Bonjour needs only the `wlan*`
  rename timed against mdnsd (risk 4).
- Step 8 (BT handoff) is restructured by risks 1+3: channel owner confirmed (`proc_tel`/libaaam
  gateway), but the BlueZ co-agent is mandatory for discovery, with two tracked sub-gaps (CSR
  co-drive from BlueZ; RFCOMM-to-gateway wiring).
- Step 10 (coexistence) is narrowed to a single written hardware test (risk 5), gated behind the
  plan's explicit hardware gate — the only remaining dump-unresolvable [GAP] on the critical path.
- Wireless Android Auto remains blocked on new software (plan Q5 route a/b); none of these six
  verdicts changes that.
