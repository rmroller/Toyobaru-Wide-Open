# iAP2 identification-layer shim (gr86_cp_ident_shim) — implementation plan

Goal: bench-verify (NO hardware) a wireless-CarPlay enablement shim for the 2023 GR86 head
unit that works at the iAP2 IDENTIFICATION layer — replacing the accessory's iAP2
identification/registration record at device-discovery time — per
`.agents/tasks/findings-iap2-identification-layer.md`. Work Item 1 (interposition target) is
done and reported below; Work Items 2–4 are planned, not implemented.

## Work Item 1 result: the interposition target is `iPodPlayerCore.out` (`ipod-player.service`)

Evidence (all from `local-data/wireless-plan-extract/`; analysis scripts
`iap2_discovered_scan.py`, `iap2_discovered_disasm.py`, `iap2_ident_init_disasm.py`,
`iap2_ident_fill_disasm.py`, `iap2_ident_static_dump.py` with their `.out.txt` outputs live
there, git-ignored; venv pyelftools 0.33 / capstone 5.0.7):

1. **Sole caller.** Across every ELF in `rootfs/{bin,usr/bin,lib,lib64}`,
   `iAP2ServiceDeviceDiscovered` is **defined** only in `rootfs/lib64/libipod-iap2-interface.so`
   (dynsym value `0x300f607760`, size 285, sha256 `AA682CCB…02F6`) and referenced **undefined**
   only by `rootfs/bin/iPodPlayerCore.out` (sha256 `67F05F38…0DEC`, 676,440 B — same digest the
   v14 benches pin in `verify_identification_response.py`). `carplay_ps`/`ipod_ps` import only
   `iAP2ServiceInitDeviceStructure/InitDeviceConnection/HandleEvents` (no registration call);
   `bin/iap2_service` is the server side; `bin/carplayd` links no iAP2 library at all.
2. **Interposable callsite.** `iPodPlayerCore.out` is ET_EXEC with a normal
   `R_X86_64_JUMP_SLOT` for the symbol (`.rela.plt` r_offset `0x69eb80`, PLT stub `0x405b80`);
   exactly one `.text` callsite, `0x41989b`, inside wrapper fn `0x419860`, called from the BT
   device-connect path at `0x41eaf3`. LD_PRELOAD interposition works through the GOT.
3. **Synchronous call model (verified, not assumed).** The interface function
   (`0x300f607760`, 285 B) is straight-line code: it reads the registration's `accessory`
   pointer at `+0x118` and `configuration` pointer at `+0x110` (68RG's `cp_registration`
   layout exactly), then calls up to 16 sender functions (one via GOT cell `0x300F80F3A0`,
   then a 15-entry table at `0x300F80F048`), each as `fn(context, accessory, registration)`,
   stopping at the first negative result. No thread, queue, or copy-out — all borrowed
   pointers inside the call. The v14 bench (`verify_identification_response.py`) reads the
   emitted IPC records from a SOCK_SEQPACKET socketpair **after** `discover()` returns,
   proving the whole multi-record send completes synchronously inside the call.
4. **Service flow.** `iAP2ServiceInitialize` (interface lib, `0x300f6073f0`) builds a
   SOCK_SEQPACKET connect to `/tmp/iAP2_Server` (path bytes in immediates) with hello `0x81` —
   the same client ABI the project's `gr86_ap_answerer.c` already uses. The interface lib is
   the client-side IPC front-end; the session lib (`libipod-iap2-session.so`, sha256
   `3924544E…F501`) supplies the dormant serializers
   (`iAP2CalcLengthiAP2WirelessCarPlayTransportComponent` `0x389d421f90`,
   `iAP2FillMsgBufiAP2WirelessCarPlayTransportComponent` `0x389d4140a0`, the 0x5702/0x5703
   Calc/Fill/Parse family) that the interface lib's senders call (it `NEEDED`s the session
   lib). `iap2_service` (sha256 `B743A62E…8300`) is the IPC server — NOT the shim target.
