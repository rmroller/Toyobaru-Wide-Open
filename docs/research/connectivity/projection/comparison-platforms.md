# Projection on comparison platforms

These are implementation comparisons from the prior source review. The Supra uses a different receiver and operating environment. Its results describe that platform.

## Source and scope

Static review, 2026-12-16. The reference vehicle here is a European GR86 with
`TG7CMM130-680`. The external implementation targets the Toyota GR Supra J29
and BMW vehicles with NBT Evo ID6. All upstream paths below refer to
[Sq00ky/NBT-AAD at e9da216](https://github.com/Sq00ky/Supra-iDrive6-Android-Auto/tree/e9da2164dae20ac0306600ee33f622084f96ceaf).
The [implementation notes](https://github.com/Sq00ky/Supra-iDrive6-Android-Auto/blob/e9da216/milestone-7/readme.md)
distinguish car-tested configurations from experimental features. We did not
build the software, inspect firmware packages or test either vehicle.

## Where the platforms differ

NBT-AAD runs a resident receiver on ARMv7 little-endian QNX. Its iDrive app
provides a menu entry and settings. This separation lets the user leave the
projection view without necessarily tearing down the phone connection.

On Denso, the AIR interface
runs on x86-64. The [architecture study](https://github.com/c0rnelone/Toyobaru-Infotainment-Turbo/blob/42cff73/docs/2026-12-16-mapa-arquitectura-hu-gr86.md)
places the interface and vehicle services on the QNX host and the projection
receiver in a Linux guest, with Hydra and service_bus bridging the two. The
study combines observations from different releases. Confirm both sides on
one build before relying on those boundaries. Recompiling for Intel would
still leave the BMW display, audio and vehicle services unresolved.

The [Wi-Fi correction in 5f96e6d](https://github.com/c0rnelone/Toyobaru-Infotainment-Turbo/blob/5f96e6d/docs/2026-12-16-aa-inalambrico-cp15-subaru.md)
supersedes the earlier identical-chip claim. It reports CSR symbols and an
SDIO driver in the GR86 startup path, while the related Subaru CP1.5 study
points to mwifiex. A shared configuration file cannot identify the active
radio. Hardware identity and sustained access-point operation with Bluetooth
still need independent confirmation.

## From pairing to a visible frame

Paths in this section are relative to [milestone-7/src](https://github.com/Sq00ky/Supra-iDrive6-Android-Auto/tree/e9da216/milestone-7/src).

1. **Discovery.** `bluetooth_manager.cpp` and `dsi_client.cpp` register a
   Bluetooth serial service through BMW middleware. `wireless_setup.cpp`
   handles initial negotiation. Other BMW services share the serial devices.
   The receiver distinguishes unrelated traffic and backs off on silent
   links. Short reads can discard the rest of a device message.
2. **Wi-Fi.** The phone joins the vehicle access point and connects to TCP
   port 5277. The access point may restart while the head unit stays awake
   during a short stop. Tracking network availability independently of the
   receiver process lets a stale connection expire.
3. **Session.** `tcp_server.cpp` accepts the connection. The head unit then
   acts as the TLS client. `aa_session.cpp`, `aa_cryptor.cpp` and
   `sdr_builder.cpp` handle session state, protected traffic and service
   discovery. `session_owner.hpp` arbitrates between USB and wireless.
4. **Presentation.** `video_manager.cpp` uses QNX Screen and MM-Renderer
   with hardware H.264 decoding. One upstream configuration reserves the
   bottom 240 rows of a 1280 × 720 canvas for a 1280 × 480 panel. Decoder
   ownership must be coordinated with CarPlay. Accepted frames alone do
   not prove the user can see the image.

## Audio, controls and focus

The Bluetooth mode selects the factory A2DP source for music and guidance.
An alternative routes projected audio through the car's browser audio path.
Upstream marked the v1.9.42 audio settings change as unverified in a car.
The audio code buffers and resamples PCM samples. Voice input depends on
BMW's Nuance service and the processed CarPlay microphone route.

`touch_probe.cpp` observes UDP touch events. The MOST multimedia network
client and `car/ccs_decoder.hpp` translate rotary controller input. A setup
wizard learns button layouts. The [favourite key overlays](https://github.com/Sq00ky/Supra-iDrive6-Android-Auto/blob/e9da216/milestone-7/FAVOURITE-KEYS.md)
illustrate how OEM controls remain available during projection. The iDrive
app monitors receiver state to restore the screen after an unexpected exit.
For Denso, test coordinate mapping after cropping and verify that leaving
projection cannot deliver a second copy of a button press to the OEM menu.

## Instrument cluster

BMW's KOMBI cluster uses profile-specific services including SOME/IP over
TCP. Temperature data comes from MOST. Factory navigation and other active
display owners take priority over optional content.

The [independent video backend](https://github.com/Sq00ky/Supra-iDrive6-Android-Auto/blob/e9da216/milestone-7/src/cluster/video/README.md)
uses channel 2 and display 2 for the cluster while the centre screen retains
channel 6. `bridge.cpp` bounds the queue and acknowledges frames.
`player.cpp` isolates the second decoder in a separate process. Upstream
documents cluster pictures and head-up display rendering separately in
`milestone-7/docs/`. No equivalent arbitrary video input has been demonstrated
for Denso MIDDraw. The ownership and fallback rules can be tested independently.
