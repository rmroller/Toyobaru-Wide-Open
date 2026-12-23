# EVIDENCE — wireless CarPlay session bring-up (plan step 9)

Unit: gr-mrb-64, US 2023 GR86, SSH-enabled TG1CMM160-980 A14 image (installed string
TG1CMM160-770, see `reference/firmware/versions.md`). Basis: sha256-verified dump
`local-data/hu-dump-2026-12-20`, the wireless-carplay QEMU benches
(`emulation/experiments/wireless-carplay/`), and the resolved-risk documents in
`.agents/tasks/resolve-wireless-risks/`. No hardware was touched; all runs are
bench/emulation. Tags: [V] verified, [I] inferred, [GAP] unknown. Raw logs, the MFi fixture
and credentials live in `local-data/wireless-session/` (git-ignored); this file cites
digests only — never raw keys, passphrases, or unit identifiers. FEAT-001 (pairing half)
evidence is recapped from its findings; this file covers FEAT-002 (session half, probes,
docs, regression).

## Benches

### Session bench (`run_session_bench.py`, radio guest) — 2026-12-20 [V]

Boot: cached 5.10 hwsim kernel + stock v14 userspace chroot, two hwsim radios, hostapd
substitute for the CSR AP (boundary unchanged from steps 1–7), stock dhcpd/mdnsd, the
FEAT-001 firewall payload. One guest boot chains three verifiers
(`start_session_bench.sh`): `verify_wireless_session.py` (pairing via FEAT-001's
`verify_pair_session.py` + `gr86_pair_peer`, then RTSP from the peer namespace via
`rtsp_peer.py`), `verify_iap2_carplay_plugin.py`, `verify_media_paths.py`.

Preserved guest log `local-data/wireless-session/session-2026-12-20.log` sha256
E5F733E130E8776F7D79AF2D72A07649A48DACC98E29A283C147E9AEFC4FBA03; host run log
`session-2026-12-20.out` sha256 26402F5AA8A34124E70DB76E84ED6A21387B89EFDBCB8ED0305D040B3AB6E52A.
Runner exit 0; `SESSION_BENCH_EXIT=0`. Markers and recorded stock responses:

1. Chain hops [all V, same as run_ap_chain_bench]: wlan0 naming before mdnsd (risk4),
   hostapd AP ENABLED (SSID from the steps 1–7 profile), receiver on port 7000, peer
   WPA2-PSK/CCMP association, DROP-policy negative control (timeout), firewall payload
   applied (10 wlan+ rules), stock dhcpd lease 10.0.0.3, `_airplay._tcp` Add via stock
   mdnsd on wlan0.
2. `GR86_PAIR_SETUP_VERIFIED`, `GR86_PAIR_VERIFY_VERIFIED` — SRP-6a pair-setup M1–M6 and
   Curve25519/Ed25519 pair-verify M1–M4 against the stock core; server proof and both
   accessory Ed25519 signatures verified by the peer [V] (FEAT-001 conventions; the MFi
   trust anchor is the documented bench fixture, table below).
3. `GR86_MFI_SHIM_VERIFIED` — fixture certificate consumed through the stock delegation
   chain (core MFiSAP -> plugin MFiPlatform_* -> shimmed AuthenticationGet*); 1 certificate
   + 1 signature shim call this boot [V].
4. `GR86_AIRPLAY_OPTIONS_VERIFIED` — RTSP `OPTIONS *` on :7000 from the peer answered
   `RTSP/1.0 200 OK`, `Server: AirTunes/280.33.12.1`,
   `Public: ANNOUNCE, SETUP, RECORD, PAUSE, FLUSH, TEARDOWN, OPTIONS, GET_PARAMETER,
   SET_PARAMETER, POST, GET, PUT` [V].
5. `GR86_SESSION_BOUNDARY_ANNOUNCE RTSP/1.0 501 Not Implemented` — the raw stock core,
   driven through its raw API **without carplayd's adapter plugins loaded**, does not
   implement ANNOUNCE on this path: a paired peer's ANNOUNCE (SDP audio offer) is rejected
   501 [V]. That is the exact session boundary: the raw core reaches pairing + OPTIONS;
   session setup past OPTIONS needs the carplayd/carplay_ps side that registers the
   session handlers (control-channel/media adapter plugins) — consistent with the risk2
   standalone-carplayd boundary. Not a pairing or networking failure: the same boot proved
   hops 1–4.

### iAP2-over-CarPlay plugin probe (`verify_iap2_carplay_plugin.py`, same boot) [V]

Marker `GR86_IAP2_CARPLAY_PLUGIN_PROBED` in the same preserved log. Findings:

- `libipod-iap2-interface.so` resolves the wireless transport messages
  `sendWirelessCarPlayTransport`/`recvWirelessCarPlayTransport`; the plugin
  `libipod-iap2_over_carplay_plugin.so` ctypes-loads once a bench shim exports its imported
  `iAP2OverCarPlayPluginCtxt` data symbol (the loader in production is iap2_service).
- `iAP2OverCarPlayComInit` activates **without a live session**: it installs 8/9 vtable
  entries in the caller's context and returns a non-NULL handle, with and without a
  `/tmp/iAPfD` peer. Static form (capstone, 2026-12-23): the init fills a 9-pointer vtable
  and opens an AF_UNIX socket towards `/tmp/iAPfD` (the iap2_service-side forwarder).
- Activation boundary (recorded): init does not dial `/tmp/iAPfD` standalone — with a bench
  listener bound, no connection arrives; the connect/send path lives in the vtable's open
  entry and expects the iap2_service peer on a live session. Anything past com-init is
  [GAP -> paired VM with iap2_service + carplayd live].

### Media/touch construction probes (`verify_media_paths.py`, same boot) [V]

Marker `GR86_MEDIA_PATHS_PROBED`. Construction level only; live compositor/audio/touch
stays [GAP -> paired VM or hardware]:

- `gst-inspect-1.0`: `h264parse`, `mfxdecode`, `waylandsink` all present in the stock
  userspace [V].
- `gst_parse_launch` constructs the stock `carplay.cfg` `gstreamer-video-pipeline` string
  verbatim (`h264parse ! mfxdecode live-mode=true ! video/x-raw(memory:DMABuf),format=BGRA
  ! waylandsink ... surface-id=5633`) [V — construction, no compositor].
- alsalib resolves the cfg device names through the stock alsa config;
  `snd_pcm_open(BASE_playback/USBHF_playback/MIC_capture_ec)` returns -19 ENODEV in the
  guest (no audio hardware) — name resolution [V], live routing [GAP -> hardware].
- wl-touch cfg readout: surface-id 41, layer-id 3001, type 3, HID VID/PID 1901/1328 [V].

### Factory-runtime carplayd liveness probe (`run_carplayd_factory_bench.py`) — 2026-12-20 [V]

Full stock systemd boot after a pre-boot `init=/bin/sh` install of the FEAT-001 MFi shim +
fixture, a `carplay.service.d` LD_PRELOAD drop-in (`LD_PRELOAD=gr86_mfi_shim.so`,
`GR86_MFI_FIXTURE_DIR`), and the wireless-ap-bringup `carplay-cfg-wireless.diff` one-line
delta (verified applied: `extended-features-1 vocoderInfo`).

Preserved guest log `local-data/wireless-session/factory-2026-12-20.log` sha256
C24C4781B1F491394D9E8D01A4A8ACE7198BBBC50CDA166EBBF1B6191A6928A3; host run log
`factory-2026-12-20.out` sha256 74E66A33087A9B773BA8649395EA8960FAE626E16AB94CEEB6D6D307022058B3.
Runner exit 0; `FACTORY_BENCH_EXIT=0`; marker **`GR86_CARPLAYD_FACTORY_FAULT`** — the risk2
residual is **carried**, not closed:

- In the bench boot `carplay.service` stays inactive and cannot be started:
  `Requires=weston.service` is unsatisfiable — weston.service is masked in the factory
  bench runtime (its own Weston runs outside systemd) [V].
- Direct launch with the stock unit's environment (plus the drop-in) after the runtime's
  compositor socket (`/opt/gr86-display/run/gr86-wayland/gr86-stock`) appeared: the MFi
  shim constructor fired inside carplayd (`GR86_MFI_SHIM CONSTRUCTOR comm=carplayd`,
  LD_PRELOAD vehicle confirmed in the carplayd process [V]); carplayd stayed alive for the
  full 120 s watch but never listened on :7000, and no segfault was emitted — the risk2
  CFRunLoopAddSource NULL-runloop fault signature was **not** reproduced in this
  configuration [V as observed; the standalone-fault condition from risk2 differs].
- Boundary carried -> paired VM (weston + iap2_service + carplayd under stock sequencing).

## Simulated vs stock-executed bytes (MFi boundary)

