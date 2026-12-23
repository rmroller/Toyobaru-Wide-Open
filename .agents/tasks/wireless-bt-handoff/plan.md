# Implementation Plan — step 8: BT discovery + WiFi credential handoff (bench/emulation only)

Scope: plan step 8 of `.agents/tasks/plan-wireless-carplay-androidauto/report.md` (Q5), restructured by
risks 1/3 in `.agents/tasks/resolve-wireless-risks/`. Steps 9/10 out of scope. No hardware access; hardware
steps are written procedures only. Additive bench files only (never modify existing bench runners); deliverables
under `.agents/tasks/wireless-bt-handoff/`; bench source keeps fixtures in
`emulation/experiments/wireless-carplay/`; logs/credentials in `local-data/wireless-bt-handoff/` (git-ignored);
local commits only.

Key decided approaches (not left open):

- **Co-agent language: python3 + dbus + GLib**, matching the stock v14 guest userspace that
  `verify_sdp_record.py`/`pair_radio.py` already run on stock BlueZ 5.41 (a C agent would need a toolchain
  the guest does not have). The record template, UUID and channel are imported from `verify_sdp_record.py`
  (module-level constants, import-safe) — the recovered factory record stays single-sourced.
- **Pairing through the co-agent's own Agent1**: the bench pairing loop registers no competing agent, so the
  co-agent demonstrably handles pairing/Agent1 duties (pair_radio.pair registers its own agent and cannot be
  reused for this; pair_radio.py itself stays unmodified).
- **Peer-side RFCOMM uses the libc sockaddr_rc ctypes pattern** from `verify_handoff.bluetooth_channel` —
  the stock guest python omits AF_BLUETOOTH sockaddr support.
- **FEAT-002 (CSR co-drive) runs before FEAT-003 (wiring)** so the wiring design cites the co-drive verdict
  in its deployment-architecture section.
- **Join design**: the analysis enumerates relay-shim vs gateway-client injection vs WCP_asc-side handoff and
  picks on disassembly evidence; the bench prototype builds whichever the evidence selects (relay shim is the
  working assumption — proc_tel does not run in the bench, so a stub stands in for the gateway/plugin peer).
- **Credential answer**: reuse the proven wifi_reply/wifi_phone adapter (0x5702→0x5703, security_type=2) fed
  from the real AP profile, and assert the formatted AP_CFG equals `ap-cfg.txt`; the guest log prints sha256
  digests only, never the passphrase. `live_wifi_credential.c` (68rg reference broker) informs the mapping
  doc; it is not ported.

- [ ] 1. Create the BlueZ co-agent `gr86_iap_agent.py` in `emulation/experiments/wireless-carplay/`.
      python3/dbus/GLib co-agent: registers the verbatim "Wireless iAP" record (import STOCK_RECORD,
      APPLE_UUID, CHANNEL from verify_sdp_record) via ProfileManager1.RegisterProfile at /org/bluez/iapbt
      (Role server, RequireAuthentication/Authorization False, as in verify_sdp_record.py); registers a
      NoInputNoOutput Agent1 as default agent (agent pattern from pair_radio.py) that auto-authorizes
      devices; on Profile1.NewConnection wraps the passed fd as a socket and runs a bounded session loop
      (log connect/disconnect/byte counts to stdout). Runnable standalone on the stock userspace and
      importable by the bench.
      Files: emulation/experiments/wireless-carplay/gr86_iap_agent.py (new)
      Verify: item 2's bench exercises it; this item alone: `& 'd:\Downloads\Kiro WorkSpaces\.kiro\.venv\Scripts\python.exe' -c "import ast; ast.parse(open(r'emulation/experiments/wireless-carplay/gr86_iap_agent.py','rb').read())"` exits 0.

