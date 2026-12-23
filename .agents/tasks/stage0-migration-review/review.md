# Stage-0 migration review

Verdict: APPROVED. No blockers.

## Evidence checked

- Read `local-files\migration-report.md` in full.
- `git status --short` lists only untracked (`??`) paths, and `git diff --stat HEAD` is empty, so no tracked DEST file changed. `git log` HEAD is `8dc73d3` (00:57:48), which predates the 01:36 copy window. No commits were made.
- Narrow spot-checks (read-only):
  - SHA-256 matches SOURCE for `headunit-emu\linux-hmi\native_meter.py`, `headunit-emu\linux-hmi\firmware_vm.py`, `local-files\car-logger\qnx21-fast.log` and `.agents\tasks\emu-cluster-1to1\evidence.md`.
  - `local-files\car-logger\` holds 22 files. `local-files\hu-dump-2026-12-20\MANIFEST.txt` is present.
  - `local-files\migrated-root-docs\` holds the 5 root files plus the git bundle.
  - The `.WideOpen` wrappers and `prepare_stock_linux_pair_disks.wide-open.sh` exist. `Start-HeadunitWithCluster.WideOpen.ps1` contains no `Toyobaru-Open-Headunit` reference.
  - `headunit-emu\README.md` sha is still `490894FA…1147` (the DEST original).
  - The `consolidate-*` task dirs have no files written after 01:00.

## PROOF OF DONE

| Item | Result |
|---|---|
| Every mapped area copied, with counts and hashes | Met. J1–J9 have counts, bytes, robocopy rc and hashes. Full hashes cover every area except J4 bulk, which has sampled hashes, a `/L` dry run with 0 differences, and exact byte totals. J4's main rc 9 comes from dangling symlinks with no target content. Those are listed individually. |
| Car-logger captures in `local-files\` | Met. All 22 files are in `local-files\car-logger\` and all hashes match. |
| Firmware dump present, not recopied | Met. It was excluded with `/XD`. MANIFEST sha matches, and 5 entries were verified. |
| Staged-runtime path fixup | Met. A grep inventory and the qcow2 and `.lnk` checks are recorded. The live-chain references were repointed through suffixed copies. Historical artifacts and `firmware_vm.py:217` are listed for the user. |
| DEST boot attempt | Met. The boot ran with podman and visible windows. QEMU ran from DEST paths and the meter frame was captured. The foreign PIDs and locks were not touched. |
| SOURCE untouched | Met. Only reads and a bundle written to DEST were run. The SOURCE byte delta is explained by other writers. |
| No-unmapped-leftovers check | Met. A top-level table is included. The three brief-named task dirs do not exist anywhere, and the report documents their absence. |

## Notes (not blockers)

- `local-files\` is not git-ignored in DEST, and DEST has no `.gitignore`. The report flags this prominently. Adding ignore rules was outside this copy-only step.
- `DEST\wireless-carplay\` and `.agents\tasks\r2-hcf-patch-authoring\` were created by other sessions, not by this migration. The report documents `wireless-carplay`. `r2-hcf-patch-authoring` does not exist in SOURCE and was written at 01:55, so it is DEST-native work.
- The report gives 13 failed files for J4 but lists 14 dangling symlinks. None of them has content, so no data is affected.
