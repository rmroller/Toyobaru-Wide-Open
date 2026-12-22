# Linux HMI bench results

These observations cover TG1CMM160-980 in QEMU. Bench-supplied vehicle status, simulated radios and guest storage account for some differences from the production unit. The [service inventory](inventory.md) records sampled units, HMI views and QNX components.

## Verification from the reorganized copy

On December 19, 2026, the relocated bench booted from its copied backing image. The stock compositor matched the 800 × 480 firmware reference pixel-for-pixel. A separate factory HMI inventory run captured the Home grid and reported IVI surface 4097. The capture is in `local-data/emulation/linux-hmi/bench/inventory-q0jvhii6/inventory.tgz`.

## Repairs verified on the guest

| Reproduced behavior | Change and verification |
|---|---|
| Switching to FM left USB audio playing after FM appeared. | FM now releases the USB decoder. The guest reported no active decoder on FM, then opened the same track at its retained position when Play was pressed in USB. The host WAV contained the selected 660 Hz tone. |
| Waking the screen always unmuted the mixer. | The faceplate reads the mixer before switching off. Wake restored both the originally muted and originally unmuted states. Both halves of the factory surface went black while the side controls remained visible. |
| The interactive serial shell held up shutdown until systemd killed the bench service after 90 seconds. | The bench service now sends a terminal hangup on shutdown. Two cold shutdowns completed without that timeout. A ten-second faceplate Power hold produced a different boot ID and returned to Home. |

USB source-switch results (local evidence `local-data/emulation/linux-hmi/observations/function-checks-q0z5b81a/audio-fixed/results.jsonl`) · Power and reboot results (local evidence `local-data/emulation/linux-hmi/observations/function-checks-q0z5b81a/panel-fixed/results.jsonl`) · Shutdown before the fix (local evidence `local-data/emulation/linux-hmi/observations/function-checks-q0z5b81a/cold-1.log`) · Shutdown after the fix (local evidence `local-data/emulation/linux-hmi/observations/function-checks-q0z5b81a/fixed-cold-2.log`)

## Functional coverage

| Function | Observed result |
|---|---|
| Build, desktop-shell display test and verification | Built from the supplied kernel, root filesystem and display archive. The stock shared-memory client drew its 250 × 250 test pattern. All 800 × 480 pixels of the verified desktop background matched the firmware asset. The separate graphical `--display-test` launch also showed the expected background. |
| Factory boot, geometry and input | Compact and full-surface runs reached the four-column Home screen with three vCPUs and 1536 MiB. The guest inventory reported surface 4097 on layer 3 with 1600 × 480 source and destination rectangles. Touch navigation, drag scrolling, right-click Home and the separate side controls worked. |
| Home, Phone, Apps, Maintenance and Add Shortcut | Radio and Media opened their respective sources. Phone showed its initialization dialog and returned Home with no paired device. Apps showed unavailable connected services. Add Shortcut opened and closed with its categories disabled. Maintenance returned Home without a vehicle-data page. |
| Settings and sound | General scrolled, opened the Display submenu and restored the settled scroll position after leaving and reopening Settings. Holding Tune opened Sound Customization. |
| Radio and faceplate knobs | FM Tune advanced from 87.9 to 88.1 MHz, reversed to 87.9, and advanced again by mouse wheel. Volume buttons and wheel moved both mixer channels between 94% and 89%. Short Power push toggled mute in both channels. |
| Dealership and Factory Mode | Both shortcuts worked. Holding both Seek buttons and pressing Tune six times also opened Dealership Mode. System Information opened Product Information and Version Information. The fixture supplied no product or version values on those pages. Factory Mode opened Vehicle Signal, Camera Setting and Audio Check. |
| USB playback | Browse listed `A440.WAV`, `B660.WAV` and `TONE.WAV` on the read-only disk. Select, play, pause and resume were checked against the guest player state and host recording. Faceplate and touchscreen Previous/Next changed tracks. A held Seek moved the paused track to 0:10 and back to 0:01. Repeat and Shuffle published their selected states on screen. |
| USB removal and reinsertion | Removed the drive while the guest was playing `B660.WAV`. The decoder exited and the player displayed “No Device Connected.” Reinsertion restored the player and its three-song list. Switching from FM back to USB, pausing a resumed track and pressing Next also changed tracks correctly. |
| Headless boot and persistent disks | Wrote a distinct test token to `/data`, `/pdm` and `/log`, powered down, then verified the token on all three disks in a new QEMU process. |