- [ ] 2. Create the co-agent btvirt bench (browse → pair → RFCOMM-connect evidence).
      `run_coagent_bench.py` mirrors `run_sdp_bench.py` (cached radio runtime + kernel .deb checksum, module
      set incl. rfcomm, qcow2 over the stock rootfs, payload tar, rdinit=/bench-init, timeout ~150,
      asserts markers in the guest log). `start_coagent.sh`/`start_coagent_guest.sh` mirror the sdp pair
      (btvirt -l2, hci1 wait, chroot, private dbus, stock bluetoothd -n). `verify_coagent.py` starts the
      co-agent first, discovers + pairs the peer with NO other agent registered (pair loop modeled on
      pair_radio.py minus agent registration), reuses `browse()` from verify_sdp_record to assert name /
      Apple UUID / channel 18, then opens RFCOMM channel 18 from hci1 via the libc sockaddr_rc ctypes
      pattern (verify_handoff.bluetooth_channel), asserts two-way payload transfer through the co-agent's
      NewConnection fd, prints GR86_COAGENT_RFCOMM_VERIFIED; guest exits COAGENT_BENCH_EXIT=0.
      Files: emulation/experiments/wireless-carplay/{run_coagent_bench.py, start_coagent.sh, start_coagent_guest.sh, verify_coagent.py} (all new)
      Verify: detached run (`Start-Process` with redirected output under local-data/wireless-bt-handoff/, then poll): guest log contains COAGENT_BENCH_EXIT=0 and GR86_COAGENT_RFCOMM_VERIFIED; host stdout prints the `radio verified …` lines. Preserve host+guest logs under local-data/wireless-bt-handoff/ and record sha256.

- [ ] 3. Regression for item 2: re-run `run_sdp_bench.py` detached; confirm GR86_SDP_RECORD_VERIFIED and
      SDP_BENCH_EXIT=0 unchanged (co-agent files are additive; nothing existing was modified).
      Files: none (verification only)
      Verify: preserved rerun log under local-data/wireless-bt-handoff/ contains both markers.

