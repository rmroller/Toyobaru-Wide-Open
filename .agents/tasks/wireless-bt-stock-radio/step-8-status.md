# Step 8 status — BT discovery + WiFi credential handoff, stock-radio redesign

Corrected step-8 text for `.agents/tasks/plan-wireless-carplay-androidauto/report.md` Q5 step 8.
Supersedes `.agents/tasks/wireless-bt-handoff/step-8-status.md` (second-radio design). Evidence:
`.agents/tasks/wireless-bt-stock-radio/findings.md` (Q1–Q3) and `step-8-architecture.md` (Q4);
traces `local-data/wireless-plan-extract/{sd_invoke_trace,spp_channel_trace,conrq_trigger_trace}.out.txt`.
No hardware was touched; this task's work is static RE of the unit's sha256-verified dump.

## Corrected step-8 text

8. **BT discovery + credential handoff.** The stock BT advertisement carries no Apple iAP2 SDP
   record (risk3), and BlueZ cannot co-drive the CSR link while `proc_tel` runs (FEAT-002
   verdict: single-owner hydra ldisc 19 chain, no second HCI channel) — so the "Wireless iAP"
   record is registered **inside the production CSR stack** by a shim running in the `proc_tel`
   process (LD_PRELOAD via a `tel.service.d` drop-in; fallbacks: `start_tel_service.sh`
   wrapper, or a persistent patch to libwcm's static record table). The registration is a small
   CSR scheduler-message post — entry handlers `CsrBtSdRegisterServiceRecordReqSave`
   @0x3016bdbad0 / `...ReqIdleState` @0x3016bdbb30, post via `CsrBtSdMessagePut` @0x3016be0230,
   RAM-only persistence, with a working in-dump caller example in `libptest.so`
   (`wcm_spp_SendResRegisterService` @0x3b9a00) — traced statically end-to-end
   (`sd_invoke_trace.out.txt`). The record bytes (96 B, sha256
   `4C18A2769C430EEB53675320D619DDD4573CD5E978E15213E67EB44F106940B8`) follow the stock factory
   template (UUID 2d8d2466-e14d-451c-88bc-7301abea291a, "Wireless iAP", SerialPort profile
   v1.0, availability 0xff) and carry the stock iAP SPP channel, which the CSR stack assigns at
   runtime (sequential from 1 in registration order; traced value 3 [I] — HFP's HS+HF pair
   registers first, SPP third; the shim reads the live value from the SPP instance state +0x2e,
   `spp_channel_trace.out.txt`). The accept leg is stock and now fully closed statically: the
   phone's RFCOMM connection on that channel raises `wcm_iap_Spp_Connect_Ind`, and the gateway
   attach is eager at aaam module start (`aaam_main_Loop` → `RfcomGw_main_start` →
   `RfcomGw_asynccom_init` → `RfcomGw_asynccom_conrq` → `WCP_asc_conn("/BTArbit/CP161")`,
   `conrq_trigger_trace.out.txt` — FEAT-003 GAP-2 closed), with the peer gate (bdflg) raised
   when the CSR-side iAP device-setup event delivers the phone's bdaddr
   (`Aaam_idev_exec_Event` @0x3027c0969b → `RfcomGw_asynccom_setbdadd` @0x3027c102f7). The
   gateway forwards raw bytes onto `/tmp/AAAM_plugin_sock` → `iap2_service`; 0x5702 is answered
   by the FEAT-004 answerer with the steps 1–7 AP credentials (GR86_AP_CREDENTIAL_VERIFIED);
   the phone joins the GR86-CarPlay AP and CarPlay runs over AirPlay. Phone functions cost
   nothing: `proc_tel` and the CSR stack keep running; the record is additive and RAM-only.

   The prior step-8 text (wireless-bt-handoff) said a BlueZ co-agent on a second radio is
   mandatory — corrected: the co-agent and relay shim remain bench fixtures only; the record is
   registered in the stock stack by the in-proc_tel shim.

## Remaining [GAP] list (explicit)

1. **Firmware AP-role acceptance under BT concurrency** (risk5 residual, hardware): whether the
   production WLAN firmware accepts the AP-role MLME start while the BT subsystem is active —
   runtime-only hardware test per risk5 §4; not blocking the BT-leg design.
2. **Real iPhone session** (risk6 residual, hardware): benches prove record bytes, registration
   chain, gateway framing and credential content; a real iPhone completing pair → 0x5702/0x5703
   → AP join is still open.
3. ~~**LD_PRELOAD vs AT_SECURE**~~ — **closed by FEAT-002's shim bench [V]**: `getcap
   /usr/bin/proc_tel` is empty and the `tel.service.d` drop-in LD_PRELOAD loaded the shim
   inside proc_tel (`AmbientCapabilities` does not trigger AT_SECURE);
   GR86_PROCTEL_SHIM_VERIFIED. The drop-in is the deployment vehicle; the wrapper/record-table
   fallbacks stay specified but unneeded.
4. **Live SPP channel value** (hardware or shim runtime read): the traced value 3 [I] is
   confirmed at runtime by the shim reading instance +0x2e (or a one-command laptop
   `sdptool browse <hu>` in the hardware procedure).
5. **PTAP/sniff residuals** (FEAT-002, low value): PTAP duplicate-service/mirror semantics;
   hydra sniff queues are kernel-side (`DisableSniff` load param).
6. **Reversed-iAP2 hypothesis** (low value): HU-initiated iAP2 session needing no SDP record —
   bench-unverifiable without an iPhone; written runtime procedure only (item 8).

## Bench / trace results (this task)

- `sd_invoke_trace.py` — exit 0; entry functions, queue target (type 0x11e), in-process
  context requirement, RAM-only Save semantics, each with address evidence (sd_invoke_trace.out.txt)
- `spp_channel_trace.py` — exit 0; channel patch chain traced; record assembled (96 B, sha256
  4C18A276…40B8) and parsed via `wcm_records.try_record`: uuid128(2d8d2466-…), RFCOMM u8=0x03,
  text('Wireless iAP') (spp_channel_trace.out.txt)
- `conrq_trigger_trace.py` — exit 0; conrq call site @0x3027c0fd34 (aaam module start), bdflg
  set site @0x3027c102f7 (idev bdaddr event), exhaustive import scan (zero importers)
  (conrq_trigger_trace.out.txt)
- `run_csr_record_bench.py` (FEAT-002 item 6, Unicorn form) — exit 0,
  `GR86_CSR_RECORD_VERIFIED` + `CSR_RECORD_BENCH_EXIT=0`: the real libwcm handlers executed
  under Unicorn embed the 96-byte FEAT-001 record verbatim (CsrMemDup copy + forward to
  `CsrBtCmSdsRegisterReqExtSend`), busy path defers via `CsrMessageQueuePush` (type 0x11e),
  `CsrBtSdMessagePut` posts type 0x11e. Log sha256 E3E735F8…3CBF11 (local-data).
- `run_shim_bench.py` (FEAT-002 item 7, factory runtime) — exit 0,
  `GR86_PROCTEL_SHIM_VERIFIED` + `SHIM_BENCH_EXIT=0`: drop-in LD_PRELOAD constructor fired
  inside proc_tel (`CsrBtSdRegisterServiceRecordReqSave=VISIBLE`), proc_tel alive, `getcap`
  empty → LD_PRELOAD not masked (closes the AT_SECURE GAP). Guest log sha256
  DC9A2293…28FE32 (local-data).
- Regression (FEAT-002 item 9): all eight pre-existing wireless-carplay benches re-run
  detached and pass with their documented markers (`run_bench.py` five GR86_* markers +
  `BENCH_EXIT=0`, `GR86_BONJOUR_INTERFACE_VERIFIED`, `GR86_SDP_RECORD_VERIFIED`,
  `GR86_COAGENT_RFCOMM_VERIFIED`, `GR86_GATEWAY_RELAY_VERIFIED`, `GR86_AP_CREDENTIAL_VERIFIED`,
  `GR86_AP_CHAIN_VERIFIED`, `GR86_FIREWALL_REAPPLY_VERIFIED`). Log paths + sha256 digests in
  `EVIDENCE.md`.
