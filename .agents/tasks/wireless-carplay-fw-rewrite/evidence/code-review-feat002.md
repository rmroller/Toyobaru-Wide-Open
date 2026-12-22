# Kiro code-quality review — FEAT-002 authored/modified files

Scope: changes to `root-ssh/build-ssh-package-v3/build_custom_pkg.py`, `validate_pkg.py`,
`gate_sim.py`, and the glue scripts used to edit the rootfs and build the package. Prioritized,
concise; no unrequested refactors were made.

## High impact

1. **`gate_sim.py` is still `sys.argv`-scraped, not `argparse`.** It now has `--current`,
   `--assy`, `--basepkg`, `--csv`, `--fast` all parsed by hand with
   `sys.argv.index(...)`. That is fragile (no validation, silent on a missing value) and
   inconsistent with `build_custom_pkg.py`/`validate_pkg.py`, which use `argparse`. Converting
   `main()` to `argparse` would remove a class of silent-misparse bugs. Left as-is to keep the
   diff minimal and avoid touching the gate logic, but it is the top candidate for a follow-up.

2. **`gate_sim.py` G0 prints a hardcoded `version=TG1CMM160-980` label** in the "canonical
   layout" PASS line even though the real gate (G3/G4) reads the actual version from the
   package. Cosmetic, but it reads as a contradiction next to the G3 line that correctly shows
   `TG1CMM161-980`. Worth parameterizing that string with the detected version.

3. **Default paths in `gate_sim.py` now encode a workspace-relative firmware location**
   (`../../local-files/local-data/firmware/us/a14`). That is correct for this repo but is an
   implicit layout dependency. A short module docstring note (or requiring `--basepkg`/`--csv`
   explicitly) would make the coupling obvious to the next caller.

## Medium impact

4. **Version-bump duplication across the three tools.** `SOURCE_VERSION`/
   `DEFAULT_TARGET_VERSION` (builder), `DEFAULT_EXPECTED_VERSION` (validator), and the
   `--current` default (gate_sim) all independently hardcode the `TG1CMM16x-980` strings. They
   are consistent now, but a single shared constant module would prevent them drifting apart.

5. **The rootfs edit moved from `debugfs -w` to a WSL loop mount.** This was the right call —
   `debugfs write` silently fails when the host source path contains spaces (it splits args on
   whitespace), and `debugfs mkdir` left `/home/root/.ssh` with an inconsistent parent link
   count that `e2fsck -fy` would relocate to `lost+found`, orphaning `authorized_keys`. The
   mount-based path produces an `e2fsck -fn`-clean image directly. Recommendation: fold this
   lesson back into `build_rootssh.py`'s `create_image()` (which still uses `debugfs` and
   asserts a space-free C: path) so the known-good builder gains the same robustness.

## Low impact / nits

6. **Glue scripts under `C:\zigbuild\`** (`extract_rfs.py`, `ver_patch.py`, `edit_mount.sh`,
   etc.) are scratch build tooling, not committed source. If this build is to be reproducible,
   they should be promoted into the task's `package/` folder with a short README rather than
   left in a temp directory.

7. **`build_custom_pkg.py` version-bump edits the copied descriptor bytes in place.** The guard
   (`counted_string(...) != SOURCE_VERSION` → raise) is good defensive practice and matches the
   project's "verify, don't hope" convention. No change needed; noted as a positive.

Overall: the validator/builder changes are small, parameterized, and preserve the existing
"verify every invariant" posture. The main debt is `gate_sim.py`'s hand-rolled arg parsing,
which predates this task.
