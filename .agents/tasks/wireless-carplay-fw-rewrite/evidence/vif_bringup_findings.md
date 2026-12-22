# FEAT-001 — what the VIF bring-up emulation proves, and what it does not

## Artifacts

- Patched driver: `driver/unifi_sdio.ko.patched`, sha256
  `bada7570d65a1f9519910177c00633ca41c62198eac6fa84440049558028807f` (fielded Patch A
  `320fb1bb…1079` + Patch C).
- Bring-up client: `driver/gr86_ap_vif_bringup` (ELF x86-64), source
  `driver/gr86_ap_vif_bringup.c`.
- Boot trigger: `driver/gr86-ap-vif-bringup.service`.
- Emulation: `driver/verify_vif_bringup.py`; transcript `evidence/vif_bringup_emulation.txt`.

## What the emulation proves (host-side driver bookkeeping only)

Running `CsrWifiHipVifModeSetReq` (.text 0x38bd9) under Unicorn against the fielded driver's
real `.text`/`.rodata`, with only externs and the packet-scheduler list/queue helpers stubbed,
shows end to end:

1. On a tag whose packet-scheduler slot `[sched + vif*8 + 0x720]` starts NULL, a teardown
   (`CsrWifiHipPacketSchedulerVIFDisassociate`, .text 0xe405) returns **0xFFFF** — the exact
   "instance does not exist" idempotency-mismatch line the vif-disassociate report documents.
2. `ModeSetReq(mode = 3 / AP)` runs `CsrWifiHipPacketSchedulerVIFAssociate` (.text 0xe0cb),
   which allocates the 0x638-byte instance and stores it into the slot — the slot becomes
   non-NULL. This is the "Settings installed" path, not an associate-error path.
3. With the instance present, `VIFDisassociate` on the same vif returns **0** (success), frees
   the instance, and clears the slot — **not** 0xFFFF.
4. Driving the full NONE-mode route through `CsrWifiHipVifModeSetReq(mode = 0)` after a fresh
   mode-3 bring-up clears the slot cleanly, with no disassociate-failure branch taken.

Conclusion for the host side: once the documented bring-up sequence has created the AP-mode
packet-scheduler VIF, the `0xFFFF` "Failed to disassociate VIF in packet scheduler" line
**cannot** occur for that vif. The bring-up and its teardown are internally consistent.

Note on the slot index: `CsrWifiHipVifModeSetReq` associates using the **interfaceTag** as the
packet-scheduler `vif_id` (.text 0x38d83, `mov esi, r12d`) and tears down using the stored
`vifIndex` at `[hip + tag*0x35f0 + 0x28]` (.text 0x38f1a). The RouterCtrl `VifAddReq(vifIndex=2)`
the client sends populates the separate tag↔vifIndex map, which is distinct from this
packet-scheduler slot index. The emulation models tag 1 and asserts the slot the driver itself
uses.

## What the emulation does NOT prove

- **It does not prove the firmware accepts `ApStartReq` on tag 1.** Everything verified here is
  host-side (the driver's own packet-scheduler bookkeeping). Per Q6-D of
  `.agents/tasks/investigate-vif-disassociate/report.md`, whether the firmware's status-4/6
  refusal is keyed on interface type (which a tag-1 AP VIF would address) or on config content /
  personality (which it would not) is an **on-car-only discriminator**. No offline artifact in
  this workspace can settle it: the ptest/PTDL path is confirmed closed (a non-AP RF-test
  personality), and no XAP5 firmware disassembler exists.
- It does not exercise the firmware-side interface add (the SME-prim `InterfaceAddReq` 0x404/0x15,
  whose wire sigid is still a GAP), nor `AP_SET_CFG` / `AP_BSS_START`.
- The stubbed list/queue helpers mean internal queue state is not asserted — only the
  instance allocation, slot population, slot clearing, and return codes are.

## Exact next on-car steps (from the vif-disassociate report)

- **Q6-A (zero cost):** with the a′ 0x8042 record active, sweep `ApStartReq` configs
  (SEC=open, CHANNEL=1/6/11, MAX_SCB=1). Any status ≠ 4 ⇒ config was the gate. All 4 ⇒
  interface-type gate ⇒ go to Q6-C.
- **Q6-B (zero risk):** enable the driver's `trace_levels` and re-run `AP_BSS_START` to capture
  the exact wire sigids proc_tel emits and whether the firmware signals anything before refusing.
- **Q6-C (this FEAT's deliverable, on-car):** flash the Patch-A+C driver, let
  `gr86-ap-vif-bringup.service` run the client (InterfaceAddReq/VifAddReq/ModeSetReq on tag 1),
  then do the firmware-side interface add and `iwpriv ethN AP_BSS_START` over the proc_tel relay.
  Success = ApStartCfm status 0 and beacons on air; a status-4 on tag 1 means the refusal is
  config/personality, not interface type.

No firmware-side acceptance is claimed anywhere in this FEAT.
