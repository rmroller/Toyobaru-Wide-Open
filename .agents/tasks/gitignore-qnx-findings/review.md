# Review: gitignore local-files/ + QNX decomp findings commit

Commit `1a0abdf` ("docs: add QNX decomp findings and gitignore local-files/ policy") adds a `.gitignore` for the repo's 253 GB `local-files/` raw-dump directory plus Python caches and OS cruft, and commits 18 new markdown/JSON research documents covering QNX guest VM extraction, boot chain, filesystem layout, HMI/cluster interfaces, and CAN research. The task scope was commit-locally-only; the original request mentioned pushing to GitHub, but the task brief overrides that with a local-only constraint, and the commit message and report.md both state explicitly that no push occurred. The author redacted a DES crypt password hash found mid-task in one finding before staging it.

**Verdict**: APPROVED

## High-level view

The `.gitignore` covers all four required patterns (`local-files/`, `__pycache__/`/`*.pyc`, `.DS_Store`, `Thumbs.db`) and nothing under `local-files/` is tracked in the repo. The commit's 19 files are all plain text (markdown and one JSON function-map), topping out at 993 KB. No push occurred — `origin/main` sits at `1bfd040` while local `main` is 7 commits ahead at `1a0abdf`.

The one secret encountered mid-task, a DES crypt hash for the QNX guest's root account, was redacted from the finding before staging; the report.md documents this explicitly and the committed text confirms the hash itself is absent, replaced by a description of the hash type. A VIN/serial regex sweep over the full diff turned up no false negatives — the only 17-character alphanumeric matches are sha256 digests and API function-table strings, not vehicle identifiers.

The author was conservative about scope: large working-tree directories with compiled `.so` files, multi-gigabyte firmware packages, and a 253 GB raw-dump tree were deliberately left untracked and ungitignored rather than guessed on, with the rationale recorded in report.md's "open questions" section. Two files (`qnx-re/findings.md` and `qnx-re/scripts/analyze_canmid.py`) show as modified in the working tree but are not part of this commit — they're pre-existing uncommitted edits outside this task's scope.

<details>
<summary>Issues (0)</summary>

No blocking or non-blocking issues found.

</details>

<details><summary>Details</summary>

### .gitignore ordering

`git ls-files | grep '^local-files/'` returns nothing — the directory was never tracked, so the ignore rule is prophylactic rather than a retroactive untrack-and-reignore. That ordering matters: an untrack-after-the-fact would still leave the dump content reachable in earlier history.

### Binary/dump check on the committed file set

`hu-functions-map.json` (993 KB, the largest file in the set) is a structured function-name map (`"usr/bin/AnimationManager": {...}`), not a serialized binary or firmware blob, despite being the one non-markdown file. No `.img`, `.pkg`, `.so`, `.zip`, `.pcap`, or similar artifact appears in `git show --stat HEAD`.

### Secret redaction (QNX root password hash)

`.agents/tasks/qnx-vm-dump/report.md` as committed reads "Root password is a traditional DES crypt hash (DES is 8-char-limited and crackable offline); hash redacted from this report, see local copy." The actual hash value (`E4m.vvfkKBbRo`, salt `E4`, per report.md's own description of what was removed) does not appear anywhere in the diff, confirmed by direct search against the committed blob.

### VIN/serial sweep — false positives only

A regex sweep for private-key headers, `password=`/`secret=` patterns, AKIA-style AWS keys, and 17-character VIN-shaped strings across the full `git show HEAD` output returned only false positives: sha256 hashes (64 hex chars, containing 17-char alphanumeric substrings) and CSR/Bluetooth API function names from the function-map JSON. No vehicle identifiers, serial numbers, or credentials are present.

### Scope boundary on excluded paths

report.md's "open questions" section documents, per path, why `wireless-carplay/` (compiled `.so` files, a pickle file), `root-ssh/build-ssh-package-v3/` (7.4 GB including multi-GB firmware `.pkg`/`.img` files and an SSH public key), `headunit-emu/{experiments,linux-hmi,paired-a14,tools}` (compiled binaries, VM/QEMU tooling), `docs/reference/` (an unreviewed zip and PDF), and most `.agents/tasks/*` subfolders were left both untracked and un-ignored rather than committed or guessed into the ignore file. Large binary-bearing trees are flagged for a follow-up pass instead of being swept into either side of the ignore boundary without individual review.

### No-push verification

`git reflog show origin/main` shows the remote ref's last update was a push predating this session (`update by push` at `1bfd040`), with no subsequent push entries, consistent with `git status -sb` reporting `ahead 7`.

</details>

<details>
<summary>File map</summary>

- `.gitignore` — new, adds `local-files/`, `__pycache__/`, `*.pyc`, `.DS_Store`, `Thumbs.db`.
- `.agents/tasks/qnx-vm-dump/report.md` — new, QNX guest VM extraction/decompilation findings (IFS, boot chain, basefs AIR/SWF, live-access path), with password hash redacted.
- `docs/research/README.from-open-headunit-research.md` — new, pointer doc.
- `docs/research/connectivity/projection/{README.md,comparison-platforms.md}` — new, CarPlay/projection research.
- `docs/research/connectivity/ssh-access/README.md` — new, SSH access findings.
- `docs/research/connectivity/usb/README.md` — new, USB findings.
- `docs/research/diagnostics/README.md` — new, diagnostics research notes.
- `docs/research/emulator-results/linux-hmi/{README.md,inventory.md}` — new, emulator result write-ups.
- `docs/research/emulator-results/paired-a14/README.md` — new, paired-device emulator notes.
- `docs/research/interface/center-display/README.md` — new, center-display interface findings.
- `docs/research/interface/instrument-cluster/{README.md,textures.md}` — new, cluster interface and texture findings.
- `docs/research/platform/architecture/{README.md,hu-functions-map.json}` — new, platform architecture doc and function-name map.
- `docs/research/platform/filesystems/README.md` — new, filesystem layout findings.
- `docs/research/platform/updates/README.md` — new, update-mechanism findings.
- `docs/research/vehicle-data/can/README.md` — new, CAN research findings.

Full diff: `git -C "d:/Downloads/Kiro WorkSpaces/Toyobaru-Wide-Open" show 1a0abdf`

</details>