- [ ] 4. CSR co-drive analysis + written hardware procedure (sub-gap a). Read
      `local-data/wireless-plan-extract/rootfs/usr/bin/proc_tel_init.sh` (ldattach -e2s 921600 19 /dev/ttyS1,
      GPIO434) and `hydra-synergy-reload-modules`; identify line discipline 19 from
      `lib/modules/denso/hydra_core.ko` (pyelftools/capstone, venv python — pull the module from the dump
      rootfs.tar.gz if not already extracted; N_HCI is 15, so 19 is expected to be a private hydra/BCSP
      ldisc [I to confirm]); analyze the libwcm.so HCI shim (`rootfs-extras/usr/lib64/libwcm.so`,
      CsrBtHcishimAclDataReq / CsrHciAclDataReqHandler per risk3 §1) and proc_tel's /dev/ptap usage
      (risk5 §1) for whether a second HCI/BCSP consumer is architecturally possible. Deliver
      `.agents/tasks/wireless-bt-handoff/csr-codrive.md`: ownership chain, the verdict with [V]/[I]/[GAP],
      the candidate deployment architectures (BlueZ co-drive; BlueZ full ownership with proc_tel stopped;
      register the Apple record into the CSR SDP set via libwcm's CsrBtSdRegisterServiceRecordReq path)
      each with evidence and consequences, and — since RF behavior cannot close off-hardware — the exact
      runtime-only hardware test procedure (risk5 §4 style: baseline capture to /dev/shm, phases,
      discriminator, abort criteria, teardown, outcome mapping; written only, NEVER run; no persistent
      writes; SSH path preserved).
      Files: .agents/tasks/wireless-bt-handoff/csr-codrive.md (new); ephemeral analysis scripts under local-data/wireless-plan-extract/ only
      Verify: doc exists, every claim tagged, digests cited (libwcm.so sha256 66A79069DB2E…B9C per risk3), procedure has abort criteria + outcome mapping; `wsl -d Ubuntu -- bash -n` passes on any shell snippet the procedure contains.

- [ ] 5. Gateway framing analysis (sub-gap b, first half). Disassemble with pyelftools/capstone (venv):
      libaaam.so `RfcomGw_socketcom_init/read/write/clear`, `RfcomGw_socketmng_init/main/stathread`,
      `RfcomGw_cb_socketrecv` (server side of /tmp/AAAM_plugin_sock, entry vaddr 0x3027c10fc0 per risk1);
      client side `libipod-bt-com.so` Rfcom_socketClient_Open (path immediates vaddr 0x302f80270f ff.) and
      `libipod-iap2_bluetooth_plugin.so` usage; RFCOMM side `RfcomGw_asynccom_*` / `RfcomGw_cb_asyncconn` /
      `RfcomGw_cb_asyncrecv` and the WCP_asc_* import call sites. Produce: framing tables for both sides of
      the socket (compare against the iap2_service-side SEQPACKET 5-I model in verify_wifi_phone.py —
      confirm or correct it for the STREAM plugin↔gateway hop), the socket-client routing model (how many
      clients, how they map to RFCOMM connections), what transformation (if any) sits between RFCOMM bytes
      and socket bytes, and an explicit answer to whether libaaam can accept an externally-accepted RFCOMM
      channel (exported symbols + xrefs to the accept path).
      Files: findings go into the doc in item 6; ephemeral scripts under local-data/wireless-plan-extract/
      Verify: item 6's doc contains the framing tables with file offsets/vaddrs reproducible from the named binaries (spot-check one: the /tmp/AAAM_plugin_sock strncpy at 0x3027c110c5–0x11100).

- [ ] 6. Wiring design doc + relay prototype bench (sub-gap b, second half).
      `.agents/tasks/wireless-bt-handoff/rfcomm-gateway-wiring.md`: framing tables (item 5), routing model,
      the chosen join design selected on the item-5 evidence (relay shim / gateway-client injection /
      WCP_asc-side handoff — pick one, reject the others with reasons), the deployment-architecture section
      citing item 4's co-drive verdict, and the explicit remaining [GAP] list. Prototype:
      `gr86_rfcomm_relay.py` (bridges the co-agent's accepted NewConnection fd ↔ a bench Unix socket
      speaking the discovered framing) plus `run_relay_bench.py` + guest scripts + a peer fixture modeling
      the other side's protocol from item 5; extend the co-agent bench scaffolding (new files only).
      Marker GR86_GATEWAY_RELAY_VERIFIED + RELAY_BENCH_EXIT=0. If item 5 selects a non-relay join, the
      prototype implements that join instead; either way framed bytes must flow end-to-end in the btvirt
      guest.
      Files: .agents/tasks/wireless-bt-handoff/rfcomm-gateway-wiring.md (new); emulation/experiments/wireless-carplay/{gr86_rfcomm_relay.py, run_relay_bench.py, start_relay.sh, start_relay_guest.sh, verify_relay.py} (new; exact set may shrink if the bench folds into the co-agent guest scripts — new files only either way)
      Verify: detached run; guest log contains RELAY_BENCH_EXIT=0 and GR86_GATEWAY_RELAY_VERIFIED; logs preserved under local-data/wireless-bt-handoff/ with sha256 recorded; rerun of run_coagent_bench.py still passes.

- [ ] 7. Credential-handoff mapping (scope item 4, analysis half). Analyze
      `local-data/wireless-plan-extract/rootfs/usr/lib64/libiapad.so` callbacks
      (iapad_cb_iAP2RequestAccessoryWiFiConfigurationInformation_cb 0x0498a,
      iapad_cb_iAP2WiFiInformation_cb 0x24360, iapad_cb_iAP2WirelessCarPlayUpdate_cb 0x247e0,
      iapad_cb_iAP2BluetoothConnectionUpdate_cb 0x044e5 — plan Q2 offsets) and their registrants
      (IAPAD_Init / libaaam Aaam_iap_* in proc_tel): does the stock proc_tel/libiapad path answer
      RequestAccessoryWiFiConfigurationInformation, and from what credential source? Cross-reference the
      factory flow in libcarplay-test-iap2-session.so and the proven bench adapter semantics
      (wifi_reply.c: 0x5702 request → 0x5703 reply, security_type=2 WPA2). Read the 68rg broker
      `reference/68rg/hp3721-68RG-71ef6e1/headunit-emu/tools/bench/live_wifi_credential.c` for the
      guarded credential-supply pattern. Deliver `.agents/tasks/wireless-bt-handoff/credential-handoff.md`:
      who answers, what the co-agent must inject vs what proc_tel already answers, where the AP profile
      (local-data/wireless-ap-bringup/ap-profile.json) enters, tagged and digest-cited.
      Files: .agents/tasks/wireless-bt-handoff/credential-handoff.md (new)
      Verify: doc exists; the inject-vs-answered split is stated with per-claim [V]/[I]/[GAP]; offsets cited are consistent with plan Q2 / risk1.

- [ ] 8. AP-credential bench (scope item 4, bench half). `verify_ap_credential.py` +
      `run_credential_bench.py`: build the wifi_reply/wifi_phone adapter by importing `build()` from
      run_bench (unmodified) with the same zig + 7-Zip extraction of the three stock libs; guest loads the
      real AP profile, drives gr86_update_wifi_phone + the 0x5702 request path (verify_wifi_phone.py
      patterns), asserts the 0x5703 reply fields equal the profile (SSID GR86-CarPlay, channel 6,
      passphrase) and that gr86_format_csr_ap_config output equals ap-cfg.txt byte-for-byte; the guest log
      prints sha256 digests only — never the passphrase. Marker GR86_AP_CREDENTIAL_VERIFIED +
      CREDENTIAL_BENCH_EXIT=0.
      Files: emulation/experiments/wireless-carplay/{verify_ap_credential.py, run_credential_bench.py} (new; guest wiring may reuse item 2/6 scripts — new files only)
      Verify: detached run; guest log contains CREDENTIAL_BENCH_EXIT=0 and GR86_AP_CREDENTIAL_VERIFIED; grep of the preserved guest log finds no passphrase substring (check against a local-data-only read of ap-profile.json, do not print it).

- [ ] 9. Closeout: EVIDENCE.md + step-8-status.md + index updates + full regression.
      `.agents/tasks/wireless-bt-handoff/EVIDENCE.md`: one section per scope item (co-agent bench, co-drive,
      wiring, credential handoff) with [V]/[I]/[GAP] and sha256 citations of every preserved log; an
      Emulation boundaries section (btvirt virtual controllers — CSR RF not exercised; proc_tel absent from
      the bench — gateway/plugin sides are protocol stubs; no hardware touched).
      `.agents/tasks/wireless-bt-handoff/step-8-status.md`: the step-8 status update suitable for merging
      into the plan report (corrected step-8 text + remaining [GAP]s explicitly listed: CSR co-drive
      hardware confirmation, gateway listener trigger timing per risk1 residual, end-to-end iPhone session
      per risk6 residual). Update the indexes: the Wireless CarPlay row of
      `emulation/experiments/README.md` (add the new benches) and the handoff-status lines of
      `research/connectivity/projection/README.md` (lines 3/20/45 area — preserve corrections style).
      Regression (detached, markers confirmed): run_bench.py (BENCH_EXIT=0 + five GR86_* markers),
      run_bonjour_bench.py (GR86_BONJOUR_INTERFACE_VERIFIED), run_sdp_bench.py, run_coagent_bench.py.
      Files: .agents/tasks/wireless-bt-handoff/{EVIDENCE.md, step-8-status.md} (new); emulation/experiments/README.md; research/connectivity/projection/README.md
      Verify: all four regression logs contain their markers; EVIDENCE.md cites each log's sha256; indexes render (markdown links resolve to existing files).

## Digest

| File | Block to change | Covering test | Verified today |
|---|---|---|---|
| emulation/experiments/wireless-carplay/gr86_iap_agent.py (new) | whole file: co-agent (Profile1 /org/bluez/iapbt + Agent1 + NewConnection fd loop); imports STOCK_RECORD/APPLE_UUID/CHANNEL from verify_sdp_record.py (lines 21–40) | run_coagent_bench.py → GR86_COAGENT_RFCOMM_VERIFIED | verify_sdp_record.py pattern proven: GR86_SDP_RECORD_VERIFIED (risk3 §5) |
| emulation/experiments/wireless-carplay/verify_coagent.py (new) | whole file: agent-free pair loop (modeled on pair_radio.pair, lines 14–76, minus RegisterAgent/UnregisterAgent), browse() reuse (verify_sdp_record.py lines 56–63), RFCOMM connect via libc sockaddr_rc (verify_handoff.py bluetooth_channel lines 94–150) | same bench | pair_radio.pair proven (GR86_SDP_RECORD_VERIFIED log); bluetooth_channel pattern proven in run_bench.py (GR86_WIRELESS_HANDOFF_VERIFIED, rerun log sha256 1D0B236D…, 2026-12-20) |
| emulation/experiments/wireless-carplay/{run_coagent_bench.py, start_coagent.sh, start_coagent_guest.sh} (new) | mirror run_sdp_bench.py main() (lines 23–72), start_sdp.sh verify() (lines 4–26), start_sdp_guest.sh (lines 1–7); markers COAGENT_BENCH_EXIT=0 / GR86_COAGENT_RFCOMM_VERIFIED | self-verifying runner | run_sdp_bench.py passes today (SDP_BENCH_EXIT=0, risk3 §5) |
| emulation/experiments/wireless-carplay/{gr86_rfcomm_relay.py, run_relay_bench.py, start_relay*.sh, verify_relay.py} (new) | relay bridging NewConnection fd ↔ Unix socket with item-5 framing; guest scaffolding mirrors the co-agent bench | run_relay_bench.py → GR86_GATEWAY_RELAY_VERIFIED | scaffolding pattern as above |
| emulation/experiments/wireless-carplay/{verify_ap_credential.py, run_credential_bench.py} (new) | reply assertion reuses verify_wifi_phone.check_reply (lines 43–45) + AccessPoint (lines 15–16); adapter build reuses run_bench.build (lines 30–40) and its lib extraction (lines 47–54); profile from local-data/wireless-ap-bringup/ap-profile.json (exists, 118 B; digest cited in wireless-ap-bringup EVIDENCE) | run_credential_bench.py → GR86_AP_CREDENTIAL_VERIFIED | verify_wifi_phone 0x5703 mechanics proven: GR86_WIFI_PHONE_VERIFIED (run_bench rerun 2026-12-20) |
| .agents/tasks/wireless-bt-handoff/csr-codrive.md (new) | analysis of proc_tel_init.sh, hydra-synergy-reload-modules (both exist in local-data/wireless-plan-extract/rootfs/usr/bin/), hydra_core.ko ldisc 19, libwcm.so (local-data/wireless-plan-extract/rootfs-extras/usr/lib64/libwcm.so, sha256 66A79069DB2E…B9C per risk3 §1) | doc review; bash -n on procedure snippets | risk5 §4 procedure style is the template; no hardware |
| .agents/tasks/wireless-bt-handoff/rfcomm-gateway-wiring.md (new) | framing tables from libaaam.so (local-data/wireless-plan-extract/rootfs/usr/lib64/libaaam.so, sha256 26071F406D… per risk1; socketcom_init vaddr 0x3027c10fc0), libipod-bt-com.so (immediates 0x302f80270f ff.), libipod-iap2_bluetooth_plugin.so | doc review + relay bench | risk1 disassembly anchors cited verbatim |
| .agents/tasks/wireless-bt-handoff/credential-handoff.md (new) | libiapad.so callbacks (rootfs/usr/lib64/libiapad.so exists; offsets 0x0498a/0x24360/0x247e0/0x044e5 per plan Q2); broker reference reference/68rg/hp3721-68RG-71ef6e1/headunit-emu/tools/bench/live_wifi_credential.c (read, 249 lines) | doc review | risk6 RESOLVED (auth chain unblocked); wifi_reply.c semantics proven |
| .agents/tasks/wireless-bt-handoff/{EVIDENCE.md, step-8-status.md} (new) | per-scope sections + mergeable step-8 text; wireless-ap-bringup/EVIDENCE.md is the format template | review-loop verdict | — |
| emulation/experiments/README.md | Wireless CarPlay row (line 5): add the new bench entry points | link check | — |
| research/connectivity/projection/README.md | status lines 3, 20, 45 (wireless handoff now benched; preserve corrections) | link check | — |

Environment verified by me this session: venv `d:\Downloads\Kiro WorkSpaces\.kiro\.venv\Scripts\python.exe`
has unicorn 2.1.4 + capstone 5.0.7 (pyelftools present per context.json); zig at
local-data/tools/cross/ziglang/zig.exe; stock rootfs local-data/firmware/us/a14/carved/NAVILRFS/Linux_rfs.img;
radio bench cache local-data/emulation/linux-hmi/bench — all present. Benches passing today per preserved
evidence (not re-run by me): run_bench.py BENCH_EXIT=0 + 5 markers (rerun 2026-12-20, sha256 1D0B236D…),
run_bonjour_bench.py GR86_BONJOUR_INTERFACE_VERIFIED (2026-12-20, sha256 D6BFD8FE…), run_ap_chain_bench.py
GR86_AP_CHAIN_VERIFIED (2026-12-20, sha256 0DA00ADB…), run_firewall_bench.py
GR86_FIREWALL_REAPPLY_VERIFIED (2026-12-20, sha256 F0539B43…), run_sdp_bench.py GR86_SDP_RECORD_VERIFIED
(risk3 §5), run_cfg_trace.py CFGTRACE_DONE (2026-12-20, sha256 1F81D70D…). Build command: none (zig cc only
for the adapter, invoked inside runners). Test command per bench: venv python -B <runner>, always detached
under local-data/wireless-bt-handoff/ (foreground commands die at ~2–3 min; every guest boot takes 1–5 min).
