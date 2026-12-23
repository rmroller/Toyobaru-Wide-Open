# Payload inventory — GR86 wireless CarPlay hardware staging

Every file in `local-data/hardware-staging/payload/` (git-ignored: carries the AP
passphrase), what it is, and which install phase of the hardware procedures consumes it.
Digests: `payload/MANIFEST.txt` (sha256 per file); the same digests are cited in
STAGING.md. Procedures (never duplicated here):

- **Shim install / baseline / abort / teardown**:
  `.agents/tasks/wireless-bt-stock-radio/hardware-procedure.md` (Phase A read-only baseline,
  Phase B the single flagged install step, teardown)
- **AP bring-up runtime test**:
  `.agents/tasks/resolve-wireless-risks/risk5-bt-ap-coexistence.md` §4
- **Steps 1–7 AP payload provenance**: `.agents/tasks/wireless-ap-bringup/payload/` +
  `local-data/wireless-ap-bringup/` (digests pinned in
  `.agents/tasks/wireless-bt-handoff/credential-handoff.md`)

| File | Origin / evidence | Consumed by |
|---|---|---|
| `gr86_wiap_shim.so` | Functional registration shim (`gr86_wiap_shim_functional.c`): FEAT-002 constructor marker + the step-8 registration post, 96-byte record embedded (sha256 4C18A276…40B8), zig cc x86_64-linux-gnu.2.17. `GR86_WIAP_REGISTRATION_VERIFIED` (Unicorn), `GR86_PROCTEL_SHIM_VERIFIED` (factory boot) | hardware-procedure.md Phase B1 (stage to /dev/shm), B2 flagged install step (`/usr/lib64/gr86_wiap_shim.so`) |
| `wiap.conf` | `tel.service.d` drop-in (`Environment=LD_PRELOAD=/usr/lib64/gr86_wiap_shim.so`), content per step-8-architecture.md | Phase B1/B2 (`/etc/systemd/system/tel.service.d/wiap.conf`) |
| `gr86_ap_answerer` | FEAT-004 0x5703 answerer, native (stock guest python lacks json/hashlib): registers 0x5703 sent / 0x5702+0x4e0d received with iap2_service over `/tmp/iAP2_Server`, sources the AP profile from a file path, G86W update rendezvous on 127.0.0.1:7083. `GR86_ANSWERER_VERIFIED` | Phase B5 expectation ("the FEAT-004 answerer replies 0x5703"); run wiring decided in the staging session |
| `gr86_ap_profile_push` | G86W update notifier (profile mtime = generation); run after (re)staging a profile so regenerated credentials invalidate stale answers | Same phase as the answerer |
| `ap-profile.json` | Steps 1–7 generated profile (SSID GR86-CarPlay, ch 6, WPA2; **contains the passphrase — never print**) sha256 6CBC0966…0C4C | Answerer profile source; AP bring-up |
| `ap-cfg.txt` | CSR `ASCII_CMD=AP_CFG` string for `iwpriv sapconfig` (digest matches credential-handoff.md pin) | risk5 §4 Phase A / cplay-ap.service (`ap-bringup.sh`) |
| `carplay-wireless.cfg` | Full `/etc/pfcfg/carplay.cfg` with the wireless enable applied (install form of `carplay-cfg-wireless.diff`) | Steps 1–7 config install |
| `carplay-cfg-wireless.diff` | One-line diff enabling `vocoderInfo` (required when the accessory supports wireless CarPlay) | Steps 1–7 config install (patch form) |
| `ap-bringup.sh` | CSR UniFi SoftAP bring-up/teardown on the production driver (iwpriv sap path; no module reload, no proc_tel kill) | risk5 §4 / `cplay-ap.service` |
| `71-cplay-ap-net.rules` | udev rule naming a distinct SAP interface `wlan0` before mdnsd allowlisting (risk4) | Steps 1–7 install |
| `cplay-ap.service` | systemd unit wrapping `ap-bringup.sh` | Steps 1–7 install |
| `cplay-ap-dhcpd.service` | DHCP on `wlan0` (stock `/etc/hostapd/cplay-dhcpd.conf`, 10.0.0.0/24) | Steps 1–7 install |
| `gr86-cplay-firewall.sh` | Re-apply loop for the stock CarPlay/DHCP firewall block on `wlan+` | Steps 1–7 install |
| `gr86-cplay-firewall.service` | systemd unit for the re-apply loop | Steps 1–7 install |

Not in the payload (referenced by the procedures, already on the unit or host-side only):
`sdptool` laptop checks, the libwcm pristine backup (made on-unit during Phase B2), and the
fallback patched libwcm (built on demand from `/dev/shm/libwcm.so.pristine` per
step-8-architecture.md fallback 2 — not needed while the drop-in vehicle holds, per
GR86_PROCTEL_SHIM_VERIFIED).
