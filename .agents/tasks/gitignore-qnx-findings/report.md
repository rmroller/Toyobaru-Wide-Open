# gitignore + QNX decomp findings — report

## Commit
- Hash: `1a0abdf`
- Message: `docs: add QNX decomp findings and gitignore local-files/ policy` (full body records the checks run — see `git show 1a0abdf`)
- **No push was performed.** The original request said "online github repo," but the hard constraint for this task was commit locally only; pushing `main` to `origin` is left to the user.

## .gitignore (repo root)

```
local-files/
__pycache__/
*.pyc
.DS_Store
Thumbs.db
```

Rationale per pattern:
- `local-files/` — 253 GB directory: raw head-unit dumps, firmware images, `hu-dump-2026-12-20`, `ranktec-analysis`, a firmware-update zip, car-logger/CP1CCU_DREC captures, migrated-root-docs. Matches the README's explicit ban on "firmware or dump images, raw captures, ... generated output" verbatim. Not walked for size (253 GB, out of scope to scan); excluded wholesale per existing size/description already known.
- `__pycache__/`, `*.pyc` — Python bytecode caches produced by the repo's analysis scripts (e.g. `.agents/tasks/qnx-re/scripts/__pycache__/`, `wireless-carplay/__pycache__/`, `root-ssh/build-ssh-package-v3/__pycache__/`). Pure build byproduct, regenerable, not source.
- `.DS_Store`, `Thumbs.db` — standard OS cruft, not currently present but requested explicitly.

## Paths added (and why)

All of these are plain-text markdown/JSON research documents, checked individually for size and content (not just by name):

| Path | Size | Why added |
|---|---|---|
| `.agents/tasks/qnx-vm-dump/report.md` | 6 KB | The QNX guest VM extraction/decompilation findings doc: IFS image decode, QNX6 filesystem layout, boot chain, basefs AIR/SWF decode, live-access path. The core "QNX decomp findings" the task asked for. Redacted — see below. |
| `docs/research/README.from-open-headunit-research.md` | 1.4 KB | Short pointer doc, no binaries/secrets. |
| `docs/research/connectivity/**` (projection, ssh-access, usb) | ~20 KB total | Sanitized markdown findings on CarPlay/projection comparison, SSH access, USB. |
| `docs/research/diagnostics/README.md` | 8.7 KB | Diagnostics research notes, markdown only. |
| `docs/research/emulator-results/**` (linux-hmi, paired-a14) | ~36 KB | Emulator result write-ups, markdown only. |
| `docs/research/interface/**` (center-display, instrument-cluster) | ~42 KB | HMI/cluster interface findings, markdown only. |
| `docs/research/platform/**` (architecture, filesystems, updates) | ~1 MB (dominated by `hu-functions-map.json`, 993 KB) | Platform architecture/filesystem/update research; `hu-functions-map.json` is a structured function map (text JSON), not a binary or dump. |
| `docs/research/vehicle-data/can/README.md` | 30 KB | CAN research findings, markdown only. |

`.agents/tasks/qnx-re/scripts/out/met_table.json` and `middraw_recipes.json` were already tracked in a prior commit (not part of this change); confirmed via `git status`, no action needed.

Checked and staged `git diff --cached --stat`: 19 files, 26,820 insertions, 0 deletions, all text, largest file 993 KB. No binaries, images, firmware, or VM images in the diff.

## Paths excluded from this commit (left untracked, not gitignored)

These were inspected individually and found to be working trees with generated/binary output, not QNX decomp findings docs, so they're out of scope for this commit. They are **not** gitignored either — leaving them as open items for a separate, dedicated pass rather than silently hiding or guessing on them:

- `wireless-carplay/` (161 files, 1.46 MB) — Bluetooth/CarPlay wireless research: compiled `.so` files (`carplay_adapter.so`, `gr86_wiap_shim.so`, `wifi_reply.so`), a pickle file (`csr_eir_callgraph.xrefs.pkl`), many scripts. Not QNX findings.
- `root-ssh/build-ssh-package-v3/` (125 files, 7.4 GB including `work/`) — SSH firmware-patch build tooling; `work/` contains multi-GB firmware package builds (`ALLUPD-NAVI-ssh-*.pkg`, `Linux_rfs*.img`, each 3.6–3.7 GB) and an SSH public key (`gr86_owner.pub`). Clearly generated/build output per README policy; not touched.
- `headunit-emu/experiments/`, `headunit-emu/linux-hmi/`, `headunit-emu/paired-a14/`, `headunit-emu/tools/*` — large lab working trees (compiled `.so`, `.pyc`, patches, VM/QEMU tooling, 1.9 MB `qnx700_tree.txt`, etc.). Related to QNX/graphics emulation infrastructure, not QNX decomp findings documents.
- `docs/reference/` (68rg, compatibility, firmware, provenance subfolders, ~7.4 MB) — includes a 1.9 MB zip (`68RG-main.zip`) and a 1.4 MB PDF bulletin; mixed reference material, not reviewed file-by-file for this task since it isn't QNX findings.
- Most `.agents/tasks/*` subfolders (`build-from-68rg`, `emu-68rg`, `emu-cluster-1to1`, `firmware-ap-enable`, `r2-hcf-patch-authoring`, `repair-emulator-ssh-68rg`, `stage2-apps` (62 MB, mostly PNG screenshots), `wireless-carplay-fw-rewrite` (contains an 11 GB `package/` with firmware `.img`/`.pkg` files), etc.) — these are task working directories for unrelated engineering efforts (emulator builds, firmware packaging, wireless bring-up), not QNX decomp findings. `wireless-carplay-fw-rewrite/package/` in particular holds the same multi-GB firmware images as `root-ssh/build-ssh-package-v3/work/` and should likely be gitignored in a follow-up (see open questions).

## Secrets found and excluded

- `.agents/tasks/qnx-vm-dump/report.md` originally contained the QNX guest's root account password as a DES crypt hash (`E4m.vvfkKBbRo`, salt `E4`). This is a credential per the README's exclusion list. **Redacted before commit**: replaced the hash with a description of the hash type and crackability, keeping the substantive finding (sshd allows root login, DES-limited password) while dropping the actual secret value. The on-disk working copy was edited in place (not just filtered from git); the finding content is otherwise unchanged.
- No other matches for private-key headers, `password=`/`passwd=`, AWS-style API keys, VINs, or serial numbers in the staged diff (grepped with `git diff --cached` after staging).

## Open questions (left uncommitted, not guessed)

1. **`root-ssh/build-ssh-package-v3/work/` and `.agents/tasks/wireless-carplay-fw-rewrite/package/`** both contain multi-GB firmware images/packages (`ALLUPD-NAVI*.pkg`, `Linux_rfs*.img`, 3.6–3.7 GB each). These clearly match the README's firmware/dump exclusion and are strong gitignore candidates, but they sit inside otherwise-mixed task folders (some scripts/docs in the same tree may be fine to add). Whether to gitignore just the `work/`/`package/` subpaths or the whole parent folder is a scope decision beyond "QNX decomp findings" and is left open.
2. **`wireless-carplay/` and `headunit-emu/tools|experiments|linux-hmi|paired-a14`** contain a mix of scripts, compiled binaries (`.so`), and one `.pkl`/large `.txt` dump (`qnx700_tree.txt`, 1.9 MB). These are legitimate engineering artifacts but weren't part of the "QNX decomp findings" ask and weren't individually triaged file-by-file for secrets/size in this pass. Recommend a dedicated review pass.
3. **`docs/reference/`** (68rg zip, firmware PDF bulletin, provenance) wasn't reviewed in depth since it's reference material rather than QNX findings; the zip and PDF may be legitimate reference artifacts per the README's "`root-ssh/`...engineering references" allowance, but that wasn't confirmed here.

None of the above were added or gitignored — they remain untracked, exactly as `git status` showed them before this task, pending a separate decision.
