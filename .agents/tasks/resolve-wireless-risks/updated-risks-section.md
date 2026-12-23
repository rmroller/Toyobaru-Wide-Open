### Risks and open gaps

Updated 2026-12-22 by the six investigations under `.agents/tasks/resolve-wireless-risks/` (verdict
summary: `summary-verdicts.md`). Corrections preserved inline; per-risk evidence (offsets, hashes,
bench logs) lives in the cited findings docs.

- **2.4 GHz only** [I]: wireless CarPlay strongly prefers 5 GHz; expect reduced video throughput/range
  and 2.4 GHz congestion sensitivity. Wireless AA at 2.4 GHz is within normal practice. (Unchanged;
  not one of the six investigations.)
- **BT/AP coexistence** [GAP → RESOLVED-WITH-PROCEDURE]: the stock BT/Wi-Fi exclusion is a
  module-reload artifact of the kenpro factory scripts (`check_unload` refuses to unload while
  `proc_tel` holds hydra/PTAP handles), not an RF/firmware prohibition — correction: the earlier
  "resolves contention by exclusion" wording overstated the scripts. CSR coexistence machinery
  (Unity-3e+ hardware PTA PSKEYs, SME CoexInfo PSIDs, shipped `CoexConfig` default, driver
  `UNIFI_CFG_PERIOD_TRAFFIC` iwpriv channel) is present at every layer, and STA-mode concurrency is
  observed live [V]. What remains is firmware runtime behavior a dump cannot show (AP-role MLME start
  with BT active); the minimal runtime-only hardware test with outcome mapping is written in
  `.agents/tasks/resolve-wireless-risks/risk5-bt-ap-coexistence.md` §4 — procedure only, not run,
  gated behind the hardware gate below.
- **`/tmp/AAAH` server owner** [GAP → RESOLVED]: correction — the socket is
  `/tmp/AAAM_plugin_sock`, not `/tmp/AAAH` (string-extraction artifact: `movabs` immediate merged
  with the next instruction's REX.W prefix 0x48='H' in the client libraries). The server is
  `libaaam.so` (`RfcomGw_socketcom_init`: socket→bind→listen, sha256 26071F40…), driven by
  `proc_tel`, the only rootfs ELF linking it; clients `libipod-bt-com.so`/`libipod-iap2_bluetooth_plugin.so`
  build the 21-byte path from immediates. See
  `.agents/tasks/resolve-wireless-risks/risk1-aaah-socket.md`.
- **BT advertisement / Apple service records** [GAP → RESOLVED, answer negative] (promoted from Q4):
  the production SDP set compiled into `libwcm.so` (16 records, 0x555bf8–0x57da20) has no Apple
  record; the "Wireless iAP" UUID `2d8d2466-…` exists only in the dead factory test library
  (`libcarplay-test-iap2-session.so`, record XML 0x17370–0x182f8); production iAP-over-BT runs in
  the client direction (`iap_uuid` = phone-side DECA-FADE UUID). Correction: `iap2_service` does not
  link `libbluetooth.so.3` (Q1) — the string at 0x26857 is a runtime/dlopen reference. Consequence:
  the step-8 BlueZ co-agent is mandatory, not a fallback, and the stock record registers and serves
  on stock BlueZ 5.41 (bench `run_sdp_bench.py`, `GR86_SDP_RECORD_VERIFIED`). Co-driving the CSR
  link from BlueZ while `proc_tel` owns ttyS1 remains unproven [GAP]. See
  `.agents/tasks/resolve-wireless-risks/risk3-bt-advertisement.md`.
- **Bonjour advertiser interface binding** [GAP → RESOLVED]: the stock `_airplay._tcp` advertiser
  registers on kDNSServiceInterfaceIndexAny; `BonjourAdvertiserSetInterfaceName` is uncalled in the
  image and the `interfaceName` property is never set by anything stock. Interface selection is
  entirely `mdnsd`'s `mdnsd.conf` allowlist (`allowed cplay* wlan*`, prefix-`*` matcher at 0x404b80,
  reject path 0x40594c). Bench-verified: no advertisement on `eth0`, advertisement appears after
  rename to `wlan0` with zero advertiser config (`run_bonjour_bench.py`,
  `GR86_BONJOUR_INTERFACE_VERIFIED`). Caveat: this mdnsd build does not re-apply the allowlist on
  rename, so the AP interface must carry its final `wlan*` name before mdnsd first registers it
  (step 3 timing). See `.agents/tasks/resolve-wireless-risks/risk4-bonjour-interface.md`.
- **Wireless config keys** (`AirPlayGetConfig*`) [GAP → RESOLVED]: complete enumeration of cfg keys
  read by the core (9, all `core-` prefixed, none wireless) and the plugin (~40, read-site vaddrs
  listed); the entire wireless cfg delta is uncommenting `extended-features-1 vocoderInfo`.
  Corrections: `disableBluetooth`/`bluetoothIDs` are session/control property names, not cfg keys;
  `core-seed`/`core-name`/`core-settingsIconPath` are dead cfg entries in this build. Runtime-traced
  on the byte-identical bench libraries (`cfgtrace-run13.log` sha256 549E203A90…). See
  `.agents/tasks/resolve-wireless-risks/risk2-wireless-config-keys.md`.
- **MFi authentication for wireless** [GAP → RESOLVED]: wireless pair-setup/pair-verify → MFiSAP
  needs only the accessory MFi certificate and ECDSA signatures, obtained via the same chain as
  wired (core `MFiPlatform_*` → plugin → `AuthenticationGetCertificate/SignatureData` →
  `/dev/i2c-1`, every hop call-verified); link closure is complete in stock `carplayd`, the chip
  node exists live, chip access is serialized (`/iPodAuthSyncSem` + `flock`), and no cfg key gates
  pairing. Residual: end-to-end iPhone pair-verify is a bench rehearsal item (validation step 8),
  and chip timing under wired+wireless contention is unmeasured [GAP → bench]. See
  `.agents/tasks/resolve-wireless-risks/risk6-mfi-wireless-auth.md`.
- **iptables ownership** [V]: `tcf_network_manager` can reload over static rules; rule application
  must be sequenced/re-applied after it (pattern exists). (Unchanged; not one of the six
  investigations.)
- **Regulatory note**: the module's certification covers its shipped configuration; running a SoftAP
  is a configuration change the owner makes at their own responsibility on their own vehicle.
  (Unchanged.)
- **Architectural gap of the dump**: QNX side and raw eMMC are not visible; any QNX arbitration of BT
  or the hydra link is unverifiable from this dump. (Unchanged.)
