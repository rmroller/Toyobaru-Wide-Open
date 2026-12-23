# Stage 2 (center-display apps): independent review of convergence iteration 2

Reviewer: independent read-only reviewer (workflow wf_66a75a8530d9973c), 2026-12-22. I did not launch the emulator, edit code or commit. I read the files and opened the screenshots named below myself.

## Verdict: APPROVED (with non-blocking notes)

All 7 `phase3-review.md` findings are resolved in the delivered state. Findings 1, 2, 3 and 6 are shown with opened screenshots and guest logs. Findings 4 and 5 are resolved in code but were not exercised live. The review allowed "or document" for both, and the restriction is documented, so neither blocks. Finding 7 is a labelling fix, and the corrected table rows are present. The fixer-written `verdict.json` is accurate in substance. It slightly overstates two points (see the notes on findings 2 and 4).

No finding is only asserted and unbacked to the point of blocking. Items that are backed by code inspection only: finding 5 (the failure path was never forced) and finding 4 (the stale-source case could not be reproduced on the emulator).

Check levels used below: **[compositor]** = QEMU/A14 screenshot opened, **[meter]** = cluster window frame, **[guest]** = guest log or command output, **[static]** = code read on the host.

## Per-finding results

| # | Finding | Result | Evidence I checked |
|---|---|---|---|
| 1 | Unopened "session time" screens | **PASS** | See 1 below |
| 2 | Audio Settings cause | **PASS** (cause = not the mock is proven; "amp/DSP" is inference) | See 2 |
| 3 | Repeat/Shuffle 0x4b8/0x4e8 | **PASS** | See 3 |
| 4 | Stale `source` key routing | **PASS (static only)** | See 4 |
| 5 | Failed start restores stopped units | **PASS (static only)** | See 5 |
| 6 | TAP guard on destructive screens | **PASS** | See 6 |
| 7 | Maintenance tire-frame labels | **PASS** | See 7 |

### 1. Unopened screens [compositor, guest]
Opened by me:
- `screens\p3c2-m3.png`: Language modal (English selected, Français, Español) and the General list with Language / Home Screen Shortcuts / Birthday List / Anniversary List. The `p3c2-bday` tile in this sheet and every tile in `p3c2-m4.png` show the System Information popup instead. These are the collision frames from the parallel p5 agent, and the fixer redid them afterwards (below).
- `screens\p3c2-m6.png`: Birthday List ("No Current Birthdays", Add), Shortcuts toggle on (cyan) and back off.
- `screens\p3c2-m7.png`: Anniversary List ("No Current Anniversaries", Add).
- `screens\p3c2-m8.png`: Settings Phone tab (Manage Devices, Phonebook/Recent Calls, Message, Change Device Name, Apple CarPlay), Manage Devices ("No registered devices available"), Phonebook/Recent Calls (rows dimmed).
- `screens\p3c2-m10.png`: Change Device Name keyboard (0/16, then the stray-space 1/16 the evidence reports, then back).
- `screens\p3c2-m12.png`: Android Auto settings, Radio tab (FM/AM/SiriusXM), FM Settings (HD Radio, Saved Bookmarks).
- `screens\p3c2-m16.png`, `p3c2-m17.png`: Media Browse > Songs list (Redline Sunset, Hairpin, Coastal Highway, Long Way Home, Neon Rain) and song select to Coastal Highway / Nora Vale / Open Road. `work\p3c2-log.txt` has `media request select (5, 4)` followed by `media track 4 Coastal Highway`.
- `screens\p3c2-m19.png`: Registered Wi-Fi tap. The screen stays on Wi-Fi Settings, and the log has `wifi request saved 0x11000001 [1]`. This is reclassified as a **mock fixture** gap (no saved-network fixture), not a hardware gap. It is filed in the per-app list (evidence.md line 367/487), not the hardware list. That is honest, but it is fixable in software (see recommendations).
- Seek/Scan: `screens\p3c2-scan-QEMU-...png` shows the FM main screen (104.1 COUNTRY, Scan/Replay/Station List/HD Radio OFF, presets 100.9/103.3/104.1/SXM). The scan sequence is in the handover. The reclassification "Scan is a mode of the FM main screen, no separate screen" is backed by evidence.

None of the reclassified items cites "ran out of time". Not every one of the "6 Phone-tab rows" frames was checked individually. I opened m8, m10 and m12, which cover 5 rows plus Android Auto.