5. **systemd service.** `rootfs/lib/systemd/system/ipod-player.service` (sha256
   `F8874206…3A5C`): `ExecStart=/bin/iPodPlayerCore.out -d iPodPlayerDeviceDetection`,
   `Requires=`/`After=iap2_service.service`, `Restart=always`, `WantedBy=multi-user.target`.
   The LD_PRELOAD vehicle is a drop-in `/etc/systemd/system/ipod-player.service.d/cpident.conf`
   with `Environment=LD_PRELOAD=/usr/lib64/gr86_cp_ident_shim.so` — the exact pattern the
   installed EIR shim uses for `tel.service.d/wiap.conf` (`shim_bench_install.sh`).
6. **Record provenance.** Per discovery, fn `0x421f70` rebuilds the 45-entry application
   callback table (0x168 B, calloc'd) plus stack/extension tables from static code pointers;
   the registration struct (the same aggregate as 68RG's `device_options`: callbacks `@+0x120`,
   stack `@+0x128`, extensions `@+0x130/0x138`) persists with `configuration@+0x110` /
   `accessory@+0x118` filled at device-structure init. The stock message lists are static in
   the player binary: sent `{0x4E01,0xFFFB,0xA101}` (file off `0x9f430`), received
   `{0xFFFA,0xFFFC,0xA100,0xA102}` (`0x9f420`), EAP variant adds `{0xEA00,0xEA01}` (`0x9f410`)
   — no 0x5702/0x5703/0x4e0d/0x4e0e anywhere, confirming the dormant-wireless premise in the
   production record itself.

## Design decision (b): the 0x5702→0x5703 binding uses the existing answerer process

Chosen: **the project's existing `gr86_ap_answerer` design** (separate iap2_service client
process), NOT the 68RG `phone.c` in-player callback model. Rationale:

- Work Item 1 shows the player process is the registration path only; its stock session
  callback table slots for 0x5702/0x4e0d are trace-only stubs (`credential-handoff.md` §1).
  Binding 0x5703 inside the player would require a second, deeper interposition (replacing
  the `device_options` callback tables via `iAP2ServiceInitDeviceStructure`), contradicting
  the brief's "interposing ONLY `iAP2ServiceDeviceDiscovered`" constraint and expanding the
  crash surface of the process that owns BT audio-adjacent iAP2 sessions.
- The answerer already binds exactly what 68RG's `cp_phone_subscribe` binds — a device
  registration declaring 0x5703-sent / 0x5702,0x4e0d-received with a `wifi_request` session
  callback at table slot `[43]` — and is bench-verified end-to-end through the stock dispatch
  and serializer (`GR86_ANSWERER_VERIFIED`, `run_answerer_bench.py`;
  `GR86_AP_CREDENTIAL_VERIFIED`, `run_credential_bench.py`). It is fail-isolated: its crash
  cannot touch `iPodPlayerCore`.
- Consequence: 68RG `broker.c/session.c/phone.c/wifi.c` and their headers are **not ported**.
  `wifi_reply.c` already covers `wifi.c`'s 0x5703-encoder role (bench-verified
  byte-for-byte). Only `identification.c/.h`, `registration.c/.h`, `player.c`, and the
  `owner_capability.c/.h` readiness role are ported/reimplemented.

## Design decision (d): wireless identifier = `0x0300`, name "Wireless CarPlay Transport"

- `0x0300` is already the bench-proven wireless component id: `verify_identification_response.py`
  publishes it through the stock serializer and obtains the field-24 (WirelessCarPlayTransport)
  TLV `{0:[03 00], 1:["Wireless CarPlay Transport\0"], 2:[], 4:[]}` byte-identical to the
  factory test lib's own mode-4 output.
