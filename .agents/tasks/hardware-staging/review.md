# Review — hardware-staging payload (commits f5c0391 + 22d998c, pass 2)

Scope: build + package only for wireless CarPlay on the physical 2023 GR86 head unit.
Evidence read, not re-run; spot-checks limited to digest consistency (justified by prior
finding B1, which was a digest mismatch).

## Verdict: APPROVED (0 blockers)

## Prior finding verification

### B1 (prior pass, CHANGES_REQUESTED): three stale log digest pins — RESOLVED

Commit 22d998c changed only `.agents/tasks/hardware-staging/build-evidence.md` (2 lines).
Re-hashing every file under `local-data/hardware-staging/logs/` on this pass: all 20 pins
in the build-evidence.md tables now match the files on disk, including the three
previously stale ones:

| Log | Pin in build-evidence.md | Actual sha256 | Match |
|---|---|---|---|
| `shim_registration_bench.log` | `C140666D…95AA08` | `C140666D96729DAA0194AAC330114FBEECAA40F9F708B6E9444363E1DE95AA08` | yes |
| `run_answerer_bench2.log` | `2C0CB4D2…86EAB52` | `2C0CB4D280D4C1316A58B48C5A6240E3E3EECB7C8EC33CCB9956382EB86EAB52` | yes |
| `answerer_bench_guest.log` | `943449D4…4666581` | `943449D43231626753080CCB1CF0B1660340E009FD859E23B5CEB0EA94666581` | yes |

The remaining 17 pins (unchanged since pass 1) also still match their files. The
digest-pinned trust chain is now intact end to end.

## Spot-checks performed this pass

- **MANIFEST.txt**: all 14 payload files under `local-data/hardware-staging/payload/`
  re-hashed; every sha256 matches the MANIFEST entry (MANIFEST correctly excludes itself
  for `sha256sum -c`). STAGING.md's embedded digest block is byte-identical in content to
  MANIFEST.txt.
- **Pass markers in digest-verified logs**: `GR86_WIAP_REGISTRATION_VERIFIED` +
  `SHIM_REGISTRATION_BENCH_EXIT=0` (shim_registration_bench.log); `GR86_ANSWERER_VERIFIED`
  + `ANSWERER_BENCH_EXIT=0` (answerer_bench_guest.log); `GR86_PROCTEL_SHIM_VERIFIED` in
  both run_shim_bench.log (existing bench, unmodified runner) and
  run_functional_shim_bench.log.
- **Functional bench exit code**: the log carries the marker but no literal
  `SHIM_BENCH_EXIT=0` line; `battery-results.txt` (digest-verified, `D9B82A5B…1613BDA4`)
  records `run_functional_shim_bench.py rc=0 21s`, corroborating the evidence's claim.
  The `run_answerer_bench.py rc=1` line in the same file is the documented first-attempt
  failure before the fixture/parser fixes; the final passing run is the digest-pinned
  guest log. Consistent with the evidence's own narrative — not a discrepancy.
- **Push status**: local `main` (22d998c) is ahead of `origin/main` (373da28) by 24
  commits; nothing pushed.

## Acceptance criteria (carried from pass 1, re-confirmed where affected by the fix)

1. **Shim** — PASS (pass 1: record sha256 recomputed from source =
   `4C18A276…940B8`; proc_tel ELF header = ELFCLASS64/LSB/e_machine 0x3e x86-64;
   registration post matches step-8-architecture.md; existing run_shim_bench.py untouched,
   its digest-verified log carries `GR86_PROCTEL_SHIM_VERIFIED`; 17 battery runners green
   ≥ the required 13). Payload `gr86_wiap_shim.so` digest `3EE27236…FE4B4` matches
   MANIFEST and was verified byte-identical to the bench build output on pass 1.
2. **Answerer** — PASS (pass 1: native C, profile sourced from file path, no passphrase
   logging, 0x5703/0x5702+0x4e0d registration and G86W rendezvous per
   credential-handoff.md; guest bench marker verified again this pass).
3. **Payload** — PASS: 14 files, all MANIFEST digests re-verified this pass; includes
   steps 1–7 AP files, shim .so, wiap.conf drop-in, answerer + push tool,
   ap-profile.json / ap-cfg.txt / carplay-wireless.cfg.
4. **STAGING.md** — PASS: exact scp/ssh commands (`root@192.168.3.55` port 5657, key
   `local-data\ssh-pkg-68rg\build\gr86_ssh_key`, stage to `/dev/shm/gr86-install/`,
   BusyBox `sha256sum -c MANIFEST.txt`, stop-on-FAILED), all four unit constraints
   documented (BusyBox 1.24.1, 1–3 min SSH startup + ControlMaster, 1 SYN/min burst 8 on
   TCP/5657, /dev/shm reboot-clean), no activation commands (deferred to
   hardware-procedure.md / risk5 §4).
5. **Build evidence** — PASS now that B1 is fixed: build-evidence.md (compile commands,
   bench markers, 20/20 verified log digests) and PAYLOAD.md (file-to-phase inventory)
   satisfy the criterion.
6. **Hard constraints** — PASS: no hardware access evidenced; no git pushes; secrets only
   in git-ignored local-data; docs cite digests not secrets; bench changes additive only
   (both commits add files or touch docs; no existing runner modified).

## Findings

None. No blockers remain.
