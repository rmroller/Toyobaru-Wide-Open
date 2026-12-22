# Paired QNX and Linux bench

The paired A14 emulator exercises the stock QNX services alongside Linux AIR Home. The factory Linux HMI bench is a separate QEMU configuration. Observations below come from the source kit’s handoff and local meter integration notes.

| Feature | Recorded evidence |
|---|---|
| Home and input | An 800 × 480 stock Home screen rendered on the WHPX guest. Tablet and panel input reached Software Update and Dealership Mode. |
| QNX meter | Accessory power produced a black frame. The parked input and ES2 texture conversion produced the factory navigation marker on QEMU head 2. Physical gauge and telltale behavior remain unverified. |
| Stock media | The guest read six release files on the virtual USB media and the factory manifest reader received a simulated receiver product number. A version offer and installation remain unverified. |
| Receiver and controller | The projection profile has isolated virtual controller, receiver and peer fixtures. A physical phone, car and live RF path were outside those tests. |

On December 20, 2026 the relocated US A14 TG1CMM160-980 panel profile ran under WSL Podman and Windows WHPX. From creation of the paired session directory, the first meter frame took 83 seconds and the factory Home screen took 194 seconds. The captured Home screen showed Radio, Media, Phone, Apps, Settings, Maintenance and Add Shortcut. MIDDraw reported an opaque black buffer at swap 4, with `met_ign=0` and `screen_status=0`. Its instrument-cluster UART had no receive peer. The Windows viewer received the same black output and the paired session shut down cleanly.

[Source kit and ownership instructions](../../../emulation/paired-a14/README.md) · [Linux HMI bench findings](../linux-hmi/README.md)

### Meter startup on the US A14 panel profile

The A14 `MIDDraw` PPS reader opens `/pps/pps_meter?wait,delta`. Its input table places `powermode_type` at offset `0x18` and `met_ign` at offset `0x20` in the renderer state. The scene selector at `0x16058d` chooses `NORMAL` (4) when power mode is 0 and ignition is 1. It chooses `BLANK` (0) for the observed accessory-only values of 1 and 0. The live PPS probe and the black EGL backbuffer agree with this branch.

At the hardware interface, the paired QEMU device for PCI `8086:5abc` completes DMA transmission into a null sink and implements empty receive. The stock driver opens `/dev/ser3`. The physical TG1CMM160-770 export records the driver's handshake, receive state, ECU version and transition to normal, as well as the renderer's separate `BLANK -> NORMAL` transition. Those DLT events do not supply full meter UART frames.

The normal drawing loop reads `base_type` at offset `0x7c`. Its three entries at `0x2fdf2a0` select BASIC (6), TBT1 (7) or AUDIO (8). Supplying ignition alone reached `NORMAL` and logged first render completion while the frame stayed black. The parked bench selects BASIC with `navi_condition=2` and a stationary heading of zero degrees.

On the ES2 VMware driver the program linked, but format `0x9278` (ETC2 RGBA8/EAC) was absent from the supported compressed texture formats. With the basic page active, this left 64 visible pixels, two dashes. The emulator adapter converted the stock texture uploads to RGBA8. All 15 compressed texture descriptors in the local image matched Mesa llvmpipe readback byte for byte (42,397,048 decoded bytes). With the same page inputs, an independent paired boot rendered the factory red and white navigation arrow. QNX reported 579 pixels with color and alpha at swap 4, and the captured meter output also contained 579 nonblack pixels. These counts refer to the test with the default direction text unset.

The Windows panel delivered switches 1, 2, 14 and 15 and both directions of each rotary encoder to the stock guest. Captures from separate launches showed Dealership Mode and Factory Mode. The direct Dealer sequence did not enter Dealership Mode on every headless attempt.
