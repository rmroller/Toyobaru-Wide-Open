# Kiro code-quality review — FEAT-001 authored files

Scope: `apply_patch_c.py`, `gr86_ap_vif_bringup.c`, `gr86-ap-vif-bringup.service`,
`verify_vif_bringup.py`. Review-and-report only; no changes made beyond what the notes below
would call for. Prioritized high → low.

## apply_patch_c.py

- **(low) Dead constant.** `PATCH_OLD` is asserted but `PATCH_NEW` and `PATCH_OFFSET` carry the
  real intent; all three are used, so no dead code — kept as named constants deliberately
  (readability over inline magic). No action.
- **(info) Fail-loud is correct.** Every mismatch calls `sys.exit(msg)` (non-zero, stderr) with
  no silent fallback, matching the "never patch-and-hope" convention. Good.
- **(info) Offset correction documented in-file.** The module docstring records why the
  report's 0x28C42 is wrong and 0x28C43 is right, so the next reader sees the rationale at the
  patch site. Good.

## gr86_ap_vif_bringup.c

- **(medium) MAC is a compile-time constant.** `AP_MAC` is fixed at `02:11:22:33:44:55`. On a
  real unit a per-device locally-administered MAC (e.g. derived from the station MAC) would
  avoid collisions if two units are near each other. Acceptable for a single-unit bring-up
  client; flag for the on-car step if multiple units ever run it. No change now (out of scope).
- **(low) `write()` partial-write handling.** `write_msg` treats any short write as an error
  rather than looping. For a character device taking fixed-size RouterCtrl messages this is the
  right, simplest behavior (a partial RouterCtrl frame is a hard error, not a resumable write).
  No action.
- **(low) `UNIFI_DEV` env override** mirrors `mibtool.c` exactly — consistent with the sibling
  tool's convention. Good.
- **(info) Byte layouts match the report.** 18/14/23-byte messages with the documented
  `[prim][senderId][queue][msgType]` LE header and no invented fields. Verified against
  investigate-vif-disassociate Q4/Q6-C.

## gr86-ap-vif-bringup.service

- **(medium) `Requires=unifi_sdio_load.service` is strict.** If the module-load unit ever fails,
  this unit won't start — which is the intended safety (no point bringing up a VIF with no
  driver). If a softer coupling is wanted later, `Wants=` + `After=` would start best-effort.
  Current strict form is the safer default; no change.
- **(low) `wifi-setup.service` ordering only (no `Requires`).** Correct: wifi-setup renames
  `mlan0`→`wlan0` and is not strictly needed for the RouterCtrl `/dev/unifi0` path, so
  `After=` without `Requires=` is right.
- **(info) `Type=oneshot` + `RemainAfterExit=yes`** matches `unifi_sdio_load.service`'s own
  pattern. Consistent.

## verify_vif_bringup.py

- **(medium) Lazy section mapper vs. fixed scratch addresses.** `_section_base` bumps from
  `0x200000`; scratch regions are fixed at `0x400000`+. This is safe only because the driver's
  mapped sections are well under 2 MB. A larger module could collide. A defensive check
  (`assert self._next_section < GS_BASE`) would make the invariant explicit. Low-risk given the
  known binary; worth a one-line assert if the harness is reused for a bigger object.
- **(medium) Broad helper stubbing.** 20 packet-scheduler/list/queue helpers are no-op'd to a
  single `ret`. This is deliberate and documented (the harness asserts slot/return-code
  behavior, not internal queue state), and it keeps emulation bounded — the same trade-off
  `verify_csr_ap_config.py` makes. The findings file states this limit explicitly. Acceptable.
- **(low) `disassociate_rc()` reused for both the pre-bring-up baseline and post-teardown
  checks.** Clear and DRY; the two call sites differ only in expected result. Good.
- **(low) `MODE_NONE` / `VIF_INDEX` now partly informational.** `VIF_INDEX` (2) is printed and
  documents the RouterCtrl value but the slot uses `PS_VIF_ID` (= tag). Both are kept with an
  explaining comment so the tag-vs-vifIndex subtlety is not lost. No action.
- **(info) Hash gate on load.** Refuses to run against anything but the fielded Patch-A build,
  so the emulation can't silently drift to the wrong binary. Good.

## Overall

No high-severity issues. The two medium notes worth carrying forward: the client's fixed MAC
(revisit only if multiple units ever run concurrently) and the harness's implicit
section/scratch address separation (one defensive assert if reused for a larger binary).
Nothing blocks the artifact. All fail-loud/hash-verify conventions from the task's key_patterns
are honored.
