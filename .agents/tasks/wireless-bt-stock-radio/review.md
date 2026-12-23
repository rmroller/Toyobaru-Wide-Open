# Step 8 redesign: "Wireless iAP" SDP registration inside the stock CSR stack

This run replaces the refuted second-radio design for plan step 8 (BT discovery + Wi-Fi credential handoff for wireless CarPlay) with an in-process approach: register Apple's "Wireless iAP" SDP record inside the production CSR stack (libwcm.so in proc_tel) via an LD_PRELOAD shim, then ride the stock accept leg into the existing iAP2 gateway. FEAT-001 delivered three static traces of the unit's own dump (registration invocation chain, RFCOMM channel derivation, gateway accept trigger) plus findings/architecture/status docs; FEAT-002 bench-validated the design with two new additive benches, re-ran the eight pre-existing benches as regression, and wrote a runtime-only hardware procedure and digest-cited evidence. The reviewer's independent check confirms all ten cited log digests match the preserved files byte-for-byte and every claimed marker is present. No hardware was touched, per the task's own rules. Watch for: the functional registration shim has never been built or executed — only the constructor-only LD_PRELOAD vehicle is proven; the RFCOMM channel value 3 baked into the pinned record bytes is inferred, not verified; the README edits are content-preserving line replacements, not the strictly append-only diffs FEAT-002's acceptance text demands.

**Verdict**: APPROVED

## High-level view

The registration mechanism is traced end to end in libwcm: a caller builds a small message struct carrying the record pointer and posts it via CsrBtSdMessagePut (scheduler type 0x11e) to the SD task. Persistence is RAM-only — the earlier "records live in a file" hypothesis is dead — so the whole intervention is reversible by restarting tel.service. The API is reachable in-process only, which is what forces the LD_PRELOAD-or-binary-patch deployment vehicle.

The record to inject follows the factory template in libcarplay-test-iap2-session.so (Apple UUID 2d8d2466-…, "Wireless iAP") and is pinned by sha256. Its one soft spot is the RFCOMM channel: the stack assigns channels sequentially at runtime, the trace derives 3 with a plausible alternative of 2, and the pinned bytes hardcode 0x03. The design handles this correctly — the functional shim reads the live value from SPP instance state — but the benched bytes themselves carry the inferred value.