- Stock BT identifier evidence: the factory identification builder `iap2u_InitAccInfo` takes
  the 6 BD_ADDR bytes by value and derives the BT transport component identifier from them;
  the production record is heap-built at device init the same way (fill fn `0x421f70` stores
  only code pointers; data fields persist from init). So the "existing" identifier is
  runtime-derived from the unit's BD_ADDR — a unit identifier, kept out of docs per
  convention. In the fixture (TEST_ADDRESS `02:00:00:86:00:01`) the identifier's first u16 LE
  is `0x0002 ≠ 0x0300`.
- Backstop: the ported `owner_capability.c` guard runs on the live record at discovery time —
  reads accessory `+0x108` modern BT field → component `+0x10` identifier sub-field → u16 —
  and **fails closed to stock** on equality (and on a present wireless component). A collision
  can therefore never produce a duplicate-identifier record; it can only suppress the feature.
- Component name uses the factory/bench-proven "Wireless CarPlay Transport" (68RG's
  "GR86Wireless" was a lab-only value).

## Readiness contract (Work Item 3)

Fail-closed probes evaluated synchronously at each discovery call (never at constructor):

| Flag | Probe | Fails closed when |
|---|---|---|
| `ap_start_available` | `/dev/shm/gr86-install/ap-profile.json` readable, ≤512 B, parses (ssid 1–32, passphrase 8–63 printable ASCII 32–126, channel ≠ 0) — the same rules `gr86_ap_answerer.c`/`wifi_reply.c` enforce | file missing/unparseable/invalid |
| `callbacks_installed` + `wifi_reply_available` | `/dev/shm/gr86-ap-answerer.ready` present with `1 <pid> <generation> <fnv64>`; `kill(pid,0)==0`; `generation>0`; FNV-1a-64 of the current profile file bytes equals `<fnv64>` | marker missing, answerer dead, generation 0, or profile changed without an answerer re-arm |
| `wireless_id` | constant `0x0300` + the live-record collision guard above | equality with the stock BT identifier |

The FNV-1a-64 (offset `1469598103934665603`, prime `1099511628211`) staleness token avoids a
crypto dependency in the shim; it is a liveness token, not a security check (the directory is
root-only tmpfs). `gr86_ap_answerer.c` gains a ~25-line additive `publish_marker()` called
after every successful `gr86_update_wifi_phone` arm (startup READY and each applied G86W
update); write failure logs `GR86_AP_ANSWERER_MARKER_FAILED` and is non-fatal to answering.
On today's real unit neither the AP payload nor the answerer is deployed, so the shim passes
every registration through stock — correct fail-closed behavior until the hardware step.

# Implementation Plan

