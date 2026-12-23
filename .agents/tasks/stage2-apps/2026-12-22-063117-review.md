# Opt-in guest mocks bring the A14 center-display apps toward 1:1 (Phase 3, Stage 2)

Phase 3 adds an opt-in, per-boot Python mock that is pushed over SSH into the A14 Linux guest at `/tmp/gr86-mock`. It ports the Turbo ctypes services, which apply here because the guest library digests match Turbo's pins. The mock replaces the stock UsRadioSvc, SolidMVSvc, AudioAppsvc, TelApplicationLauncher and ConnectionService (Wi-Fi) servers with fixture-backed ones and drives view modes through a DirectorService client. A marker-gated `MockHome()` fallback in A14Panel.cs works around the panel Home press that the QNX side drops, and a bounded `TAP:x,y` request in `a14_controls.Navigation.observe` covers screens that `TARGETS` does not catalog. Radio, Media, HOME and Settings > Wi-Fi show realistic fake data in the opened screenshots. Phone, Apps, Dealer and Factory stop at hardware-bound [GAP]s that are documented precisely. The regression on a fresh default boot without mocks is intact, there are no Phase 3 commits, and SOURCE is untouched.

Watch for: several items in the consolidated [GAP] list are reachable screens left unopened for "session time", not hardware limits (**confirmed**). The cause given for the empty Settings > Sound > Audio Settings panel (the audioapp mock) is contradicted by evidence from the same feature set, and the follow-up check that FEAT-003 asked for was never run (**confirmed**). The mock also dropped Turbo's Repeat/Shuffle listeners (**confirmed**).

**Verdict**: NEEDS_CHANGES

## High-level view

The mock is opt-in and lives only in guest tmpfs, so the default boot chain does not change. Ownership is decided per feature: `objdump -T` for server-constructor imports, with a `/proc/<pid>/maps` fallback for `proc_tel`, which loads its service libraries with dlopen. The script stops the stock unit and records it in `stopped-units`, and `-Stop` restarts each recorded unit. Convergence iteration 1 verified all six features running together, including phone and wifi sharing `tel.service`.

Radio and Media are the strongest results. The opened screenshots show FM 100.9 KDFC from the Radio tile, a seek to 103.3 KOIT, AM 680, frequency-only station lists, USB now-playing "Midnight Drive / The Boxer Four / Touge Sessions" going from 0:08 to 0:14, and NEXT changing to "Redline Sunset" 2/8. The Radio and Media tiles open only when the `audioapp` feature replaces `audioapp_ps`. The real presets bar comes from `radiopreset_ps` and ignores the mock's preset publish.

HOME works only through the mock's Director client. The stock QNX press is still sent first, and `Send-MockKey.ps1 HOME` follows only when `work\mock-running` exists. A default boot without mocks therefore still has a broken panel Home. This is documented as a [qnx-decompile] seam.

Phone and Apps stop at proc_tel waiting for the absent CSR hydra BT chip. The phone feature only routes PhoneScreenLaunch to `VIEW_MODE_HF`, and `phone.json` is unused. In Settings, Wi-Fi shows the mock networks, while Maintenance values do not persist. Dealer and Factory are view-only sweeps whose Vehicle Signal, camera, mic and amplifier rows depend on the absent V-CPU/CAN link and peripherals. Their source search (`/pps/pps_meter`, DiagService `du`, VehicleInformationService with no server) is specific enough to act on.

Coverage is the gap. The brief asked for "every submenu", but the [GAP] list mixes hardware limits with screens nobody opened. Two claims also need correction or verification before this phase can be called done.

<details>
<summary>Issues (7)</summary>

