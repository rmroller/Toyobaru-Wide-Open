# Stage-1 cluster parity: stale-reader fix, PPS grammar/staging, 49-page switcher and evidence set

The change fixes the cluster-window reader so a redraw into the same frame-disk slot is no longer dropped, widens the staged-runtime PPS write grammar (camelCase names, spaces in strings), adds a guest file-staging path (`stage_b64` + `work\stage_file.py`), and adds `cluster-page.ps1`, a 49-page switcher that supersedes `meter-page.ps1`. The evidence work maps MIDDraw's field readers statically, drives every reachable page with realistic mocks, and records precise [GAP]s where MIDDraw draws nothing. The conclusion is well supported: the HU's 272x480 pane draws compass, audio, nav-unit glyph, popups and a generic warning, while gauges, telltales, TPMS and EyeSight come from the meter ECU. Every PROOF-OF-DONE item has a row in the master table, and the screenshots I opened match their recorded descriptions.

Watch for: **the repo's `.git` directory disappeared during this review** (confirmed). At 01:05:2x `git status` worked (HEAD `38ac7ea`, with README, LICENSE, `research\` and `tools\` already showing as deleted in the working tree). About 20 s later `.git` was gone and the root directory listed only `.agents`, `emulation`, `local-data` and `reference`. Nothing in this change set does that. A concurrent workstream is the likely cause: a consolidation into `Toyobaru-Wide-Open` copied `hu-dump-2026-12-20` at 01:04. Because of this, "no commits by this task" can no longer be re-checked from git, and the tracked `native_meter.py`/`test_native_meter.py` edits now exist only in the working tree. Lower down: the cluster window does not go black on legitimately black pages (likely), and the user's control-panel Steering Wheel request is still open (deferred to Stage 2).

**Verdict**: APPROVED

## High-level view

The reader fix is a one-guard deletion in `RendererFrames.read()`, so the candidate-slot read now runs on every new generation. Two new unit tests cover the same-slot redraw and the black-slot fallback. The fix was observed live: window sha equalled frame-disk sha on all 19 b0 pages, including the consecutive same-slot pairs the old guard would have frozen.

The staged-runtime probe gained the widened `meter_set`/`meter_fields`/`GR86_METER_EXTRA_PPS` grammar and a `stage_b64` kind. Every value is still matched against a strict `fullmatch` regex before it is put into a single-quoted shell line, so the probe still accepts no free shell text. Staging falls back to printf-octal chunks because this guest has no uudecode, and the host checks the cksum, so a corrupted transfer fails closed.

`cluster-page.ps1` ports the 19 legacy pages unchanged and adds TBT, metadata, popup, warning, mode, dest-variant and vehicle-mock pages, plus `-All`, `-Shot` and `-Next/-Prev`. Two behaviours found during the work are now encoded in the switcher. MIDDraw applies the first copy of a repeated key, and state leaks between pages, so the switcher overrides values in place and adds resets. A failed write now prints a warning.

On the evidence side, the static reader map, the whole-binary displacement scan and the live negative shots agree that vehicle data is not drawn by HU MIDDraw. The switch/MID-navigation finding is a precise [GAP]: the switches travel UART → CANMiddle → MeterCore devctl `0xc0080602`, the 400-byte payload is undecoded, and the emulator has no peer on that channel. The PPS `-Next/-Prev` stand-in was verified with shots. The regression has two runs: r1 was a fresh default boot with renderer noise late in the session, and x2 was clean with 48/49 pages equal to their reference shas.

<details>
<summary>Issues (5)</summary>

1. **Repo `.git` removed mid-review (environment)**: the git metadata and several tracked trees vanished at about 01:05 while this review was running. Stop any concurrent consolidation job and restore `.git` (or re-clone and reapply the working-tree edits) before anyone relies on `git diff`/`git status`. Back up `emulation\linux-hmi\native_meter.py` and `test_native_meter.py` now, because they are the only copy of this task's tracked edits.
2. **Commit check now unverifiable**: HEAD moved `d0a6d22` → `d908b65` → `38ac7ea`, and the evidence attributes both commits to other workstreams. The user should confirm both commits are theirs, which was impossible from git once `.git` was gone.
3. **Cluster window not black on black pages**: by design the window keeps the previously drawn slot when the live slot is black, so `mode-ign-off` and `mode-power-acc` show the compass in the visible window while the evidence records them as black from the frame disk. Note this divergence in the master table, or decide whether the fallback should apply only when the other slot belongs to the same generation.
4. **Page-cycle index advances on failed writes**: `-Next/-Prev` persist the new index before `Set-Page` runs, and `work\page-cycle.json` is not tied to a control dir. After a failed write or a new boot, the stored page no longer matches the screen. Write the index after a successful write, or reset it when the control dir changes.
5. **Steering Wheel control-panel section still open**: the user asked (message 4) for up/down/left/right/select/back in the control panel "once the workflow is done". This stage only delivers the hand-off table (evidence 5.6). Schedule the Stage-2 UI so the request does not get lost.

</details>

<details>
<summary>Details</summary>

### Git state and the vanished repository metadata