The gateway accept trigger (FEAT-003's open GAP-2) is closed with a correction: what the earlier doc called a callback table crossing the libiapad boundary is a .dynsym/.got.plt relocation artifact, and the real trigger is eager at aaam module start. The correction is preserved alongside the refuted claim, per repo convention.

Bench validation proves two distinct layers. The Unicorn bench (the preferred form, not the fallback) executes the real libwcm handlers against the pinned record and asserts verbatim embedding, busy-path deferral, and the queue post. The shim bench boots the full stock systemd runtime and proves the drop-in LD_PRELOAD fires a constructor inside proc_tel with the registration entry dlsym-visible, closing the AT_SECURE question (getcap is empty). What neither bench proves is stated plainly: the functional registration post and its radio-side SDP effect remain hardware observations.

The regression ran clean: all eight pre-existing benches passed with their documented markers, one co-agent socket.timeout flake was disclosed and passed on retry, and every preserved log's sha256 matches EVIDENCE.md exactly. Two acceptance-criteria nits exist — the README diffs contain line replacements (content fully preserved, but FEAT-002 asked for diffs with no removals) and task.json still says "pending" while both FEATs are completed — neither affects the deliverables' correctness.

<details>
<summary>Issues (5)</summary>

1. **Functional shim never built** (confirmed) — the benched shim is constructor-only; the registration-posting shim exists only as a spec in step-8-architecture.md. Build and digest-pin it off-unit before hardware Phase B; EVIDENCE.md already states this boundary, but reviewers should not read GR86_PROCTEL_SHIM_VERIFIED as proof of functional registration.
2. **RFCOMM channel 3 is inferred** (confirmed, disclosed as [I]) — the pinned 96-byte record hardcodes 0x03; the traced alternative is 2 if HFP's second registration is disabled. The design mitigates (functional shim reads instance +0x2e live), and hardware Phase B4's laptop `sdptool browse` is the one-command confirmation; keep the GAP open until then.
3. **README edits are not strictly append-only** (confirmed) — FEAT-002's criterion says "the two README edits are additions only (git diff shows no removals)"; both diffs contain 3 deletion lines total (extended table row and two extended sentences). All prior content is carried verbatim, so the intent is met, but the literal criterion is not; future runs should either append-only or the criterion should be reworded to "content-preserving".
4. **task.json left at "pending"** (confirmed) — both FEAT-001 and FEAT-002 are "completed" but the task-level status was never flipped; update it so downstream tooling doesn't re-dispatch.
5. **run_bench regression artifact lacks BENCH_EXIT=0** (confirmed) — the EVIDENCE-cited console log for run_bench.py contains the GR86_* markers but not BENCH_EXIT=0 (the runner asserts it against the guest log internally, which is not preserved; host EXIT=0 is in reg_iter1.out.txt). EVIDENCE.md discloses this; future regression runs should preserve the guest log or echo the marker host-side for independent verification.

</details>

<details>
<summary>Details</summary>

## Registration invocation chain (FEAT-001 item 1)

The caller-visible contract: a message struct with the app handle at [rbx+2], record length at [rbx+8], record pointer at [rbx+0x10], posted via CsrBtSdMessagePut @0x3016be0230 (scheduler type 0x11e). The idle handler copies the record into SD task state and forwards it to the CM SDS layer; the busy handler defers the whole message onto the task's saved-message queue. Failure is fail-soft: a malformed post gets a 12-byte type-0x8009 confirm with an error result and a payload free, not a crash — relevant because the shim will post into a running telephony process. Registration is RAM-only end to end (the sc_db.db persistence hypothesis was killed in planning: 316-byte paired-device DB, no records), which is what makes the Q3 reversibility claim hold.

Two load-bearing details earned their [V]. The context requirement is in-process only — no IPC, socket, or config path exists — which is precisely why FEAT-002's earlier dismissal of architecture (C) as "outside any supportable deployment" was wrong without evaluating LD_PRELOAD or patching, and why the vehicle question dominated this run. And libptest.so's wcm_spp_SendResRegisterService @0x3b9a00 is an in-dump caller posting through the same scheduler-message pattern, so the shim mirrors a working call rather than inventing one.

## Channel derivation and the pinned record bytes

The stock SerialPort record's channel is baked 0 and patched at runtime from SPP instance state +0x2e; CM assigns channels sequentially from 1 in server-registration order. The traced order — HFP's HS+HF pair first (channels 1, 2), DUN registering none, SPP third — yields 3, tagged [I] because HFP's second registration has a runtime disable gate.

The asymmetry a reviewer should hold onto: the pinned bytes and the Unicorn bench both carry channel 3, while the architecture doc correctly specifies the functional shim must read the live value before assembling. If the live value turns out to be 2, nothing in the bench evidence breaks — the bench proves embedding semantics, not the value — but only the hardware Phase B4 browse actually closes this.

## Accept-leg trigger and the GOT correction (FEAT-001 item 3)

The stored RfcomGw_asynccom_conrq pointer at 0x3027e19900 that rfcomm-gateway-wiring.md described as a callback table crossing the libiapad boundary is a .got.plt slot (with a .dynsym st_value sibling) — relocation artifacts, zero readers in libaaam's .text. The real path is PLT-internal: aaam_main_Loop → RfcomGw_main_start → RfcomGw_asynccom_init → conrq after WCP_asc_creh("/BTArbit/CP161") succeeds. The trigger is eager at module start, not phone-triggered; the peer gate (bdflg) is raised separately by the idev device-setup event delivering the phone's bdaddr. The eager-attach finding simplifies the hardware story: the gateway side is already up before any phone connects, so the injected record is the only missing piece on the BT leg.

## Bench validation: what each form proves

Item 6 used the preferred Unicorn form, justified by the trace showing the handlers are small with only PLT-stubbable externals. verify_csr_record.py digest-checks the dump's own libwcm.so (66A79069…B9C) before executing it, and the assertions are behavioral: verbatim record copy into task state with field offsets, deferral as type 0x11e, the 0x8009 confirm layout, the payload free. One caveat worth naming: the busy/not-busy branch selection is driven by the harness stubbing CsrBtSdSdpQueueHandler's return value — a legitimate stub for an external, but it means that branch choice is harness-injected, which the log lines state accurately.

Item 7's answer to the AT_SECURE question — getcap empty, drop-in LD_PRELOAD honored, constructor fired with comm=proc_tel and the entry VISIBLE — is the most decision-relevant result of the run: it makes the primary deployment vehicle real and relegates both fallbacks (wrapper script, record-table patch) to specified-but-unneeded. Two guest divergences are recorded rather than hidden: tel.service is inactive at guest boot (no usr_systemctld mq trigger), so the bench starts it manually, and the stock image has no journalctl, so the shim logs to /dev/shm. Both are bench-guest facts, clearly labeled as not design divergences.

## Evidence discipline and regression

Independent verification: all ten sha256 digests in EVIDENCE.md match the preserved files exactly, and every claimed marker is present in its log. The d2c3029 commit discloses the one regression wrinkle — run_coagent_bench.py failed once on a guest-side socket.timeout and passed on detached retry — the right way to record a flake. The run_bench.py regression is the one artifact where independent verification bottoms out: the preserved console log has the GR86_* markers but BENCH_EXIT=0 lives only in the guest log the runner doesn't preserve (host EXIT=0 is in reg_iter1.out.txt, and the runner hard-fails on an incomplete guest marker set, so the pass claim is still anchored — Issue 5). All thirteen bench files in the diff are new (git name-status A); no existing bench was modified.

## Hardware procedure: the fail-closed parts

Every command honors the csr-codrive §5 / risk5 §4 hard rules (SSH path never touched, no module/ldattach/GPIO changes, no iptables flushes); the single flagged install step in Phase B2 is the only write outside /dev/shm, and teardown removes exactly what was added. The detail that matters most is the posture: the procedure is fail-closed on identity — the libwcm sha256 must match 66A79069…B9C before the install step and any mismatch stops the test, and the pristine backup is digest-pinned before anything is written. For a procedure that patches a telephony library, that is the right gate.

## Acceptance-criteria conformance

FEAT-001's five criteria hold (trace outputs carry the required addresses and semantics; findings.md verdicts match plan.md's conclusions; both docs carry the required tags, supersedes note, and GAP list). FEAT-002's criteria hold with two exceptions, both recorded in the Issues rather than waived: the README diffs are content-preserving line replacements rather than the append-only diffs the criterion literally requires, and task.json was never flipped from "pending". Neither touches the technical deliverables.

