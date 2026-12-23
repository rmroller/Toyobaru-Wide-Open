# Why the active-call shim crashed proc_tel (SIGSEGV, 139)

Subject: 2023 Toyota GR86 head unit, `libwcm.so` (CSR Synergy BT stack, loaded
by `proc_tel`), sha256 `66a79069db2eadada3e5646a5fba23eff1d34a8472cad85bbaa02968f6822b9c`
(re-hashed this session, matches). Desk/binary analysis only, no hardware
access, nothing redeployed. Tags: [V] verified in the binary or by rereading
the exact source, [I] inference from the two combined, [GAP] not established
from available evidence.

## Summary answer

**Root cause: stack-buffer-lifetime bug, confirmed by disassembly. The
crash is caused by the shim, not by the synthetic phandle, and the WLAN/hydra
teardown lines are themselves part of the fatal chain, not an unrelated
"deliberate shutdown that then happened to crash".**

`CsrBtCmSdsRegisterReqExtSend` (VA `0x3016b56800`) does exactly what
`disassemble-csr-eir-trigger/report.md` Q1 says: it allocates a 24-byte
message with `CsrPmemAlloc(0x18)` and stores the **pointer** it was passed
(`mov qword ptr [rax+8], r12` where `r12 = rsi` = the `record` argument) into
that message, then tail-jumps to `CsrBtCmMsgTransport`, which posts the
message onto the CM task's queue via `CsrSchedMessagePut` and returns
immediately. **No byte of the 96-byte record is copied anywhere in this call.**
`gr86_wiap_post_registration` in the modified shim passes `payload`, a
96-byte array on its own stack frame, as that `record` argument, then returns.
By the time the CM task dequeues message `0x11d` and `CsrBtCmSdsRegisterReqHandler`
dereferences `[msg+8]` to call `CsrBtCmEirExtractServicesFromRecord`, the
`gr86_wiap_post_registration` stack frame is gone â€” reused by whatever the
`active_call_thread` pthread's stack does next (it returns immediately after
logging, so this is a live NX/reused-stack read into previously-popped or
re-pushed data). This is read-after-free-of-stack, not a fault at the moment
of the call, which matches the live log: the registration call returns and
logs success, and the crash in `proc_tel` shows up only once the
asynchronously-scheduled CM task actually touches the dangling pointer.

The dmesg lines (`unifi0 WLAN service S0 already disabled`,
`handle_service_driver_unregistered`, `ptap_service_driver_unregistered`,
later `hci_uart_tty_close`/`UartDrv_Stop`/`Unregistered`) are the kernel
driver's reaction to `proc_tel` dying (its hydra/UART device nodes and
service handles getting torn down because the process that held them
exited/was killed by the kernel on SIGSEGV), not a userspace error-handling
branch that ran before the crash and decided to shut the radio down on
purpose. See Q4 for the evidence read from the kernel module strings and the
ordering in the log.

The synthetic phandle `0x5701` is a secondary, real risk but not what fired
here: nothing in `CsrBtCmSdsRegisterReqHandler`, `CsrBtCmSdsRegisterCfmHandler`,
or the CM state at `[cm+0x190]` validates the phandle against any existing
client/task table at registration time. It is stored verbatim and later used
**as a raw scheduler queue id** passed straight to `CsrBtCmPutMessage` /
`CsrSchedMessagePut` when the confirm is sent back. That is a latent
second bug (Q3), but it only fires on the *confirm* path, and the live log
never shows a `0x8719`-triggered second crash signature distinct from the
timing already explained by the stack-buffer bug â€” the stack-buffer bug is
sufficient on its own and fires first (at EXTRACT time, before any confirm
would even be generated).

## Evidence

### Q1 â€” Does the record pointer cross an async boundary without being copied?

[V] Disassembly of `CsrBtCmSdsRegisterReqExtSend`, VA `0x3016b56800`,
file offset `0x356800`, 73 bytes (`csr_eir_callgraph.py dis CsrBtCmSdsRegisterReqExtSend`):

