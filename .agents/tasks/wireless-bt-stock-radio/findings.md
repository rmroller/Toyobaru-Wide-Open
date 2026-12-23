# Findings — step 8 redesign on the stock CSR radio (Q1–Q3)

Unit: gr-mrb-64, US 2023 GR86, TG1CMM160-980 A14 image (installed string TG1CMM160-770 per
`reference/firmware/versions.md`). Basis: this unit's sha256-verified dump
`local-data/hu-dump-2026-12-20` and the FEAT-001 traces (`sd_invoke_trace.out.txt`,
`spp_channel_trace.out.txt`, `conrq_trigger_trace.out.txt`; scripts in
`local-data/wireless-plan-extract/`, uncommitted per convention). Tags: [V] verified,
[I] inferred, [GAP] unknown. Verdicts are the Q1/Q2/Q3 conclusions of `plan.md`; the item 1–3
trace results are filled in below them. FEAT-002 builds on the trace outputs.

## Q1 — the stock-radio technique

**Verdict (plan Q1 conclusion, stands): the technique is architecture (C) — register the Apple
"Wireless iAP" SDP record inside the production CSR stack (libwcm.so, in `proc_tel`), with the
missing caller supplied by code running inside the `proc_tel` process. No BlueZ, no second
radio; the stock accept leg then carries the iPhone's RFCOMM session into the existing iAP2
gateway.** [V]

- FEAT-002's (A)/(B) verdicts stand: BlueZ cannot co-drive the CSR link (one hydra ldisc-19
  owner, no second HCI channel), and full BlueZ ownership kills the `libaaam` gateway the
  handoff terminates in [V, `wireless-bt-handoff/csr-codrive.md` §1–§4]. Neither changes.
- (C) + in-process registration is the redesign basis. What FEAT-002 missed, now corrected:
  1. It dismissed the in-process requirement as "outside any supportable deployment" without
     evaluating the concrete in-process mechanisms. The mechanisms exist and are traceable
     (item 1): the registration entry is a small scheduler-message post, reachable from an
     LD_PRELOAD shim via a `tel.service` drop-in; no `/etc/ld.so.preload` exists in the image
     and `tel.service` runs `proc_tel` via `start_tel_service.sh`, so both a drop-in
     `Environment=LD_PRELOAD=` and a wrapper-script variant are available [V mechanism]. The
     AT_SECURE question under `AmbientCapabilities` was benched by FEAT-002 and is closed [V]:
     `getcap /usr/bin/proc_tel` is empty and LD_PRELOAD is honored (GR86_PROCTEL_SHIM_VERIFIED).
  2. It missed the in-dump working caller example: `libptest.so` (7,756,296 B, extracted
     planning) posts registration messages through the same scheduler-message pattern
     (`wcm_spp_SendResRegisterService` @0x3b9a00, build + `CsrSchedMessagePut` @0x3b9a91) and
     its `CsrBtSppInit` mirrors libwcm's internal static registration [V,
     sd_invoke_trace.out.txt §(e)].
  3. The persistence hypothesis "records live in a file" is dead: `/data/tel/sc_db.db` is a
     316-byte binary paired-device DB, not SQLite, no records [V, planning `sc_db_inspect.py`].
     Item 1 confirms the whole registration chain is RAM-only [V].
- Vendor attribution is [I]: no public writeup documents the unnamed commercial product's BT
  leg, and the 68RG snapshot contains no second-radio hardware work for the physical unit, yet
  its author reports wireless CarPlay on his stock unit; an in-`proc_tel` shim is the only
  architecture consistent with all three constraints (stock radio, stock iOS behavior, phone
  functions retained). The reversed-iAP2 hypothesis (HU-initiated `wcm_iap_Req_Iap_Connect`
  session needing no SDP record) stays [GAP] — bench-unverifiable without an iPhone; not the
  primary design.
- Correction preserved (FEAT-003): `rfcomm-gateway-wiring.md` §3 described the stored
  `RfcomGw_asynccom_conrq` pointer @0x3027e19900 as "a callback table that crosses the libiapad
  boundary" [I]. Refuted by item 3: the 0x3027c01740 "table" is libaaam's `.dynsym` and the
  0x3027e19900 cell is its `.got.plt` slot — both relocation artifacts of the exported symbol.
  The real call path is PLT-internal (below). The accept-leg framing tables in that doc are
  unaffected. [V]

### Item 1 — CSR SD registration invocation chain [V]

Full evidence in `sd_invoke_trace.out.txt`.