- [ ] 1. Create the shim source and version script: `emulation/experiments/wireless-carplay/gr86_cp_ident_shim.c`
      and `gr86_cp_ident_shim.map`. One translation unit porting the 68RG
      `identification.c` view builders (`cp_with_wireless_transport`, `extend_messages`,
      `cp_with_setup_messages`, `bluetooth_view`, `cp_with_wireless_setup`) with their
      `_Static_assert` layout guards verbatim, the `registration.c` single-send discipline
      (`cp_register_via` + `cp_registration_path`), the `player.c` interposer
      (visibility-default `iAP2ServiceDeviceDiscovered`, real function via
      `dlsym(RTLD_NEXT)`, `-1` if unresolved or self), the readiness contract above
      (file probes, `kill(pid,0)`, FNV-1a-64, `wireless_id=0x0300`, name "Wireless CarPlay
      Transport"), and a constructor that dual-logs `GR86_CP_IDENT_CONSTRUCTOR comm=… pid=…`
      to syslog + `/dev/shm/gr86_cp_ident_shim.log` (wiap-shim pattern). All record views on
      the stack; no malloc/calloc/free/pthread anywhere in the file; the wireless component
      is validated with dlsym-resolved `iAP2CalcLengthiAP2WirelessCarPlayTransportComponent`
      (`size == n+19`) BEFORE any send; no second send after a partial extended submission;
      nothing retained past the synchronous stock send. `CP_IAP2_BLUETOOTH` = 4 (verified:
      `projection_identification.c` and "player selector 2 maps to iAP2 transport 4").
      The map exports ONLY `iAP2ServiceDeviceDiscovered` (`GR86_CP_IDENT_1 { global: …; local: *; };`).
      Files: `emulation/experiments/wireless-carplay/gr86_cp_ident_shim.c`,
      `emulation/experiments/wireless-carplay/gr86_cp_ident_shim.map`
      Verify: `local-data/tools/cross/ziglang/zig.exe cc -target x86_64-linux-gnu.2.17 -O2 -fPIC -shared
      -Wall -Wextra -Werror -Wl,-z,defs -Wl,--version-script=emulation/experiments/wireless-carplay/gr86_cp_ident_shim.map
      emulation/experiments/wireless-carplay/gr86_cp_ident_shim.c -o local-data/build-cp-ident-shim/gr86_cp_ident_shim.so -ldl`
      exits 0; a pyelftools check prints exactly one default-visibility dynsym export
      (`iAP2ServiceDeviceDiscovered`) and no undefined `malloc/calloc/free/pthread_*`.

- [ ] 2. Add the readiness marker to the answerer. In
      `emulation/experiments/wireless-carplay/gr86_ap_answerer.c`, add `publish_marker()`
      (FNV-1a-64 over the profile file bytes; writes `1 <pid> <generation> <fnv64>\n` to
      `/dev/shm/gr86-ap-answerer.ready`, mode 0600) and call it after each successful
      `gr86_update_wifi_phone` arm — at startup before `GR86_AP_ANSWERER_READY` and on each
      applied G86W update. Best-effort: failure logs `GR86_AP_ANSWERER_MARKER_FAILED` and
      continues. No change to the G86W protocol, callbacks, or the profile loader.
      Files: `emulation/experiments/wireless-carplay/gr86_ap_answerer.c`
      Verify: `uv run --no-project --with unicorn==2.1.4 --with pyelftools python -B
      emulation/experiments/wireless-carplay/run_answerer_bench.py` (detached; QEMU guest)
      prints `GR86_ANSWERER_VERIFIED` + `ANSWERER_BENCH_EXIT=0`; the guest log contains no
      `GR86_AP_ANSWERER_MARKER_FAILED`.

- [ ] 3. Create the Unicorn bench `emulation/experiments/wireless-carplay/verify_cp_ident_shim.py`,
      reusing the Harness patterns (import `Harness` from `verify_csr_eir_trigger`, the
      `ShimImage`/tracked-allocator/poison pattern from `verify_shim_heap_ownership`) without
      modifying any existing script. Map: the built shim (PT_LOAD + RELATIVE relocs +
      PLT→Python stubs), `libipod-iap2-interface.so` and `libipod-iap2-session.so` at their
      prelinked bases, plus `libipod-iap2-linklayer.so`/`libipod-iap2-dlt_logging.so`
      (interface `NEEDED`s them; map transport/plugins only if the send chain reaches them —
      the harness errors name the missing symbol). Cross-lib PLT names that resolve in a
      mapped lib jump to the real code; libc is stubbed (tracked allocator with poison,
      native mem*/str* stubs, `send` capture per seqpacket record, canned-fs `open/read`
      for the two marker paths, `kill`, `dlsym` serving mapped-lib addresses).
      Assertions (each a named PASS/FAIL line like the existing benches):
      (a) not-ready pass-through — canned fs denies markers; the REAL interface function
      receives the original record pointer unchanged; captured records contain 0x8b and no
      0x8c; return == stock result;
      (b) ready path — markers served; exactly one 0x8c record emitted; every record decodes
      with the stock `recv*` functions and re-encodes through the session lib
      (`iAP2InitDeviceStructureService` → `iAP2GenerateiAP2StartIdentificationResponse` →
      CalcLength/Fill, the `verify_identification_response.py` flow) yielding field 24
      `{0:[03 00],1:["Wireless CarPlay Transport\0"],2:[],4:[]}` and extended fields 6/7
      (+0x5703 sent; +0x5702,0x4e0d,0x4e0e received), all other fields byte-identical to (a);
      (c) memory safety — tracked allocator shows zero allocations BY the shim, poison-fill
      on the extended view region after return flags no reads, `free` hook flags no free of
      borrowed pointers, shim dynsym imports contain no `malloc/calloc/free`;
      (d) construction-failure fallback — `dlsym` serves a failing CalcLength → stock record
      sent exactly once, no 0x8c, return == stock result;
      (e) no second send after partial extended submission — a harness fake `original`
      consumes the extended view and returns -1 → shim returns -1, total sends == 1, no
      stock resend;
      (f) collision guard — fixture BT identifier u16 forced to 0x0300 → stock fallback.
      The stock fixture record mirrors `projection_identification.c`'s `accessory_info`
      layout with the stock sent/received lists from the player binary (offsets
      0x9f410–0x9f43a) and a BT component shaped like the factory builder's (identifier
      sub-field at component +0x10 → 6 fixture address bytes; name at +0x20 per
      `verify_identification.py`).
      Files: `emulation/experiments/wireless-carplay/verify_cp_ident_shim.py`
      Verify: `D:\Downloads\Kiro WorkSpaces\.kiro\.venv\Scripts\python.exe -B
      emulation/experiments/wireless-carplay/verify_cp_ident_shim.py --build` prints all PASS
      lines and exits 0 (runs on the Windows host; no VM).