```
0x3016b56800: push r13
0x3016b56802: mov  r13d, edi        ; r13 = phandle (arg1, edi)
0x3016b56805: mov  edi, 0x18        ; CsrPmemAlloc(0x18) -- 24-byte message, NOT a record copy
0x3016b5680c: push r12
0x3016b5680e: mov  r12, rsi         ; r12 = record pointer (arg2, rsi) -- kept as a POINTER
0x3016b56810: mov  ebp, edx         ; ebp = len (arg3)
0x3016b56813: mov  ebx, ecx         ; ebx = flags (arg4)
0x3016b56819: call CsrPmemAlloc
0x3016b5681e: mov  edx, 0x11d       ; message type CSR_BT_CM_SDS_REGISTER_REQ
0x3016b56823: mov  word [rax], dx
0x3016b56829: mov  word [rax+2], r13w   ; [+2]  = phandle
0x3016b5682e: mov  qword [rax+8], r12   ; [+8]  = record POINTER (8 bytes, a pointer, not record bytes)
0x3016b56832: mov  word [rax+0x10], bp  ; [+0x10] = len
0x3016b56836: mov  word [rax+0x12], bx  ; [+0x12] = flags
0x3016b56844: jmp  CsrBtCmMsgTransport
```

`CsrBtCmMsgTransport` (VA `0x3016b565a0`, 23 bytes):

```
0x3016b565a0: mov  rax, [rip+0x4eac59]   ; CM's own qid variable
0x3016b565a7: mov  rdx, rdi              ; rdx = the 24-byte msg pointer (unchanged)
0x3016b565aa: mov  esi, 0x104            ; event class
0x3016b565af: movzx edi, word [rax]      ; destination qid = CM task qid
0x3016b565b2: jmp  CsrSchedMessagePut
```

`CsrSchedMessagePut` (VA `0x3016bf9640`, 621 bytes) enqueues the 24-byte
message onto the target task's input queue (a linked list hung off a
per-task slot indexed by `CsrGetThreadIndex()`) and returns without touching
`[msg+8]` at all â€” it only ever reads/writes the message's own 24-byte
header/link fields, never the record payload. **It returns to the caller
(here, `gr86_wiap_post_registration`) before the CM task has run at all.**
This is the asynchronous hand-off: posting is O(1) list insertion; processing
happens later, on a different thread/scheduler tick, whenever the CM task is
next scheduled.

The actual dereference of `[msg+8]` happens only when the CM task dequeues
that message and dispatch reaches `CsrBtCmSdsRegisterReqHandler` (VA
`0x3016b5ff70`, confirmed by `report.md` Q1 and re-read here):

```
0x3016b5ff79: mov  rbx, [rdi]          ; rbx = the posted msg
0x3016b5ff7c: cmp  qword [rdi+0x118], 0 ; EIR store present?
0x3016b5ff84: mov  rax, [rbx+8]         ; rax = record POINTER, read back out of the message
0x3016b5ff8f: movzx esi, word [rbx+0x10]; esi = len
0x3016b5ff93: mov  rdx, rax             ; rdx = record pointer
0x3016b5ff96: call CsrBtCmEirExtractServicesFromRecord(cm, len, record_ptr)
```

