# iAP2 identification-layer shim for iPodPlayerCore (68RG port, LD_PRELOAD)

This change ports the 68RG identification-layer interposition to the GR86 head unit as a single-TU LD_PRELOAD shim (`gr86_cp_ident_shim.so`) for `iPodPlayerCore.out`, the sole caller of `iAP2ServiceDeviceDiscovered`. At each Bluetooth discovery the shim probes a fail-closed readiness contract published by the project's existing `gr86_ap_answerer` process and, only when it is live, sends an extended registration: the stock record plus a WirelessCarPlayTransport component (id `0x0300`) and the 0x5703-sent / 0x5702,0x4e0d,0x4e0e-received message IDs. Every construction failure falls back to one unchanged stock send, and the ported registration.c discipline guarantees no second send after a partial extended submission. Verification is a new additive 15-check Unicorn bench that runs the shim against the real stock serializers, plus a 24-runner regression sweep (22/23 green; the one failure is a documented pre-existing gap the workflow owner accepted). This pass independently rebuilt the shim and re-ran the host bench: 15/15 PASS, exactly one default-visibility export, no allocator/pthread imports.

Watch for: 11 of 24 sha256 log digests pinned in `EVIDENCE.md` do not match the current artifacts under `local-data/cp-ident-regression/` (confirmed) — the sweep logs were overwritten by a re-run after the pins were committed, so the evidence trail does not currently verify.

**Verdict**: NEEDS_CHANGES

## High-level view

The interposition surface is as small as claimed: the version script exports only `iAP2ServiceDeviceDiscovered`, the interposer resolves the real function per call via `dlsym(RTLD_NEXT)` and refuses to run when it resolves to itself, and the export/import checks were re-run against the built artifact this pass.

The failure-safety invariants are structural, not just tested: the extended path is recorded before entering the stock multi-record sender, construction failures return before any send, and every record view is a stack copy whose lifetime ends with the synchronous stock send. The bench drives each path through the real stock code and captures the emitted records.

The readiness design reuses `gr86_ap_answerer` rather than 68RG's in-player callback model: the answerer publishes a pid/generation/FNV marker after every arm, and the shim recomputes the FNV-1a-64 over the current profile bytes at each discovery, so a profile staged without a re-arm fails closed. One behavioral change rides along: the answerer's generation now seeds from the profile mtime instead of zero. On a unit without the AP payload deployed, every registration passes through stock.

The sweep's one red runner (`run_shim_registration_bench`) is confirmed pre-existing and was accepted by the workflow owner; it is context, not a finding of this change. The one blocking issue is evidence hygiene: roughly half the sha256 pins in `EVIDENCE.md` are stale because the sweep logs were re-run after the doc was committed — the current logs are green, but the pinned digests no longer prove it.

<details>
<summary>Issues (1)</summary>

1. **Stale log digest pins in EVIDENCE.md** — 11 of 24 cited sha256 digests do not match the current logs (sweep logs were overwritten by a re-run after the pins were committed). Re-pin the digests to the current logs (or re-run once and pin those), and update the FEAT-002 findings citation `2B94C3C4…621E` to match.

</details>

<details>
<summary>Details</summary>

## Single-send discipline and the collision guard

The 68RG registration.c invariant lives in `submit_extended`: the path flag flips to EXTENDED *before* entering the stock sender, and `cp_register_via` performs the stock fallback only when the path is still UNSENT. Bench assertion (e) proves the failure mode directly: a fake original that captures the extended view and returns -1 yields exactly one original call, no stock resend, and -1 propagated. Assertion (d) proves the mirror image — a failing CalcLength aborts construction before any send and the stock record goes out exactly once, byte-identical to baseline.

The extended view is assembled from stack copies with 68RG's layout `_Static_assert`s and odd-byte/null/bounds checks intact; the wireless component is validated by the real `iAP2CalcLengthiAP2WirelessCarPlayTransportComponent` (`size == strlen(name)+19`) before any send. Assertion (c) poison-fills the view region after return and hooks MEM_READ to prove the stock sender retained nothing, with zero allocations attributed to shim code. The `0x0300` collision guard reads the live record's modern BT component identifier and fails closed to stock on equality (assertion (f)), so a collision can only suppress the feature, never duplicate an identifier — the right failure direction.

## Readiness contract: the FNV deviation and the mtime seed

The marker token is a liveness check, not a security boundary (root-only tmpfs). The FNV-1a-64 offset basis used is `1469598103934665603`, not the standard `…037` — a documented deviation, harmless here because both the shim and the answerer use the same constant and only ever compare equality (confirmed in both files).

