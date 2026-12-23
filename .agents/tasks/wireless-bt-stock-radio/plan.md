# Implementation Plan — step 8 redesign on the stock CSR radio (no second radio)

Supersedes the second-radio architecture of `.agents/tasks/wireless-bt-handoff/` for plan step 8
(BT discovery + WiFi credential handoff). Basis: re-investigation of the 68RG snapshot
(`.agents/tasks/build-from-68rg/reference/68rg`, 368 files), the prior handoff artifacts
(`wireless-bt-handoff/csr-codrive.md`, `rfcomm-gateway-wiring.md`, `credential-handoff.md`,
`step-8-status.md`), the risk findings (`resolve-wireless-risks/risk3-bt-advertisement.md`,
`risk5-bt-ap-coexistence.md`), the repo research tree, public web sources, and new disassembly of
this unit's dump performed during planning (scripts in `local-data/wireless-plan-extract/`,
uncommitted per convention). Tags: [V] verified, [I] inferred, [GAP] unknown.

Unit: gr-mrb-64, US 2023 GR86, TG1CMM160-980 A14 image (installed string TG1CMM160-770 per
`reference/firmware/versions.md`). Every load-bearing fact below is from THIS unit's
sha256-verified dump `local-data/hu-dump-2026-12-20`, so Q2's "does it hold on the 2023 unit" is
answered by construction; the 2024 68RG unit is the same Denso DNNS114 / TG1CMM A14 platform and
no hardware-revision divergence was found in the compared components (libwcm/libwccm digests match
the paired-A14 source-kit pins, risk3 §1).

## Q1 conclusion — the stock-radio technique (with citations)