1. **Unopened screens filed as [GAP]**: Language, Home Screen Shortcuts, Birthday/Anniversary List, the Settings Phone-tab and Radio-tab rows, Registered Wi-Fi Networks, the Radio Seek/Scan screen (fix: close the Station List modal at 723,65 first) and Media song select (DirectPlay) are reachable without hardware. Open and screenshot them, or move them to a separate "not yet exercised" list outside the hardware [GAP] list.
2. **Audio Settings cause unverified**: Settings > Sound > Audio Settings is empty (`p3-set-m16`). The evidence blames the audioapp mock, but `p3-radio-sound` shows full Sound Customization (EQ, Balance/Fader) while the audioapp mock was running (`p3-mock-start5.txt`). Run Audio Settings with mocks `director,radio,media` and no audioapp, then record the real cause. If the mock is the cause, document the trade-off in the Start-Stage2Mocks usage.
3. **Repeat/Shuffle dropped from the Turbo port**: `mock_media.py` publishes Repeat/Random mode but does not listen on SetRepeatMode/SetRandomMode (0x4b8/0x4e8), which Turbo `offline_audio.py` serves. Port the two listeners, or list Repeat/Shuffle as a Media gap.
4. **Stale `source` routes transport keys to the radio**: `a14_mock.py` changes `source` only when the mock itself requests a mode. After a source change in the stock UI (a USB tab tap), NEXT/PREV/SEEK still go to the radio. Update `source` from the SolidMV/radio requests or document the restriction.
5. **Failed start leaves stock services down**: if READY never appears, `Start-Stage2Mocks.ps1` throws after it has stopped radio/solidmv/audioapp/tel, and nothing restarts them until the next start or `-Stop`. Run the `$stopOld` restore on failure.
6. **`TAP:x,y` has no screen guard**: the bounded TAP point overrides every view, including Software Update, Memory Initialization and Factory Data Reset confirmations. Today only operator discipline prevents a destructive tap. Refuse TAP on the `software-update`, `update-initializing` and dealer-settings views, or document the hazard in Tap.ps1.
7. **Maintenance evidence is thinner than the table suggests**: only Engine Oil had value changes. Tires, Oil Filter and Schedule were opened view-only. The frames named `p3-mnt-tires`, `p3-mnt-tires-u3` and `p3-mnt-tires-set` in `p3-mnt-m4` actually show the Engine Oil editor. Fix the labels, and add one change-and-reopen per remaining editor or state that they are view-only.

</details>

<details><summary>Details</summary>

### Mock lifecycle and the ownership rule

```
host: Start-Stage2Mocks.ps1 ──guest_ssh.py (script on stdin)──> guest
  prep: tmpfs /tmp/gr86-mock (exec), restore old stopped-units
  push: guest\*.py, *.json, service-listener.so
  owners: objdump -T | /proc/pid/maps  →  systemctl stop <unit>  →  stopped-units
  launch.py (env of audioapp_ps/ipod_ps) → a14_mock.py → READY
host marker work\mock-running  ←── read by A14Panel.cs MockHome()
```

Stopping and restoring is symmetric only on the success path (**confirmed**). The `$stopOld` restore runs in prep and on `-Stop`. When the READY poll fails, `Invoke-Guest 'start'` throws with the owners already stopped and the mock possibly half-registered, and no handler restarts them. The next start recovers, because prep restores them, but a failed run leaves Radio/Media/Phone dead in the meantime. The marker logic is fail-safe. It is deleted before every start, and a stale marker only produces a `MOCK_NOT_RUNNING` exit 3.

### Radio and Media fixtures

The opened screenshots show realistic data throughout. FM 100.9 KDFC is on the Radio tile, with the stock presets bar (100.9/103.3/104.1 FM, SXM Holly/Hits 1/Lithium). The Station List shows 88.5/89.3/91.1/93.7. The USB track advances from 0:08 to 0:14 with the remaining time going from -3:26 to -3:20, and NEXT gives Redline Sunset 2/8 at -2:59. The Station List rows show only frequencies, although `publish_list` fills `_StationListInfo.name` with the PS name. The name probably needs another field or the RDS ProgramService path, and it is already filed as a [GAP].

Key routing in `a14_mock.py` depends on a `source` variable (**confirmed**, lines in the `while True` loop). The variable changes only after a successful mock `request_mode` for a `VIEW_MODE_AUDIO_*` mode. If the source is switched in the stock UI, for example with a USB tab tap or a Media tile tap without the audioapp feature, `source` stays FM. `Radio.key` then consumes NEXT/PREV/SEEKUP/SEEKDOWN before `Media.key` sees them.

