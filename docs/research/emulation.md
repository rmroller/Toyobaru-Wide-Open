# Emulation

## Evidence level

[V] The target emulator documentation describes a paired QNX and Linux A14 environment with an 800 × 480 touch view and a separate control panel. Its published behavior is authoritative over conflicting emulator claims in imported research.

[V] The Linux HMI bench reached factory HMI screens and exercised selected input, media, settings, and persistent-disk behaviors. Those results depend on simulated vehicle status, radios, storage, and guest peripherals.

[V] The paired A14 bench reached a factory Home screen and recorded meter-rendering states. Its virtual update media was read by stock components, but update eligibility and installation were not confirmed.

> Correction: the paired-A14 bench result above is scoped to a stock reference image only. [V] The paired QNX+Linux A14 emulator can also boot the owner's own dumped real-unit firmware, not only stock reference images, reaching the stock Home UI with root SSH and a rendering digital cluster — a capability this document did not previously describe; readers should not assume the earlier "reached a factory Home screen" bullet covered a real dump.

[I] Booting a real firmware dump in the emulator needed several emulator-only fixes, each specific to the emulated environment rather than a confirmed root cause in the stock firmware: a compositor crash workaround, an inter-VM/buffer-ordering fix, and a missing status-publish call. These are emulator-only artifacts, distinct from real-firmware behavior.

[V] Cross-checked against the panel's own source, three real (non-emulator-artifact) HMI bugs are confirmed as facts about stock behavior: the physical Home button is received by the vehicle-side OS but never navigates the Linux HMI back to its home screen; the Radio and Media tiles register taps but never open; and no scroll/swipe/long-press touch gesture exists anywhere in the panel's input protocol by design. There is no earlier claim in this document for these three bugs to supersede.

[I] Emulator results are useful for controlled software-path evidence but cannot establish physical RF, vehicle-bus, camera, speaker, cluster, or phone behavior.

[GAP] Live CarPlay requires separately provisioned private inputs and an authorized lab setup. Those identities, keys, phone-derived data, and generated output are not repository material.

## Authoritative runbooks

[V] See the existing [emulator README](../../headunit-emu/README.md), [virtual-fixture guide](../../headunit-emu/VIRTUAL.md), and [CarPlay guide](../../headunit-emu/CARPLAY.md) for the target's current runbooks.

## Sources

- Target 68RG documentation: `headunit-emu/README.md`, `VIRTUAL.md`, and `CARPLAY.md`.
- `Toyobaru-Open-Headunit@373da28d559b0ccbb90804a8a45db90e5d91f050`: `research/emulator-results/linux-hmi/README.md` and `paired-a14/README.md`.
- `Toyobaru-Open-Headunit@d526790441532a968d6677c7e39d91586f1e5fe8: .agents/tasks/{emu-from-hu-dump/evidence.md,emu-full-functional-sweep/evidence.md}` (uncommitted working tree at time of citation; see [source register](sources.md)).