### 2. Audio Settings [compositor, guest]
- `screens\p3c2-audio-QEMU-...png` (boot 8, 11:56): an empty "Audio Settings" panel with a red X. `work\p3c2-mock-nr8.txt` shows features `director,radio,media` only, `OWNER_STOPPED` for radio and media, and no audioapp, so stock `audioapp_ps` was running.
- `screens\p3c2-n-audio-QEMU-...png` (boot 9, 12:05): the same empty panel. Boot 9 started fresh at 07:00:45 (`work\p5-boot-9.txt`), and the first mock on boot 9 is `work\p3c2-mock-9.txt` at 07:22:59. The mock lives in guest tmpfs, so the 07:06 shot was taken with **no mock at all**. `work\p3c2-status.txt` confirms `navigation state: audio-settings` at 07:06:27.
- The audioapp mock is therefore proven not to be the cause.
- The "amplifier/DSP, hardware" cause is an **inference**. `work\p5-sound-probe*.txt` shows stock `soundsetting_ps` running and serving `SoundSettingSvcService` with `AmpConnectStatus`, `FunctionAvailableStatus` and similar properties. No probe read those values, so "absent amp" is plausible but unmeasured. evidence.md states it without an [I] tag. This is a non-blocking doc nit.

### 3. Repeat/Shuffle [static, guest, compositor]
- `headunit-emu\paired-a14\stage2-mocks\guest\mock_media.py` lines 78-79: `listen_setting` is registered for `(0x4b8, "14_SetRepeatMode")` and `(0x4e8, "14_SetRandomMode")` with `Getmode`. Lines 141-143 (`publish_settings`) publish 0x7b8/0x7d0. Lines 145-153 (`set_order`/`step`) implement the Turbo play order. Line 277 replays the current track when Repeat is 1.
- `work\p3c2-log.txt`: `Repeat (2,)`, `Repeat (1,)`, `Random (1,)`, then NEXT gives `track 5 Long Way Home`. Later `Repeat (0,)` and `Random (0,)` follow.
- `screens\p3c2-m15.png`: the Repeat button goes cyan, then Repeat and Shuffle are both cyan. `p3c2-m16.png`: NEXT goes to Long Way Home. `p3c2-m17.png`: both buttons return to white, and the play time advances from 0:07 to 0:27.

### 4. Stale source [static]
- `guest\a14_mock.py` lines 230-239: after each loop iteration, `media.ui_seen` routes keys to USB and `radio.ui_seen` routes them to FM/AM from `radio.current`, and the change is logged as `SOURCE ... from stock UI`. `mock_media.py:118-120` (`ui_request`) and `mock_radio.py:67-68, 84-86` set the flags.
- Not exercised live. The evidence states, and the m14 sheet backs, that stock source tabs do not switch source on this emulator, so the stale case cannot be reproduced. No `SOURCE` line appears in `p3c2-log.txt`.
- Small inaccuracy: evidence.md item 4 says the "Repeat/Random/select" requests reach the flag paths. Repeat and Random go through `listen_setting`, which appends events directly and does **not** set `ui_seen`. Only transport, browse and select requests set it. Routing is unaffected.

### 5. Failed start restore [static]
- `Start-Stage2Mocks.ps1` last lines: `try { Invoke-Guest 'start' $setup 150 } catch { Invoke-Guest 'restore' $stopOld; throw }`. `$stopOld` kills the mock pid and restarts every unit in `stopped-units`. Owners are only stopped inside the `start` script, so the earlier `prep`/`push` failures leave nothing stopped. The logic is correct.
- The failure path was not forced live, as the evidence itself states. Edge case: if `restore` also throws, PowerShell reports the restore error and the original start error is lost. This is non-blocking.

### 6. TAP guard [static, compositor]
- Both `a14_controls.py` copies, line 86: `TAP_REFUSED = {"software-update", "update-initializing", "dealer-settings"}`. Lines 299-301 refuse the tap and write `navigation\tap-refused`. Lines 302-303 keep the 0..799 × 0..479 bound.
- `work\p5-tapguard.txt`: offline `identify()` over saved frames gives refusals on software-update (2 frames) and dealer-settings, and accepts taps elsewhere.
- `screens\p3c2-m1.png`: four Software Update frames are unchanged across the collision taps (Auto Check off, nothing confirmed).
- `Tap.ps1` header documents that Factory Data Reset confirmations are not catalogued and must be identified first. That satisfies the review's "or document" option for uncatalogued screens.

### 7. Maintenance labels [static]
evidence.md line 386 now says the `p3-mnt-m4` frames named tires are a second Engine Oil attempt. Item 7 (line 537) states that Tires, Oil Filter and Schedule are view-only. I did not reopen `p3-mnt-m4`. The handover describes its content in detail (`--/--/----`, then `01/01/----`).

## Regression and hardware gaps

