# US v14 Linux firmware VM

## Original QNX digital cluster

The `cluster` command launches the portable TG1CMM A14 QNX and Windows Linux pair. The head unit and meter use that pair's staged images and vehicle services. The factory `MIDDraw` supplies the meter pixels. The Windows meter window samples the package's 480 × 272 VMVGA head 2 about eight times per second. It starts capture during QNX boot and displays complete frames of that size. The window title identifies a black QNX frame. The display transport stays inside the private container and its session directory.

The Windows launcher defaults to `local-data/emulation/paired-a14/runtime` in this repository. The paired bench guide covers the shortcut, offline Podman image, clean source kit, SDK references and integration patch. [Paired A14 setup](../paired-a14/README.md)

Build the two QEMU runtimes and the `panel` or `projection` profile using the kit's `qemu/README.md` and `images/README.md`. In the Ubuntu 22.04 WSL distro named `Ubuntu`, install Podman and set `export GR86_CONTAINER_ENGINE=podman` for the build. Use `podman pull docker.io/cerroy/qnx700:1.0` and pass `--sdk-image docker.io/cerroy/qnx700:1.0` to the image builder. This is the QNX 7.0 SDK base named by the supplied Dockerfile. Run the builds as the same Ubuntu user the cluster launcher uses, so Podman can find the staged images.

From `emulation/linux-hmi`, using the Python 3.12 interpreter:

```powershell
python firmware_vm.py cluster --check
python firmware_vm.py cluster
```

Use `--package` to select another prepared extraction. The cluster launcher selects the panel profile when available and otherwise uses the projection profile. The existing `run <vm>` command opens the original standalone Linux emulator.

[V] This bench boots the TG1CMM160-980 kernel and ext4 root filesystem from the Toyota GR86 update. The default window shows the factory caution screen, followed by Director's home menu. Stock AIRPlayer renders through the firmware's Weston 2 IVI shell. Alpine provides Xvfb and Weston 11's X11 backend inside the guest.

## Build

Use Python 3.11 or later and QEMU with `qemu-img` and `qemu-system-x86_64`. The launcher finds QEMU on PATH or in the standard Windows Program Files installation. Install Pillow in the Python environment used for verification.

Supply the carved factory `NAVIHVOS/bzImage`, `NAVILRFS/Linux_rfs.img` and the x86-64 display runtime archive. The first factory launch downloads the checksum-pinned Debian libraries listed in `mesa-packages.json`. For offline setup, populate `<bench>/mesa-cache` with the listed packages or pass `run --mesa-cache <directory>`. To create the Alpine display runtime with Docker Buildx, run this from `emulation/linux-hmi`.

```sh
docker buildx build --platform linux/amd64 -f Dockerfile.display --output type=local,dest=display-runtime .
```

Build into a new directory outside the repository. The overlay references the original raw image by its absolute path. Keep the backing image and kernel at their recorded locations. The input paths and SHA-256 digests are in `inputs.json`.

```sh
python firmware_vm.py build /path/to/bench --kernel /path/to/NAVIHVOS/bzImage --rootfs /path/to/NAVILRFS/Linux_rfs.img --display-runtime display-runtime/weston-runtime.tar.gz
python firmware_vm.py verify /path/to/bench
python firmware_vm.py run /path/to/bench
```

## Run in a window

On Windows the launcher uses QEMU's SDL display.

[V] `run` opens **GR86 Head Unit** and keeps the serial shell in the launching terminal. The host cursor stays visible over the guest display. Left-click to tap, drag to scroll, and right-click for Home. The stock AIRPlayer service runs `Director20FHI-app.xml` as `ivilinux`. The IVI shell routes all 1600 × 480 pixels of surface 4097 to screen 0 through layer 3, matching the physical unit’s Weston log. The compact window shows the left 800 × 480 beside the controls. Use `run --full-surface` to see both halves beside the same controls. The guest polls the framebuffer for changes up to 30 times per second.

The window includes a 240-pixel side panel with Home, Phone, Apps, Radio, both Seek switches and both rotary knobs. Use the minus and plus buttons or the mouse wheel to turn a knob. A short Power push toggles mute. Hold Power for one second to turn the audio and screen off. Push it again to wake the screen and restore the previous mute setting. A ten-second hold requests a guest restart. Hold Tune to open sound settings. In USB playback, a short Seek press changes tracks and a held press moves within the track.

**Dealer menu** and **Factory menu** open the respective stock HMI views. To reproduce the dealer button sequence with a mouse, right-click each Seek button to hold it, then click Tune **Push** six times. Right-click a held switch again to release it. The shortcuts select screens in the offline HMI. Vehicle signals and diagnostic operations still depend on their respective services.

