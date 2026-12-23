# Implementation Plan — plan step 9: wireless CarPlay session bring-up (bench/emulation only)

Goal: prove a phone-class peer completes the full chain against the stock userspace — SoftAP join,
DHCP, Bonjour resolve, pair-setup/pair-verify, AirPlay session to TCP :7000 — with the steps 1–8
plumbing live (wlan0, stock dhcpd, firewall block, stock mdnsd). Deliverables land under
`.agents/tasks/wireless-session/`; new bench files are additive in
`emulation/experiments/wireless-carplay/`; fixtures/logs in `local-data/wireless-session/`
(git-ignored; cite digests, never raw keys). Tags per AGENTS.md: [V]/[I]/[GAP].

## Scope decisions (all four, decided)

### 1. Peer simulation — scripted protocol peer (new compiled guest helper)

A new C helper `gr86_pair_peer` speaks the exchanges byte-exactly from the peer network namespace:
Bonjour resolve of `_airplay._tcp` (stock `dns-sd`, as in verify_ap_chain.py), HTTP POST
`/pair-setup` and `/pair-verify` with HAP TLV8 bodies on :7000, then the RTSP session setup
(OPTIONS/ANNOUNCE/SETUP/RECORD) on :7000. Rejected alternatives: (a) an open-source AirPlay/CarPlay
client — none exists phone-side that runs in the stock v14 guest (python 3.4, no json/hashlib, no
pip); porting a modern client stack would prove the client, not the stock stack; (b) the bench's
existing control-browser pieces — `CarPlayControlClient*`/`control_peer.py` cover only the
`_carplay-ctrl._tcp` path (already proven, GR86_DISCOVERY_VERIFIED) and do not drive
pair-setup/pair-verify. A scripted peer records the stock stack's exact response at every stage,
which is the deliverable ("findings on how far the stock stack negotiates"). Crypto: SRP-6a
(3072-bit, SHA-512) and ECDSA via the stock `usr/lib64/libcrypto.so.1.0.2` (extracted and linked
with the run_bench.py `build()` pattern); Curve25519/Ed25519 for pair-verify are not in OpenSSL
1.0.2, so the helper vendors public-domain curve25519-donna + ed25519 sources as new bench fixtures
(the stock core itself uses curve25519_donna, risk6).

### 2. MFi boundary — LD_PRELOAD-style interposer of the libipod-auth exports, bench certificate

