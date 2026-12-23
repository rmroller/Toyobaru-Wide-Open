# Step 9 status — wireless CarPlay session bring-up (bench/emulation)

Corrected step-9 text for `.agents/tasks/plan-wireless-carplay-androidauto/report.md`.
Evidence: `.agents/tasks/wireless-session/EVIDENCE.md` (markers, preserved-log paths +
sha256 digests, simulated-vs-stock byte table). No hardware was touched; all results are
QEMU bench runs against the stock v14 userspace (byte-identical to the dump copies).

## Corrected step-9 text

9. **Session.** A phone-class peer (scripted TLV8/RTSP peer in the bench, byte-exact per
   stage) joins the GR86-CarPlay SoftAP, takes a stock dhcpd lease, resolves
   `_airplay._tcp` via the stock mdnsd on wlan0, and completes pair-setup (SRP-6a 3072-bit
   /SHA-512, M1–M6) and pair-verify (Curve25519/Ed25519, M1–M4) against the stock AirPlay
   core on TCP :7000 [V]. MFi runs through the stock delegation chain (core MFiSAP ->
   plugin MFiPlatform_* -> libipod-auth AuthenticationGet*); in the bench the chip I2C
   boundary is interposed by a shim answering with a bench fixture certificate/signature,
   so the mechanism is proven end to end while the trust anchor is simulated [V, with the
   simulated-vs-stock byte table in EVIDENCE.md]. After pairing, the raw stock core answers
   RTSP OPTIONS with its full method list (`AirTunes/280.33.12.1`) [V] but rejects ANNOUNCE
   with 501 Not Implemented when driven without carplayd's adapter plugins [V] — session
   setup past OPTIONS is performed by the carplayd/carplay_ps side, not the bare core; this
   replaces the plan's implied "the core alone negotiates the session". Video
   (`h264parse ! mfxdecode ! waylandsink`, surface-id 5633), audio (`BASE_playback`,
   `USBHF_playback`, `MIC_capture_ec`) and touch (wl-touch surface 41, layer 3001) paths
   are transport-independent and confirmed present and constructible in the guest [V,
   construction level]; their live activation follows the session, which needs the
   carplayd-side plugins. iAP2-over-CarPlay control runs via
   `libipod-iap2_over_carplay_plugin.so`: its com-init activates standalone (vtable +
   AF_UNIX socket towards `/tmp/iAPfD`) and expects the iap2_service peer on a live session
   [V, activation boundary recorded].

## Plan-report [I] mapping

| Plan-report item | Disposition |
|---|---|
| Step 9 [I]: joins AP / resolves Bonjour / opens AirPlay to :7000 | [V] `GR86_AP_CHAIN_VERIFIED` chain hops + `GR86_PAIR_SETUP_VERIFIED` / `GR86_PAIR_VERIFY_VERIFIED` / `GR86_AIRPLAY_OPTIONS_VERIFIED` (session-2026-12-20.log); full session corrected to the ANNOUNCE-501 boundary above |
| Step 9 [I]: video/audio/touch transport-independent and unchanged | [V] construction level (`GR86_MEDIA_PATHS_PROBED`); live activation carried as [GAP] 3 below |
| Step 9 [I]: iAP2-over-CarPlay via libipod-iap2_over_carplay_plugin.so | [V] `GR86_IAP2_CARPLAY_PLUGIN_PROBED` with recorded activation boundary; live session carried as [GAP] 4 below |
| Risks: "MFi authentication for wireless [GAP]" | [V] mechanism proven through the stock delegation chain with a simulated trust anchor (byte table in EVIDENCE.md); real MFi silicon carried as [GAP] 2 below |
| Step 6 residual: Bonjour advertiser interface binding [GAP -> observe on bench] | closed earlier [V]: `GR86_BONJOUR_INTERFACE_VERIFIED` (wireless-ap-bringup) — no interface binding needed, mdnsd.conf allowlist governs |

## Remaining [GAP] list (explicit, with owners)

1. **Real-iPhone session behavior** (owner: hardware trial or paired VM): benches use a
   scripted peer; a real iPhone completing pair -> session -> media is unverified.
2. **Real MFi silicon** (owner: hardware, risk6 list): the trust anchor is a bench fixture;
   end-to-end MFi against the I2C auth chip is unverified.
3. **Media/touch on the live compositor** (owner: paired VM or hardware): construction
   proven; live waylandsink surface, ALSA routing and wl-touch delivery unverified.
4. **iAP2-over-CarPlay live control channel** (owner: paired VM with iap2_service +
   carplayd live): com-init boundary recorded; the open/send vtable path past init is
   unverified.
5. **carplayd-launcher boundary** (owner: paired VM): the factory bench recorded
   `GR86_CARPLAYD_FACTORY_FAULT` — in the bench boot carplay.service cannot run
   (Requires=weston.service unsatisfiable, unit masked) and a direct-launched carplayd
   (stock unit env + compositor socket) stayed alive 120 s without listening on :7000 and
   without the risk2 CFRunLoopAddSource fault signature. Whether stock carplayd completes
   startup under full production sequencing is open; the FEAT-001/002 session evidence does
   not depend on it (the raw core path is proven independently).

## Bench results (this task)

- `run_session_bench.py` — exit 0, `SESSION_BENCH_EXIT=0`, `GR86_MFI_SHIM_VERIFIED`,
  `GR86_PAIR_SETUP_VERIFIED`, `GR86_PAIR_VERIFY_VERIFIED`, `GR86_AIRPLAY_OPTIONS_VERIFIED`,
  `GR86_SESSION_BOUNDARY_ANNOUNCE RTSP/1.0 501 Not Implemented`,
  `GR86_IAP2_CARPLAY_PLUGIN_PROBED`, `GR86_MEDIA_PATHS_PROBED`. Guest log
  `local-data/wireless-session/session-2026-12-20.log` sha256 E5F733E1…C4FBA03.
- `run_carplayd_factory_bench.py` — exit 0, `FACTORY_BENCH_EXIT=0`,
  `GR86_CARPLAYD_FACTORY_FAULT` (risk2 residual carried, [GAP] 5). Guest log
  `factory-2026-12-20.log` sha256 C24C4781…6928A3.
- Regression: all ten pre-existing wireless-carplay benches re-run detached and pass with
  their documented markers, plus `run_pair_bench.py` (FEAT-001) green. Log paths + sha256
  digests in `EVIDENCE.md`. Runner fix recorded there: `run_pair_bench.py`'s marker
  assertion moved from exact-line set matching (unmatchable — the MFI marker line carries
  the shim-call counts) to substring matching; no other pre-existing file modified.