`CsrBtCmEirExtractServicesFromRecord` (908 bytes, per `report.md`'s table)
then calls `CsrBtSdcGetAttribute(len, record, 1, ...)`, which parses the
pointed-to bytes directly â€” this is the first and only point anything reads
the 96 bytes of the record. That read happens strictly after
`CsrSchedMessagePut` has returned to `gr86_wiap_post_registration`, i.e.
after an async queue hop onto the CM task.

**Verdict on Q1: confirmed, not refuted.** `CsrBtCmSdsRegisterReqExtSend`
stores a pointer into the posted message (`mov qword [rax+8], r12`, 8 bytes,
pointer-width), not the pointed-to bytes. `CsrBtCmMsgTransport`/
`CsrSchedMessagePut` only move that 24-byte message header across the
scheduler queue; the record itself is never copied. The eventual dereference
happens asynchronously in `CsrBtCmSdsRegisterReqHandler`, run by the CM task
on its own schedule.

### Q2 â€” Is the shim's stack frame actually gone by the time of use?

[V] Reading `gr86_wiap_shim_functional.c`:

```c
int gr86_wiap_post_registration(uint8_t channel) {
    if (!real_sds_send)
        return -1;
    uint8_t payload[RECORD_LEN];                 /* <-- stack array, this call's frame */
    memcpy(payload, wireless_iap_record, RECORD_LEN);
    payload[RECORD_CHANNEL_OFF] = channel;
    real_sds_send(ACTIVE_CALL_PHANDLE, payload, RECORD_LEN, 0);  /* passes &payload[0] */
    char line[160];
    snprintf(line, sizeof line, ...);             /* writes into THIS SAME frame, after the call returns */
    shim_log(line);
    return 0;
}
```

`real_sds_send` is `CsrBtCmSdsRegisterReqExtSend` (resolved via `dlsym` in the
constructor). Per Q1, that call returns as soon as `CsrSchedMessagePut` has
linked the 24-byte message into the CM task's queue â€” well before the CM
task runs. Control returns to `gr86_wiap_post_registration`, which then
**reuses its own stack frame** for `line[160]` (the `snprintf`/`shim_log`
call), and then returns to its caller, `active_call_thread`:

```c
static void *active_call_thread(void *arg) {
    ...
    if (real_sds_send && sd_task_qid() != 0) {
        if (__sync_bool_compare_and_swap(&posted, 0, 1)) {
            ...
            shim_log(line);
            gr86_wiap_post_registration(channel);   /* <-- call; payload[] lives only until this returns */
            return NULL;                            /* <-- thread function returns right after */
        }
    }
    ...
}
```

`active_call_thread` returns `NULL` immediately after
`gr86_wiap_post_registration` returns. Because it was spawned with
`pthread_create` + `pthread_detach`, the pthread implementation tears down
and frees/recycles that thread's stack once the thread function returns â€”
there is no `pthread_join` keeping the stack pinned. So within the same
short window (microseconds to low milliseconds, well under any scheduler
tick), the 96-byte `payload` array is: (a) passed by pointer into a posted
message, (b) its enclosing frame is immediately overwritten by `line[160]`
within the same function, then (c) the entire frame's memory is handed back
to the allocator/stack-cache when the detached thread exits. **All of this
happens before the CM task â€” which runs on an entirely different
thread/schedule â€” ever gets a chance to dequeue message `0x11d` and
dereference `[msg+8]`.** The call sequence in the modified shim gives no
mechanism that keeps `payload` alive past `gr86_wiap_post_registration`'s own
return, so by the time `CsrBtCmSdsRegisterReqHandler` runs, the pointer in the
posted message refers to stack memory that something else (another thread's
stack allocation, a subsequent `active_call_thread` instance for a different
`pthread_create`, or just unmapped/clobbered guard memory) may already have
overwritten or whose page may already be in a different state, since the
originating thread is gone.

**Verdict on Q2: confirmed.** The stack frame is provably gone (function
returned, owning thread exited and was detached) well before the CM task's
async dispatch of message `0x11d` can run, since that dispatch only happens
on a later scheduler tick of a separate task, never synchronously inside
`CsrBtCmSdsRegisterReqExtSend`/`CsrSchedMessagePut`.

### Q3 â€” Does the synthetic phandle 0x5701 get validated or looked up anywhere?

[V] Disassembly of `CsrBtCmSdsRegisterReqHandler` (`0x3016b5ff70`):

```
0x3016b5ff9f: movzx edx, word [rbx+2]     ; edx = phandle from the message (our 0x5701)
0x3016b5ffa6: mov   rcx, [rip+0x4e1253]
0x3016b5ffad: mov   word [rbp+0x190], dx  ; [cm+0x190] = phandle  -- stored verbatim, no check
0x3016b5ffb8: movzx edi, word [rcx]
0x3016b5ffbb: mov   word [rbp+0x1b0], dx
```

`[cm+0x190]` is written unconditionally with whatever 16-bit value arrived in
the message â€” there is no comparison, no table lookup, no bounds check
against a list of known CM client phandles anywhere in this handler. The
value is purely stored for later use as a destination.

[V] That stored value is read back only in `CsrBtCmSdsRegisterCfmHandler`
(`0x3016b60010`) when building the confirm, and in
`CsrBtCmServiceManagerLocalQueueHandler` (`0x3016b602f0`) for an unrelated
cleanup confirm:

```
0x3016b600ee: movzx edi, word [rbx+0x190]   ; edi = stored phandle (0x5701)
0x3016b600f5: mov   rsi, rax                ; rsi = confirm message
0x3016b600f8: call  CsrBtCmPutMessage        ; -> CsrSchedMessagePut(qid=edi, event=0x104, msg)
```

`CsrBtCmPutMessage` (16 bytes) is a thin wrapper that calls
`CsrSchedMessagePut(qid, 0x104, msg)` directly with whatever 16-bit value it
was given as `qid`. `CsrSchedMessagePut` (621 bytes, disassembled above)
treats that value purely as a **scheduler task-table index**: it computes
`CsrGetThreadIndex()` for the *caller*, and separately derives a destination
slot from the `qid` argument via `and ebx, 0xf` / `imul ..., 0x418` indexing
into a fixed-size per-task array (at most 15 live task slots, `0x418` bytes
apart). There is no symbolic/identity check that the qid corresponds to a
real, currently-registered task â€” it is used as a raw array index/bit
pattern. If the low bits of `0x5701` (`0x5701 & 0xf = 1`) happen to index a
slot that is unused or holds a different task's queue state, the function
either silently misdirects the confirm message into the wrong task's queue
or, per the `cmp bl, 0xf` / `je` branch and the `CsrPanic` calls at
`0x3016bf9860`/`0x3016bf9873`, can call `CsrPanic` outright if the computed
slot looks invalid. **This is a real, independent hazard**, but it is a
*confirm-path* bug: it can only manifest once a confirm for message `0x11d`
actually gets sent, and the confirm is only sent by
`CsrBtCmSdsRegisterCfmHandler`, which itself depends on the SDS layer having
first processed a *valid, non-corrupted* registration â€” i.e. it is downstream
of, and gated by, the EXTRACT step in Q1/Q2, which is what reads the
already-dangling pointer. Given the live log shows `GR86_WIAP_SHIM_READY` â†’
`GR86_WIAP_SHIM_POST` â†’ crash with no further shim log line at all
(`GR86_WIAP_SHIM_REGISTERED`, or any confirm-side effect, never appears), the
crash is consistent with failing during or shortly after the EXTRACT
dereference (Q1/Q2), before a confirm would even be generated. The phandle
issue is real but secondary, exactly as instructed.

**Verdict on Q3: confirmed as a real, unvalidated, independently fixable
defect, but not what caused this crash** â€” the stack-buffer bug fires first
and is sufficient to explain the observed crash timing on its own.

### Q4 â€” Is the WLAN/hydra teardown a deliberate branch, or a symptom of the crash?

[V] `local-data\wireless-plan-extract\rootfs\lib\modules\denso\hydra_core.ko`
and `uart.ko` contain the exact strings seen in the live log
(`ptap_service_driver_register` / `_unregister` / `_unregistered`,
`UartDrv_Start`/`UartDrv_Stop`, `hci_uart_tty_close`) as kernel-module symbol
names, confirmed via `hydra_ldisc.out.txt` (lines 140-143, 167-170, 196-198).
These are Linux kernel driver (`.ko`) symbols, not `libwcm.so`/`proc_tel`
userspace code â€” `hydra_core.ko` and `uart.ko` are separate kernel modules
that implement the HCI UART line discipline and the PTAP transport service
underneath the Bluetooth stack `proc_tel` talks to over a character device.

[I] The ordering in the live log â€” `unifi0 WLAN service S0 already disabled`
â†’ `handle_service_driver_unregistered` â†’ `ptap_service_driver_unregistered`
â†’ `tel.service: Main process exited, code=exited, status=139/n/a` â†’ (later)
`hci_uart_tty_close`/`UartDrv_Stop`/`Unregistered` â€” is the standard Linux
device-close teardown order for a line-discipline-backed character device
whose sole opening process has exited: the kernel driver unregisters the
service/ptap handles that were only kept alive by the open file descriptor
`proc_tel` held, and only once the last reference (the open fd, closed on
process exit) is dropped does the TTY layer itself get to `hci_uart_tty_close`.
This is exactly the sequence you'd see from the kernel's own `release()`/`close()`
path reacting to a process dying, not from a piece of code *inside*
`proc_tel`/`libwcm.so` executing a graceful "shut the radio down" branch â€” a
SIGSEGV'd process cannot run any further userspace error-handling code at
all; the signal handler (if any) either crashes too or the default SIGSEGV
disposition kills the process immediately, and the kernel then runs its own
fd-release/driver-unregister paths on whatever file descriptors that process
had open. The fact that `hci_uart_tty_close`/`UartDrv_Stop` appear *after*
`status=139` in the dmesg ordering, rather than before, is exactly what
"OS cleanup following an already-detected crash" looks like, and is
inconsistent with "stock error-handling code ran a deliberate shutdown branch
that then, separately, crashed" (which would require userspace code to keep
running and log further `GR86_WIAP_SHIM_*` or other application-level lines
after the point the kernel/systemd already consider the process `exited,
status=139`, which it does not).

