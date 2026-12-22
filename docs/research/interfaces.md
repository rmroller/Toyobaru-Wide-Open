# Interfaces

## Center display

[V] The Linux HMI uses Director, AIRPlayer, and Weston for the center display. A physical capture recorded a 1600 × 480 HMI surface; panel pixel dimensions remain unverified.

[V] The stock Driving Statistics view exposes vehicle status and maintenance screens through service-container interfaces. Its presenters apply driving lockouts and obtain vehicle values only after validity checks.

[V] The examined home-screen atlas is a firmware asset format with ETC2 RGBA content. Offline decoding and re-encoding preserved the documented container layout; runtime acceptance of edited assets remains unverified.

## Meter and cluster

See [vehicle-data.md](vehicle-data.md)'s "Platform architecture clarification" for the HU↔meter transport mechanism and the VM/hypervisor relationship between the Linux and QNX guests; that is the canonical location for the platform-split finding.

[V] QNX MeterService and MeterCore route structured display data to MIDDraw through the MeterCom path. The recovered dispatch vocabulary covers 114 documented message IDs, while some handlers remain unnamed.

[V] Android Auto, CarPlay, and stock navigation have identified turn-by-turn routes through services into cluster guidance scenes. The stock pipeline is distinct from a general drawing interface.

[I] Existing message structures are a lower-scope customization route than patching the MIDDraw renderer, but both require target-specific validation.

[GAP] The complete wire layouts, several anonymous handlers, added-asset behavior, and cross-market cluster compatibility remain unresolved.

## Sources

- `Toyobaru-Open-Headunit@373da28d559b0ccbb90804a8a45db90e5d91f050`: `research/interface/center-display/README.md` and `instrument-cluster/README.md`.
- `Toyobaru-Open-Headunit@d526790441532a968d6677c7e39d91586f1e5fe8: .agents/tasks/emu-cluster-live-unit-recon/{evidence.md,qnx-hop-evidence.md}` (uncommitted working tree at time of citation; see [source register](sources.md)).
- `Toyobaru-findings-sync@91b10f230346693cc47b998fb811220e22232214`: `docs/cluster/README.md` and `personalization/README.md`.