The answerer's startup generation is now the profile mtime rather than 0, so a pushed update must offer a strictly newer mtime. This matches `gr86_ap_profile_push.c`, which derives generations from `st_mtime` (confirmed by reading it), and the answerer bench covers the update path green (`GR86_AP_ANSWERER_UPDATE generation=… applied`, no `GR86_AP_ANSWERER_MARKER_FAILED` anywhere in the guest log). The visible consequence: a profile regenerated within the same mtime second is now rejected as stale where the zero seed would have accepted it. Intended monotonic semantics, but the seed moved — worth knowing before hardware.

## Why the new bench can be trusted

`verify_cp_ident_shim.py` is additive — the committed range modifies no existing file under `emulation/experiments/wireless-carplay/` besides the FEAT-001-owned answerer (confirmed from commit stats). Its assertions run against real machine code, not reimplementations: the stock libs are mapped at their prelinked addresses, PLT calls that resolve in a mapped lib jump into real code, and anything unexpected fails the run with the symbol's name. The ready-path check decodes every captured record with the stock `recv*` functions and re-encodes through `iAP2InitDeviceStructureService` → Generate → CalcLength → Fill before comparing fields, so a serializer mismatch in the shim's construction would surface as a decode or field mismatch, not a shrug.

## Stale digest pins in EVIDENCE.md (confirmed, blocking)

`EVIDENCE.md` pins sha256 digests for the bench and sweep logs. Checked this pass against the artifacts in `local-data/cp-ident-regression/`: 13 of 24 citations match, 11 do not (10 sweep-table rows — `run_credential_bench`, `run_firewall_bench`, `run_answerer_bench`, `run_shim_bench`, `run_functional_shim_bench`, `run_csr_record_bench`, `run_session_bench`, `run_pair_bench`, `run_carplayd_factory_bench`, `run_cfg_trace` — plus the inline `verify_cp_ident_shim.log` pin `2B94C3C4…82621E`, actual `B06BB8DC…27047F`). The cause is visible in the filesystem: `EVIDENCE.md` was committed at 21:12:51, and the sweep logs on disk were written 21:33–21:37 by a later re-run; benches with byte-deterministic output still match, ones embedding nondeterministic content do not. The pinned digests are the doc's stated provenance mechanism, and the repo has fixed this exact class once before (`22d998c`). Re-pin the 11 digests to the current logs (or re-run the sweep once and pin those), and amend the FEAT-002 findings citation accordingly.

## Sweep anomaly: run_shim_registration_bench (pre-existing, accepted — context only)

The sweep's single exit-1 dies in the functional shim's constructor on `AssertionError: unexpected shim import called: pthread_create` — the constructor spawns a thread and the host `ShimBench` stub table has no `pthread_create` entry. Confirmed pre-existing: `verify_shim_registration.py`, `gr86_wiap_shim_functional.c`, and `run_shim_registration_bench.py` were all last modified in `f5c0391`, an ancestor of this run's starting commit `df31431`, and nothing in this range touches them. The owner accepted the 22/23 exception in `60f258d`; a follow-up task adding the stub would restore 23/23 but is out of scope here.

## Mandated hygiene checks

All confirmed this pass: the committed range touches only the task directory, the two shim files, the answerer, the new bench, and a two-line provenance note (`d0a6d22`); the four unrelated dirty files remain uncommitted; `origin/main` does not contain the run's starting commit, so nothing was pushed; `EVIDENCE.md` contains no MAC-address patterns or serials — the real BD_ADDR is described as a unit identifier and not reproduced.

</details>

<details>
<summary>File map</summary>

- `emulation/experiments/wireless-carplay/gr86_cp_ident_shim.c` — new 398-line shim: 68RG identification/registration port, readiness adapter, interposer, constructor logging
- `emulation/experiments/wireless-carplay/gr86_cp_ident_shim.map` — version script exporting only `iAP2ServiceDeviceDiscovered`
- `emulation/experiments/wireless-carplay/gr86_ap_answerer.c` — additive `publish_marker()` + mtime generation seed
- `emulation/experiments/wireless-carplay/verify_cp_ident_shim.py` — new 804-line Unicorn bench, assertions (a)–(f)
- `.agents/tasks/iap2-identification-shim/` — plan, context, FEAT-001/002, EVIDENCE.md
- `reference/provenance/research-sources.md` — public-snapshot note for referenced material

Full diff: `git diff df31431..HEAD` in the repo root.

</details>
