# fix-shim-sigsegv: corrected active-call shim, bench-verified in Unicorn (no hardware touched)

Evidence tags: [V] verified by disassembly or emulation in this task, [I] inferred, [GAP] not established.

## Verdict

Conditional GO for a supervised hardware redeploy. The corrected shim builds clean, and the Unicorn bench shows the EIR-write chain still works (HCI 0x0c52 with the accessory UUID) and that the shim's record is never read after being freed and is freed exactly once on unregister. The same bench flags the original defect in a control run. Remaining [GAP]s are listed at the end; none can be closed without hardware.

## Artifacts and digests

| Item | sha256 |
|---|---|
| `gr86_wiap_shim_functional.c` (corrected) | `191F57F75046A85E71262E2CC86F0C01B553125BC7DC94FEC2487236E793D6D6` |
| `gr86_wiap_shim_functional.so` (zig cc, built to ignored `local-data/build-fix-shim/`) | `8B36856C3AFBFC37C4793B3371CCCA1B5F0C7BA7D278877F989F2859C5095F7B` |
| `libwcm.so` analysed | `66A79069DB2EADADA3E5646A5FBA23EFF1D34A8472CAD85BBAA02968F6822B9C` (matches the brief) |

Build: `zig cc -target x86_64-linux-gnu.2.17 -O2 -fPIC -shared -fno-stack-protector -Wall -Wextra -Werror -Wl,-z,defs gr86_wiap_shim_functional.c -o ...so -ldl -lpthread`. Exit 0, zero warnings under `-Werror` [V].

## Changes to the shim (A5 items 1 to 4)

1. `gr86_wiap_post_registration` allocates the record with `real_pmem_alloc(RECORD_LEN)`, returns -1 on NULL, copies `wireless_iap_record`, patches `RECORD_CHANNEL_OFF` in the heap copy, passes the heap pointer, and never frees it. The static global array is only copied from.
2. `ACTIVE_CALL_PHANDLE 0x5701` is removed. The phandle is the live CM qid from the new `cm_task_qid()`, which shares `task_qid()` with `sd_task_qid()` and the same `WCM_MAP_BOUND` range check. `post_registration` returns -1 if the qid reads 0. `GR86_WIAP_SHIM_READY` now ends with `cm_qid=0x.. settle_ms=5000`; all prior fields are kept.
3. CM-ready gate: a fixed 5000 ms settle (`ACTIVE_SETTLE_MS`), see below.
4. `ACTIVE_RETRY_MAX`, `ACTIVE_RETRY_SLEEP_MS` and the `posted` CAS gate are unchanged. The only added loop condition is `cm_task_qid() != 0`.

## Confirmed CM-qid cell offset (item 2) [V]

`csr_eir_callgraph.py dis CsrBtCmMsgTransport`: `0x3016b565a0: mov rax, [rip+0x4eac59]` (7 bytes), so the cell VA is `0x3016b565a7 + 0x4eac59 = 0x3017041200`. This equals the report's arithmetic. Checked against the ELF:

- Segment 2 is `p_offset 0x628000, p_vaddr 0x3017028000`, so the file offset is `0x641200`.
- `.rela.dyn` has a GLOB_DAT at exactly that address for the symbol `CSR_BT_CM_IFACEQUEUE`. The sibling SD cell `0x3017041c18` is GLOB_DAT `CSR_BT_SD_IFACEQUEUE`.
- The shim's existing `WCM_SD_QID_CELL_OFF 0x841c18` is load-base-relative (`VA - 0x3016800000`), not a file offset, despite its comment. The new constant uses the same convention: `WCM_CM_QID_CELL_OFF 0x841200`. The file offset (`0x641200`) must not be used with `dli_fbase`.
- The cell content is a pointer to the u16 qid variable (`0x301705a430`), inside `base + WCM_MAP_BOUND`.