| Element | Result | Evidence |
|---|---|---|
| Entry functions | `CsrBtSdRegisterServiceRecordReqSave` @0x3016bdbad0 (busy, 94 B) and `CsrBtSdRegisterServiceRecordReqIdleState` @0x3016bdbb30 (idle, 156 B), the SD task's message handlers | libwcm dynsym + disasm |
| Message build (fields a caller must supply) | msg struct: `[rbx]` u16, `[rbx+2]` u16 app handle, `[rbx+8]` u16 record length, `[rbx+0x10]` record payload pointer | reads @0x3016bdbade–0x3016bdbae5, 0x3016bdbb3c–0x3016bdbb49 |
| Helpers | 0x30168e9df0 = `CsrBtSdSendRegisterServiceRecordCfm`@plt, 0x30168ec0d0 = `CsrBtSdSdpQueueHandler`@plt, 0x30168dd160 = `CsrPmemFree`@plt | `.rela.plt` resolution |
| Queue target / post | `CsrBtSdMessagePut` @0x3016be0230 → `CsrSchedMessagePut(qid, type 0x11e, msg)`; confirm = 12-byte message type 0x8009, result u32 @+4 (`CsrBtSdSendRegisterServiceRecordCfm` @0x3016bdba80) | disasm |
| Thread/scheduler context | In-process only: the caller posts a CSR scheduler message to the SD task queue; the SD task's scheduler context does the work. No IPC/socket/config path exists. Any thread that can call into libwcm can post; the libptest caller posts from its own context | [V] mechanism + ptest example; [I] that arbitrary-thread post is safe (queue is the scheduler's own primitive) |
| "Save" semantics | Two senses, both RAM-only: busy path defers the message onto the SD task's saved-message queue (`CsrBtSdUtilSaveMessage` @0x3016be0350); idle path copies the record via `CsrMemDup` into the SD task state (+0xc8/+0xca/+0xd0) and forwards it to the CM SDS layer (`CsrBtCmSdsRegisterReqExtSend` @0x3016bdbbb8). No file I/O anywhere in the chain | disasm; sc_db dead-end above |
| Internal static registration | `CsrBtSppHandler` @0x3016be2760/0x3016be27bc copies the 0x57da20 SerialPort record and registers it via `CsrBtCmSdsRegisterReqExtSend`; DI record 0x555bf8 is consumed by `wcm_gap_comctl_handler` @0x3016a87a1a (EIR builder). The "SendActivateReq To Store the serviceRecord" string @va 0x3016d660bb has no direct rip-xref (computed log-string-block reference) | xref scan + disasm |

### Item 2 — RFCOMM channel for the injected record [V mechanism; value [I]]

Full evidence in `spp_channel_trace.out.txt`.

| Element | Result | Evidence |
|---|---|---|
| Who patches the stock record's channel | `CsrBtSppHandler` patches the channel into the record copy at record offset 0x18 from SPP instance state +0x2e, then registers it | @0x3016be277d / @0x3016be27db |
| Where the value comes from | CM register confirm msg+2 → instance +0x2e (`CsrBtSppInitStateCmRegisterCfmHandler` @0x3016be2e98). SPP requested channel 0 = auto-assign (`CsrBtSppInit` @0x3016be20e2) | disasm |
| Assignment rule | Sequential from 1 in server-registration order: first RFCOMM server → channel 1, then lowest free (`rfc_handle_register_req` @0x3016b982f0; count==0 → 1 @0x3016b9833e) | disasm |
| Registration order | `wcm_gap_start_profile` @0x3016a84e60 branch order + queue-id relocations: HFP (`qid_btapi_hfp`) → DUN (`qid_btapi_dun`) → SPP (`qid_btapi_spp`) → iAP (`qid_btapi_iap`) → OPPS → … HFP's module has two server slots (HS+HF, instance +2/+3, `CsrBtHfNullStateCmRegisterCfmHandler` @0x3016bac810); DUN is client-only (no DUN SDP record) | disasm + `.rela.dyn` |
| **Traced channel value** | **3** [I]: HFP registers its HS+HF pair first (channels 1, 2), DUN registers none, SPP's SerialPort server is third. Alternative 2 if the Hf second (HS) registration is disabled at runtime (gate instance +0x5b @0x3016bac029). The exact value is runtime-readable from the SPP instance state +0x2e — the shim must read it live rather than hardcode | chain above |
| iAP SPP accept channel | The phone's RFCOMM connection to the record's channel is routed by CM to the SPP instance owning that channel; `wcm_iap_Spp_Connect_Ind` @0x3016aae0d0 is the iAP module's indication on that instance. The record channel IS the accept channel | [V] disasm + CM routing model |
| Assembled "Wireless iAP" record | 96 bytes, sha256 `4C18A2769C430EEB53675320D619DDD4573CD5E978E15213E67EB44F106940B8`, channel field 0x03. Factory template semantics verified against `libcarplay-test-iap2-session.so` 0x17370–0x182f8; parses through `wcm_records.try_record`: `uuid128(2d8d2466-e14d-451c-88bc-7301abea291a)`, RFCOMM u8=0x03, `text('Wireless iAP')` | spp_channel_trace.out.txt |