</details>

<details>
<summary>File map</summary>

Full diff: `git diff f8d40be..HEAD` in the repo root (three commits: 39fb433 FEAT-001 traces + docs, 080733f FEAT-002 benches + procedure + evidence, d2c3029 AT_SECURE GAP closure).

- `.agents/tasks/wireless-bt-stock-radio/plan.md` — plan with Q1–Q3 cited conclusions and items 1–9
- `.agents/tasks/wireless-bt-stock-radio/findings.md` — Q1–Q3 verdicts with item 1–3 trace evidence tables
- `.agents/tasks/wireless-bt-stock-radio/step-8-architecture.md` — Q4 component spec, shim design, deployment sketch, supersedes note
- `.agents/tasks/wireless-bt-stock-radio/step-8-status.md` — corrected step-8 text, remaining-GAP list, bench results
- `.agents/tasks/wireless-bt-stock-radio/hardware-procedure.md` — runtime-only hardware test (written, never executed)
- `.agents/tasks/wireless-bt-stock-radio/EVIDENCE.md` — bench logs by sha256, emulation boundaries, remaining GAPs
- `.agents/tasks/wireless-bt-stock-radio/features/FEAT-001.json`, `FEAT-002.json` — feature status + recorded findings
- `.agents/tasks/wireless-bt-stock-radio/{task,context}.json` — task bookkeeping
- `emulation/experiments/wireless-carplay/verify_csr_record.py` + `run_csr_record_bench.py` — Unicorn bench of the libwcm registration chain (new)
- `emulation/experiments/wireless-carplay/gr86_wiap_shim.c`, `run_shim_bench.py`, `shim_bench_install.sh`, `shim_bench_check.sh` — LD_PRELOAD vehicle bench (new)
- `emulation/experiments/wireless-carplay/{gr86_rfcomm_relay,verify_relay,verify_ap_credential,run_relay_bench,run_credential_bench,start_relay,start_relay_guest}.*` — relay/credential benches from the prior task, committed in this range (new, additive)
- `emulation/experiments/README.md` — bench index row extended with the six new runners
- `research/connectivity/projection/README.md` — new [V] bench evidence bullets + superseded-design correction
- `.agents/tasks/wireless-bt-handoff/*` — prior task's FEAT-003/FEAT-004 docs committed in this range (context, not this run's deliverables)

</details>