No code searched in `libwcm.so` (callers of `CsrBtCmSdsRegisterReqExtSend`'s
confirm/EIR chain, per `report.md` Q2) shows any branch that calls into a
"disable WLAN service" or "unregister ptap service" routine as a *response*
to a bad SDS registration or EIR rebuild â€” those are kernel-module symbols
entirely outside the EIR/SDS call graph that `csr_eir_callgraph.py` indexed
(which only covers `libwcm.so`'s own `.text`). [GAP]: the kernel module
`.ko` files were not disassembled in this session (only their exported/string
symbol table was read from `hydra_ldisc.out.txt`); whether `hydra_core.ko`
itself contains any deliberate "tear down on detecting a bad CM message" path
independent of fd-close was not checked, but nothing in the `libwcm.so`
call graph gives `proc_tel` a code path that would call into the kernel to
request that teardown from inside the SDS/EIR handlers, and a SIGSEGV would
preempt any such call anyway if it were ever reached mid-handler.

**Verdict on Q4: the teardown sequence is a symptom of the crash (kernel's
own release-on-exit handling of `proc_tel`'s device file descriptors), not a
deliberate stock error-handling branch that ran first and separately caused
a later crash.** The corrected design does not need to avoid triggering any
stock shutdown branch; it needs only to fix the memory-safety bug in Q1/Q2
(and, for defense in depth, the phandle issue in Q3).

## Corrected design (Q5) â€” not implemented, for a later session

Ordered, source-level changes to `gr86_wiap_shim_functional.c`:

1. **Heap-allocate the record buffer with a lifetime that outlives the async
   post.** In `gr86_wiap_post_registration`, replace
   `uint8_t payload[RECORD_LEN];` (stack array) with a buffer obtained from
   the real `CsrPmemAlloc(RECORD_LEN)` (already resolved via `dlsym` as
   `real_pmem_alloc` in the constructor, currently unused by the active-call
   path) â€” mirroring the pre-session passive design's own pattern of
   `real_pmem_alloc(RECORD_LEN)` for the payload. `memcpy` the 96-byte record
   into that heap buffer, patch the channel byte into the heap buffer (not a
   stack copy), and pass the heap pointer to `real_sds_send`. Do **not**
   `CsrPmemFree` it in the shim: ownership transfers to the CSR stack exactly
   like the original design assumed, since nothing in the traced call chain
   (`CsrBtCmSdsRegisterReqExtSend` â†’ `CsrBtCmMsgTransport` â†’
   `CsrBtCmSdsRegisterReqHandler` â†’ `CsrBtCmEirExtractServicesFromRecord`)
   frees `[msg+8]`; it is a pure read. (If a later audit of
   `CsrBtCmEirRemoveServiceRecord`/unregister path shows the stack does free
   it on unregister, that is the correct and only place ownership should be
   released â€” out of scope here, flag it instead of guessing.)

2. **Keep the message struct allocation path unchanged.** The 24-byte
   message itself is already allocated correctly by the real
   `CsrBtCmSdsRegisterReqExtSend` internally (`CsrPmemAlloc(0x18)`, per Q1).
   Nothing about the shim's own call site needs to allocate or manage that
   header; only the *record payload* pointer passed in needs a non-stack
   lifetime.

3. **Replace the synthetic phandle `ACTIVE_CALL_PHANDLE = 0x5701` with a
   real, valid qid/phandle.** Per Q3, `CsrSchedMessagePut` uses this value as
   a raw scheduler task-table index with no identity validation, so an
   arbitrary constant risks misdirecting or faulting the eventual confirm.
   The shim already resolves and successfully reads `sd_task_qid()` â€” the
   real SD-task qid cell at `WCM_SD_QID_CELL_OFF` â€” before deciding to post;
   reuse that same live qid value (or `proc_tel`'s own CM-task qid, if a
   distinct read is available/needed) as the phandle argument instead of the
   made-up constant, so any confirm the stack sends back lands in a real,
   currently-scheduled task's queue rather than an arbitrary slot.

4. **Do not change the retry/polling structure itself** (the
   `active_call_thread` poll loop, `ACTIVE_RETRY_MAX`/`ACTIVE_RETRY_SLEEP_MS`,
   and the `posted` compare-and-swap gate are sound and unrelated to the
   crash); only the allocation strategy inside
   `gr86_wiap_post_registration` (item 1) and the phandle source (item 3)
   need to change.

5. **Add a correctness check before the next hardware test**: confirm no
   code path frees the heap buffer from item 1 twice or prematurely by
   re-reading `CsrBtCmEirExtractServicesFromRecord`'s full disassembly (908
   bytes, only partially walked in `disassemble-csr-eir-trigger/report.md`)
   for any `CsrPmemFree` call on the record pointer it was handed â€” if one
   exists, the shim must not free its own copy a second time, and if the
   record is freed synchronously inside Extract, that changes how long the
   buffer needs to live (shorter-lived heap allocation would still be safe,
   but the shim should not assume it needs to keep the pointer valid forever
   either). This is a verification step for the next session, not a change
   to make now.

These are the only changes required; nothing else in the current shim
(constructor resolution, logging, the passive interposer path, the RFCOMM
channel capture logic) is implicated by this analysis.

## Gaps

- [GAP] Whether `CsrBtCmEirExtractServicesFromRecord` itself frees or retains
  the record pointer beyond the synchronous parse (only its call site and
  signature were re-confirmed here, not its full 908-byte body) â€” relevant to
  corrected-design item 5.
- [GAP] `hydra_core.ko`/`uart.ko` were read for their exported/string symbol
  tables only (confirming the log line strings exist in those modules); their
  disassembly was not walked to rule out a deliberate kernel-side teardown
  trigger with full certainty, though nothing in `libwcm.so`'s own call graph
  gives userspace a path to request it from inside the SDS/EIR handlers, and
  a SIGSEGV'd process cannot keep running to request it anyway.
- [GAP] The precise matching dmesg timestamps/journal lines referenced in the
  brief were described in the brief, not re-pulled from a live log file in
  this read-only desk session (no hardware access per the hard constraints);
  this report relies on the brief's verbatim ordering/content of those lines
  and cites the kernel module symbol strings that back the `hydra`/`ptap`
  line text, not a fresh capture.

## Verdict

Root cause confirmed by disassembly: **`CsrBtCmSdsRegisterReqExtSend` stores
a pointer into an asynchronously-queued message rather than copying the
record bytes (Q1), and the modified shim's `gr86_wiap_post_registration`
passes a pointer to its own stack-local `payload[96]` array, whose frame is
provably gone â€” function returned, owning detached pthread exited â€” before
the CM task can dequeue and dereference it (Q2).** The synthetic phandle
`0x5701` is a real but secondary defect: it is stored without validation and
later used as a raw, unchecked scheduler-queue index (Q3), but it only
matters on the confirm path, which the crash timing shows was never reached.
The WLAN/hydra teardown lines in dmesg are the kernel's own device-release
reaction to `proc_tel` already having been killed by SIGSEGV, not a stock
error-handling branch that ran first and triggered an unrelated later crash
(Q4). The corrected design (Q5) is: heap-allocate the record payload with
`CsrPmemAlloc` and never free it from the shim, keep everything else in the
active-call path unchanged, and replace the synthetic phandle with the real
SD-task qid the shim already reads. **None of this has been implemented or
deployed; `gr86_wiap_shim_functional.c` is unmodified by this investigation.**

## Addendum: corrections to the sections above (supersedes them where they conflict)

The sections above treat the record pointer as read once, synchronously, by `CsrBtCmEirExtractServicesFromRecord`. A second hop in the chain shows the pointer is retained for the life of the registration. This makes the stack buffer worse than a short race, and it changes the design in Q5.

### A1. The record pointer crosses a second async hop and is stored in the SDS database [V]

- `CsrBtCmSdsRegisterReqHandler` (`0x3016b5ff70`) ends with `jmp sds_register_req` (`0x3016b5ffcc`), passing the same `[msg+8]` record pointer and length.
- `sds_register_req` (`0x3016b6e700`, 85 bytes) allocates a 16-byte message, writes type `0x800`, the pointer at `[msg+8]` (`mov [rax+8], rbp`) and the length at `[msg+6]`. It tail-jumps to `CsrSchedMessagePut(sds qid, event 7, msg)`. No bytes are copied here either.
- The SDS task handler `sds_fn_register_service` (`0x3016b9f830`) loads `[msg+8]` and `[msg+6]` and calls the register routine at `0x3016b9e9d0` (symbol attributed as `writePtrValue+0x50`). That routine does `CsrPmemAlloc(0x1a)` for a list node. It then calls `writePtrValue(&node+0x12, &record_ptr)` (`0x3016b9ea4f`..`0x3016b9ea53`), so the node holds the record **pointer** and is linked into the SDS service-record list. Later SDS lookups (the routine at `0x3016b9ea90` reads `node+0x12`) parse the record through that stored pointer.
- `sds_fn_unregister_service` (`0x3016b9fe30` area) calls `CsrPmemFree` twice (`0x3016b9fe64`, `0x3016b9fe6e`). [I] One of the two frees the node and the other the record, as in the usual CSR ownership convention. This needs one more disassembly pass to confirm which pointer each free takes.

So the real function expects `record` to be a **CsrPmemAlloc'd block whose ownership transfers to the stack**. It is read at Extract time on the CM task and again on every SDP query served from the SDS list, and it is probably freed with `CsrPmemFree` on unregister or deinit.

Consequences of passing `payload[96]` from `active_call_thread`:
1. The pointer dangles as soon as `gr86_wiap_post_registration` returns. The detached thread then exits, so glibc caches or unmaps that stack. Extract and the SDS registration read freed or reused stack memory. The first dereference can fault or misparse. The SDS list also keeps the dangling pointer permanently.
2. Any later SDP search from a paired phone, or unregister/deinit on teardown, dereferences or `CsrPmemFree`s a thread-stack address. That is a heap-corruption or SIGSEGV path.
3. The earlier statement that "nothing frees `[msg+8]`; it is a pure read" is wrong for the SDS stage. The earlier design item 1 ("do not free in the shim") is still right, but for a different reason: the stack owns the block.

### A2. Correction to the "never crashed" comparison [V]

The pre-session passive design (commit `f5c0391`) allocated both message and record with `CsrPmemAlloc`. Its hardware runs never crashed because it never executed: no `GR86_WIAP_SHIM_POST` line appeared in two runs, per the shim header comment. Its heap lifetime pattern is the right one, but it provides no hardware evidence of safety. That design also posted a type `1` message via `CsrBtSdMessagePut` to a different task layer, so it is not interchangeable with the `0x11d` path.

### A3. Phandle, revised [V/I]

`CsrBtCmSdsRegisterCfmHandler` (`0x3016b60010`) sends its confirm with `CsrBtCmPutMessage([cm+0x190], msg)` (`0x3016b600ee`..`0x3016b600f8`). That is `CsrSchedMessagePut(0x5701, 0x104, msg)`. `[cm+0x190]` is set verbatim from `[msg+2]` (`0x3016b5ffad`). On a successful registration the confirm is therefore always sent to qid `0x5701`, which is not a real task, so the earlier "only maybe" reading is too weak. It fires whenever the SDS confirm succeeds, which comes after the SDS node is created. It is the second independent fault and can hit even once the buffer is fixed. [I] Whether `CsrSchedMessagePut` panics or silently drops the message for an unknown qid was not traced to the end. The earlier report cites `CsrPanic` branches at `0x3016bf9860` and `0x3016bf9873`.

The phandle must be a live scheduler queue id. Two candidates:
- the CM's own qid, read from the variable that `CsrBtCmMsgTransport` loads from (`[rip+0x4eac59]` at `0x3016b565a0`). The confirm then lands in the CM queue as an unrecognised message. [GAP] unknown how the CM dispatcher treats it.
- a qid for a task the shim owns. This needs a registered scheduler task, which the shim does not have.

### A4. Q4, revised [I]

The earlier argument is consistent with the evidence. dmesg lines for `unifi0`, `handle_service_driver_unregistered` and `ptap_service_driver_unregistered` immediately before systemd's `Main process exited, status=139` match kernel fd-release after the process dies. They come before the systemd line only because the kernel closes fds during exit and systemd reports after reaping. `hci_uart_tty_close` / `UartDrv_Stop` come later, when `tel.service` stops and kills `ldattach`. No code in the libwcm.so SDS/EIR chain issues a radio teardown. [GAP] The raw log was not re-read in this step. The log text is as given in the brief.

### A5. Corrected design, replacing Q5 (NOT IMPLEMENTED)

1. In `gr86_wiap_post_registration`, allocate the record with `real_pmem_alloc(RECORD_LEN)` (already resolved in the constructor). Return -1 on NULL. Copy `wireless_iap_record`, patch `RECORD_CHANNEL_OFF` in the heap copy, and pass it to `real_sds_send`. Remove `uint8_t payload[RECORD_LEN]`. Do not free it in the shim, because the SDS database owns it from then on. Do not reuse the global `wireless_iap_record` or any static buffer, since the stack will `CsrPmemFree` it.
2. Replace `ACTIVE_CALL_PHANDLE 0x5701` with a live qid. Read the CM qid through the same path `CsrBtCmMsgTransport` uses. Its qid pointer cell is the rip-relative operand of `mov rax,[rip+0x4eac59]` at `0x3016b565a0`, i.e. VA `0x3016b565a7 + 0x4eac59 = 0x3017041200`, which is a data cell holding a pointer to the u16 qid (confirm the file offset with the callgraph tool before coding). Use it the way `sd_task_qid()` reads its cell, with the same `WCM_MAP_BOUND` range check. Log the value in the `GR86_WIAP_SHIM_READY` line.
3. Gate the call on a CM-ready condition. The SDS `[cm+0x118]` EIR store (set by `CsrBtCmEirInitData`) should be non-null, or Extract is silently skipped. Poll for it only if the offset can be read safely, otherwise keep the existing qid-cell gate and add a fixed settle delay (e.g. a few seconds) after `sd_task_qid()` first becomes non-zero.
4. Call once. Keep `posted` CAS and the retry loop unchanged.
5. Before redeploy, run `verify_csr_eir_trigger.py` extended with a harness that frees the record via the stubbed allocator after the call, to check that the heap record is the only memory touched. Check by disassembly which pointer each `CsrPmemFree` in `sds_fn_unregister_service` takes, so teardown cannot double-free.

None of this has been implemented or deployed. `gr86_wiap_shim_functional.c` is unmodified by this investigation.

### Revised verdict

Root cause: [V] the record passed to `CsrBtCmSdsRegisterReqExtSend` must be a `CsrPmemAlloc`'d block owned by the stack, because the pointer is queued twice (CM task, then SDS task) and then stored in the SDS service-record list. The shim passed a thread-stack array in a detached thread that exited at once. [I] The crash is the first dereference or free of that dangling pointer. [V] The synthetic phandle `0x5701` is a second, independent fault on the confirm path. The teardown lines are consequences of the process death [I].

