# Platform

## Scope

[V] The documented US A14 platform is a Denso CP1 unit with a type-1 hypervisor that hosts QNX vehicle services and a Linux infotainment guest. QNX owns cluster rendering, display routing, CAN middleware, and vehicle services; Linux hosts the Weston/AIRPlayer HMI, projection, audio, and telematics services.

[V] The guests communicate through the Hydra and service-bus stack over SDIO. The QNX boot path uses SLM, while the Linux guest uses systemd.

## Storage and packages

[V] Official package inspection identified QNX, Linux, and hypervisor component groups. The documented storage layout uses redundant QNX and Linux slots, plus separate application, logging, backup, and secure-data partitions.

[V] The inspected QNX content includes compressed IFS images; the Linux root filesystem is ext4. These observations describe examined releases and do not establish a complete device image or a restore procedure.

[I] Redundant operating-system slots are consistent with an update design that stages an inactive slot before a later transition.

[GAP] A complete physical backup, recovery method, and restore validation remain unverified.

## Update boundary

[V] Existing 68RG material in this repository is authoritative for overlapping access, update-package, and emulator claims. This page deliberately does not restate competing procedures.

[V] Official-media research supports inspecting package structure and observing virtual media. It does not establish that a modified package is accepted or recoverable on a physical unit.

[V] A custom two-group (NAVIHVOS+NAVILRFS) update package built at a version one patch level above the installed version clears the unit's modeled version gate and flashes successfully via the stock dealer-style USB update path on a 2023 TG1CMM160-770 unit — previously only modeled/inferred, now hardware-verified.

[V] The package's integrity record (HASHLISTEX) is CRC-32 only, not cryptographic authentication, and the Linux rootfs carries no dm-verity.

[V] After flashing, both Linux A/B slots end up mirrored with the same modified image — the inactive slot is not a clean stock fallback.

> Correction: the Storage and packages section above infers that redundant OS slots are "consistent with an update design that stages an inactive slot before a later transition" — hardware testing now shows the inactive slot is mirrored to the same modified content, not held as a stock-recovery copy; the earlier inference about a recovery safety net does not hold.

[I] The 68RG reference tooling's defaults (built for a 2024 USDM unit) did not directly apply to this 2023 unit and required adaptation — a market/year-variance finding, not a defect in the 68RG reference.

### Verified exception: 2023 TG1CMM update-package shape (hardware-proven 2026-12-20)

[V] For the 2023 TG1CMM unit, the configuration that flashed successfully and gave root SSH is a two-group `NAVIHVOS+NAVILRFS` package at section/in-image version `TG1CMM161-980`, with key-only root SSH and no injected Wi-Fi payload — native settings-menu Wi-Fi join supplies the network path instead (see [connectivity.md](connectivity.md#root-ssh-access-paths)). This differs from this repository's own `root-ssh/firmware-patch-ssh` reference tooling (`build_rootssh.py`) in three ways: that tool's default behavior preserves the official package's three input sections rather than rewriting to two; its auto-bump produces `TG1CMM160-981`, one patch level above its own modeled `TG1CMM160-980` baseline, rather than the `TG1CMM161-980` used here; and its default root SSH is password-capable (`PermitRootLogin yes`, no `PasswordAuthentication no`), not key-only. Where this exception conflicts with the general rule that 68RG material is authoritative in this repository, the hardware-verified two-group/`TG1CMM161-980`/native-WiFi/key-only configuration is the one that applies for the 2023 TG1CMM unit; see [conflicts.md](../../.agents/tasks/consolidate-gr86-and-open-headunit/conflicts.md) for the full comparison.

[V] A separately attempted configuration — official three-input-section shape kept at the stock `TG1CMM160-980` target version, with a `Match User root` passwordless-root SSH block layered onto otherwise key-only sshd, plus a CSR SoftAP (`iwpriv`/`unifi0`) Wi-Fi access point instead of native client-mode join — passed the same class of offline/emulator validation gates but was not confirmed hardware-accepted: the one physical flash attempt against this configuration's `TG1CMM161-980` predecessor build showed the USB updater reporting "unsuccessful" immediately after confirmation, before any visible write progress. The two approaches were not tested side by side on the same unit, so this does not establish that the SoftAP/passwordless-root shape itself caused the failure; it establishes only that the two-group/`161-980`/native-WiFi/key-only shape is the one with a confirmed successful flash and working root SSH on real hardware. See [conflicts.md](../../.agents/tasks/consolidate-gr86-and-open-headunit/conflicts.md).

[GAP] Whether the official three-section container shape, the exact target version, or the SoftAP Wi-Fi path individually caused the one observed "unsuccessful" flash attempt remains unresolved; the failing attempt's own report ranks container-shape and version-target corrections first for any retry, ahead of the Wi-Fi-path question.

## Sources

- `Toyobaru-Open-Headunit@373da28d559b0ccbb90804a8a45db90e5d91f050`: `research/platform/architecture/README.md`, `filesystems/README.md`, and `updates/README.md`.
- `Toyobaru-Open-Headunit@d526790441532a968d6677c7e39d91586f1e5fe8: .agents/tasks/ssh-pkg-68rg/{build-report.md,evidence.md}` (uncommitted working tree at time of citation; see [source register](sources.md)).
- `GR86/gr86-headunit-firmware/.agents/tasks/build-ssh-package-v3/report.md` and `investigate-ssh-update-failure/report.md` (GR86 repository, uncommitted task tree; see [source register](sources.md)) — the alternate three-section/`TG1CMM160-980`/SoftAP/passwordless-root configuration and the one observed hardware flash failure.
- `Toyobaru-findings-sync@91b10f230346693cc47b998fb811220e22232214`: `docs/architecture/README.md`, `catalog/README.md`, and `updater/README.md`.
- 68RG precedence: [source register](sources.md).
