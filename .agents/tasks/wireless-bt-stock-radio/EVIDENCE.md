# EVIDENCE — FEAT-002 benches for the stock-radio step-8 redesign

Bench evidence for `.agents/tasks/wireless-bt-stock-radio/` (plan items 6–9). All benches are
additive (`emulation/experiments/wireless-carplay/`); every pre-existing bench was re-run and
passed. Logs are preserved under `local-data/wireless-bt-stock-radio/` (git-ignored) and cited
by sha256. Tags: [V] verified, [I] inferred, [GAP] unknown. Run date 2026-12-20, host .kiro
venv python (pyelftools 0.33, unicorn 2.1.4), all runs detached.

## New benches (items 6–7)

| Bench | Marker | Preserved log (sha256) |
|---|---|---|
| `run_csr_record_bench.py` (item 6, **Unicorn form** — see below) | `GR86_CSR_RECORD_VERIFIED`, `CSR_RECORD_BENCH_EXIT=0` | `csr_record_bench.log` `E3E735F8165A01B3F822A8FB1EDEFA3854D1459E06D3AAFE18253983FD3CBF11` |
| `run_shim_bench.py` (item 7, factory runtime, full stock systemd boot) | `GR86_PROCTEL_SHIM_VERIFIED`, `SHIM_BENCH_EXIT=0` | `shim_bench_guest.log` `DC9A22937603D5BE43B27771EE8DC8C54E74BE3D4D28B2DA0ACD5F0AD628FE32` |

**Item 6 — form decision: Unicorn (the preferred form), not the fallback.** FEAT-001's trace
(`sd_invoke_trace.out.txt`) showed the build path is harnessable: the entry handlers
(`CsrBtSdRegisterServiceRecordReqSave` @0x3016bdbad0, `...ReqIdleState` @0x3016bdbb30), the
queue post (`CsrBtSdMessagePut` @0x3016be0230) and the cfm builder are small self-contained
functions whose only externals are PLT-stubbable (`CsrMemDup`, `CsrMessageQueuePush`,
`CsrSchedMessagePut`, `CsrBtCmSdsRegisterReqExtSend`, …). `verify_csr_record.py` therefore
executes the real libwcm.so code under Unicorn (harness pattern from `verify_csr_ap_config.py`)
with the FEAT-001 record bytes as input and asserts: the idle handler CsrMemDup-copies the
96-byte record **verbatim** into SD task state (+0xc8/+0xca/+0xd0) and forwards it to
`CsrBtCmSdsRegisterReqExtSend(qid, payload, 96, 0)`; the busy handler defers the message via
`CsrMessageQueuePush` (type 0x11e); `CsrBtSdMessagePut` posts type 0x11e to
`CsrSchedMessagePut`; the empty-record cfm is a 12-byte type-0x8009 message and frees the
payload. The record bytes are additionally re-parsed with `wcm_records.try_record`
(uuid128(2d8d2466-…), RFCOMM u8=0x03, text('Wireless iAP'), sha256-pinned). [V]

**Item 7 — LD_PRELOAD vs AT_SECURE: LD_PRELOAD is honored; the drop-in variant works.** In the
factory guest, `getcap /usr/bin/proc_tel` is **empty** (no file capabilities; the unit's
`AmbientCapabilities` does not trigger AT_SECURE), the `tel.service.d/wiap.conf` drop-in
(`Environment=LD_PRELOAD=/usr/lib64/gr86_wiap_shim.so`) loads the shim, and the constructor
fired **inside proc_tel** (`GR86_WIAP_SHIM_CONSTRUCTOR comm=proc_tel pid=1203
CsrBtSdRegisterServiceRecordReqSave=VISIBLE` — the registration entry is resolvable via
`dlsym(RTLD_NEXT)`). proc_tel was alive at multi-user.target and `tel.service` active. The
wrapper fallback did not need to run. One bench-guest divergence, not a design divergence:
`tel.service` is inactive at guest boot (on the physical unit usr_systemctld starts it via an
mq event; the guest has no trigger), so the bench starts it with `systemctl start tel.service`.
Also recorded: the stock image has no `journalctl` (journal is DLT-bridged), so the shim
appends its marker to `/dev/shm/gr86_wiap_shim.log`. [V]

## Regression (item 9) — all eight pre-existing benches re-run detached, all pass