- [ ] 4. Full regression sweep, detached (foreground dies at ~2–3 min). Run every existing
      wireless-carplay runner plus the host-side Unicorn verifies, collect logs under
      `local-data/cp-ident-regression/`: `run_bench.py`, `run_bonjour_bench.py`,
      `run_sdp_bench.py`, `run_coagent_bench.py`, `run_relay_bench.py`,
      `run_credential_bench.py`, `run_ap_chain_bench.py`, `run_firewall_bench.py`,
      `run_answerer_bench.py`, `run_shim_bench.py`, `run_shim_registration_bench.py`,
      `run_functional_shim_bench.py`, `run_csr_record_bench.py`, `run_session_bench.py`,
      `run_pair_bench.py`, `run_carplayd_factory_bench.py`, `run_discovery.py`,
      `run_cfg_trace.py` (18 QEMU runners, `uv run --no-project --with unicorn==2.1.4
      --with pyelftools python -B …`), and host-side `verify_csr_eir_trigger.py`,
      `verify_shim_heap_ownership.py`, `verify_shim_null_eir.py`,
      `verify_shim_registration.py`, `verify_csr_record.py` (venv python).
      Files: none (logs only, git-ignored)
      Verify: every runner exits 0 with its marker line (pattern from
      `local-data/wireless-bt-stock-radio/run-reg-iter1.ps1`); the sweep script's summary
      shows 23/23 green.

- [ ] 5. Write `.agents/tasks/iap2-identification-shim/EVIDENCE.md`: Work Item 1 evidence
      (offsets, NEEDED/dlsym, digests — no raw unit identifiers), the (b)/(d) decisions, the
      bench output digests, and emulation boundaries (Unicorn stub set; no real iPhone; no
      hardware). Commit locally on `main` (never push): stage ONLY the files this task owns
      — the two shim files, `gr86_ap_answerer.c`, `verify_cp_ident_shim.py`, this directory —
      never the unrelated dirty files currently in the worktree (`native_meter.py`,
      `a14_controls.py`, the probe script, `wireless-bt-handoff/verdict.json`).
      Files: `.agents/tasks/iap2-identification-shim/EVIDENCE.md`
      Verify: `git status --short` shows the task's files committed and the four unrelated
      modifications still uncommitted; `git log -1 --stat` lists only the task's files.

## Digest

