# Connectivity

## Projection and radio

[V] The inspected platform includes wired phone-projection services and a CSR UniFi SDIO Wi-Fi driver. Firmware evidence does not establish a complete wireless CarPlay or Android Auto session on a physical unit.

[V] The examined production configuration does not expose a stock wireless CarPlay handoff path. Factory Wi-Fi test material is separate from the consumer boot path and its documented setup conflicts with Bluetooth use.

[GAP] Wireless projection on target hardware, radio coexistence, and a supported station or access-point configuration remain unverified.

## USB Ethernet evidence

[V] In the US v14 emulator, a generic USB Ethernet device enumerated and bound the `cdc_ether` driver. The sampled interface remained administratively down with no IPv4 address.

[V] The same review observed an SSH protocol banner only through guest loopback. It did not establish physical USB networking, authentication, file transfer, or persistent write access.

## Root SSH access paths

[V] A runtime gate normally withholds the debug-Ethernet SSH path on this platform; a persistence patch disables that gate so the path comes up automatically on boot instead of needing a manual enable step each time.

[V] The stock Linux WiFi stack can be put into a working client mode through the unit's own settings-menu WiFi-join UI. This hands the guest a real DHCP-leased interface, and this path yields root SSH with no credential injected by the research. This native-join, key-only-SSH configuration is the one confirmed to flash and give root SSH on real 2023 TG1CMM hardware; see [platform.md's verified exception](platform.md#verified-exception-2023-tg1cmm-update-package-shape-hardware-proven-2026-12-20).

[I] A separate line of research built a CSR SoftAP (driver `iwpriv`/`unifi0`) access point as the WiFi path instead of native client-mode join, paired with a passwordless-root SSH exception layered onto otherwise key-only sshd. That configuration passed offline/emulator validation but was not confirmed hardware-accepted; see [platform.md's verified exception](platform.md#verified-exception-2023-tg1cmm-update-package-shape-hardware-proven-2026-12-20) and [conflicts.md](../../.agents/tasks/consolidate-gr86-and-open-headunit/conflicts.md).

[GAP] Live DHCP lease persistence, firewall-rule survival across reloads, and coexistence of the debug and WiFi SSH paths remain hardware-unconfirmed for every specific rebuilt package.

## Wireless CarPlay architecture

[V] The real gate for wireless CarPlay on this platform is the iAP2 identification layer — the step where an accessory declares its capabilities to a connected phone — not the Bluetooth discovery layer (EIR/SDP/CoD).

[V] A corrected Bluetooth-discovery-layer fix was hardware-tested, ran stably with no crashes, and did not cause the car to appear under wireless CarPlay discovery, consistent with that gate not being the Bluetooth discovery layer.

[GAP] Wireless CarPlay and Android Auto remain unresolved on real hardware: the architecture is understood, but there is no working end-to-end session.

See the 68RG boundary paragraph below for the authoritative reference on this platform's access mechanisms; this document does not restate shim detail, message identifiers, or library/function names.

## 68RG boundary

[V] The repository's [firmware-patch README](../../root-ssh/firmware-patch-ssh/README.md) and [iAP2 cover-art README](../../root-ssh/iap2-coverart-ssh/README.md) are the 68RG-authoritative references for their existing material. This document does not duplicate access payloads, credentials, or exploit steps.

## Sources

- `Toyobaru-Open-Headunit@373da28d559b0ccbb90804a8a45db90e5d91f050`: `research/connectivity/projection/README.md` and `usb/README.md`.
- `Toyobaru-Open-Headunit@d526790441532a968d6677c7e39d91586f1e5fe8: .agents/tasks/{ssh-pkg-68rg/wifi-investigation.md,eth-debug-ssh-autostart/evidence.md}` (uncommitted working tree at time of citation; see [source register](sources.md)) — root SSH access paths.
- `GR86/gr86-headunit-firmware/.agents/tasks/build-ssh-package-v3/report.md` (GR86 repository, uncommitted task tree; see [source register](sources.md)) — the alternate SoftAP/passwordless-root configuration, not hardware-confirmed.
- `Toyobaru-Open-Headunit@d526790441532a968d6677c7e39d91586f1e5fe8: .agents/tasks/findings-iap2-identification-layer.md` (committed at `df31431`, part of `main` history) and `.agents/tasks/hardware-staging/phase-a-baseline.md` (uncommitted working tree at time of citation) — wireless CarPlay architecture verdict and the hardware-tested Bluetooth-discovery-layer fix.
- `Toyobaru-findings-sync@91b10f230346693cc47b998fb811220e22232214`: `docs/hardware/README.md` and `wireless-aa/README.md`.
- `gr86-usb-ethernet-evidence-review/report.md`: SHA-256 `BAEFA80023D8B84EA62120CE819E652FC087BB0DA37624A358BC87039278F2AF`.
