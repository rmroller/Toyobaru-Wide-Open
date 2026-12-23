# Step 8 status — BT discovery + WiFi credential handoff (mergeable into the plan report)

Corrected step-8 text for `.agents/tasks/plan-wireless-carplay-androidauto/report.md` Q5 step 8.
Evidence: `.agents/tasks/wireless-bt-handoff/EVIDENCE.md`; details in `csr-codrive.md`,
`rfcomm-gateway-wiring.md`, `credential-handoff.md`. All bench work is emulation-only; no hardware
was touched.

## Corrected step-8 text

8. **BT discovery + credential handoff.** The stock BT advertisement carries **no** Apple iAP2
   SDP record (risk3), so a BlueZ **co-agent is mandatory**: `gr86_iap_agent.py` registers the
   recovered "Wireless iAP" record (UUID 2d8d2466-e14d-451c-88bc-7301abea291a, RFCOMM channel 18,
   verbatim from the stock test library) plus the default pairing agent on stock BlueZ 5.41 —
   benched end-to-end: peer browse, pairing served by the co-agent, encrypted two-way RFCOMM
   (`run_coagent_bench.py`, `GR86_COAGENT_RFCOMM_VERIFIED`). BlueZ cannot co-drive the CSR link
   while `proc_tel` runs (single-owner hydra ldisc 19 chain, no second HCI channel — FEAT-002
   verdict), so the co-agent runs on a **second radio** (btvirt on the bench; a USB BT dongle is
   the leading hardware candidate) and the production CSR path stays untouched. The accepted
   RFCOMM channel joins the stock iAP2 path through a **relay shim** owned by the co-agent: it
   serves `/tmp/AAAM_plugin_sock` exactly as `libaaam`'s gateway does (raw byte stream, ≤0x3f3
   per op, one client — `libaaam` `RfcomGw_socketcom_init` 0x3027c10fc0) and pumps bytes raw to
   the co-agent's NewConnection fd; the gateway is raw passthrough (0xf-byte WCP_asc envelope
   only), so the phone's iAP2 session reaches `iap2_service` unmodified
   (`run_relay_bench.py`, `GR86_GATEWAY_RELAY_VERIFIED`). On the wire the iAP2-over-BT session
   carries `RequestAccessoryWiFiConfigurationInformation` (0x5702), and **the stock path answers
   it with nothing**: the registered `libiapad` handler is a trace-only stub and no production
   binary imports the 0x5703 sender — only the factory test library answers, from hostapd.conf,
   on the dead smoketest path. The answer must therefore be **injected** by an answerer colocated
   with `iap2_service`, sourced from the steps 1-7 AP profile (`ap-profile.json`; SSID
   GR86-CarPlay, channel 6, WPA2-PSK); the bench proves the 0x5703 reply through the stock
   serializer equals the real AP profile byte-for-byte and that the formatted `AP_CFG` equals
   `ap-cfg.txt` byte-for-byte (`run_credential_bench.py`, `GR86_AP_CREDENTIAL_VERIFIED`). A
   guarded-broker pattern for supplying the credentials to the answerer at runtime (nonce +
   generation guards) is cited from the 68RG reference kit, not ported.

   The original step-8 text said "iPhone pairs to the HU BT (existing proc_tel flow)" and left
   the co-agent as a fallback — corrected: the co-agent is mandatory (risk3), the gateway owner
   is libaaam in proc_tel (risk1), and the answer source is not "static config vs generated" in
   stock but *new software*, because stock answers nothing.

## Remaining [GAP] list (explicit)

1. **Second radio on hardware** (FEAT-002 GAP-1, THE on-hardware blocker): USB BT dongle
   enumeration, power and boot availability on the unit's USB host ports — untested.
2. **CSR co-drive hardware confirmation** (FEAT-002): whether the chip accepts non-hydra HCI
   (BCSP/H4) with the hydra ldisc detached — written-only Phase B procedure in `csr-codrive.md`
   section 5; never executed.
3. **Gateway listener trigger timing** (risk1 residual, FEAT-003 GAP-1/2): when the production
   `/tmp/AAAM_plugin_sock` listener first opens and what triggers the stored
   `RfcomGw_asynccom_conrq` pointer — read-only hardware observation (`ss -x`), not blocking.
4. **Socket-path arbitration on hardware** (FEAT-003 GAP-3): shim vs stock libaaam bind/unlink
   ordering for `/tmp/AAAM_plugin_sock` — needs GAP-3's boot-order measurement first.
5. **End-to-end iPhone pair/session** (risk6 residual): the benches prove record, pairing
   transport, relay framing and credential content; a real iPhone completing pair-setup/verify
   and the WiFi-config exchange over the emulated session is still open (also covers chip timing
   under concurrent wired auth).
6. Low-value residuals (FEAT-002/003): PTAP duplicate-service/mirror semantics; ldisc-26 provider
   for factory scripts; libptest.so SDP-registration hook; plugin GetProperty/Abort server-side
   tolerance [I].

## Bench results (this task, all detached, logs in `local-data/wireless-bt-handoff/`)

- `run_coagent_bench.py` — GR86_COAGENT_RFCOMM_VERIFIED + COAGENT_BENCH_EXIT=0 [V]
- `run_relay_bench.py` — GR86_GATEWAY_RELAY_VERIFIED + RELAY_BENCH_EXIT=0 [V]
- `run_credential_bench.py` — GR86_AP_CREDENTIAL_VERIFIED + CREDENTIAL_BENCH_EXIT=0; passphrase
  absent from all preserved logs [V]
- Closeout regression: `run_bench.py` (all five GR86_* markers + BENCH_EXIT=0),
  `run_bonjour_bench.py` (GR86_BONJOUR_INTERFACE_VERIFIED + BONJOUR_EXIT=0),
  `run_sdp_bench.py` (GR86_SDP_RECORD_VERIFIED + SDP_BENCH_EXIT=0),
  `run_coagent_bench.py` (re-run) — all pass [V]