| File | Block to change | Test that covers it | Verified today |
|---|---|---|---|
| `emulation/experiments/wireless-carplay/gr86_cp_ident_shim.c` (new) | whole file: ported 68RG identification/registration/player logic + readiness adapter; `_Static_assert` guards from `identification.c` lines 3–5 and 33–34 verbatim | `verify_cp_ident_shim.py` (new, item 3) | n/a (new) — 68RG sources read in full |
| `emulation/experiments/wireless-carplay/gr86_cp_ident_shim.map` (new) | `GR86_CP_IDENT_1 { global: iAP2ServiceDeviceDiscovered; local: *; };` (68RG `exports.map`) | same Unicorn bench (import assertion) | n/a (new) |
| `emulation/experiments/wireless-carplay/gr86_ap_answerer.c` (~323 lines) | add `publish_marker()` (~25 lines) + call after the two successful `gr86_update_wifi_phone` sites (startup READY at the `GR86_AP_ANSWERER_READY` log; applied G86W update at `status=0`) | `run_answerer_bench.py` + `verify_answerer.py` (existing, unmodified) | builds via `run_answerer_bench.py` zig command; bench markers `GR86_ANSWERER_VERIFIED`/`ANSWERER_BENCH_EXIT=0` (passing per `reg_iter1`-era logs; re-run in item 4) |
| `emulation/experiments/wireless-carplay/verify_cp_ident_shim.py` (new) | whole file; imports `Harness` from `verify_csr_eir_trigger.py` (lines 42–120, unchanged) and mirrors `ShimImage`/`Tracked` from `verify_shim_heap_ownership.py` (unchanged) | itself (item 3) | `verify_csr_eir_trigger.py` and `verify_shim_heap_ownership.py` run green on the venv today (host Unicorn, no VM) |
| `.agents/tasks/iap2-identification-shim/EVIDENCE.md` (new) | Work Item 1 evidence + decisions + bench digests | review step | n/a (new) |
| `local-data/wireless-plan-extract/rootfs/bin/iPodPlayerCore.out` (read-only) | sha256 `67F05F38F37380EBF78B93E87590FBF1A5A9E86E5A63069ECB8D587705C30DEC`; sole UNDEF of `iAP2ServiceDeviceDiscovered`; PLT `0x405b80`/GOT `0x69eb80`; callsite `0x41989b`; stock lists @`0x9f410/0x9f420/0x9f430` | Work Item 1 scan scripts (`iap2_*_scan/disasm*.out.txt`) | read-only evidence, not modified |
| `local-data/wireless-plan-extract/rootfs/lib64/libipod-iap2-interface.so` (read-only) | sha256 `AA682CCB…02F6`; defines `iAP2ServiceDeviceDiscovered` @`0x300f607760` (285 B, synchronous 16-sender loop); `iAP2ServiceInitialize` @`0x300f6073f0` (`/tmp/iAP2_Server`, hello `0x81`) | same | read-only evidence |
| `local-data/wireless-plan-extract/rootfs/lib64/libipod-iap2-session.so` (read-only) | sha256 `3924544E…F501`; `iAP2CalcLengthiAP2WirelessCarPlayTransportComponent` @`0x389d421f90`, Fill @`0x389d4140a0`, 0x5703 Fill @`0x389d40fa10`, 0x5702 Parse @`0x389d42fb80` | same | read-only evidence |
| `local-data/wireless-plan-extract/rootfs/lib/systemd/system/ipod-player.service` (read-only) | sha256 `F8874206…3A5C`; `ExecStart=/bin/iPodPlayerCore.out -d iPodPlayerDeviceDetection` | same | read-only evidence |

Build/test commands used above: zig `cc -target x86_64-linux-gnu.2.17` (shims),
`uv run --no-project --with unicorn==2.1.4 --with pyelftools python -B <runner>` (QEMU
benches, detached), `D:\Downloads\Kiro WorkSpaces\.kiro\.venv\Scripts\python.exe -B
<verify>.py` (host Unicorn benches). No hardware anywhere; local commits only, never push.
