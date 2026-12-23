"""Unicorn bench: corrected shim's active-call path when cm+0x118 (EIR store) is NULL at call time (no hardware).

Additive companion to verify_shim_heap_ownership.py, reusing its Tracked/ShimImage harness and setup_cm/
dispatch_cm/run_chain helpers unchanged. Answers harden-shim-pre-redeploy item 4: if the shim's active-call
thread fires CsrBtCmSdsRegisterReqExtSend before CsrBtCmEirInitData has run (cm+0x118 == 0, the state the
5000 ms ACTIVE_SETTLE_MS delay exists to avoid), does the already-mapped call chain
  CsrBtCmSdsRegisterReqHandler -> sds_register_req -> sds_fn_register_service (SDS list node)
  -> CsrBtCmSdsRegisterCfmHandler -> sds_fn_unregister_service (frees record, then node)
still hold every memory-safety invariant verify_shim_heap_ownership.py checks on the EIR-present path: no
double free, no free of an unknown pointer, no use-after-free, and (new here) no null-pointer dereference of
the EIR store itself. Disassembly (csr_eir_callgraph.py dis CsrBtCmSdsRegisterReqHandler /
CsrBtCmSdsRegisterCfmHandler) shows both handlers gate their *only* cm+0x118 read with a `cmp ...,0` / `je`
before using it, and CsrBtCmEirAddServiceRecord/CsrBtCmEirExtractServicesFromRecord are only reachable past
that gate -- so this run must observe EirExtractServicesFromRecord and EirAddServiceRecord both skipped
(zero HCI 0x0c52 writes), not crash, and still complete the SDS register/confirm/unregister sequence.
usage: verify_shim_null_eir.py [--shim PATH] [--build]
"""
import argparse
import subprocess
import sys
from pathlib import Path

from verify_shim_heap_ownership import (CM_QID, DEFAULT_SHIM, OLD_PHANDLE, ROOT, SD_QID, SETTLE_MS, SRC, ZIG,
                                        ShimImage, Tracked, dispatch_cm, run_chain, setup_cm)