`mock_media.py` dropped Turbo's `SetRepeatMode`/`SetRandomMode` listeners (0x4b8/0x4e8) (**confirmed** by comparing with Turbo `offline_audio.py` lines 141-142). The Repeat and Shuffle buttons render enabled in `p3-media-play`, but nothing serves them. The consolidated list does not mention this.

### Audio Settings attribution

FEAT-003 records Settings > Sound > Audio Settings as an empty panel (`p3-set-m16`, opened: an "Audio Settings" title, a close X and no rows) and attributes it to the tile-only AudioAppsvc mock. That attribution is unproven (**confirmed** contradiction). `p3-radio-sound` (opened: Sound Customization with Equalizer and Balance/Fader tabs and Bass/Mid/Treble centered) was taken at 04:09, while `p3-mock-start5.txt` shows `OWNER_STOPPED audioapp`. Common sound settings therefore render while the audioapp mock is running. FEAT-003 itself said the next FEAT should test without audioapp, but neither FEAT-004 nor convergence iteration 1 ran that check. Until someone does, the evidence cannot say whether the mock causes a regression in a stock screen.

### Coverage vs. the [GAP] list

The brief asks for a precise [GAP] list for hardware-bound limits. The hardware section names the missing peer and the screen for each limit. The per-app section also files untested, reachable UI under [GAP] with "session time" as the reason (**confirmed**). That covers Language, Shortcuts, Birthday/Anniversary lists, the Phone and Radio settings tabs, Registered Wi-Fi Networks, Seek/Scan (the cause and the fix are already known) and song select. None of these needs hardware, and plan items 3, 4 and 7 asked for them explicitly.

### Panel input paths

The `TAP:` branch is bounded to 0..799 × 0..479 and reachable only from the local inbox, but it overrides the view-specific safety handling: a raw TAP on the Software Update or Memory Initialization screens is accepted (**likely** hazard). The coders avoided those taps on purpose. The code does not prevent them.

### Regression and repo hygiene

Opened frames: `p4-reg-boot` cluster shows the compass arrow with two heading dashes (default page), and `p4-reg-cluster-sheet` runs FM1 93.30MHz → No Device Connected → compass → volume 13 popup → compass → No Device Connected → compass → No Device Connected, matching the recorded press table. Both A14Panel.cs copies hash `BCA69EFD…8FE4` and both a14_controls.py copies `234C03DC…3C19`. The commits after 02:00 (`1a0abdf` through `e34e49c`) touch only qnx-re, wireless-carplay-fw-rewrite, root-ssh and docs. No stage2 path is tracked. The newest file in `Toyobaru-Open-Headunit` is from 01:44. In `hu-dump-2026-12-20`, the newest write is `vdi.img` at 02:38 (creation time 02:38:21, during migration). Both predate the Phase 3 FEATs, which started after 02:45.

</details>

<details>
<summary>File map</summary>

- `headunit-emu\paired-a14\stage2-mocks\Start-Stage2Mocks.ps1`: push, ownership stop/restore, launch, READY poll, marker.
- `Send-MockKey.ps1`: one validated datagram to `/tmp/gr86-mock/ctl`.
- `Tap.ps1`: `TAP:x,y` into the newest ready session's navigation inbox.
- `guest_ssh.py`: SSH/SCP to 127.0.0.1:5657, script on stdin.
- `guest\a14_mock.py`: Service/Listeners/Strings port, Director client, AudioApp tile menu, key loop.
- `guest\mock_radio.py`, `mock_media.py`, `mock_phone.py`, `mock_wifi.py`: per-service servers.
- `guest\launch.py`, `make_media.py`: detached start with HMI env; tmpfs WAV generation.
- `guest\stations.json`, `media.json`, `phone.json` (unused), `wifi.json`: fixtures.
- runtime and source-kit `tools\graphics\A14Panel.cs`: `MockHome()` marker-gated fallback.
- runtime and source-kit `tools\graphics\a14_controls.py`: `TAP:` request, `SUBMENU_TITLES`, Settings/Maintenance/Dealer/Factory targets.
- Files are untracked, so there is no git diff. Evidence: `.agents\tasks\stage2-apps\evidence.md` "## Phase 3" and the FEAT-001..004 findings.

</details>