Both `CsrBtCmMsgTransport` and `CsrBtCmSdsRegisterReqExtSend` send through this qid, so the phandle the shim now passes equals the qid the request itself is queued to.

## sds_fn_unregister_service free-pointer disambiguation (item 5) [V]

Disassembly of `sds_fn_unregister_service` (`0x3016b9fdd0`), with `writePtrValue(dst, src)` (`0x3016b9e980`) confirmed as an unaligned 8-byte copy `*dst = *src`:

- `0x3016b9fe4e..0x3016b9fe5a`: `writePtrValue(&local10, node+0x12)`, so `local10` holds the record pointer stored at `node+0x12`.
- `0x3016b9fe5f..0x3016b9fe64`: `CsrPmemFree([rsp+0x10])`, the **record pointer** (the shim's heap buffer).
- `0x3016b9fe69..0x3016b9fe6e`: `CsrPmemFree([rsp+8])`, the **list node**.

The register routine (`0x3016b9e9d0`) confirms the layout: node is `CsrPmemAlloc(0x1a)`, handle at `node+0xe`, record pointer at `node+0x12` (`writePtrValue(node+0x12, &record_ptr)`). So an unregister frees the shim's buffer exactly once with `CsrPmemFree`, and the node separately. No double free. Consequences:

- The record **must** be a `CsrPmemAlloc` block (now true). A stack pointer there would hand a non-heap address to `CsrPmemFree`.
- Do not free the buffer in the shim; that would double-free on unregister.
- `sds_fn_register_service` increments a u32 at `head_record+0x14` (`sdp_uint32_w`) on the **head** list record, not on the new one. The shim's record is not written by the stack at registration [V by disassembly].
- Observation, not ours: when the unregistered node is the list head, the code frees it and then re-reads `[state+8]` (`0x3016b9fe73`). Never the case for the shim record while the SDP server's own record is head [I].

## CM-ready gate decision (item 3): fixed settle delay [V/I]

The EIR store `cm+0x118` is read by `CsrBtCmSdsRegisterReqHandler` (`0x3016b5ff7c`) and `CsrBtCmSdsRegisterCfmHandler` (`0x3016b60031`). If it is null, both **silently skip** `EirExtractServicesFromRecord` and `EirAddServiceRecord`. The record is still registered, so the failure would be "no EIR update", not a crash. `cm` is the CM task's scheduler instance pointer. The only caller of `CsrBtCmEirInitData` is `CsrBtCmDmHciWriteInquiryModeCompleteHandler+0x17`, which receives `cm` as its argument. I found no global cell exposing `cm` in the disassembled paths [I]. Reading `cm+0x118` from the shim would need an unverified pointer. A wrong guess faults the host process, which is the failure being fixed, so I chose the delay.

Implementation: after both qids are non-zero and the CAS is won, `nanosleep(5000 ms)`, then log READY and post. Sleeping after the CAS also stops the interposed path from posting a second time during the wait. The 5 s value is a judgment: it covers HCI inquiry-mode completion after stack bring-up, but it was not measured on hardware [GAP].

## Unicorn verification (`verify_shim_heap_ownership.py`, additive; imports `Harness` from `verify_csr_eir_trigger.py`)

The harness maps the **built shim .so** and the real libwcm into one Unicorn space, runs the shim's own `active_call_thread` and `gr86_wiap_post_registration` machine code (libc imports stubbed, `real_pmem_alloc` backed by a tracked allocator, `real_sds_send` recording its arguments), and then calls the real `CsrBtCmSdsRegisterReqExtSend` with those arguments. It then drives: CM dispatch (frees only the message, as `CsrBtCmHandler` does) -> `CsrBtCmEirExtractServicesFromRecord` -> real `sds_register_req` -> real `sds_fn_register_service` -> SDS confirm -> EIR rebuild -> confirm delivery -> real `sds_fn_unregister_service` (twice). Every `CsrPmemAlloc/Free` is tracked, freed blocks are poisoned with 0xDD, and a memory-read hook flags any read of freed memory.

Commands (from `emulation/experiments/wireless-carplay`, venv python): `python verify_shim_heap_ownership.py` and `python verify_csr_eir_trigger.py`.

Result: **26/26 checks passed**, exit 0 [V]. Key checks:

- EIR re-proof: HCI opcode `0x0c52`, EIR contains the little-endian `ec884348-cd41-40a2-9727-575d50bf1fd3` (`1107d31fbf505d572797a24041cd484388ec` then name `GR86`), using the shim's own 96-byte record. The original `verify_csr_eir_trigger.py` still passes unchanged.
- No double free, no free of an unknown pointer, no read of freed memory across register, confirm, EIR rebuild, CM dispatch, unregister and a second unregister.
- The record pointer passed by the shim is a live 96-byte tracked heap block. `node+0x12` holds exactly that pointer. The record stays live until unregister, which frees `[record, node]` in that order. The second unregister frees nothing.
- The static `wireless_iap_record` is byte-identical after the run; the heap copy equals it with byte `0x26` set to 3.
- Shim log lines: `GR86_WIAP_SHIM_READY attempt=3 channel=3 sd_qid=0x43 cm_qid=0x42 settle_ms=5000`, then `GR86_WIAP_SHIM_POST channel=3 phandle=0x42 len=96 (direct call)`. Sleep sequence `[250,250,250,250,5000]`, and the POST comes after the settle sleep.
- NULL allocation and CM qid 0 both return -1 without calling the real send.
- Phandle: the SDS confirm (`0x8107`) is addressed to the live CM qid. Fed back into the CM queue, `CsrBtCmProfileProvider` takes the unrecognised-message path (`CsrStateEventExceptionWithInfo`, then `CsrBtCmFreeUpstreamMessageContents`, then the handler frees it). No fault, no extra free [V in emulation]. This partly closes the prior report's A3 gap.
- Control run (the original defect: record in a dead thread stack, phandle `0x5701`): the detector flags a read of freed memory, and `0x5701` is not a live qid. This shows the checks would have failed on the old code.

## [GAP] list

1. `fsm_16bit_run` (SDS state machine to CM confirm plumbing) and `CsrSchedMessagePut` are stubbed. The SDS confirm is delivered by hand, and the real scheduler's routing and qid-table validation are not emulated.
2. `CsrStateEventExceptionWithInfo` is stubbed. Its disassembly shows only `CsrGetBaseName`, `CsrSnprintf`, `puts` and a stack check, so I expect it to log and return, but I did not read its full 180 bytes against every callee [I].
3. The 5 s settle is unmeasured on hardware. If EIR init takes longer, registration still succeeds but the EIR is not updated (silent skip), so the symptom would be "phone does not see the accessory UUID", not a crash.
4. The interposed `CsrBtCmSdsRegisterReqExtSend` path (never observed firing on hardware) posts without the settle wait. It is still serialized by the CAS and now uses the heap record and live phandle.
5. The bench seeds a stand-in SDP-server head record. That the device's list head is the SDP server record, as the head-record analysis assumes, is [I].
6. The `0x841200` convention assumes the same `dli_fbase` behaviour as the SD cell, which is consistent with the earlier hardware run reaching the post step [I].
7. Hardware redeploy is out of scope here. No device was contacted.

## Go / no-go for a hardware redeploy session

**GO, with conditions:** (a) supervised first run with `tel.service` log capture and a pre-agreed revert (shim and drop-in removal, as done after the crash); (b) check for `GR86_WIAP_SHIM_READY ... cm_qid=0x.. settle_ms=5000` followed by `GR86_WIAP_SHIM_POST ... phandle=<same cm_qid>` and no `status=139`; (c) if no crash but the phone still does not show the accessory UUID, suspect gap 3 before changing the design.
