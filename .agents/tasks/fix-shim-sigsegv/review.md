# Review: fix-shim-sigsegv
Verdict: APPROVED. No blockers.

## Evidence
- Commit b1c85ae touches only the shim, three additive harness/analysis scripts and the report. No push, no hardware access. The working tree copy of the .c hashes to 191F57F7... and the built .so on disk hashes to 8B36856C..., both matching the report and commit message.
- Recorded results: zig cc build with the required flags exit 0 under -Werror. verify_shim_heap_ownership.py passed 26/26. verify_csr_eir_trigger.py still passes. I did not re-run them.

## Requirements
1. Heap record: `real_pmem_alloc(RECORD_LEN)`, returns -1 on NULL, channel patched in the heap copy, never freed in the shim. Met.
2. `ACTIVE_CALL_PHANDLE` removed. `cm_task_qid()` reads cell 0x841200 through the same range-checked `task_qid()` as `sd_task_qid()`. The offset is justified by the disassembly, the GLOB_DAT relocation for CSR_BT_CM_IFACEQUEUE and the base-relative convention shared with the SD cell. READY line keeps all old fields and adds cm_qid and settle_ms. Met.
3. Gate: a fixed 5000 ms settle after both qids are live, taken after the CAS. The decision is documented. cm+0x118 is not reachable through any global, so a wrong read would fault the host. The consequence if 5 s is too short is a silent EIR skip, recorded as [GAP]. Met.
4. `ACTIVE_RETRY_MAX`, `ACTIVE_RETRY_SLEEP_MS` and the CAS gate are unchanged. The only addition is `cm_task_qid() != 0` in the loop condition. Met.
5. Unregister disassembly: the first CsrPmemFree frees the record pointer and the second frees the list node. The harness asserts the free order is `[record, node]`. Met.

## Does the harness prove the claims?
Yes.
- It runs the built shim's own `active_call_thread` and `post_registration` machine code against the real libwcm, with a tracked allocator.
- It poisons freed blocks with 0xDD and hooks memory reads over the heap range, so a read after free is caught.
- Double free and free of an unknown pointer are recorded as errors, and the run asserts `errors` is empty.
- The unregister checks cover free order and a second unregister that frees nothing.
- The EIR check requires opcode 0x0c52 and the accessory UUID in the EIR payload.
- The control run (record in a dead stack, phandle 0x5701) is flagged as a read of freed memory, so the detector can fail.
- Stubs (fsm_16bit_run, scheduler, exception logger) are disclosed as [GAP]s.

## Non-blocking observations
- The interposed `CsrBtCmSdsRegisterReqExtSend` path posts without the settle wait. If it ever fires while the CM qid is still 0, `posted` is set and the post returns -1, so the shim goes inert. This path has never been seen firing on hardware and is disclosed as report GAP 4.
- The go/no-go is a conditional GO for a supervised redeploy. That is consistent with the evidence.