- **Default boot regression [meter, compositor].** `screens\p4-reg-boot-GR86-Digital-Cluster.png` (opened) shows the compass arrow with two heading dashes, which matches the Phase 2 default frame. That regression ran on boot 7 (06:05), **before** the iteration-2 edits. After those edits, boot 9 loaded the p5 `a14_controls.py`, which is compiled at boot. With no mock running, `p3c2-n-home` reached `home` and `p3c2-n-set` reached `general` (`work\p3c2-status.txt`), so the default navigation path still works with the new guard. `A14Panel.cs` is unchanged since 03:51, and `cluster-page.ps1` is unchanged since 02:22, so the Steering Wheel and cluster regression from boot 7 still applies.
- **Radio [compositor]:** `p3c2-scan` shows FM 104.1 COUNTRY with real presets. `p3c-radio` per the evidence shows 100.9 KDFC.
- **Media [compositor]:** the m15-m17 sheets show title, artist, album, track n/8 and advancing time.
- **HOME [compositor]:** `p3c2-final-QEMU-...png` (opened) shows the six-tile Home grid at 12:29 with the Wi-Fi icon. HOME on a default boot without mocks still depends on the [qnx-decompile] seam, and this is documented.
- **Wi-Fi [compositor]:** `screens\p3-set-m10.png` (opened) shows Available Wi-Fi Networks with Hachiroku Garage, Boxer-4 Guest, TrackDay-Paddock and Cafe Redline. `p3c-wifi` shows the toggle ON.
- **Hardware gaps.** Phone and Apps are documented as hardware limits, not failures (evidence.md "Phase 3 FEAT-002"): proc_tel `After=/Wants=` on the hydra/sdio units, no `/sys/class/bluetooth`, and Phone stays at "Phone is initializing". The consolidated list separates the "Hardware-bound" items from the "Per-app" items.
- **Tests [static].** `work\p3c2-checks.txt`: unittest Ran 4 OK, csc rc 0, both `A14Panel.cs` hashes `BCA69EFD…8FE4`, both `a14_controls.py` hashes `44C612D6…28D3`, cluster-page -List 49, and `stage2-mocks/` untracked with no commit.

## Separately flagged

### Phone popup black on the cluster: pre-existing, not a Stage 2 regression
- Before Stage 2, `emu-cluster-1to1\evidence\x-phone.png` (00:51, opened) was already a black frame with only "Unknown" in the middle (`work\x-phone.txt`: nonblack_px 636). `emu-cluster-1to1\evidence.md` lines 183-192 and 215 document two things from Stage 1. First, caller name and number are never drawn ([GAP]). Second, MIDDraw output degraded mid-run into black frames or white bars, and `v2-phone-in-progress` showed "white horizontal bars at the top, nothing else".
- Stage 2 touched nothing on the meter render path. `native_meter.py` was last written 12-21 21:42, and MIDDraw is unchanged. The only `cluster-page.ps1` edits are the Phase 1 path fix and the Phase 2 `-ControlDir` parameter (lines 10 and 92-93), and the phone page definitions on lines 30, 56 and 75-80 are unchanged. The guest mocks run in Linux and do not drive the QNX PPS path (convergence iteration 1 notes the same).
- Limit: no Stage 2 run captured the cluster `phone` page, so the evidence shows the symptom predates Stage 2 but has not re-measured it today. A black popup "before any writes" also matches the Stage 1 note that `met_ign 0` / `powermode_type 2` blanks the cluster (evidence.md lines 266-267) [I].

### Two-agent edits (p5 and p3c2): reconciled cleanly
- `a14_controls.py`: the p5 agent alone wrote both copies at 06:52:48, and they are byte-identical (`44C612D6…`). The p3c2 agent did not edit them and says so ("kept as is").
- `Tap.ps1`: p3c2's hazard comment was replaced by p5's at 06:52:57. One version remains, and it is coherent.
- `A14Panel.cs`: neither agent touched it (03:51 for both copies, identical).
- The guest mock files and `Start-Stage2Mocks.ps1` were edited only by p3c2 (06:38-06:59).
- There are no conflicting duplicates. The live session did collide: interleaved taps broke batch `p3c2-b4` (Software Update and System Information frames in m1/m3/m4), and Change Device Name got a stray space that was deleted unsaved. These were redone afterwards.

## Recommendations (not implemented)
1. Tag the Audio Settings cause as [I]. To confirm it, read `AmpConnectStatus`/`FunctionAvailableStatus` from `SoundSettingSvc` on a default boot.
2. Fix evidence.md iteration-2 item 4: Repeat/Random do not set `ui_seen`.
3. Force one failed start (for example a bad feature fixture) to exercise the `restore` path. Consider preserving the original error if `restore` also fails.
4. Add a saved-network fixture to `mock_wifi.py` so Registered Wi-Fi shows a list. This is a software gap, not a hardware one.
5. Capture the cluster `phone` page once on a fresh boot to re-baseline the black-popup report against `x-phone.png`.
6. Operational: boots 7 and 8 died right after `.py` edits in DEST, when the host python restarted. Do not edit `.py` files during a session, and enforce single-operator ownership to avoid another p5/p3c2-style collision.