| Stage | Executed by the stock stack | Simulated (bench fixture) |
|---|---|---|
| pair-setup M1–M6 | SRP-6a 3072-bit/SHA-512 server math, salt/public key generation, proof verify/generate, HKDF keys, ChaCha20-Poly1305 M5/M6 encryption, Ed25519 accessory identity + signature | setup code `3939` input from the scripted peer |
| pair-verify M1–M4 | Curve25519 key agreement, HKDF session keys, Ed25519 signature over the verify transcript, accessory pairing-state persistence | controller X25519/Ed25519 keys from the scripted peer |
| MFi certificate | Copy-out through core MFiSAP -> plugin MFiPlatform_CopyCertificate -> AuthenticationGetCertificate | fixture DER cert bytes (414 B) returned by the shim instead of the I2C auth chip |
| MFi signature | 20-byte digest presentation through MFiPlatform_CreateSignature -> AuthenticationGetSignatureData | ECDSA P-256 signature (~71 B DER) computed by the shim with the fixture key via the stock libcrypto |
| Serial number | Not imported by libcarplay-plugin.so (FEAT-001 static analysis) | fixture serial file (unused at runtime) |

The signature **mechanism** (delegation chain, digest format, verification path) is proven
end to end [V]; the **trust anchor** is simulated — never claimed against real MFi silicon
[GAP -> hardware, risk6 list].

## Fixture digests (bench only; regenerated only with `generate_mfi_fixture.py --force`)

- `mfi-fixture/mfi-cert.der` sha256 237BBFC1D32B6A2CE3337CE9A3FA5E08F10868E0391383609077F51697F58211
- `mfi-fixture/mfi-key.der` sha256 934967A6C36C00F0A5BFD34EC9A98EF8913459CD850609A07624FB8419ED3B90
- `mfi-fixture/mfi-pub.bin` sha256 55D09996BAC4B6583A14160AF847B81AF393C3E4E30FA8D95382149BB85B4869
- `mfi-fixture/fixture-serial.txt` sha256 211C61B39E120637547E95B3591DC9745B54F87BA162AD5E521EA0D200F265E1
- `mfi-fixture/manifest.json` sha256 82ECF26C2318D51DC9FC788FA30C8436DAB5C180DF018B4D3FFD6418AC3EE3A4

Unchanged from FEAT-001 (re-hashed 2026-12-20). No fixture cert/key bytes or AP passphrase
appear in any repo file or preserved log (digests/lengths only).

## Regression battery — 2026-12-20, all detached [V]

All ten pre-existing runners re-run green with their documented markers, plus the task's
three new benches. Host rerun logs under `local-data/wireless-session/` (sha256 below;
guest logs preserved via `--log` where the runner supports it — run_bench.py has no
`--log`, host log only, as in prior batteries):

| Runner | Marker(s) | Host log sha256 |
|---|---|---|
| run_bench.py | five GR86_* + BENCH_EXIT=0 | 1D0B236D0811927DDC201CFF8287ED43D73F0CC094115025B1B278BF2B02AD08 |
| run_bonjour_bench.py | GR86_BONJOUR_INTERFACE_VERIFIED | 44F154345D0616607EE4BA56EA3BFB045865B294A43C47A718D98E963440F262 |
| run_sdp_bench.py | GR86_SDP_RECORD_VERIFIED | 1C396AB2B5B05C1576338B4B640F23BFB71137F57842F3E9531D0081E47BE286 |
| run_coagent_bench.py | GR86_COAGENT_RFCOMM_VERIFIED | A83FFBFCEB602C3E0161CEAA7115B47E263D037B4F79FF160E7E42CF8B346131 |
| run_relay_bench.py | GR86_GATEWAY_RELAY_VERIFIED | D219A7AC5582C6E2ABFD963AE9368BA3E6B31DB68C5BAB8AFC198E93EB18B846 |
| run_credential_bench.py | GR86_AP_CREDENTIAL_VERIFIED | 589CB6DDB0927DD032C03BAAAE9650C42DF332412A95D683CF3B0A67A4B7F19B |
| run_ap_chain_bench.py | GR86_AP_CHAIN_VERIFIED | 9252377988D809EF9DEE48225C678763BF5C91CAEA6AAAA53A52092B6B9B6434 |
| run_firewall_bench.py | GR86_FIREWALL_REAPPLY_VERIFIED | 9558EC8750EA2A24D45C6F5D35EDC1FF8C231A90E680719820EB11188F13C294 |
| run_csr_record_bench.py | GR86_CSR_RECORD_VERIFIED | 4D6B22434E6B4AFB267634F71DE8ABBD969469DDDC2173C165B872D256EA59C1 |
| run_shim_bench.py | GR86_PROCTEL_SHIM_VERIFIED | A3E1F70B3A2B194F92F956F7EF0B7A39E8325BD26BEB0F81A42E2DF5C85B7292 |
| run_pair_bench.py (FEAT-001) | GR86_MFI_SHIM_VERIFIED, GR86_PAIR_SETUP_VERIFIED, GR86_PAIR_VERIFY_VERIFIED, PAIR_BENCH_EXIT=0 | 96D49572D764AA64B89ABFCE980230EBA8DDDCD0223D7923D174F0337F562D99 |
| run_session_bench.py (FEAT-002) | SESSION_BENCH_EXIT=0 + markers above | 26402F5AA8A34124E70DB76E84ED6A21387B89EFDBCB8ED0305D040B3AB6E52A |
| run_carplayd_factory_bench.py (FEAT-002) | FACTORY_BENCH_EXIT=0, GR86_CARPLAYD_FACTORY_FAULT | 74E66A33087A9B773BA8649395EA8960FAE626E16AB94CEEB6D6D307022058B3 |

