# Vehicle data

## Platform architecture clarification

[V] The Linux head-unit guest and the QNX instrument-cluster/meter guest are not two ECUs joined by a vehicle bus — they are two guest VMs co-resident on one SoC under a hypervisor, sharing the GPU via GPU passthrough, bridged by a dedicated inter-VM kernel-module/daemon pair (a `service_bus` kernel module plus a `bus_proxy` daemon) over a private internal virtio network link, separate from the vehicle's actual CAN bus.

> Correction: this document's CAN-delivery section already describes a QNX+Linux split bridged by `hydra_core`/`service_bus` over SDIO, which was correct as far as it went; this clarifies that the bridge is a hypervisor/VM relationship on shared silicon, not a bus connection between separate ECU hardware — readers should not infer two physical boxes.

[GAP] The Linux guest has zero CAN-bus kernel support and cannot see steering-wheel/MID switch input at all; that path is entirely internal to the QNX side and was not observable from the Linux guest in this investigation.

## CAN delivery

[V] Firmware and trace analysis identified 21 registered receive IDs and three transmit IDs in the head-unit CAN middleware. Registration records describe subscriptions, not proof that an ID carried traffic on a particular vehicle.

[V] The middleware delivers a full eight-byte payload when its notification conditions are met. Its 64-bit masks are change-notification triggers rather than field selectors; zero denotes whole-frame delivery.

[V] Engine RPM was observed on CAN ID `0x040`, bytes 2–3, little-endian with mask `0x3fff`, in collaborator multi-bus logging. The documented periodic refresh estimate remains a calculation until measured on a live unit.

[V] `VehicleInformation::Rev` represents reverse state, not engine RPM. `ShiftPos` is a separately identified vehicle-information property consumed by projection services.

## Meanings and gaps

[E] Community decoder tables propose meanings for many registered IDs, including steering, speed, temperatures, odometer, and ignition signals. They are candidates for confirmation on the target vehicle, not verified target mappings.

[I] The observed CAN-to-service architecture makes the registered data available to downstream head-unit services, subject to the unresolved AppID-to-service mapping.

[GAP] The mapping from every subscriber identifier to a service, remaining signal semantics, manual-transmission gear behavior, and live update rates need controlled vehicle or bench evidence.

## Provenance

[V] Vehicle configuration and region fields are documented as car-provided data brokered by the STC path. The inference that a firmware flash preserves those values depends on unverified persistence of the relevant vehicle-side data.

[V] A previously-considered persistent device-info file (a 356-byte stock record with an 8-field header) was investigated on real hardware and confirmed to be a device-pairing record, carrying fields consistent with a device address, serial number, model string and a right-hand-drive flag plus an integrity tail — not a vehicle-equipment-flag store as earlier research had guessed.

> Correction: earlier research guessed this file was the source of equipment flags such as camera/rear-view support; real-hardware inspection refutes that — the file has no structural room for such flags, and the real source of those flags remains `[GAP]`.

## Sources

- `Toyobaru-Open-Headunit@373da28d559b0ccbb90804a8a45db90e5d91f050`: `research/vehicle-data/can/README.md`.
- `Toyobaru-Open-Headunit@d526790441532a968d6677c7e39d91586f1e5fe8: .agents/tasks/emu-cluster-live-unit-recon/{evidence.md,qnx-hop-evidence.md}` (uncommitted working tree at time of citation; see [source register](sources.md)).
- `Toyobaru-findings-sync@91b10f230346693cc47b998fb811220e22232214`: `docs/can/README.md`.
