# iAP2 identification shim — evidence (FEAT-001/FEAT-002)

All evidence is host-side Unicorn CPU emulation and QEMU guest benches of the stock US v14
rootfs snapshot. No hardware access, no physical-unit observations in this document. Raw unit
identifiers stay in git-ignored local-data/; artifacts are cited by sha256 digest.

## Work Item 1: interposition target (archive inspection)

- Sole caller of `iAP2ServiceDeviceDiscovered`: `rootfs/bin/iPodPlayerCore.out`
  (sha256 `67F05F38F37380EBF78B93E87590FBF1A5A9E86E5A63069ECB8D587705C30DEC`), the only ELF in
  `rootfs/{bin,usr/bin,lib,lib64}` with the symbol undefined. Defined only in
  `rootfs/lib64/libipod-iap2-interface.so` (sha256 `AA682CCB…02F6`) at dynsym value
  `0x300f607760`, size 285 B: straight-line code, reads registration `+0x118` (accessory) and
  `+0x110` (configuration), then calls up to 16 senders `fn(context, accessory, registration)`
  (GOT cell `0x300F80F3A0` + 15-entry table `0x300F80F048`), stopping at the first negative
  result — fully synchronous, borrowed pointers only.
- Interposable callsite: ET_EXEC with `R_X86_64_JUMP_SLOT` (`.rela.plt` r_offset `0x69eb80`,
  PLT stub `0x405b80`); one `.text` callsite `0x41989b` (wrapper `0x419860`, called from the BT
  device-connect path `0x41eaf3`). LD_PRELOAD interposition works through the GOT.
- Service flow: `iAP2ServiceInitialize` (interface lib, `0x300f6073f0`) connects
  SOCK_SEQPACKET to `/tmp/iAP2_Server` with hello `0x81`. The interface lib `NEEDED`s
  `libipod-iap2-session.so` (sha256 `3924544E…F501`), which supplies the dormant wireless
  serializers (`iAP2CalcLengthiAP2WirelessCarPlayTransportComponent` `0x389d421f90`,
  Fill `0x389d4140a0`, 0x5702/0x5703 Calc/Fill/Parse family). The shim resolves both of its
  symbols per call with `dlsym(RTLD_NEXT, …)`.