[V] A guest-local service supplies the offline vehicle profile, reports IVI layer visibility, restores the default modes and publishes the built-in shortcut catalog through the US v14 native service libraries. The fixture uses grade 2, destination 1 and car type 8, the values reported independently by the physical GR86’s HMI and projection services. Director selects its four-column home layout for this car type. The image is the USB version 14 build `TG1CMM160-980`. The car displayed Toyota’s OTA version 14 build `TG1CMM160-770`.

[V] The home screen shows Radio, Media, Phone, Apps, Settings, Maintenance and Add Shortcut. Radio opens the FM view and Media opens the USB source. These are the default sources chosen for the bench. Apps opens with Travel Link, Apple CarPlay and Android Auto unavailable in the offline VM. Settings opens its General page and Display submenu. The General list restored its saved scroll position across a cold boot. Add Shortcut opens its factory dialog. The offline categories appear disabled and the close button returns Home. The VM stores those positions under `/data/gr86-scroll` and reports STARLINK auto-connect unavailable through the factory interface.

[V] With the parked status available, the Maintenance tile opens the stock dashboard for engine oil, tires, oil filter and the maintenance schedule. The bench has no vehicle service history.

[GAP] Station List reports stations unavailable on the bench, which has no RF tuner. Phone opened the stock initialization dialog and returned Home without a paired device. Reception, pairing, camera input and physical vehicle controls remain unverified.

The small `guest/tablet-touch.so` module translates the outer compositor's left button into native Wayland touch events. Its source is `guest/tablet-touch.c`. To rebuild on Alpine 3.17 x86-64 with Weston 11 development headers, run `cc -shared -fPIC -O2 $(pkg-config --cflags libweston-11) -o guest/tablet-touch.so guest/tablet-touch.c`.

`guest/service-listener.cpp` adapts the scroll-position, Home menu and audio operations to the native service container's event-listener interface. The included x86-64 guest module can be rebuilt using `zig cc -x c++ -target x86_64-linux-gnu.2.24 -std=c++14 -fno-rtti -fno-exceptions -fno-sized-deallocation -O2 -shared -fPIC -s -nostdlib -o guest/service-listener.so guest/service-listener.cpp`. The HMI service checks the factory library digests in `guest/hmi-libraries.sha256` before registering.

Use `systemctl poweroff` in the console to shut down. `run --headless` uses the same factory services with a serial console. `run --display-test` selects the older Weston desktop and MySubaru test graphic. `verify` exercises that diagnostic display.

## General settings

The bench reports a parked vehicle with the ignition on through the factory vehicle-information service. The stock US Settings screen uses the driving-restriction status to enable Clock, Wi-Fi and Reminder. Meter Screen also requires valid ignition and instrument-cluster data. Language uses the North American catalog in the firmware and offers English, French and Spanish.

Clock Format, automatic or manual clock adjustment, Reminder switches, display language and rev-indicator preferences are saved under `/data/gr86-settings`. Automatic time follows the guest clock. Manual adjustment stores an offset. The simulated cluster starts with a 6,000 rpm threshold and accepts 2,000–7,400 rpm in 100 rpm steps. These are bench values. The shortcut includes `--virtual-radios`, which supplies the Settings Wi-Fi power response and an empty list of external networks. The companion's CarPlay access point operates independently of this client preference.

## Audio, media and persistence

- [V] The first factory launch creates a separate root overlay and three persistent virtual disks under `<bench>/factory`. Linux mounts them as `/data`, `/pdm` and `/log`. Test files survived a cold boot on all three volumes. A longer bench run saw the firmware remount them read-only. [GAP] The lifecycle trigger for that transition is unresolved.
- [V] QEMU presents a USB Audio Class device to the factory ALSA driver. The guest's 440 Hz test tone reached a host WAV capture. Use `run --audio-wav <new-file.wav>` to capture PCM. The default Windows audio backend is DirectSound.
- [V] `run --usb-media <disk.raw>` attaches a read-only raw USB mass-storage image. The VM indexes PCM WAV files from mounted USB volumes. Select Media, USB, Browse, then a song to play it through the guest's ALSA device. The stock Songs list displayed three WAV files. Selecting a 660 Hz track produced 660 Hz in the host recording. Play, pause, resume, previous and next use the factory controls. Unplugging the disk stops playback and displays No Device Connected. The fixture indexes by filename. Other codecs and vehicle amplification remain unverified.