Desktop capture (local evidence `local-data/emulation/linux-hmi/observations/function-checks-q0z5b81a/desktop-mode.png`) · Factory inventory (local evidence `local-data/emulation/linux-hmi/observations/function-checks-q0z5b81a/clean-build/inventory-38jux2ny/inventory.tgz`) · Home and Settings results (local evidence `local-data/emulation/linux-hmi/observations/function-checks-q0z5b81a/menus/results.jsonl`) · Radio and service-menu screens (local evidence `local-data/emulation/linux-hmi/observations/function-checks-q0z5b81a/features-fixed/results.jsonl`) · USB transport and hot-plug results (local evidence `local-data/emulation/linux-hmi/observations/function-checks-q0z5b81a/transport/results.jsonl`) · Cold-boot serial log (local evidence `local-data/emulation/linux-hmi/observations/function-checks-q0z5b81a/fixed-cold-2.log`)

Seven host regression tests also passed. They cover audio-device release, retained track position, pause, end-of-track repeat behavior, shuffle membership, seek bounds, mute restoration and mixer-read failure. The QEMU display captures exercise the emulated input and framebuffer. Host window-manager gestures and audio latency were outside this run.

## Hardware and service gaps

The inventory listed **184 service unit files**. Its runtime snapshot had **45 active, 19 inactive and seven failed** services. The failed units were `audio-setup-virtio`, `bus_proxy`, `dwc3-setup`, `heartbeat_load`, `jhi-dal-vm-reset`, `kdump` and `usb-setup`. The exercised USB audio and storage paths used QEMU devices. Their successful tests do not establish that the corresponding factory hardware services work.

RF reception, Bluetooth pairing, live CarPlay or Android Auto, camera video, vehicle signals and physical speaker routing require inputs absent from this run. The camera and audio diagnostic tabs were tested for navigation. Actual camera, speaker and vehicle measurements remain unverified. Short Tune push displays an acknowledgement. AM reception and tuning were not demonstrated.

## General settings and persistence

The first General page applied the stock US driving restriction while the bench lacked a valid parked-vehicle report. In one disposable boot, publishing parked enabled Clock, Wi-Fi and Reminder. Publishing moving greyed the rows again and the Clock tap stayed on General. Restoring parked reopened the controls. The bench now supplies a parked status and ignition on through the factory vehicle-information service. Parked (local evidence `local-data/emulation/linux-hmi/observations/settings-checks-07b78c98/radios-baseline/top-parked.png`) · Moving (local evidence `local-data/emulation/linux-hmi/observations/settings-checks-07b78c98/radios-baseline/top-moving.png`) · Clock tap while moving (local evidence `local-data/emulation/linux-hmi/observations/settings-checks-07b78c98/radios-baseline/top-moving-tap.png`)

Clock and Reminder also need separate native service replies to draw and save their settings. The tests selected 24-hour format, changed a minute in Manual, switched on all three reminders, and switched Wi-Fi on and off. After a guest reboot, the factory Clock and Reminder screens restored their selections and Wi-Fi restored its power preference. Manual clock (local evidence `local-data/emulation/linux-hmi/observations/settings-checks-07b78c98/radios-final/minute-edited.png`) · Clock after reboot (local evidence `local-data/emulation/linux-hmi/observations/settings-checks-07b78c98/radios-final/cold-clock-format.png`) · Reminders after reboot (local evidence `local-data/emulation/linux-hmi/observations/settings-checks-07b78c98/radios-final/cold-reminder-switches.png`) · Wi-Fi after reboot (local evidence `local-data/emulation/linux-hmi/observations/settings-checks-07b78c98/radios-final/cold-wifi-switch.png`)

The stock settings daemon and the emulator both register maintenance services. On a boot where the emulator started first, the factory HMI logged the Reminder tap but kept displaying General. Restarting the emulator provider after the stock service restored the page and all three setters on that same boot. Startup now orders the stock settings service before the emulator provider and waits for the display runtime. The ordered fixture restored all three switches after reboot. Rebooted Reminder page (local evidence `local-data/emulation/linux-hmi/observations/settings-checks-07b78c98/radios-ordered/cold-reminders.png`) Reminder after reordering (local evidence `local-data/emulation/linux-hmi/observations/settings-checks-07b78c98/radios-delivery/reminder-after-service-order.png`) · Three saved switches (local evidence `local-data/emulation/linux-hmi/observations/settings-checks-07b78c98/radios-delivery/reminders-on.png`)

Language needs a catalog and an active language. The firmware offered English, French and Spanish, saved the French selection and rendered Home in French. Language catalog (local evidence `local-data/emulation/linux-hmi/observations/settings-checks-07b78c98/radios-complete/language-menu.png`) · French Home (local evidence `local-data/emulation/linux-hmi/observations/settings-checks-07b78c98/radios-complete/language-applied.png`)

