# Conflicts recorded during GR86 + Open-Headunit consolidation

Standing rule: where GR86 and Toyobaru-Open-Headunit (68RG) research disagree, 68RG's position wins
and is stated as the repository's position, with provenance noted. One verified exception applies
below, where hardware testing on the 2023 TG1CMM unit overrides 68RG's own reference-tooling
defaults for update-package construction.

## 1. 2023 TG1CMM update-package shape, target version, SSH auth mode, and Wi-Fi path

**Claim A — GR86 (`build-ssh-package-v3`), not hardware-confirmed for this exact build:**
Source: `GR86/gr86-headunit-firmware/.agents/tasks/build-ssh-package-v3/report.md`.
Keeps the official package's three input sections, targets the stock `TG1CMM160-980` version,
layers a `Match User root` passwordless-root SSH exception onto an otherwise key-only sshd
configuration, and replaces the Wi-Fi path with a CSR SoftAP access point (driver `iwpriv`/
`unifi0`) rather than using the unit's native client-mode Wi-Fi join. Passed GR86's own offline
container/gate validation and an emulator-level AP-config parse, but this exact v3 build was never
flashed to physical hardware.

**Claim A, related — GR86 (`investigate-ssh-update-failure`), hardware-observed failure of a
predecessor build:** Source:
`GR86/gr86-headunit-firmware/.agents/tasks/investigate-ssh-update-failure/report.md`. The one
physical flash attempt made against this line of work used an earlier, noncanonical build
(`TG1CMM161-980`, sections ordered `NAVILRFS, NAVIHVOS` with a stale third-group offset word — not
the canonical `NAVIHVOS, NAVILRFS` shape). The unit reported "unsuccessful" immediately after
confirmation, before any visible write progress, pointing at the post-confirmation/pre-flash path
rather than the write itself. The report's own ranked corrections for a retry are (1) canonical
two-group container shape and (2) the official `TG1CMM160-980` target version — not the Wi-Fi path.

**Claim B — Toyobaru-Open-Headunit (`ssh-pkg-68rg`), hardware-verified 2026-12-20:** Source:
`Toyobaru-Open-Headunit@d526790441532a968d6677c7e39d91586f1e5fe8: .agents/tasks/ssh-pkg-68rg/
{build-report.md,evidence.md}` (uncommitted working tree at time of citation). Rewrites the
official package to the canonical two-group `NAVIHVOS+NAVILRFS` shape at a fixed candidate version
`TG1CMM161-980` (one patch level above the officially released `TG1CMM160-980`, and above the
installed `TG1CMM160-770`), uses key-only root SSH (`PermitRootLogin prohibit-password`,
`PasswordAuthentication no`, `PermitEmptyPasswords no`), and uses no injected Wi-Fi payload at all —
the user joins an existing network through the unit's own stock Settings → General → Wi-Fi menu,
and the stock Linux network manager supplies DHCP. This exact package was flashed via the stock
dealer-style USB update path on the real 2023 unit and gave root SSH.

**Claim C — this repository's own reference tooling default (`root-ssh/firmware-patch-ssh/
build_rootssh.py`):** Preserves all three input sections rather than rewriting to two, auto-bumps
to `TG1CMM160-981` (one patch level above its own modeled `TG1CMM160-980` baseline, not
`TG1CMM161-980`), and defaults to password-capable root SSH (`PermitRootLogin yes`, no
`PasswordAuthentication no` restriction) with no built-in native-Wi-Fi-only constraint.

**What the docs now state:** [platform.md](../../docs/research/platform.md#verified-exception-2023-tg1cmm-update-package-shape-hardware-proven-2026-12-20)
and [connectivity.md](../../docs/research/connectivity.md#root-ssh-access-paths) state that for the
2023 TG1CMM unit specifically, the hardware-verified configuration — two-group
`NAVIHVOS+NAVILRFS` at `TG1CMM161-980`, key-only root SSH, native settings-menu Wi-Fi join — is the
one that applies, citing the 2026-12-20 hardware verification. GR86's three-section/`160-980`/
SoftAP/passwordless-root configuration (Claim A) is recorded as offline/emulator-validated only,
not hardware-confirmed, and the one observed hardware attempt in this line of work failed before
any flash write began (Claim A, related) for reasons the failing report itself attributes most
likely to container shape and version target, not to the SoftAP-vs-native-Wi-Fi choice.

**Why:** this is the one topic in this consolidation carrying a verified exception to the standing
68RG-wins rule, per the task's explicit instruction: 68RG's own reference-tooling defaults
(Claim C — three sections, `TG1CMM160-981` auto-bump, password-capable SSH) were themselves
rejected in favor of the hardware-tested two-group/`161-980`/native-WiFi/key-only configuration
(Claim B) for this specific 2023 unit, because Claim B is the one with a confirmed successful flash
and working root SSH on real hardware, which outranks both 68RG's own unmodified defaults and
GR86's not-hardware-confirmed alternative. Claim A is not adopted because it has no successful
hardware flash of its own exact build, and the one hardware data point available in that line of
work (Claim A, related) is a failure, not a success — it is recorded as a `[I]`/`[GAP]`-qualified
alternative, not a settled fact, per the evidence scheme in
[docs/research/README.md](../../docs/research/README.md#evidence-labels).

## 2. Root SSH authentication mode for the Linux guest

**Claim A — GR86:** The v3 build's "open" configuration is deliberately passwordless for root
(`etc/shadow` root field emptied, plus an sshd `Match User root` block permitting empty passwords
and password authentication), while leaving the pre-existing `adit-service` account and its global
sshd posture key-only, matching GR86's own v2 baseline.

**Claim B — Toyobaru-Open-Headunit / 68RG (hardware-verified):** Root SSH is key-only
(`PermitRootLogin prohibit-password`, `PasswordAuthentication no`, `PermitEmptyPasswords no`); no
account's password field is emptied or unlocked.

**What the docs now state:** [connectivity.md](../../docs/research/connectivity.md#root-ssh-access-paths)
states the native-WiFi/key-only path as the one that gave root SSH on real hardware; it does not
restate GR86's passwordless-root construction as an alternative credential path, consistent with
this repository's existing sanitization boundary of not detailing access/credential mechanisms
beyond capability-level description. The disagreement is recorded here rather than in the domain
doc because the domain doc's scope is capability, not a side-by-side credential-policy comparison.

**Why:** governed by the same verified-exception reasoning as conflict 1 — Claim B is the
hardware-flashed, hardware-confirmed configuration for the 2023 unit; Claim A has no confirmed
hardware flash of its own exact build.

## Count

2 conflicts recorded.