Switching from USB playback to FM releases the USB decoder and retains its playback position. Select Media and press Play to continue the track. Run `python -m unittest -v test_audio_controls` from this directory to check source switching and mute restoration on the host.

## Virtual Wi-Fi and Bluetooth

Run `python firmware_vm.py run /path/to/bench --virtual-radios` to attach the simulated radios. The first launch downloads the SHA-256-pinned Debian packages in `radio-packages.json` to `<bench>/radio-cache` and builds the radio image. Subsequent launches reuse the image. The launcher starts a second QEMU guest with one vCPU and 256 MiB of RAM and stops it when the head unit exits.

The Wi-Fi companion runs hostapd and a simulated phone station on separate mac80211_hwsim radios. The AP uses 2.4 GHz channel 6, 802.11n and WPA2-PSK with CCMP to match the firmware's CarPlay AP template. The bench uses the SSID `GR86-Bench` and generates a new key at each boot. A private USB Ethernet bridge connects the head unit at `10.0.0.1/24`. Its stock DHCP daemon serves the firmware's `10.0.0.3`–`10.0.0.13` range. The AP and station exchange simulated frames inside the companion.

BlueZ supplies an H4 controller on the head unit's `/dev/ttyS1` and a discoverable peer named `GR86 Bench Phone`. From the firmware serial console, run `python3 /opt/gr86-bench/radio-check.py` to ping the leased Wi-Fi station, query the controller and discover the peer by name. Each launch records the radio boot log at the path printed in the terminal.

The physical unit logs show UniFi SDIO Wi-Fi and HCI UART. The VM models the AP, station and Bluetooth transport. The stock Phone screen displayed “Phone is initializing…” and returned to Home. Vendor SDIO and Synergy integration, hands-free calling, Bluetooth audio and wireless CarPlay remain outside the verified behavior. The simulated devices are local to the two VMs.

## Inventory

`python firmware_vm.py inventory /path/to/bench` boots temporary snapshots of the factory root and data disks. It records systemd unit files and runtime states, installed HMI SWFs, mounts, sound devices, compositor routing and the AIRPlayer surface when present. The host checks the guest archive's SHA-256. Each run writes a new `inventory-*` directory containing `boot.log` and `inventory.tgz`. A unit's active state alone establishes process or initialization status.

`home-screen.txt` reports whether the capture contained all four expected first-row icon colors in their assigned positions on the factory AIR surface.

Generate a per-component inventory from those measurements. `--qnx-root` adds component names from the extracted QNX SLM configuration files.

```sh
python coverage_report.py /path/to/inventory.tgz --qnx-root /path/to/qnx_fs --output coverage.md
```

## Verify the display

`verify` boots a temporary snapshot of the overlay and writes each run into a new `verify-*` directory. The host declares success after the following checks.

- The firmware kernel starts systemd as PID 1, reaches `multi-user.target`, exposes `/dev/service_bus`, and reports the stock bus loader and service manager active.
- The factory `weston-simple-shm` client submits a shared buffer and receives a release. The host compares the client frame with the pre-client baseline.
- The firmware's Weston 2 desktop shell displays the factory MySubaru local-content background. The host decodes the source PNG and the 800 × 480 compositor capture and compares every RGB pixel. Verification disables the virtual pointer so the cursor cannot cover the reference image.

`boot.log`, `client.log`, `weston.log` and `stock-weston.log` identify the participants in each run. `weston-shm.png` contains the shared-memory test pattern. `stock-background.png` contains the rendered firmware asset. Keep firmware images and exported stock artwork in the private bench workspace.

## Bench configuration

[V] Direct kernel boot uses Q35, three virtual CPUs and 1536 MiB of RAM, approximating the physical Linux guest allocation. Windows uses WHPX with QEMU’s interrupt controller and TCG fallback. Other hosts use TCG. Factory mode places a generic USB hub on root port 1. An image supplied with `--usb-media` attaches read-only to its second downstream port, corresponding to the branch where the car enumerated the export drive. The generic QEMU hub runs at 12 Mb/s and supplies its own device identity. The verification disk carries a distinct serial identifier. The guest checks it before exporting the display captures. Factory mode starts AIRPlayer once the nested IVI socket is accessible and uses a guest-local loopback address for Linux STC. QEMU attaches the private radio network only when `--virtual-radios` is selected.

[V] The Weston 11 X11 backend acknowledges the fullscreen request from Weston 2. The diagnostic desktop configuration uses Pixman. In factory mode, Weston 2 uses Mesa llvmpipe with two rendering threads. AIRPlayer retains its softpipe renderer.