My first command (`git log -1; git status; git diff --stat`) returned HEAD `38ac7ea (HEAD -> main) investigate sapconfig MIB gate…`. It also listed working-tree deletions of `.gitattributes`, `.gitignore`, `AGENTS.md`, `LICENSE`, `README.md`, `research\**` and `tools\**`, plus modifications of `native_meter.py` and `test_native_meter.py`, two source-kit files and `wireless-bt-handoff\verdict.json`. The next command failed with `not a git repository`. `Test-Path …\.git` was `False`, and the root directory's mtime was 01:05:31, which was the current time. None of this task's scripts deletes files outside `work\`/`evidence\`, and the integration step had finished writing at 01:05. A concurrent job (likely, not confirmed) is the more plausible cause: the `Toyobaru-Wide-Open` consolidation task has `local-files\hu-dump-2026-12-20` written at 01:04:28. The hu-dump originals under `local-data` are intact (136 files, newest write 2026-12-20 06:16). The source-kit's two modified files are dated 2026-12-20 17:28/18:32, which is before this task started, so this task did not touch them. Both facts are confirmed.

### Reader fix and its black-page behaviour

```
if generation == self.generation: return cached
for candidate in (slot, slot ^ 1):      # now runs on every new generation
    read candidate; if any channel non-zero: break
```

The fallback keeps this pre-existing branch, and the second test now locks it in: when the live slot is black, the window shows the other slot. That fits MIDDraw's "draw once, present the undrawn buffer" behaviour, but it is wrong when the page really is black, such as `met_ign 0` or `powermode_type 1/2`. Evidence 7.3 states that "on the two black mode pages the window keeps the previous drawn slot", so the visible cluster window shows the compass for ignition-off while the frame-disk PNG is black (likely; the cause is the code path above). For 1:1 fidelity, the master table should note this, and Stage 2 could check whether the other slot belongs to an older generation before falling back.

### Probe grammar and guest staging

The widened item regex `[A-Za-z][A-Za-z0-9_]*:(?:n:-?[0-9]+|s:/?[A-Za-z0-9 ._/-]*)` is applied identically to `meter_set` and `GR86_METER_EXTRA_PPS`. It still excludes `'`, `\`, `;` and newline, and the live test rejected `bad'quote:n:1`. `stage_b64` confines paths to `/tmp/[A-Za-z0-9._-]{1,64}`, and its payloads are base64 characters or `\ooo` octal escapes inside single quotes, so no shell metacharacter can reach the guest. The function is still named `readonly_probe_line`, but `meter_set` (pre-existing) and `stage_b64` (new) write to the guest. The writes are limited to `/pps/pps_meter` and `/tmp`, which is within the emulator-only scope, but the name is now misleading. `stage_file.py` retries a failed `oct` chunk as `oct0`. If the first attempt appended before failing, the file would get duplicate bytes, but the final cksum comparison catches that and exits with `STAGE_MISMATCH` (confirmed), so the failure is visible.

### Switcher behaviour

The interrupt 0→N edge rule matches on `interrupt_id:n:1*` at the start of the page string. That covers every popup page, including `warning` (131) and `nav-popup` (132). `-Next/-Prev` write `page-cycle.json` before calling `Set-Page`, and `Set-Page` only warns on a failed write. So a failed write advances the index without changing the screen. The stale file also carries over between boots, which is why the c1 cycle check needed a manual reset to 0 (confirmed in 5.5's "index reset to 0"). The Stage-2 panel will read this file to show the current page, so the mismatch will become visible to users.

### Evidence quality

I opened the TBT/nav shots: `n03`/`x-tbt-stock` show "mi" only, `n08` shows "mi" lower, and `n04` is black. I opened every metadata shot: FM Seeking/Scanning/93.30MHz, AM Seeking, the BT icon, USB "Not Available", the CarPlay icon, the AA chevron, iPod "Not Available" and "AUX Connected". For vehicle and mode pages I opened `c1-g-gauges`, `c1-g-telltales` and `x-vehicle-mock` (all the unchanged compass), `c1-g-interrupt131` (red frame with amber triangle), `c1-m-destveh2` ("FM 93.3") and `c1-m-ign0` (black). I also opened the cycle shots (BT "No Device Connected", "AM"), `x-phone-incoming-blocked`, `x-volume-icon6` (speech bubble), the noisy `r2-audio-usb` and `r-hu-dealer`. Every one matches its evidence row. No task script or log references a `192.168.` address.

</details>

<details>
<summary>File map</summary>

- `emulation\linux-hmi\native_meter.py`: drop the same-slot guard in `RendererFrames.read()`.
- `emulation\linux-hmi\test_native_meter.py`: `RendererFramesTest` (same-slot redraw, black-slot fallback).
- `local-data\emulation\paired-a14\runtime\tools\graphics\probe_qnx_vmvga_emmc_es1370_busproxy_persistent.py`: camelCase/space grammar, `stage_b64` kind.
- `local-data\…\gr86_serial_rpc.py`: `--stage-b64` flag.
- `.agents\tasks\emu-cluster-1to1\cluster-page.ps1`: 49-page switcher with `-All`, `-Shot`, `-Next/-Prev` and a write-failure warning.
- `.agents\tasks\emu-cluster-1to1\work\`: static RE scripts/outputs (`metcore.py`, `readers.py`, `fullscan.py`, `metrecv.py`, JSON maps), `stage_file.py`, `navgen.py` + nav PNGs, run logs.
- `.agents\tasks\emu-cluster-1to1\evidence.md` + `evidence\*.png` (191 shots), `plan.md`, `task-cluster-1to1\{task,context}.json`, `features\FEAT-001..003.json`.

Full diff: `git -C "D:\Downloads\Kiro WorkSpaces\Toyobaru-Open-Headunit" diff` (unavailable after `.git` disappeared; the staged-runtime diff can be reproduced with `git diff --no-index` against `emulation\paired-a14\source-kit\tools\graphics\`).

</details>