- systemd vehicle: `rootfs/lib/systemd/system/ipod-player.service` (sha256
  `F8874206…3A5C`), `ExecStart=/bin/iPodPlayerCore.out -d iPodPlayerDeviceDetection`,
  drop-in `Environment=LD_PRELOAD=/usr/lib64/gr86_cp_ident_shim.so` (same pattern as the
  installed EIR shim's `tel.service.d/wiap.conf`).
- Stock message lists in the player binary: sent `{0x4E01,0xFFFB,0xA101}` (file offset
  `0x9f430`), received `{0xFFFA,0xFFFC,0xA100,0xA102}` (`0x9f420`), EAP variant adds
  `{0xEA00,0xEA01}` (`0x9f410`) — no 0x5702/0x5703/0x4e0d/0x4e0e anywhere, confirming the
  dormant-wireless premise in the production record itself.

## Design decisions (from plan.md)

- (b) 0x5702→0x5703 binding lives in the project's existing `gr86_ap_answerer` process, not
  the 68RG in-player callback model. The player's stock session callback slots for
  0x5702/0x4e0d are trace-only stubs; binding there would need a second, deeper interposition.
  The answerer is bench-verified end-to-end (`GR86_ANSWERER_VERIFIED`,
  `GR86_AP_CREDENTIAL_VERIFIED`) and fail-isolated from `iPodPlayerCore`.
- (d) wireless identifier `0x0300`, name `Wireless CarPlay Transport`. `0x0300` is the
  bench-proven wireless component id (field-24 TLV `{0:[03 00],1:["Wireless CarPlay
  Transport\0"],2:[],4:[]}` byte-identical to the factory test lib's mode-4 output). The stock
  BT identifier is derived from the unit BD_ADDR at runtime (unit identifier, not reproduced
  here); the ported owner_capability guard reads the live record's modern BT component
  (`accessory+0x108` → `component+0x10` identifier sub-field → u16) and fails closed to stock
  on equality, so a collision can only suppress the feature, never duplicate an identifier.

## Readiness contract (Work Item 3, fail-closed, probed at each discovery)

| Flag | Probe | Fails closed when |
|---|---|---|
| `ap_start_available` | `/dev/shm/gr86-install/ap-profile.json` readable, ≤512 B, ssid 1–32, passphrase 8–63 printable ASCII, channel ≠ 0 | missing/unparseable/invalid |
| `callbacks_installed` + `wifi_reply_available` | `/dev/shm/gr86-ap-answerer.ready` = `1 <pid> <generation> <fnv64>`; `kill(pid,0)==0`; `generation>0`; FNV-1a-64(profile bytes) == `<fnv64>` | marker missing, answerer dead, generation 0, stale profile |
| `wireless_id` | constant `0x0300` + live-record collision guard above | equality with the stock BT identifier |

The answerer publishes the marker after every successful arm (`publish_marker()`, FEAT-001).
On today's real unit neither the AP payload nor the answerer is deployed, so the shim passes
every registration through stock — correct fail-closed behavior until the hardware step.

## FEAT-002 Unicorn bench (verify_cp_ident_shim.py)

`D:\Downloads\Kiro WorkSpaces\.kiro\.venv\Scripts\python.exe -B
emulation/experiments/wireless-carplay/verify_cp_ident_shim.py --build` exits 0 with
**15/15 checks PASS** (log: `local-data/cp-ident-regression/verify_cp_ident_shim.log`,
sha256 `B06BB8DC17E23B5EF7A49ABE695C2A57DA08E53B037456AC8B43C6F23D27047F`):

- (a) not-ready: the real sender received the original fixture record
- (a) not-ready: records byte-identical to the stock baseline (0x8b, no 0x8c)
- (a) not-ready: return value equals the stock baseline
- (b) ready: real sender received an extended stack view (wireless count 1), not the fixture
- (b) ready: exactly one 0x8c record captured
- (b) ready: field 24 WirelessCarPlayTransport matches the factory mode-4 component
- (b) ready: field 6 gains 0x5703 and field 7 gains 0x5702/0x4e0d/0x4e0e in order
- (b) ready: all other identification fields byte-identical to (a)
- (c) zero allocations attributed to shim code across the run
- (c) no reads of the poisoned extended view after return
- (c) no free of fixture/borrowed pointers, no double/unknown frees
- (c) shim dynsym imports contain no malloc/calloc/free/realloc
- (d) CalcLength failure falls back to one stock send, no 0x8c, return == baseline
- (e) failed extended send is not retried: one original call, extended view, no stock resend
- (f) wireless_id collision with the stock BT identifier fails closed to stock

The fixture is the factory builder's mode-4 accessory (`iap2u_InitParameter_Init` /
`iap2u_InitAccInfo` from `libcarplay-test-iap2-session.so`) with the stock list overrides and
no wireless component — the exact `verify_identification_response.py` trial construction —
plus the production-derived BT identifier (address bytes; the factory test lib zeroes that
sub-field). The (b) re-encode flows through the stock `recv*` decoders →
`iAP2InitDeviceStructureService` → `iAP2GenerateiAP2StartIdentificationResponse` →
CalcLength/Fill, all real mapped code.

## Regression sweep (detached, logs + per-bench exit files under `local-data/cp-ident-regression/`)

18 QEMU runners via `uv run --no-project --with unicorn==2.1.4 --with pyelftools python -B …`
and 5 host Unicorn benches on the venv: **22/23 exit 0 with their marker lines**.

| Log (local-data/cp-ident-regression/) | Exit | Key markers | sha256 of log |
|---|---|---|---|
| run_bench.log | 0 | GR86_WIRELESS_HANDOFF_VERIFIED, GR86_WIFI_ASSOCIATION_VERIFIED, GR86_BLUETOOTH_HANDOFF_VERIFIED, GR86_DISCOVERY_VERIFIED, GR86_WIFI_REPLY_VERIFIED, GR86_IDENTIFICATION_RESPONSE_VERIFIED, GR86_WIFI_PHONE_VERIFIED | D46BEEB8…BCB2C0 |
| run_bonjour_bench.log | 0 | GR86_BONJOUR_INTERFACE_VERIFIED | F4E88015…F54CC54 |
| run_sdp_bench.log | 0 | GR86_SDP_RECORD_VERIFIED | 714BB088…83E9553 |
| run_coagent_bench.log | 0 | GR86_COAGENT_RFCOMM_VERIFIED | C1D55F0A…D63D72F |
| run_relay_bench.log | 0 | GR86_GATEWAY_RELAY_VERIFIED | 69850E24…88C1040A |
| run_credential_bench.log | 0 | GR86_AP_CREDENTIAL_VERIFIED | 7BABCA2E…74983D1D |
| run_ap_chain_bench.log | 0 | GR86_AP_CHAIN_VERIFIED | 5C0F21BB…F3D1F453 |
| run_firewall_bench.log | 0 | GR86_FIREWALL_REAPPLY_VERIFIED | 7451025C…D177EAFB |
| run_answerer_bench.log | 0 | GR86_ANSWERER_VERIFIED | D102975B…94A76A |
| run_shim_bench.log | 0 | GR86_PROCTEL_SHIM_VERIFIED | A28254F0…5226ED8C |
| run_shim_registration_bench.log | **1** | (fails before markers — see below) | 5FCA33E3…16C2522DB |
| run_functional_shim_bench.log | 0 | GR86_PROCTEL_SHIM_VERIFIED | F381B658…F367906C |
| run_csr_record_bench.log | 0 | GR86_CSR_RECORD_VERIFIED, CSR_RECORD_BENCH_EXIT=0 | F2183B1F…6FC292D2 |
| run_session_bench.log | 0 | GR86_PAIR_SETUP_VERIFIED, GR86_PAIR_VERIFY_VERIFIED, GR86_MFI_SHIM_VERIFIED, GR86_AIRPLAY_OPTIONS_VERIFIED | EA12E6DA…26D32205 |
| run_pair_bench.log | 0 | GR86_PAIR_SETUP_VERIFIED, GR86_PAIR_VERIFY_VERIFIED, GR86_MFI_SHIM_VERIFIED | 1F545A08…7C80961B |
| run_carplayd_factory_bench.log | 0 | GR86_CARPLAYD_FACTORY_INSTALLED, GR86_FACTORY_SURFACE_ROUTED, GR86_CARPLAYD_FACTORY_FAULT | F30D068C…0C15C7D2 |
| run_discovery.log | 0 | GR86_DISCOVERY_VERIFIED | E5D4720E…C79E1FDB5 |
| run_cfg_trace.log | 0 | TRACE_OBSERVED, CFGTRACE_DONE | 5073960F…7BB7545D |
| verify_csr_eir_trigger.log | 0 | exit-0 pass (analysis output, no marker by design) | BA39BD7F…A8F018 |
| verify_shim_heap_ownership.log | 0 | 26/26 checks passed | 6DFF7399…860813FE |
| verify_shim_null_eir.log | 0 | 14/14 checks passed | DC028D3C…EE7C78AD |
| verify_shim_registration.log | 0 | exit-0 pass (library-style bench, no output by design) | E3B0C442…7852B855 |
| verify_csr_record.log | 0 | exit-0 pass (library-style bench, no output by design) | E3B0C442…7852B855 |

### Sweep anomaly (pre-existing, reproduced twice): run_shim_registration_bench exit 1

`run_shim_registration_bench.py` builds `gr86_wiap_shim_functional.c` and drives it with the
host `ShimBench` from `verify_shim_registration.py`; the run dies in the shim constructor on
`AssertionError: unexpected shim import called: pthread_create`
(`verify_shim_registration.py:133`). Root cause: the functional shim's constructor spawns
`active_call_thread` via `pthread_create` (introduced in commit `f5c0391`, same commit that
last touched the bench files) and `ShimBench`'s import-stub table has no `pthread_create`
entry. Both files are untouched by FEAT-001/FEAT-002, so the failure predates this task and is
unrelated to the identification shim. The fix (a synchronous-start-routine `pthread_create`
stub in `verify_shim_registration.py`) modifies an existing bench script, which FEAT-002
forbids; reported to the workflow owner for a scope decision.

## Emulation boundaries

- Host Unicorn bench (verify_cp_ident_shim.py): x86-64 CPU emulation only; no kernel, no real
  sockets/filesystem. Stubbed in Python: libc allocator (tracked, 0xDD poison on free),
  mem*/str* family, `send` (per-call seqpacket capture), `socket/connect/recv` (inert),
  canned fs for exactly the two readiness marker paths (contents injectable per test),
  `kill` (pid verdict injectable), `dlsym` (serves mapped-lib addresses by name, with test
  knobs), `pthread_mutex_*`, `iPodDltLog`/`iPodDltConvertAndLog`/`PluginLogf`/`PluginLog`
  (no-op), `__errno_location`, stat family/`ioctl` (fail), `__isoc99_sscanf`/`snprintf`
  (minimal). GOT cells for every undefined symbol in the mapped libs are redirected to named
  stubs; any unexpected external fails the run with the symbol's name.
- Mapped stock code (real machine code at prelinked p_vaddrs): the built shim,
  libipod-iap2-interface/session/linklayer/dlt_logging, plus libipod-iap2-transport and its
  four plugin libs (needed only by the decode/re-encode flow's
  `iAP2InitDeviceStructureService` → `iAP2TransportInit` → BT plugin `ComInit` chain), and
  libcarplay-test-iap2-session (fixture construction only). The discovery send chain itself
  (16 senders → serializers → `send`) stays inside interface+session+linklayer+dlt_logging.
- The `0x5703` credential content, the answerer protocol, and the BT EIR/RF path are covered
  by their own benches (see sweep), not by this shim bench. No real iPhone session, no MFi
  authentication, no hardware anywhere; the CSR radio/RF path is not emulated.
