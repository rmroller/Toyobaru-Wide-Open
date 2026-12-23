# Report — consolidate GR86 and Open-Headunit into Toyobaru-Wide-Open

## Starting state

A prior consolidation pass (commits `d8f0f00`, `1bfd040`, already merged to `main`) had already
pulled the bulk of Toyobaru-Open-Headunit's findings (root SSH access paths, wireless-CarPlay
architecture, update-boundary hardware verification at `TG1CMM160-770`, VM/hypervisor
architecture clarification, device-info-file reinterpretation, real-firmware-dump emulator
capability) and GR86/Toyobaru-findings-sync's findings (CAN IDs, STC/vehicle-parameter brokering,
architecture, personalization, applications) into the current `docs/research/*.md` files. This
task's job was to find and add what that pass had not yet captured, and to record the conflict the
task specifically flagged: the 2023 TG1CMM update-package configuration.

## Files changed

- `docs/research/platform.md` — added a "Verified exception: 2023 TG1CMM update-package shape"
  subsection under "Update boundary," recording the hardware-verified two-group
  `NAVIHVOS+NAVILRFS` / `TG1CMM161-980` / native-WiFi / key-only-SSH configuration from
  Toyobaru-Open-Headunit's `ssh-pkg-68rg` task, how it differs from this repository's own
  `root-ssh/firmware-patch-ssh` reference-tool defaults, and the not-hardware-confirmed
  alternative from GR86's `build-ssh-package-v3`. Added two new Sources entries.
- `docs/research/connectivity.md` — extended "Root SSH access paths" with an `[I]` bullet on the
  GR86 SoftAP/passwordless-root alternative and a cross-reference to the verified exception and
  to conflicts.md. Added one new Sources entry.
- `docs/research/sources.md` — added a new paragraph registering the two new GR86 citations
  (`build-ssh-package-v3/report.md`, `investigate-ssh-update-failure/report.md`), noting the GR86
  workspace root is not itself a single git repo so these carry no fixed commit pin.
- `.agents/tasks/consolidate-gr86-and-open-headunit/conflicts.md` — new file, 2 conflicts recorded.
- `.agents/tasks/consolidate-gr86-and-open-headunit/report.md` — this file.

No other domain file needed changes: vehicle-data.md, interfaces.md, emulation.md, diagnostics.md,
personalization.md, and applications.md already reflect the available GR86 and Open-Headunit
material from the prior pass, and a check of GR86's CAN/STC vehicle-parameter doc
(`Toyobaru-findings-sync/docs/can/2026-12-19-vehicle-params-region-mechanism.md`) and the
USB-NIC/Ethernet VM evidence doc confirmed their content is already represented in
`vehicle-data.md`'s "Provenance" section and `connectivity.md`'s "USB Ethernet evidence" section
respectively (citing the already-pinned `Toyobaru-findings-sync@91b10f2...`, per the existing plan's
instruction not to re-read that pin since it has not drifted).

## What was merged from where

**From Toyobaru-Open-Headunit** (`ssh-pkg-68rg/{build-report.md,evidence.md,wifi-investigation.md,review.md}`,
uncommitted task tree at `d526790...`): the hardware-verified 2023 TG1CMM build configuration —
two-group `NAVIHVOS+NAVILRFS`, version `TG1CMM161-980`, key-only root SSH, native settings-menu
WiFi join with no injected credential or SoftAP, CRC-32-only HASHLISTEX integrity, and the
observation that this exact package flashed successfully and gave root SSH on the real unit.

**From GR86** (`gr86-headunit-firmware/.agents/tasks/build-ssh-package-v3/report.md` and
`investigate-ssh-update-failure/report.md`): the alternate three-section-preserving,
`TG1CMM160-980`-targeted, SoftAP-WiFi, passwordless-root-SSH configuration, offline/emulator
validated but not hardware-confirmed for its own exact build; and the one hardware flash attempt
in that line of work (against a noncanonical `TG1CMM161-980` predecessor), which reported
"unsuccessful" before any write progress, with the report's own ranked corrections pointing at
container shape and target version rather than the Wi-Fi path.

