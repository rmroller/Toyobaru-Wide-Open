# Phase 2 review: meter-panel Steering Wheel controls

Verdict: APPROVED (no blockers).

## Evidence checked
- `git status`/`git diff`: every Phase 2 file is untracked, so `git diff` is empty. I reviewed the files directly. Nothing was committed.
- `local-files\local-data\emulation\paired-a14\runtime\tools\graphics\A14Panel.cs` is the copy `a14_controls.py` compiles. `SteeringWheel()` adds a caption, the on-screen stand-in note "Emulator stand-in: cycles cluster pages over PPS, not the real switch protocol.", and six buttons: Back/Up, Left/Select/Right, Down. A status line follows. Up/Left run `-Prev`, Down/Right run `-Next`, Select runs `volume` (interrupt 130) and Back runs `clear` (interrupt 0). This matches the brief's fallback mapping. Only one job runs at a time (the `wheelJob` guard, with the buttons disabled until `WheelDone()`). The `ControlDir` argument is quoted, so the workspace path with spaces works. The relative `ClusterPage` path goes up 5 levels from `runtime` (the CWD that `Main` relies on for `tmp`) and resolves to the repo root `.agents\tasks\emu-cluster-1to1\cluster-page.ps1`. The source-kit copy has the same SHA-256 (`817A67FA…`).
- `cluster-page.ps1`: the only change is the optional `-ControlDir`. The default newest-session selection is unchanged, and `-Next`/`-Prev`/`clear`/`volume` already existed.
- Fallback justification: the evidence cites `emu-cluster-1to1\evidence.md` 5.5/5.6 and the 2026-12-21 capture (UART→CANMiddle→MeterCore devctl, undecoded). It also notes that off-table ids 1-4 are HU→meter settings, not navigation. The stand-in label appears in the UI and in `evidence.md`.
- Build: `p2-build.txt` rc=0. The launcher rebuilt a 20,480 B exe in `qnx-linux-vmvga.bnpi5xt3`, the same size as `p2-build`.
- Screenshots opened:
  - `p2-boot-GR86-Controls.png` (373×901) is one plain separate box. The whole Steering Wheel section is visible with no clipping.
  - `p2-before-GR86-Digital-Cluster.png` shows CarPlay "No Device Connected". After Down, `p2-after-down-GR86-Digital-Cluster.png` shows the compass page.
  - `p2-press-seq.txt` records all six presses with status lines, `page-cycle.json` values and frame hashes that match the expected pages.
- The old `Toyobaru-Open-Headunit` folder has no files modified during this phase.

## Non-blocking observation
`cluster-page.ps1` only warns on a failed `--meter-set`, so the panel's "failed (rc N)" status may not appear for an RPC failure. The page index is also advanced before the write. Both behaviors existed before this phase.