**The technique is FEAT-002's architecture (C): register the Apple "Wireless iAP" SDP record
inside the production CSR stack (libwcm.so, in `proc_tel`), with the missing caller supplied by
code running inside the `proc_tel` process (an LD_PRELOAD shim via a `tel.service` drop-in, or a
persistent patch to libwcm's static record table). No BlueZ, no second radio; the stock accept
leg then carries the iPhone's RFCOMM session into the existing iAP2 gateway.**

Reasoning and evidence:

1. The BT leg of wireless CarPlay is, on the phone side, non-negotiable and accessory-served:
   the accessory advertises a "Wireless iAP" SDP record, the iPhone connects iAP2 over RFCOMM,
   sends 0x5702, the accessory answers 0x5703 with AP credentials, the phone joins the AP.
   Corroborated by the CarlinKit-dongle protocol documentation
   (github.com/lvalen91/CPC200-CCPA_resources, `documentation/02_Protocol_Reference/wireless_carplay.md`:
   accessory-side "Wireless iAP" SDP record, accepted RFCOMM service bound to /dev/rfcomm0) and by
   the stock factory record template in `libcarplay-test-iap2-session.so` (risk3 §4: UUID
   2d8d2466-e14d-451c-88bc-7301abea291a, ServiceName "Wireless iAP", RFCOMM channel slot). [V]
2. FEAT-002 refuted co-drive (A) beyond repair: one hydra ldisc-19 owner, no second HCI channel
   (`csr-codrive.md` §1–§3). (B) full BlueZ ownership kills the `libaaam` gateway the handoff
   terminates in — self-defeating. Neither changes. [V]
3. FEAT-002's (C) verdict was "API present, no caller": `CsrBtSdRegisterServiceRecordReqSave` /
   `...ReqIdleState` are exported by libwcm, no ELF imports them, and there is no external IPC to
   reach them [V, `csr-codrive.md` §4(C)]. **What FEAT-002 missed: it dismissed the in-process
   requirement as "outside any supportable deployment" without evaluating the concrete in-process
   mechanisms, and it missed the in-dump working caller example.** New evidence from planning:
   - `usr/lib64/libptest.so` (extracted from `rootfs.tar.gz` during planning;
     `local-data/wireless-plan-extract/rootfs-extras/usr/lib64/libptest.so`, 7,756,296 bytes;
     scan script `ptest_scan.py`) contains `SendResRegisterService` ("SendResRegisterService
     Start" / "To Store the Message Buff" strings) plus the full `CsrBtSdRegister/Unregister*`
     symbol set and the iAP module — a self-contained CSR stack build with a working
     record-registration flow to mirror. [V]
   - libwcm itself registers its 16 static records at init (the "SendActivateReq To Store the
     serviceRecord Buff CsrPmemZalloc Ret NULL" string, found during planning string scan), so the
     registration invocation chain is present and traceable inside libwcm. [V string; chain
     trace = plan item 1]
   - The registration handlers are small CSR scheduler state functions taking a message struct
     (disassembled during planning: `CsrBtSdRegisterServiceRecordReqSave` @0x3016bdbad0, 94 B;
     `...ReqIdleState` @0x3016bdbb30, 156 B; `sd_register_disasm.py`) — a queue-post flow whose
     exact entry and thread-context requirements item 1 pins down. [V]
   - The persistence hypothesis "records live in a file" is dead: `/data/tel/sc_db.db` is a
     316-byte binary paired-device DB (device names only, not SQLite; `sc_db_inspect.py`). [V]
4. On the "what did others actually do" question: no public writeup documents the unnamed
   commercial product's BT leg, and the 68RG snapshot contains no second-radio hardware work for
   the physical unit — yet its author reports wireless CarPlay working on his physical stock unit
   (68RG `README.md`). The 68RG live-CarPlay harness uses an *external* (Windows host) BT bond
   for the BT leg in the emulator (`headunit-emu/CARPLAY.md` live prerequisites), which is the
   emulator's substitute, not the physical-unit answer. The vendor's product necessarily installs
   persistent privileged code on the HU (root shell + license-gated app, per the same README) —
   for such a product, an in-`proc_tel` shim is the natural, cheapest implementation, and it is
   the only architecture consistent with all three constraints (stock radio, stock iOS behavior,
   phone functions retained). [I for attribution to the vendor; V for the constraints]
5. Circumstantial corroboration for the stock-radio family: the vendor's own user instruction
   "open media → iPod/iPhone" (68RG README credits) exercises the production iAP-over-BT path —
   the same path the accept leg serves. A secondary hypothesis stays [GAP]: a reversed,
   HU-initiated iAP2 session (stock `wcm_iap_Req_Iap_Connect`, client direction, risk3 §3)
   carrying a wireless-capable identification would need no SDP record at all; whether iOS honors
   0x5702/0x5703 on an accessory-initiated transport is bench-unverifiable without an iPhone and
   is NOT the primary design. It gets a written runtime procedure only (item 8).

**Why the redesigned path still needs the proven pieces:** behind the record, the accept leg is
already verified end-to-end: `wcm_iap_Spp_Connect_Ind` → libiapad callback table → stored
`RfcomGw_asynccom_conrq` pointer (0x3027e19900) → WCP_asc `/BTArbit/CP161` 0xf-byte envelope →
`RfcomGw` gateway → `/tmp/AAAM_plugin_sock` raw bytes → `libipod-iap2_bluetooth_plugin.so` →
`iap2_service` (risk3 §3, `rfcomm-gateway-wiring.md` §3–§5 [V]); the 0x5703 answer is injected by
the FEAT-004 answerer colocated with `iap2_service`, sourced from the steps 1–7 AP profile
(`credential-handoff.md`, GR86_AP_CREDENTIAL_VERIFIED [V]). The FEAT-003 relay shim and the BlueZ
co-agent are dropped from the hardware architecture (they stay as bench fixtures).

## Q2 conclusion — dependencies on THIS unit [V unless noted]

| Dependency | Status |
|---|---|
| Registration API exported (libwcm sha256 66A79069…B9C) | [V] risk3 §1, re-confirmed in planning |
| `proc_tel` DT_NEEDED-links libwcm; runs via `tel.service` (User=ivilinux, AmbientCapabilities, `Environment=LD_LIBRARY_PATH=/usr/lib64`, `ExecStart=/usr/bin/start_tel_service.sh`) | [V] dump `lib/systemd/system/tel.service`, read in planning |
| No `/etc/ld.so.preload` in the image; drop-in injection point available | [V] rootfs tar listing in planning |
| Accept leg (wcm_iap → libiapad → conrq → gateway → socket) | [V] risk3 §3 + FEAT-003 §3–§5; trigger caller chain = item 3 |
| 0x5703 injection point and answer content | [V] FEAT-004, GR86_AP_CREDENTIAL_VERIFIED |
| AP profile (SSID GR86-CarPlay, ch 6, WPA2) | [V] steps 1–7, ap-profile.json digest in credential-handoff.md |
| iwpriv SAP path needs no proc_tel kill / module reload → AP + BT can coexist | [V risk5 §1] + [GAP firmware AP-role acceptance, hardware] |
| Exact invocation chain / thread context of the registration API | [GAP → item 1] |
| RFCOMM channel the injected record must carry (stock SPP record channel is "patched at runtime") | [GAP → item 2] |
| conrq trigger caller across the libiapad boundary (FEAT-003 GAP-2) | [GAP → item 3] |
| LD_PRELOAD honored under `AmbientCapabilities` (AT_SECURE / file-caps on proc_tel) | [GAP → item 7 bench answers it in-guest; fallback = record-table patch or start_tel_service.sh wrapper] |

No 2023-vs-2024 divergences found: same TG1CMM A14 platform; compared library digests identical.

## Q3 conclusion — cost

- Phone functions (HFP/A2DP/PBAP/MAP): **zero cost** — `proc_tel` and the CSR stack keep running;
  the record is additive. [I: additive record; CSR stack accepts extra registrations by design of
  its own API]
- Reversibility at runtime: full — remove the drop-in / restore the pristine libwcm (digest-pinned
  backup) and restart `tel.service` or key-cycle. [V mechanism]
- Persistence across reboots: via the systemd drop-in (same persistence class as the installed
  `gr86-ssh-firewall.service`) or via the lib patch — both are rootfs writes; stated plainly, not
  hidden. [V]
- Stability risk: a shim crash kills telephony until `tel.service` restarts; mitigated by keeping
  the shim constructor-only and minimal. Record-table patch carries no runtime code risk. [I]

## Q4 — revised step-8 architecture (implemented by item 5)

```
iPhone ⇄ CSR combo radio ⇄ hydra (ldisc 19, ttyS1) ⇄ proc_tel (libwcm CSR Synergy)
  SDP: stock 16 records + registered "Wireless iAP" record
       (UUID 2d8d2466-e14d-451c-88bc-7301abea291a, RFCOMM ch = stock iAP SPP channel [item 2])
  RFCOMM accept: wcm_iap_Spp_Connect_Ind → libiapad cb table → RfcomGw_asynccom_conrq
       → WCP_asc /BTArbit/CP161 (0xf envelope) → RfcomGw gateway
       → /tmp/AAAM_plugin_sock (raw bytes) → libipod-iap2_bluetooth_plugin.so → iap2_service
  0x5702 → FEAT-004 answerer (colocated with iap2_service) → 0x5703 ← steps 1–7 AP profile
iPhone joins GR86-CarPlay AP (steps 1–7) → mDNS/_airplay._tcp → AirPlay/CarPlay session
```

Co-agent placement: (1) registration shim inside `proc_tel` (LD_PRELOAD via
`/etc/systemd/system/tel.service.d/` drop-in; fallback: record-table patch or
`start_tel_service.sh` wrapper); (2) the FEAT-004 answerer, unchanged; (3) no BlueZ, no
bluetoothd, no relay shim, no second radio. The 68RG guarded-broker pattern (wifi_5703_host.py,
G86W framing) remains the cited reference for supplying credentials to the answerer.

## Items

- [ ] 1. Trace the CSR SD registration invocation chain. New uncommitted analysis scripts in
      `local-data/wireless-plan-extract/` (pattern: existing `sd_register_disasm.py`,
      `wcm_records.py`): (a) find libwcm's internal registration of the 16 static records — xrefs
      to the record-table anchors (0x555bf8, 0x57da20) and to the "SendActivateReq To Store the
      serviceRecord" string site; (b) identify the caller-visible entry: how a registration
      request message is built (fields: the u16 words and payload pointer the state handlers read
      — `CsrBtSdRegisterServiceRecordReqSave` @0x3016bdbad0 reads `[rbx]`, `[rbx+2]`, `[rbx+8]`,
      `[rbx+0x10]`) and posted (the 0x30168e9df0/0x30168ec0d0 helpers — name them via nearby
      strings/exports); (c) determine the required thread/scheduler context (may any thread post,
      or must it be a registered Synergy task?); (d) determine what "Save" persists and where;
      (e) cross-check against libptest's `SendResRegisterService` flow as a second example.
      Output `sd_invoke_trace.out.txt` + a cited summary.
      Files: `local-data/wireless-plan-extract/sd_invoke_trace.py` (new, uncommitted)
      Verify: `& "D:\Downloads\Kiro WorkSpaces\.kiro\.venv\Scripts\python.exe" -B local-data/wireless-plan-extract/sd_invoke_trace.py`
      exits 0; output names the entry function(s), queue target, calling-context requirement, and
      Save semantics, each with address evidence (host-only, foreground-safe).

- [ ] 2. Determine the injected record's exact bytes. Trace who patches the stock SerialPort
      record's RFCOMM channel at runtime (xref to the 0x57da20 record's channel field; likely the
      SPP/iAP module init) and what value it writes; confirm the channel the CSR iAP SPP accept
      listens on (`wcm_iap_Spp_Connect_Ind` path). Then assemble the record bytes: factory
      template semantics (ServiceClassIDList = 2d8d2466-…, L2CAP+RFCOMM with the traced channel,
      BrowseGroupList 0x1002, language base, ServiceAvailability 0xff,
      BluetoothProfileDescriptorList SerialPort 0x1101 v1.0, ServiceName "Wireless iAP" — risk3 §4
      offsets 0x17370–0x182f8 in `libcarplay-test-iap2-session.so`).
      Files: `local-data/wireless-plan-extract/spp_channel_trace.py` (new, uncommitted)
      Verify: script exits 0 and prints the channel with address evidence; the assembled record
      parses cleanly through the `wcm_records.py` parser (import and call `try_record`) reporting
      uuid128(2d8d2466-…), RFCOMM channel, and text("Wireless iAP").

- [ ] 3. Close the accept-leg trigger statically. Trace who stores to and calls through the
      `RfcomGw_asynccom_conrq` pointer cell (0x3027e19900) across the libiapad boundary (extend
      `aaam_conrq_callers.py`/`iapad_cbs*.py` approach), and what sets the gateway's bdflg
      (`RfcomGw_asynccom_getbdflg()==1` gate, `rfcomm-gateway-wiring.md` §1). This closes FEAT-003
      GAP-2 and the risk1 residual without hardware.
      Files: `local-data/wireless-plan-extract/conrq_trigger_trace.py` (new, uncommitted)
      Verify: script exits 0; output names the storing site, the calling site, and the bdflg set
      site with addresses — or states the exact dead-end with evidence (then the finding flips to
      [GAP hardware] and the hardware procedure in item 8 covers it).

- [ ] 4. Write `findings.md` answering Q1–Q3 in the task dir. Build it from the Q1/Q2/Q3
      conclusions at the top of this plan (they are the cited conclusions; do not re-derive),
      filling the item 1–3 trace results into the evidence tables. Tags per AGENTS.md
      ([V]/[I]/[GAP]), digests not raw identifiers, corrections preserved. Must state explicitly:
      FEAT-002's (A)/(B) verdicts stand; (C) is the redesign basis; the vendor-attribution is [I];
      the reversed-iAP2 hypothesis is [GAP]; what FEAT-002 missed (in-process mechanisms +
      libptest caller example + sc_db.db persistence dead-end).
      Files: `.agents/tasks/wireless-bt-stock-radio/findings.md` (new)
      Verify: every Q has a verdict line and an evidence table; every [V] cites an artifact,
      address, digest, or script output from items 1–3 or the cited prior docs.

- [ ] 5. Write the revised step-8 architecture doc + updated status.
      `step-8-architecture.md`: the Q4 diagram and component spec (registration shim design from
      item 1's chain — entry point, context, error handling; record bytes from item 2; accept leg
      from item 3; answerer unchanged from FEAT-004; AP from steps 1–7), an explicit
      "supersedes" note against the second-radio design (the relay shim and BlueZ co-agent remain
      bench fixtures only), deployment sketch (drop-in content, install/remove commands as written
      procedure, digest-pinned libwcm backup for the patch fallback), and the persistence/
      reversibility statement. Update `step-8-status.md` in the wireless-bt-handoff style: new
      corrected step-8 text, the new [GAP] list, pointers to findings/architecture/EVIDENCE.
      Files: `.agents/tasks/wireless-bt-stock-radio/step-8-architecture.md` (new),
      `.agents/tasks/wireless-bt-stock-radio/step-8-status.md` (new)
      Verify: architecture doc names every box in the Q4 diagram with a [V]/[I]/[GAP] tag and a
      citation; status doc carries the corrected step-8 text and the remaining-GAP list; a reader
      can map each component to findings.md evidence.

- [ ] 6. Bench the record construction (additive). New files in
      `emulation/experiments/wireless-carplay/`: `run_csr_record_bench.py` +
      `verify_csr_record.py`. Preferred form (decided from item 1's trace): Unicorn-execute
      libwcm's registration message-build path (the traced entry function) with the item-2 record
      bytes as input, reusing the existing Unicorn harness patterns (`verify_csr_ap_config.py`
      decoder harness), and assert the produced scheduler message embeds the record bytes verbatim
      — marker `GR86_CSR_RECORD_VERIFIED`. If item 1 shows the build path is not harnessable
      (hardware/scheduler dependencies), the documented fallback is the byte-format bench:
      `wcm_records.py` parser round-trip + equality against the factory template semantics, with
      the boundary stated in EVIDENCE.md. No existing bench file is modified.
      Files: `emulation/experiments/wireless-carplay/run_csr_record_bench.py`,
      `emulation/experiments/wireless-carplay/verify_csr_record.py` (both new)
      Verify: run detached
      (`Start-Process` + redirected output; invocation per existing benches: `uv run --no-project
      --with unicorn==2.1.4 --with pyelftools python -B emulation/experiments/wireless-carplay/run_csr_record_bench.py`
      or the `.kiro` venv python); log shows `GR86_CSR_RECORD_VERIFIED` (or the documented
      fallback markers) and `CSR_RECORD_BENCH_EXIT=0`.

- [ ] 7. Bench the shim mechanism in the factory runtime guest (additive). New files:
      `run_shim_bench.py` + `shim_bench_install.sh` + `shim_bench_check.sh` +
      `gr86_wiap_shim.c` (trivial x86_64 LD_PRELOAD shim: constructor logs a marker to syslog and
      probes `dlsym(RTLD_NEXT, "CsrBtSdRegisterServiceRecordReqSave")` visibility; no functional
      registration in the bench). Mirror `run_firewall_bench.py`'s proven pattern
      (`factory_runtime.prepare`, payload tar, boot to full stock systemd, marker assertions):
      install the shim + a `tel.service.d/wiap.conf` drop-in (`Environment=LD_PRELOAD=...`) into
      the guest snapshot, boot, assert in the guest log: shim constructor fired inside proc_tel,
      proc_tel alive at multi-user.target, `getcap /usr/bin/proc_tel` result recorded (answers the
      AT_SECURE/LD_PRELOAD question in-guest), tel stack services active. Marker
      `GR86_PROCTEL_SHIM_VERIFIED`. If LD_PRELOAD is masked (AT_SECURE), the bench instead proves
      the `start_tel_service.sh` wrapper variant and records the divergence — the architecture doc
      (item 5) already names both.
      Files: `emulation/experiments/wireless-carplay/run_shim_bench.py`,
      `emulation/experiments/wireless-carplay/shim_bench_install.sh`,
      `emulation/experiments/wireless-carplay/shim_bench_check.sh`,
      `emulation/experiments/wireless-carplay/gr86_wiap_shim.c` (all new)
      Verify: run detached with the same uv/venv invocation; log shows
      `GR86_PROCTEL_SHIM_VERIFIED` (or the recorded wrapper-variant markers) and
      `SHIM_BENCH_EXIT=0`; proc_tel PID present in the check output.

- [ ] 8. Write the runtime-only hardware procedure (never run here).
      `hardware-procedure.md` in the task dir, style and hard rules per `csr-codrive.md` §5 and
      risk5 §4 (root SSH on the existing 5657 path with gr86-ssh-firewall active; no modprobe -r,
      no GPIO434, no ldattach changes, no kns_wifi*.sh, writes only to /dev/shm except the one
      flagged drop-in/lib install step, SSH path preserved): Phase A read-only baseline
      (`sdptool browse <hu>` from a laptop — proves the stock record absence at runtime;
      `ss -x | grep AAAM` listener timing — closes FEAT-003 GAP-1; `getcap /usr/bin/proc_tel`;
      `ls /sys/class/bluetooth`); Phase B deploy (install drop-in + shim or the patched libwcm
      with digest-pinned backup; key cycle; laptop browse shows "Wireless iAP" with the item-2
      channel; iPhone pair → CarPlay offer → 0x5702/0x5703 → AP join); Phase C (optional, only if
      Phase B fails and the team chooses to test the reversed-iAP2 [GAP] hypothesis: pair phone,
      open Media → iPod/iPhone, observe whether any 0x5702 arrives at the gateway — read-only
      snoop of `/tmp/AAAM_plugin_sock` traffic via the gateway's own logging level, no packet
      injection); teardown/restore (exact removal, never flush); abort criteria per the cited
      templates.
      Files: `.agents/tasks/wireless-bt-stock-radio/hardware-procedure.md` (new)
      Verify: doc review against the csr-codrive §5 / risk5 §4 rule lists; every command is
      read-only except the single flagged install step; teardown deletes exactly what was added.

- [ ] 9. EVIDENCE.md, regression, and index updates. Write
      `.agents/tasks/wireless-bt-stock-radio/EVIDENCE.md` (bench logs preserved under
      `local-data/wireless-bt-stock-radio/`, cited by sha256; emulation boundaries stated: CSR
      radio not emulable, btvirt/hwsim substitute scope, item-6/7 bench boundaries, real-iPhone
      session still open). Re-run all existing wireless-carplay benches detached and confirm their
      documented markers: `run_bench.py` (five GR86_* markers + BENCH_EXIT=0),
      `run_bonjour_bench.py`, `run_sdp_bench.py`, `run_coagent_bench.py`, `run_relay_bench.py`,
      `run_credential_bench.py`, `run_ap_chain_bench.py`, `run_firewall_bench.py`. Add the two new
      runners to `emulation/experiments/README.md`; update the "Wireless CarPlay" section of
      `research/connectivity/projection/README.md` with the new [V] evidence and the superseded
      second-radio note (correction style preserved); finish `step-8-status.md`'s bench-results
      section.
      Files: `.agents/tasks/wireless-bt-stock-radio/EVIDENCE.md` (new),
      `emulation/experiments/README.md`, `research/connectivity/projection/README.md`,
      `.agents/tasks/wireless-bt-stock-radio/step-8-status.md`
      Verify: every existing bench passes with its documented markers; `git diff` on the two
      READMEs shows only added rows/evidence lines; EVIDENCE.md cites each preserved log by path +
      sha256 and contains an explicit remaining-[GAP] list (hardware: firmware AP-role acceptance
      under BT concurrency, real iPhone session, PTAP/sniff residuals).

## Digest

| File | Block to change | Covering test | Verified during planning |
|---|---|---|---|
| `local-data/wireless-plan-extract/sd_invoke_trace.py` (+`spp_channel_trace.py`, `conrq_trigger_trace.py`) | new; patterns from `sd_register_disasm.py` (dynsym lookup + capstone disasm, read), `wcm_records.py` (`try_record` parser, read), `aaam_conrq_callers.py` / `iapad_cbs4.out.txt` (read) | items 1–3 script runs | pyelftools 0.33 + capstone 5.0.7 in `.kiro` venv ran: disassembled `CsrBtSdRegisterServiceRecordReqSave` @0x3016bdbad0 (94 B), `...ReqIdleState` @0x3016bdbb30 (156 B), `CsrBtSdSendRegisterServiceRecordCfm` @0x3016bdba80; extracted `libptest.so` (7,756,296 B) from `rootfs.tar.gz` and scanned it (`SendResRegisterService` strings + `CsrBtSdRegister*` syms present); `sc_db.db` = 316-B binary paired-device DB (not SQLite, no records); `tel.service` read (User=ivilinux, AmbientCapabilities, LD_LIBRARY_PATH, `start_tel_service.sh`); no `ld.so.preload` in rootfs listing |
| `.agents/tasks/wireless-bt-stock-radio/findings.md` | new; Q1–Q3 from this plan's conclusion sections | item 4 review | source docs read: `csr-codrive.md`, `rfcomm-gateway-wiring.md`, `credential-handoff.md`, `step-8-status.md`, `risk3-bt-advertisement.md`, `risk5-bt-ap-coexistence.md`, 68RG `README.md`/`CARPLAY.md`/`VIRTUAL.md`/`radio_peer/src/{sdp,services}.rs`/`ap_bridge/{bridge,wifi_5703_host}.py`/`root-ssh/iap2-coverart-ssh/README.md`, CPC200-CCPA wireless_carplay.md (web) |
| `.agents/tasks/wireless-bt-stock-radio/step-8-architecture.md`, `step-8-status.md` | new; Q4 diagram above; status style from `wireless-bt-handoff/step-8-status.md` (read) | item 5 review | — |
| `emulation/experiments/wireless-carplay/run_csr_record_bench.py`, `verify_csr_record.py` | new; Unicorn harness pattern from `verify_csr_ap_config.py` (decoder(module) takes raw bytes — confirmed in wireless-ap-bringup plan), parser from `wcm_records.py` | itself (item 6); regression item 9 | bench invocation style confirmed from `wireless-ap-bringup/plan.md` (uv/venv, detached) |
| `emulation/experiments/wireless-carplay/run_shim_bench.py` (+`shim_bench_install.sh`, `shim_bench_check.sh`, `gr86_wiap_shim.c`) | new; factory-runtime pattern from `run_firewall_bench.py` design (`factory_runtime.prepare` lines 84–118 per wireless-ap-bringup Digest; install/enable pattern from `guest/factory-install.sh`) | itself (item 7); regression item 9 | factory runtime present at `local-data/emulation/linux-hmi/bench/factory` (per wireless-ap-bringup plan, verified there) |
| `.agents/tasks/wireless-bt-stock-radio/hardware-procedure.md` | new; templates `csr-codrive.md` §5 and risk5 §4 (both read) | item 8 review | hard-rule lists read verbatim |
| `.agents/tasks/wireless-bt-stock-radio/EVIDENCE.md` | new; conventions from risk3/risk5 and handoff EVIDENCE style | item 9 review | — |
| `emulation/experiments/README.md`, `research/connectivity/projection/README.md` | add rows/evidence lines only | item 9 git diff + bench passes | projection README "Wireless CarPlay" section read; existing bench markers quoted from it and from `step-8-status.md` |

Not touched (deliberately): all existing bench scripts, `radio_runtime.py`, `firmware_vm.py`,
`factory_runtime.py`, the 68RG reference snapshot (read-only), prior task artifacts under
`wireless-bt-handoff/` (the new status doc lives in the new task dir). Build/test commands: RE
scripts run with the `.kiro` venv python (pyelftools/capstone/unicorn verified); benches run
detached via `uv run --no-project --with unicorn==2.1.4 --with pyelftools python -B <runner>` or
the `.kiro` venv python, `Start-Process` + redirected output + poll (foreground ~2–3 min kill);
payload shell/unit checks via `wsl -d Ubuntu -- bash -n` / `systemd-analyze verify`.