| Bench | Marker | Preserved log (sha256) |
|---|---|---|
| `run_bench.py` | five `GR86_*` markers + `BENCH_EXIT=0` | console log `reg_run_bench.out.txt` `1D0B236D0811927DDC201CFF8287ED43D73F0CC094115025B1B278BF2B02AD08` (this runner preserves no guest log) |
| `run_bonjour_bench.py` | `GR86_BONJOUR_INTERFACE_VERIFIED` | `bonjour_bench_guest.log` `1825F1DC8B355E505C3A4793812E47F32D5BBDD2CE9FFF7D3572A29EAC8F1E4D` |
| `run_sdp_bench.py` | `GR86_SDP_RECORD_VERIFIED` | `sdp_bench_guest.log` `6F2838A0CFF71C144AE3BB44F6FA1D67F604D475081E5379252DFB1AE191ADC7` |
| `run_coagent_bench.py` | `GR86_COAGENT_RFCOMM_VERIFIED` | `coagent_bench_guest.log` `721DE56BEAE6F6158618437B7B698F11A0353984E88CA2CDAF9877A9C1D5119B` |
| `run_relay_bench.py` | `GR86_GATEWAY_RELAY_VERIFIED` | `relay_bench_guest.log` `ADABA8664ED2884268BFE92E458727A4FAB144F7A42C7CE4317DE953D3575851` |
| `run_credential_bench.py` | `GR86_AP_CREDENTIAL_VERIFIED` | `credential_bench_guest.log` `E970248868E015B4AEA351D8D3E7CE7C637537AD370C96227A475C0B748927A3` |
| `run_ap_chain_bench.py` | `GR86_AP_CHAIN_VERIFIED` | `ap_chain_bench_guest.log` `9CF9DA5E417A80EB1F61DEF1B2C0DFBDC82D7E36C5AC8FC0223871D1DE80B8A3` |
| `run_firewall_bench.py` | `GR86_FIREWALL_REAPPLY_VERIFIED` | `firewall_bench_guest.log` `06614EAA450EDDB1BC60FB5481BCE6ECC1472641802A1DFFE9EF0690FF1C6617` |

Guest-script checks: `wsl -d Ubuntu -- bash -n` on `shim_bench_install.sh` and
`shim_bench_check.sh` — no syntax errors. [V]

## Emulation boundaries (stated plainly)

- **The CSR radio is not emulable.** No QEMU guest carries the hydra/ldisc-19/ttyS1 link or the
  combo chip; `btvirt` (BlueZ benches) and `hwsim`/hostapd (AP-chain bench) are substitutes for
  the BT controller and the CSR SoftAP respectively. They prove BlueZ-side and Wi-Fi-side
  behavior, never the CSR stack's radio-side behavior. [V]
- **Item 6 boundary:** the Unicorn bench executes the real libwcm handler code with the PLT
  externals stubbed — it proves the message build/embed/defer/post semantics on the traced path
  with the real record bytes. It does not execute the SD task's scheduler loop, the CM SDS
  layer below `CsrBtCmSdsRegisterReqExtSend`, or the radio-side SDP database, so actual
  advertisement of the record remains a hardware observation (hardware-procedure.md Phase B4).
  [V for the executed path, GAP for the radio side]
- **Item 7 boundary:** the guest proves the LD_PRELOAD vehicle (drop-in honored, constructor
  fires inside proc_tel, registration entry dlsym-visible, proc_tel stable). The guest's
  proc_tel runs without its hydra link, and the bench shim is constructor-only — the functional
  registration post and its SDP effect remain hardware. `tel.service` start is manual in the
  guest (no usr_systemctld mq trigger). [V for the vehicle, GAP for the functional effect]
- **Real iPhone session remains open** (pair → 0x5702/0x5703 → AP join → CarPlay):
  hardware-procedure.md Phase B5. [GAP]

## Remaining [GAP] list

1. **Firmware AP-role acceptance under BT concurrency** (risk5 residual, hardware): runtime
   test per risk5 §4 / hardware-procedure.md.
2. **Real iPhone session** (hardware): hardware-procedure.md Phase B5.
3. **Live SPP channel value** (hardware or shim runtime read): traced value 3 [I]; the
   functional shim reads instance +0x2e live; a laptop `sdptool browse` in Phase B4 is the
   one-command confirmation.
4. **PTAP/sniff residuals** (low value): PTAP duplicate-service/mirror semantics; hydra sniff
   queues kernel-side (`DisableSniff` load param).
5. **Reversed-iAP2 hypothesis** (low value): HU-initiated iAP2 session needing no SDP record —
   written procedure only (hardware-procedure.md Phase C).

Closed by this FEAT: **LD_PRELOAD vs AT_SECURE** — LD_PRELOAD honored under the stock
`tel.service` (no file caps on proc_tel); the drop-in is the deployment vehicle
(step-8-architecture.md primary path). [V]