### Item 3 — accept-leg trigger (closes FEAT-003 GAP-2) [V]

Full evidence in `conrq_trigger_trace.out.txt`.

| Element | Result | Evidence |
|---|---|---|
| conrq store sites | `.dynsym` st_value (file 0x1788) and `.got.plt` slot 0x3027e19900 — relocation artifacts of the exported symbol, not a callback table (correction above). Zero readers of the GOT slot in libaaam .text | section map + xref scan |
| conrq call site | `RfcomGw_asynccom_init` tail-jmp @0x3027c0fd34 → `RfcomGw_asynccom_conrq`@plt, on `WCP_asc_creh("/BTArbit/CP161")` success; reached from `RfcomGw_main_start` @0x3027c10e31, called by `aaam_main_Loop` @0x3027c06d0f | disasm |
| Trigger | aaam module start: the gateway eagerly creates the `/BTArbit/CP161` handle and issues the outbound `WCP_asc_conn` attach at startup (state 0x11→0x12→0x13), not on phone connect. No ELF in the dump imports the symbol (exhaustive rootfs.tar.gz scan: provider libaaam only, zero importers) | [V] |
| bdflg set site | `RfcomGw_asynccom_setbdadd` @0x3027c102f7 (bdaddr → 0x3027e1fdec, flag → 1 @0x3027e1fde2), called from `Aaam_idev_exec_Event` `idev_SetupRecv` @0x3027c0969b when the CSR-side iAP device-setup event delivers the phone's bdaddr; cleared by `asynccom_init` @0x3027c0fce9 / `asynccom_terminate` @0x3027c0fe75; gate `getbdflg` @0x3027c10300 | disasm |

## Q2 — dependencies on THIS unit

Verdict (plan Q2 conclusion, stands): every load-bearing fact is from this unit's
sha256-verified dump, so 2023-vs-2024 divergence is answered by construction [V]. Updates from
the item 1–3 traces:

| Dependency | Status |
|---|---|
| Registration API exported (libwcm sha256 66A79069…B9C) | [V] |
| `proc_tel` DT_NEEDED-links libwcm; `tel.service` (User=ivilinux, AmbientCapabilities, LD_LIBRARY_PATH, start_tel_service.sh) | [V] |
| No `/etc/ld.so.preload`; drop-in injection point available | [V] |
| Exact invocation chain / thread context of the registration API | **[V — item 1]** (was GAP) |
| RFCOMM channel the injected record must carry | **[V mechanism + [I] value 3 — item 2]** (was GAP) |
| conrq trigger caller across the libiapad boundary (FEAT-003 GAP-2) | **[V — item 3: aaam module start + idev bdaddr event]** (was GAP) |
| Accept leg (wcm_iap → libiapad → conrq → gateway → socket) | [V] risk3 §3 + FEAT-003 §3–§5 + item 3 |
| 0x5703 injection point and answer content | [V] FEAT-004, GR86_AP_CREDENTIAL_VERIFIED |
| AP profile (SSID GR86-CarPlay, ch 6, WPA2) | [V] steps 1–7, digest in credential-handoff.md |
| iwpriv SAP path needs no proc_tel kill / module reload | [V risk5 §1] + [GAP firmware AP-role acceptance, hardware] |
| LD_PRELOAD honored under `AmbientCapabilities` (AT_SECURE / file-caps) | **[V — FEAT-002 shim bench: `getcap` empty, LD_PRELOAD honored, drop-in works]** (was GAP; the record-table patch / wrapper fallbacks stay specified but unneeded) |
| Live SPP channel value on the running unit | [GAP → hardware read or shim runtime read of instance +0x2e] |

## Q3 — cost

Verdict (plan Q3 conclusion, stands):

- Phone functions (HFP/A2DP/PBAP/MAP): **zero cost** — `proc_tel` and the CSR stack keep
  running; the record is additive; the CSR stack accepts extra registrations by design of its
  own API (item 1: the SD task queues and processes registrations from any in-process caller).
  [I: additive record; V API shape]
- Reversibility at runtime: full — remove the drop-in / restore the pristine libwcm
  (digest-pinned backup) and restart `tel.service` or key-cycle. [V mechanism]
- Persistence across reboots: via the systemd drop-in (same persistence class as the installed
  `gr86-ssh-firewall.service`) or via the lib patch — both are rootfs writes; stated plainly.
  [V]
- Stability risk: a shim crash kills telephony until `tel.service` restarts; mitigated by
  keeping the shim constructor-only and minimal. Record-table patch carries no runtime code
  risk. Registration itself is low-risk: the SD task copies and queues; a malformed message
  yields a 0x8009 confirm with an error result (item 1). [I]
