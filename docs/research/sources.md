# Research sources and exclusions

This register supports evidence-based work toward end-user-friendly modification. It records provenance and exclusions; it does not make an unsupported workflow consumer-ready.

## Source precedence

The 68RG provenance snapshot is authoritative when research conflicts about access, update packages, or emulator behavior:

- Extracted source snapshot: `reference/68rg/hp3721-68RG-71ef6e1`
- Provenance archive: `reference/68rg/68RG-main.zip`
- Archive SHA-256: `F518D20B5D9E7BAB3414F6A9AD5B402703A2A5FA705ADAAF37FA69ACC1B53666`

The target already carries the relevant 68RG code. The archive and extracted snapshot are provenance only and are not added to this repository.

Canonical non-68RG research sources:

- Toyobaru-Open-Headunit at `d526790441532a968d6677c7e39d91586f1e5fe8`: platform, vehicle-data, interface, connectivity, diagnostics, emulator, update-boundary, connectivity/access, and wireless-CarPlay architecture summaries.
- GR86/Toyobaru-findings-sync at `91b10f230346693cc47b998fb811220e22232214`: architecture, catalog, updater, CAN, cluster, personalization, hardware, wireless-AA, and application summaries.
- GR86 USB Ethernet evidence review: `gr86-usb-ethernet-evidence-review/report.md`; report SHA-256 `BAEFA80023D8B84EA62120CE819E652FC087BB0DA37624A358BC87039278F2AF`.

Some cited material for the Toyobaru-Open-Headunit pin exists only in that repository's uncommitted working tree at the time of citation (modified: `wireless-bt-handoff/verdict.json`, `emulation/linux-hmi/native_meter.py`, two files under `emulation/paired-a14/source-kit/tools/graphics/`; and roughly 35 untracked task directories and files under `.agents/tasks/`, plus `build-ssh-package-v3/`, `reference/68rg/`, and two files under `emulation/experiments/wireless-carplay/`) — not reachable from a fresh checkout of that commit. Domain documents name the exact path and say so where this applies.

Each domain document names its exact source paths. The imported research is evidence context, not a replacement for 68RG authority in the stated conflict areas.

Additional GR86 repository citations (uncommitted task trees, no fixed commit pin — the `GR86` workspace root is not a single git repository; each nested package has its own history):

- `GR86/gr86-headunit-firmware/.agents/tasks/build-ssh-package-v3/report.md`: the GR86-side three-section/`TG1CMM160-980`/SoftAP/passwordless-root update-package build, offline/emulator-validated, not hardware-confirmed. Used in [platform.md](platform.md) and [connectivity.md](connectivity.md).
- `GR86/gr86-headunit-firmware/.agents/tasks/investigate-ssh-update-failure/report.md`: the one observed physical flash attempt against that configuration's `TG1CMM161-980` predecessor build, reported "unsuccessful" immediately after confirmation. Used in [platform.md](platform.md).

These are evidence context for the 2023-TG1CMM update-package conflict recorded in [conflicts.md](../../.agents/tasks/consolidate-gr86-and-open-headunit/conflicts.md); they do not supersede the hardware-verified Toyobaru-Open-Headunit configuration for that unit.

Toyobaru-Infotainment-Turbo is an older near-duplicate. Toyobaru-vm-display has uncommitted work. Neither source is copied wholesale.

## Exclusions

The following material must remain outside this public repository:

- `gr86-headunit-firmware`, which is marked private
- CP1CCU_DREC raw captures
- Source `.agents` workspaces
- Firmware and dump images
- Headunit `local-data`
- `build-ssh-package-v3`
- Private lab identities
- Keys and credentials
- VINs and serial numbers
- Generated output