## Conflicts

**2 conflicts** recorded in
[`conflicts.md`](D:\Downloads\Kiro%20WorkSpaces\Toyobaru-Wide-Open\.agents\tasks\consolidate-gr86-and-open-headunit\conflicts.md):

1. 2023 TG1CMM update-package shape, target version, SSH auth mode, and Wi-Fi path — resolved
   under the verified-exception rule in favor of Toyobaru-Open-Headunit's hardware-flashed
   configuration (two-group / `TG1CMM161-980` / native WiFi / key-only SSH), which itself also
   overrides this repository's own `root-ssh/firmware-patch-ssh` reference-tool defaults (three
   sections, `TG1CMM160-981` auto-bump, password-capable SSH) for this specific 2023 unit.
2. Root SSH authentication mode (GR86's passwordless-root exception vs. 68RG's key-only policy) —
   resolved the same way, same reasoning.

Both conflicts involve the single topic the task flagged as the verified exception to the general
68RG-wins rule; no other claim disagreement was found between GR86 and Open-Headunit material that
is new relative to the prior consolidation pass.

## Skipped, and why

- **Firmware dumps, images, local-data, captures, keys, credentials, VINs, serials**: never opened.
  `GR86/gr86-headunit-firmware`, `CP1CCU_DREC`, `Toyobaru-Open-Headunit/local-data`,
  `Toyobaru-Open-Headunit/reference/68rg` (bulk extraction) were inventoried by directory listing
  only where relevant, never read for content. This matches the existing `sources.md` exclusions
  list, which already covers all of these categories.
- **`Toyobaru-Open-Headunit/build-ssh-package-v3`**: already excluded by name in `sources.md`;
  not read.
- **GR86's `Toyobaru-Infotainment-Turbo` and `Toyobaru-vm-display`**: per `sources.md`'s existing
  text, these are an older near-duplicate and a repo with uncommitted work respectively; neither is
  copied wholesale, and nothing in them was found to add new facts beyond what
  `Toyobaru-findings-sync` (the canonical GR86 pin already cited throughout) already covers.
  `Toyobaru-vm-display`'s own cleanup note (`GR86/.agents/tasks/workspace-cleanup/findings-sync-list.md`)
  marks its live uncommitted work as belonging to a running branch, not findings — left untouched.
- **GR86's `Emulator/`, `.lnk` files, `gr86-usb-ethernet-evidence-review` raw pcaps**: the
  evidence-review *report* (already cited in `connectivity.md`'s Sources) was treated as already
  consolidated; the directory's pcap/capture contents were not opened, consistent with the
  no-captures rule.
- **GR86's loose PR/CR reviews under `.agents/reviews/`** and the `bench-iap2-overflow-*`/heap-
  overflow material: out of scope for this consolidation (the existing plan already excluded a
  memory-safety finding from this repository's purpose), not added.
- **Running emulator/qemu processes**: not touched, per instruction.

## Verification performed

- Grepped the added text in `platform.md`, `connectivity.md`, `sources.md`, and `conflicts.md` for
  MAC/OUI patterns, VIN-like strings, `password=`, passphrases, and the specific package/rootfs
  SHA-256 hashes recorded in the source task reports — zero matches (only the pre-existing
  exclusions-list line and a description of an auth *mode*, not a literal secret).
- Confirmed every new relative link (`platform.md#verified-exception-...`,
  `connectivity.md#root-ssh-access-paths`, `conflicts.md`, `sources.md`, `README.md#evidence-labels`)
  resolves to an existing file and heading.
- `git -C Toyobaru-Wide-Open status` shows only `docs/research/platform.md`,
  `docs/research/connectivity.md`, `docs/research/sources.md` modified, plus the pre-existing
  untracked `.agents/` directory (which now also contains this task's `conflicts.md` and
  `report.md`) — no other file touched, nothing committed.
- `git -C GR86/gr86-headunit-firmware status` and `git -C Toyobaru-Open-Headunit status` confirmed
  unchanged from before this task started — no edits, no commits, no staged changes in either
  source repository.