New `gr86_mfi_shim.so` defines `AuthenticationGetCertificate`, `AuthenticationGetSignatureData`,
`AuthenticationGetSerialNumber` (exact prototypes confirmed from `libipod-auth.so` exports/call
sites first, per risk6's method). The guest verifier loads the shim RTLD_GLOBAL **before**
ctypes-loading the real `libcarplay-plugin.so` (log_contexts.so load-order pattern), so the stock
`MFiPlatform_*` delegation chain executes and only the chip I2C boundary is shimmed. The fixture is
a bench ECDSA P-256 keypair + self-signed MFi-shaped DER cert generated into
`local-data/wireless-session/` (digests cited). The peer verifies the accessory signature against
the fixture public key: the signature **mechanism** is proven end to end; the **trust anchor** is
the simulated part. EVIDENCE.md carries the exact simulated-vs-stock-executed byte table. End-to-end
MFi against real silicon stays on the risk6 hardware list — never claimed. Fallback if
libcarplay-plugin.so will not ctypes-load standalone (C++ static-init): the shim also exports
`MFiPlatform_CopyCertificate/CreateSignature/Initialize` and the wider simulation is recorded as a
named divergence.

### 3. Media/touch — construction-level probes, compositor/audio activation tagged [GAP]

In the stock guest: `gst-inspect-1.0` element presence (h264parse, mfxdecode, waylandsink) and
`gst_parse_launch` construction of the stock `carplay.cfg` `gstreamer-video-pipeline` string
(surface-id 5633) — construction only, no compositor; alsalib resolution of `BASE_playback` /
`USBHF_playback` / `MIC_capture_ec`; wl-touch config values (surface 41, layer 3001) read from
`carplay.cfg`. Everything past construction (live waylandsink surface, audio routing, touch
delivery) is tagged [GAP → paired VM or hardware].

### 4. iAP2-over-CarPlay control channel — ctypes activation probe with recorded boundary

Probe `libipod-iap2_over_carplay_plugin.so` + `libipod-iap2-interface.so` via ctypes
(run_bench.py link/extraction pattern): load, invoke the transport registration/init entries,
record what activates without a live session and what it emits/expects. Marker
`GR86_IAP2_CARPLAY_PLUGIN_PROBED` with the activation boundary written to EVIDENCE.md; anything
requiring a live iap2_service + session is [GAP → paired VM].

### risk2 residual (stock carplayd standalone) — probe it, do not depend on it

The session bench drives the AirPlay core through its raw API in the radio guest (proven pattern;
the AP/DHCP/firewall hops need the hwsim radios, which the factory runtime lacks). A separate small
factory-runtime probe bench answers whether stock `carplayd` survives a full stock systemd boot with
the MFi shim + the one-line wireless cfg delta, closing or explicitly carrying the risk2 residual.
The session evidence path does not depend on the outcome; either result is a recorded marker.

## Existing benches that must stay green (run all, detached, after changes)

`run_bench.py` (five GR86_* + BENCH_EXIT=0), `run_bonjour_bench.py` (GR86_BONJOUR_INTERFACE_VERIFIED),
`run_sdp_bench.py` (GR86_SDP_RECORD_VERIFIED), `run_coagent_bench.py` (GR86_COAGENT_RFCOMM_VERIFIED),
`run_relay_bench.py` (GR86_GATEWAY_RELAY_VERIFIED), `run_credential_bench.py`
(GR86_AP_CREDENTIAL_VERIFIED), `run_ap_chain_bench.py` (GR86_AP_CHAIN_VERIFIED),
`run_firewall_bench.py` (GR86_FIREWALL_REAPPLY_VERIFIED), `run_csr_record_bench.py`
(GR86_CSR_RECORD_VERIFIED), `run_shim_bench.py` (GR86_PROCTEL_SHIM_VERIFIED).

## Environment

Windows host, PowerShell; foreground commands die at ~2–3 min, so every bench run is detached
(`Start-Process` + redirected output, poll). Host python: `d:\Downloads\Kiro WorkSpaces\.kiro\.venv\Scripts\python.exe`
(this is how the steps 1–8 benches ran). zig: `local-data/tools/cross/ziglang/zig.exe`. 7z for
member extraction (run_bench.py pattern). Guest python is 3.4 — no f-strings, no subprocess.run, no
json/hashlib (flatten on the host, as run_ap_chain_bench.py does). No hardware access; no git push;
local commits only.

---

# Items

- [ ] 1. Create `generate_mfi_fixture.py` in the experiments dir: pure-python (stdlib only, no new
      deps) P-256 keypair + self-signed MFi-shaped DER certificate + fixture serial number, written
      to `local-data/wireless-session/mfi-fixture/`; prints sha256 of each artifact for EVIDENCE
      citation. Deterministic output path; refuses to overwrite an existing fixture unless
      `--force` (preserves digest stability for citations).
      Files: emulation/experiments/wireless-carplay/generate_mfi_fixture.py (new)
      Verify: detached `& ".kiro/.venv/Scripts/python.exe" generate_mfi_fixture.py` exits 0 and
      prints three digests; fixture files exist under local-data/wireless-session/mfi-fixture/.

- [ ] 2. Confirm the libipod-auth export prototypes, then create `gr86_mfi_shim.c`: interposer
      exporting AuthenticationGetCertificate (copies fixture DER), AuthenticationGetSignatureData
      (ECDSA P-256 sign over the input with the fixture key, via stock libcrypto linked like
      run_bench.py `build()`), AuthenticationGetSerialNumber, with a constructor marker
      (gr86_wiap_shim.c pattern) `GR86_MFI_SHIM_CONSTRUCTOR comm=…`. Prototypes confirmed against
      `local-data/wireless-plan-extract/rootfs/lib64/libipod-auth.so` dynsym + the
      MFiPlatform_CopyCertificate/CreateSignature call sites in libcarplay-plugin.so (pyelftools +
      capstone in the .kiro venv, risk6's method); fixture cert/key read from a path passed via
      env var so raw key material never enters the repo. Also export the MFiPlatform_* fallback set
      (scope decision 2) behind the same file.
      Files: emulation/experiments/wireless-carplay/gr86_mfi_shim.c (new)
      Verify: zig cc build (`-target x86_64-linux-gnu.2.17 -fPIC -shared -Wall -Wextra -Werror
      -Wl,-z,defs`, linked against the 7z-extracted stock libcrypto.so.1.0.2, run_bench.py lines
      28–38 pattern) exits 0.

- [ ] 3. Create `gr86_pair_peer.c` plus vendored `curve25519_donna.c/.h` and `ed25519.c/.h`
      (public-domain, bench fixtures): stage-driven TLV8 client — `pair-setup M1`…`M6` (SRP-6a
      3072-bit/SHA-512 via stock libcrypto) and `pair-verify M1`…`M4` (Curve25519 + Ed25519), each
      stage a separate invocation printing the request TLV keys sent and the stock stack's exact
      response TLV/status; on rejection prints `GR86_PAIR_BOUNDARY_<stage>` with the response bytes.
      HTTP POST `/pair-setup` / `/pair-verify` to 10.0.0.1:7000, Content-Type application/x-apple-tlv8
      (octet-stream fallback recorded if rejected).
      Files: emulation/experiments/wireless-carplay/gr86_pair_peer.c,
      curve25519_donna.c, curve25519_donna.h, ed25519.c, ed25519.h (all new)
      Verify: zig cc build against extracted stock libcrypto (same flags as item 2) exits 0.

- [ ] 4. Create `verify_pair_session.py` (guest, 3.4-safe) and `run_pair_bench.py` (host): the
      pairing bench in the radio guest. Boot pattern mirrors run_ap_chain_bench.py (5.10 hwsim
      kernel + stock v14 chroot + netfilter module set). Guest flow reuses verify_ap_chain.py's
      helpers: wlan0 naming check (risk4), hostapd substitute AP from the steps 1–7 profile, stock
      dhcpd lease, stock mdnsd, firewall payload, peer WPA2 association, `_airplay._tcp` resolve —
      then ctypes-load gr86_mfi_shim.so RTLD_GLOBAL, ctypes-load the real libcarplay-plugin.so
      (fallback to the shim's MFiPlatform_* exports recorded as a divergence), create/start the
      receiver, and drive gr86_pair_peer from the peer namespace through pair-setup M1–M6 and
      pair-verify M1–M4. Markers: `GR86_MFI_SHIM_VERIFIED` (fixture cert consumed through the stock
      delegation chain), `GR86_PAIR_SETUP_VERIFIED`, `GR86_PAIR_VERIFY_VERIFIED`; on a stock-stack
      rejection the runner asserts `GR86_PAIR_BOUNDARY_<stage>` instead and the boundary is the
      finding. Runner mirrors run_ap_chain_bench.py: `--log` preserves the guest log under
      local-data/wireless-session/; asserts EXIT + markers.
      Files: emulation/experiments/wireless-carplay/verify_pair_session.py,
      run_pair_bench.py (both new)
      Verify: detached run of run_pair_bench.py exits 0 with the pair markers (or a recorded
      boundary marker) and PAIR_BENCH_EXIT=0 in the preserved log.

- [ ] 5. Create `verify_wireless_session.py` (guest) and `run_session_bench.py` (host): the
      session bench, superset of item 4 — pairing first (imports verify_pair_session), then the
      RTSP session from the peer: OPTIONS (control_peer.py `--receiver-options` pattern), ANNOUNCE,
      SETUP, RECORD with the paired session state, printing the stock core's exact response per
      request; markers per reached stage `GR86_AIRPLAY_OPTIONS_VERIFIED`,
      `GR86_AIRPLAY_SESSION_VERIFIED`, or `GR86_SESSION_BOUNDARY_<stage>` recorded. Same boot then
      runs the two probes: (a) `verify_iap2_carplay_plugin.py` — ctypes probe of
      libipod-iap2_over_carplay_plugin.so + libipod-iap2-interface.so (run_bench.py extraction/link
      pattern), invoking transport registration/init entries and recording the activation boundary
      → `GR86_IAP2_CARPLAY_PLUGIN_PROBED`; (b) `verify_media_paths.py` — gst-inspect/gst_parse_launch
      construction of the stock cfg pipeline (surface-id 5633), alsalib resolution of
      BASE_playback/USBHF_playback/MIC_capture_ec, wl-touch surface 41 layer 3001 config readout →
      `GR86_MEDIA_PATHS_PROBED` (construction-level [V]; live compositor/audio/touch stays [GAP]).
      Files: emulation/experiments/wireless-carplay/verify_wireless_session.py,
      verify_iap2_carplay_plugin.py, verify_media_paths.py, run_session_bench.py (all new)
      Verify: detached run of run_session_bench.py exits 0 with SESSION_BENCH_EXIT=0 and the
      reached-stage markers in the preserved log.

- [ ] 6. Create `run_carplayd_factory_bench.py` (+ guest install/check scripts following
      shim_bench_install.sh/shim_bench_check.sh): boots the linux-hmi factory runtime
      (run_shim_bench.py pattern) with a pre-boot init=/bin/sh step installing the item-2 MFi shim,
      a `carplay.service.d` LD_PRELOAD drop-in, and the one-line wireless cfg delta
      (payload/carplay-cfg-wireless.diff from wireless-ap-bringup); full stock systemd boot, then
      records whether carplayd is alive and listening on :7000 (`ss -tlnp`), capturing the risk2
      CFRunLoopAddSource fault signature if it faults. Marker `GR86_CARPLAYD_FACTORY_ALIVE` or
      `GR86_CARPLAYD_FACTORY_FAULT` with the record — closes or explicitly carries the risk2
      residual. The item-4/5 evidence path does not depend on the outcome.
      Files: emulation/experiments/wireless-carplay/run_carplayd_factory_bench.py,
      carplayd_factory_install.sh, carplayd_factory_check.sh (all new)
      Verify: detached run exits 0 with FACTORY_BENCH_EXIT=0 and one of the two markers in the
      preserved log.

- [ ] 7. Write the task documents: `.agents/tasks/wireless-session/EVIDENCE.md` (per-bench markers,
      preserved-log paths + sha256 digests, fixture digests from item 1, the simulated-vs-stock
      byte table for the MFi boundary, findings on how far the stock stack negotiates at
      pair-setup/pair-verify/session/control-channel/media-construction) and
      `.agents/tasks/wireless-session/step-9-status.md` (mergeable corrected step-9 text for the
      plan report, following `.agents/tasks/wireless-bt-stock-radio/step-8-status.md`), ending with
      the explicit remaining [GAP] list with owners: real-iPhone behavior (hardware/paired VM),
      real MFi silicon (hardware, risk6 list), media/touch on the live compositor (paired
      VM/hardware), carplayd-launcher boundary if item 6 faults (paired VM).
      Files: .agents/tasks/wireless-session/EVIDENCE.md, step-9-status.md (both new)
      Verify: every marker cited in EVIDENCE.md appears in its cited preserved log (re-run the
      digest of each log and compare), and every step-9 [I] from the plan report maps to a [V]
      citation or a carried [GAP] with an owner in step-9-status.md.

- [ ] 8. Regression battery: re-run all ten existing benches (list above) plus the new benches
      (items 4–6), all detached, and confirm every documented marker; preserve the host rerun logs
      under local-data/wireless-session/ and cite digests in EVIDENCE.md (cross-FEAT corroboration
      pattern from wireless-ap-bringup/EVIDENCE.md).
      Files: .agents/tasks/wireless-session/EVIDENCE.md (update from item 7)
      Verify: all ten existing runners print their documented markers + EXIT=0 lines; the new
      benches print theirs. Nothing pre-existing was modified, so a green rerun is the proof.

## Digest

All touched files are new (additive-only constraint); pattern sources below are what I read.

| New file | Pattern source (file: block/lines) | Covering test |
|---|---|---|
| generate_mfi_fixture.py | generate_ap_profile.py (stdlib-only generator → local-data, digest print) | item 1 run |
| gr86_mfi_shim.c | gr86_wiap_shim.c constructor marker (lines 17–44); run_bench.py build() zig flags + libcrypto link (lines 28–38, extraction lines 45–51) | zig build (item 2), verify_pair_session.py load (item 4) |
| gr86_pair_peer.c + curve25519_donna.* + ed25519.* | run_bench.py build() link pattern; TLV stage driving follows control_peer.py socket style (lines 8–30) | zig build (item 3), run_pair_bench.py (item 4) |
| verify_pair_session.py | verify_ap_chain.py main() chain + helpers (whole file: create_server/control bind lines 24–45, start_access_point/associate_station/apply_firewall_payload); verify_bonjour.py await_event (lines 53–61); verify_discovery.py ctypes core binding (lines 34–47) + log_contexts RTLD_GLOBAL load order (line 17) | run_pair_bench.py (item 4) |
| run_pair_bench.py | run_ap_chain_bench.py main() (lines 37–114: radio runtime cache, module set, qcow2 over Linux_rfs.img, payload tar, firmware_vm.boot timeout=300, --log preserve, marker assert) | item 4 detached run |
| verify_wireless_session.py | control_peer.py --receiver-options RTSP OPTIONS block (lines 33–50); verify_pair_session.py import reuse | run_session_bench.py (item 5) |
| verify_iap2_carplay_plugin.py | run_bench.py library extraction + ctypes usage of stock libs; verify_identification_response.py `function()` ctypes helper (used across verifiers) | run_session_bench.py (item 5) |
| verify_media_paths.py | carplay.cfg values cited in plan report Q1 (gstreamer-video-pipeline, alsa-main-audio*, wl-touch-*) | run_session_bench.py (item 5) |
| run_session_bench.py | run_ap_chain_bench.py main() (same as run_pair_bench.py) | item 5 detached run |
| run_carplayd_factory_bench.py + carplayd_factory_install.sh + carplayd_factory_check.sh | run_shim_bench.py main() (lines 32–69: factory_runtime.prepare, init=/bin/sh pre-boot install, SYSTEMD boot, marker assert); shim_bench_install.sh/shim_bench_check.sh two-script split | item 6 detached run |
| .agents/tasks/wireless-session/EVIDENCE.md | wireless-ap-bringup/EVIDENCE.md (digest-citation + preserved-log conventions) | item 7/8 cross-check |
| .agents/tasks/wireless-session/step-9-status.md | wireless-bt-stock-radio/step-8-status.md (mergeable corrected-text + GAP-list format) | item 7 mapping check |

Verified during exploration (read, not re-run): build/run commands come from the benches
themselves — host runs use `.kiro/.venv` python, detached (per wireless-ap-bringup EVIDENCE);
guest boots via `emulation/linux-hmi/firmware_vm.py` + `radio_runtime.py` (radio guest) and
`factory_runtime.py` (factory systemd boot). All ten existing runners pass today with their
documented markers (wireless-bt-stock-radio step-8-status regression, 2026-12-20/22 re-runs).
The wireless-session task dirs (`.agents/tasks/wireless-session/`, `local-data/wireless-session/`)
exist and are empty (created by the workflow setup step).