Preserved guest logs (sha256): regression-ap-chain 7493CB24C2B1A5FFEBF216A39FBBDA7C6243FFB5E3E586A6C6BB6377BDF09F91,
regression-bonjour 868A1ADAF976E68BAB4913A7DA86C464A899530A1C9877053529054E355B07D1,
regression-coagent 5EAB5590017977F442AE71BADFC86FC68FC8860A9AFDA735394B2E3C16B9E7A4,
regression-credential D879C984302006280DD702624D83A67A7B8DCC26E9662F4BB0562028CB683002,
regression-csr-record E3E735F8165A01B3F822A8FB1EDEFA3854D1459E06D3AAFE18253983FD3CBF11,
regression-firewall A5F2AD964A781027CBB2DAAB47B32CD7884D7439B55EAAE3CDE841791744007C,
regression-pair 96805FCCED0F69C14DE3C2AC220FA4B519104D03E67A450A2EDC720EFCC25E8E,
regression-relay D996D38A7DA501F68CFCF1434941D4A89B61F82394F443E931BA059EFBBEB554,
regression-sdp 78D5364F2B6B8D336970EF3E0B9CEE6222EC9C9475D7ED4C6E674E05C60F20C2,
regression-shim FD7AAA2073DBF23EABD125502CD3ABBB933C319AE81945966EBF833B5EC84E61.

Runner fix recorded: `run_pair_bench.py`'s marker assertion used exact-line set matching
(`markers.issubset(lines)`), which can never match the `GR86_MFI_SHIM_VERIFIED …` line
because it carries the shim-call counts; FEAT-001's acceptance was judged from the log
markers. The assertion is now substring-based (same semantics as run_session_bench.py);
re-run above passes with the full marker set. No other pre-existing file was modified.

## How far the stock stack negotiates (per stage)

| Stage | Result | Evidence |
|---|---|---|
| SoftAP join / DHCP / Bonjour / TCP :7000 | completes | [V] ap-chain + session bench |
| pair-setup (SRP-6a, MFi delegation) | completes | [V] GR86_PAIR_SETUP_VERIFIED + GR86_MFI_SHIM_VERIFIED |
| pair-verify (X25519/Ed25519) | completes | [V] GR86_PAIR_VERIFY_VERIFIED |
| RTSP OPTIONS | 200 OK, full Public list | [V] GR86_AIRPLAY_OPTIONS_VERIFIED |
| RTSP ANNOUNCE/SETUP/RECORD | 501 at ANNOUNCE without carplayd's adapter plugins | [V] GR86_SESSION_BOUNDARY_ANNOUNCE |
| iAP2-over-CarPlay control channel | com-init activates standalone; expects the /tmp/iAPfD peer on a live session | [V] GR86_IAP2_CARPLAY_PLUGIN_PROBED; past init [GAP -> paired VM] |
| Media pipeline / ALSA / touch | construct/resolve in the guest | [V] GR86_MEDIA_PATHS_PROBED; live [GAP -> paired VM/hardware] |
| carplayd standalone in factory boot | alive, never listens on :7000, no fault signature | [V] GR86_CARPLAYD_FACTORY_FAULT (carried -> paired VM) |

## Emulation boundaries

- CSR AP is not emulable (hostapd substitute); netfilter runs on the 5.10 radio kernel —
  unchanged from steps 1–7.
- The session bench drives the AirPlay core through its raw API, not through carplayd;
  ANNOUNCE+ needs the adapter-plugin registrations carplayd performs (the recorded 501
  boundary).
- The factory runtime's Weston runs outside systemd (unit masked), so carplay.service's
  stock Requires= chain cannot run in the bench boot; the direct-launch probe is the
  closest in-bench configuration and is recorded as such.
- Real iPhone behavior, real MFi silicon, live compositor/audio/touch, and the
  carplayd-launcher boundary stay on the carried [GAP] list (step-9-status.md).