def null_eir_run(shim_path):
    """Same drive as verify_shim_heap_ownership.fixed_run, except CsrBtCmEirInitData is never called:
    cm+0x118 stays 0 for the whole run, matching the shim firing before EIR init (the case
    ACTIVE_SETTLE_MS exists to avoid)."""
    h = Tracked()
    shim = ShimImage(h, shim_path)
    results = []

    f = h.byname
    h.cpu.mem_write(h.ptr_cell(0x3016b44eaf, 7, 0x4fc34a), __import__("struct").pack("<H", CM_QID))
    h.cpu.mem_write(h.ptr_cell(0x3016b6b22c, 7, 0x4d5635), __import__("struct").pack("<H", 0x0004))
    h.cpu.mem_write(h.u64(0x3017041c18), __import__("struct").pack("<H", SD_QID))
    cm = h.alloc(0x1000)
    h.cpu.mem_write(cm, bytes(0x1000))
    # Deliberately do NOT call CsrBtCmEirInitData: cm+0x118 stays 0, the condition this run tests.
    eir_cell = h.u64(cm) if False else None
    results.append(("cm+0x118 is NULL (EirInitData not yet run, the condition under test)",
                    h.rd(cm + 0x118, 8) == b"\0" * 8))
    st = {"list": h.ptr_cell(0x3016b9f85c, 7, 0x4a2415), "counter": h.ptr_cell(0x3016b9ea23, 7, 0x4a2fa6)}
    h.cpu.mem_write(st["counter"] + 0x14, __import__("struct").pack("<I", 0x10000))
    h.call(0x3016b9e9d0, rdi=0x40, rsi=h.alloc(0x40))  # SDP server's own record, list head
    h.sched.clear()

    record_global = h.rd(shim.sym["wireless_iap_record"], 96)
    sd_cell, cm_cell = h.u64(0x3017041c18), h.u64(0x3017041200)
    h.cpu.mem_write(sd_cell, __import__("struct").pack("<H", 0))
    h.cpu.mem_write(cm_cell, __import__("struct").pack("<H", 0))
    h.on_sleep = lambda n: (h.cpu.mem_write(cm_cell, __import__("struct").pack("<H", CM_QID)) if n == 2 else None,
                            h.cpu.mem_write(sd_cell, __import__("struct").pack("<H", SD_QID)) if n == 4 else None)
    h.call(shim.sym["active_call_thread"])
    print("  shim log:", *h.log, sep="\n    ")
    results.append(("poll loop still sleeps 250x4 then settles 5000 ms with EIR store null",
                    h.sleeps == [250] * 4 + [SETTLE_MS]))
    results.append(("active-call thread posts exactly once despite null EIR store", h.events == [("sds_send", 5)]))
    (phandle, record, length, flags), = h.sds_send_args
    results.append(("phandle is still the live CM qid, not the retired 0x5701 constant",
                    phandle == CM_QID and phandle != OLD_PHANDLE))
    results.append(("record is a live tracked 96-byte CsrPmemAlloc block", h.live.get(record) == 96 and length == 96))

    base_puts = len(h.sched)
    h.call(f["CsrBtCmSdsRegisterReqExtSend"], rdi=phandle, rsi=record, rdx=length, rcx=0)
    cm_put = [(q, e, m) for q, e, m in h.sched[base_puts:] if e == 0x104]
    results.append(("ReqExtSend still queues 0x11d to the live CM qid", len(cm_put) == 1 and cm_put[0][0] == CM_QID))
    h.sched.clear()
    dispatch_cm(h, cm, cm_put[0][2])
    results.append(("cm+0x118 null-check skips EirExtractServicesFromRecord: zero HCI writes from this dispatch",
                    not any(e == 4 for _, e, _ in h.sched)))
    sds_put = [m for q, e, m in h.sched if e == 7]
    results.append(("CM dispatch still queues the 0x800 SDS-register message despite the EIR skip",
                    len(sds_put) == 1))
    sds_msg = sds_put[0]
    h.sched.clear()
    h.call(f["sds_fn_register_service"], rdi=0, rsi=sds_msg)
    h.release(sds_msg)
    counter = __import__("struct").unpack("<I", h.rd(st["counter"] + 0x14, 4))[0]
    handle = counter - 1
    n = h.u64(st["list"] + 8)
    node = 0
    while n:
        if h.call(f["store_service_record_handle"], rdi=n + 0xe) == handle:
            node = n
            break
        n = h.u64(n)
    results.append(("SDS list node is created and stores the shim's record pointer, same as the EIR-present path",
                    node != 0 and h.u64(node + 0x12) == record))

    cfm = h.alloc(0x20)
    h.cpu.mem_write(cfm + 8, __import__("struct").pack("<I", handle))
    h.cpu.mem_write(cfm + 0xc, __import__("struct").pack("<H", 0))
    h.cpu.mem_write(cm, __import__("struct").pack("<Q", cfm))
    h.appput = []
    h.sched.clear()
    h.call(f["CsrBtCmSdsRegisterCfmHandler"], rdi=cm)
    h.release(cfm)
    results.append(("confirm handler's own cm+0x118 null-check skips EirAddServiceRecord: zero HCI writes",
                    not any(e == 4 for _, e, _ in h.sched)))
    results.append(("SDS confirm still reaches the shim's phandle == live CM qid",
                    bool(h.appput) and h.appput[0][:2] == (phandle, 0x8107)))

    h.frees.clear()
    unreg = h.alloc(0x10)
    h.cpu.mem_write(unreg + 4, __import__("struct").pack("<I", handle))
    h.call(f["sds_fn_unregister_service"], rdi=0, rsi=unreg)
    freed = [(p, w) for p, n_, w in h.frees]
    results.append(("unregister still frees the record pointer then the node, once each, with EIR store null",
                    [p for p, _ in freed] == [record, node]))
    h.call(f["sds_fn_unregister_service"], rdi=0, rsi=unreg)
    results.append(("second unregister frees nothing", len(h.frees) == 2))
    h.release(unreg)

    results.append(("no crash / double free / unknown free / use-after-free anywhere with the EIR store null",
                    not h.errors))
    for e in h.errors:
        print("   ERROR", e)
    return results


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--shim", default=str(DEFAULT_SHIM))
    ap.add_argument("--build", action="store_true", help="rebuild the shim with zig cc first")
    args = ap.parse_args()
    if args.build or not Path(args.shim).exists():
        Path(args.shim).parent.mkdir(parents=True, exist_ok=True)
        subprocess.run([str(ZIG), "cc", "-target", "x86_64-linux-gnu.2.17", "-O2", "-fPIC", "-shared", "-fno-stack-protector",
                        "-Wall", "-Wextra", "-Werror", "-Wl,-z,defs", str(SRC), "-o", args.shim, "-ldl", "-lpthread"], check=True)
    print("== null-EIR-store branch (shim fires before CsrBtCmEirInitData has run) ==")
    results = null_eir_run(args.shim)
    bad = 0
    for name, ok in results:
        print(("PASS " if ok else "FAIL ") + name)
        bad += not ok
    print(f"{len(results) - bad}/{len(results)} checks passed")
    sys.exit(1 if bad else 0)


if __name__ == "__main__":
    main()