The GR86 Meter Screen needs ignition, cluster availability and a valid current setting. Starting with the indicator off leaves RPM and Buzzer grey, as the stock screen intends. Enabling the indicator exposed both controls. The test switched the buzzer on and raised the threshold from 6,000 to 6,100 rpm. The bench supplies a synthetic range of 2,000 to 7,400 rpm. Indicator off (local evidence `local-data/emulation/linux-hmi/observations/settings-checks-07b78c98/radios-delivery/rev-controls.png`) · Indicator and buzzer on (local evidence `local-data/emulation/linux-hmi/observations/settings-checks-07b78c98/radios-delivery/rev-enabled.png`) · Saved 6,100 rpm (local evidence `local-data/emulation/linux-hmi/observations/settings-checks-07b78c98/radios-delivery/rev-6100.png`)

Settings Wi-Fi simulates the client power response and an empty external network list. The companion AP and virtual Bluetooth controller provide a separate transport test. The bench does not synchronize the clock with a paired phone or control a physical instrument cluster.

With the parked status available, the Home Maintenance tile opens its factory dashboard with engine oil, tires, oil filter and maintenance schedule. Maintenance dashboard (local evidence `local-data/emulation/linux-hmi/observations/settings-checks-07b78c98/radios-delivery/maintenance-settled.png`)

The Windows shortcut booted the factory Home screen with both virtual radios. An initial shortcut run returned to Home during navigation. On the repeat, the first tap opened Reminder, closing it returned to General, and a later read of the guest framebuffer still matched the captured General page. Shortcut General (local evidence `local-data/emulation/linux-hmi/observations/settings-checks-07b78c98/shortcut-general.png`) · Shortcut Reminder (local evidence `local-data/emulation/linux-hmi/observations/settings-checks-07b78c98/shortcut-reminder.png`) · Launch timings (local evidence `local-data/emulation/linux-hmi/observations/settings-checks-07b78c98/shortcut.log`)

## Graphics performance and virtual radios

Tested TG1CMM160-980 on Windows with QEMU 11.1.0 and WHPX. Both runs used three head-unit vCPUs, 1536 MiB of guest RAM, the same USB media image and the compact factory display. Each measurement ran from release of an emulated USB tablet tap until the rendered HMI region matched the reference screenshot. It includes screenshot polling time.

| Page | Earlier median | Updated median with radios | Earlier first open | Updated first open |
| --- | ---: | ---: | ---: | ---: |
| Apps | 3.06 s | 1.53 s | 5.79 s | 3.24 s |
| FM Radio | 3.65 s | 1.95 s | 6.27 s | 3.70 s |
| USB Media | 2.66 s | 2.05 s | 5.00 s | 2.88 s |
| Return to Home | 1.72 s | 0.97 s | | |

Each configuration had one first open and two repeat opens per destination, plus nine returns to Home. The earlier configuration used softpipe. The updated configuration used two llvmpipe threads for Weston and retained softpipe for AIRPlayer. Earlier measurements (local evidence `local-data/emulation/linux-hmi/observations/radio-performance-c9eb4dda/baseline/results.jsonl`) · Updated measurements (local evidence `local-data/emulation/linux-hmi/observations/radio-performance-c9eb4dda/radios-verified/results.jsonl`)

The companion logged association with `GR86-Bench` at 2437 MHz. The head unit's stock DHCP server issued `10.0.0.3` to the station, and the firmware guest received ping replies. The firmware guest read the Bluetooth controller version on `ttyS1` and resolved `GR86 Bench Phone` through a Bluetooth inquiry and remote-name request. Both checks passed twice. Companion log (local evidence `local-data/emulation/linux-hmi/observations/radio-performance-c9eb4dda/radios-verified/companion.log`) · Guest results (local evidence `local-data/emulation/linux-hmi/observations/radio-performance-c9eb4dda/radios-verified/results.jsonl`)

The stock Phone screen displayed “Phone is initializing…” and returned to Home. Pairing through the HMI, hands-free calls, Bluetooth audio and wireless CarPlay are unverified. The bench uses a private simulated Wi-Fi medium and a BlueZ controller. The physical log identifies UniFi SDIO Wi-Fi and HCI UART. The AP channel, security settings, gateway and lease pool come from the factory firmware templates. Phone screen (local evidence `local-data/emulation/linux-hmi/observations/radio-performance-c9eb4dda/radios-verified/phone-initializing.png`) · Return to Home (local evidence `local-data/emulation/linux-hmi/observations/radio-performance-c9eb4dda/radios-verified/stock-phone-return.png`)

The host's seven audio-control tests passed. The display verifier booted systemd and the service bus, exercised a shared-memory client and matched all 800 × 480 pixels of the stock diagnostic background. Display verification (local evidence `local-data/emulation/linux-hmi/bench/verify-re11swdw/boot.log`)
