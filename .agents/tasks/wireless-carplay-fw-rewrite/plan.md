# Plan — wireless CarPlay firmware/driver rewrite, packaged as one ALLUPD-NAVI.pkg

Scope recap: offline-only (car disconnected). Primary vector is a WLAN driver rewrite that
brings up a dedicated AP-type VIF at boot, documented against
`.agents/tasks/investigate-vif-disassociate/report.md`. The 403 KB WLAN firmware-personality
byte patch stays a documented, open-dependency OPTION (not claimed verified). Deliverable: one
built, structure-validated `ALLUPD-NAVI.pkg`, emulation evidence, and a report that is honest
about what is and is not proven offline, ending in exact on-car steps for the next session.

## Decomposition decision

This work splits into two large, nearly independent units:

- **FEAT-001 (driver rewrite + emulation).** Produces one output artifact: a patched
  `unifi_sdio.ko` (or equivalent instructions/tooling) plus the emulation evidence and findings
  about whether boot-time AP-VIF bring-up alone is sufficient, or whether it still depends on the
  undischarged firmware-side refusal.
- **FEAT-002 (package + shim + report).** Consumes FEAT-001's driver artifact by filename/hash
  only — it does not need to know how the driver was patched, only which file to embed and what
  its sha256 is. It builds the two-group package, installs the shim, bakes in the AP bring-up
  config/scripts, validates structure, and writes the final report (including the honest-limits
  section and the next-car-session steps).

FEAT-002 cannot start meaningfully until FEAT-001 has produced its artifact (the package
embeds the driver file and records its hash in the report), so the two run **in sequence**, not
in parallel, in the same checkout. This is restructured into two separate implement-review
loops below.

## Key findings from exploration (ground truth driving both FEATs)

1. **PTDL/ptest offline vector is closed, with evidence, not a new path.** The notification's
   `ptest_unifi_93xx_a07_ptdl.xbv` (sha256 `4f948f02…ca36c7`) is the *same* ptest file already
   analyzed in `.agents/tasks/r2-hcf-patch-authoring/report.md`: softmac **build 1839**
   ("Amber D03 Shadow RAM firmware image"), a separate RF-test personality from the fielded
   **build 1885** patch0 that's actually running. That report already concludes, on evidence
   (full `0x8042` reference scan): *"the ptest image has zero 0x8042 references and no AP
   machinery — it is an RF-test personality, not an AP donor."* I extracted `libptest.so`
   (sha256 `8156d224…0cbd8`, 7,756,296 B) from `local-files/hu-dump-2026-12-20/rootfs.tar.gz`
   this session (the prior extraction attempt left an empty log) and confirmed by symbol table
   it is a **userspace SDIO/HIP bus-master re-link of the unifi driver stack**
   (`unifi_init_card`, `sdio_read_f0/write_f0`, `unifi_bulk_rw`, `unitest_download_firmware`,
   `unihosttran_download_ptest_fw`) — a tool for driving the physical chip directly over SDIO,
   not something that can inject a patch at firmware-load time without the live chip. Loading
   the ptest xbv would also replace the whole WLAN personality with a non-AP RF-test build, which
   is the wrong firmware entirely. **Conclusion: no new offline-authorable firmware vector.** The
   driver rewrite remains the primary vector; the XBV/PTDL byte-patch to the *1885* patch0 stays
   the documented, open-dependency option it already was.
2. **`cpident.conf` and the shim's install path are not missing — the setup step's read-only
   check pointed at a path that systemd never serves on the stock image.** The file exists at
   `wireless-carplay/cpident.conf` (`[Service]\nEnvironment=LD_PRELOAD=/usr/lib64/gr86_cp_ident_shim.so\n`).
   Its target install path, confirmed from the extracted stock unit
   (`local-files/local-data/firmware/us/a14/extracted/linux/lib/systemd/system/ipod-player.service`,
   `ExecStart=/bin/iPodPlayerCore.out`), is the systemd drop-in
   `/etc/systemd/system/ipod-player.service.d/cpident.conf`. The built shim `.so` to ship is
   `local-files/local-data/build-cp-ident-shim/gr86_cp_ident_shim.so` (28,600 B); its source of
   truth is `wireless-carplay/gr86_cp_ident_shim.c` + `.map` (not the `headunit-emu/experiments`
   duplicate). FEAT-002 rebuilds it from source with zig for a reproducible, hash-recorded
   artifact rather than trusting the pre-built file blindly.
3. **The "lost" two-group package builder is not lost — it already exists, more rigorously
   than `build_rootssh.py`.** `root-ssh/build-ssh-package-v3/build_custom_pkg.py` splits the
   **official 3-group** stock package (`NAVIQRFS`+`NAVILRFS`+`NAVIHVOS`,
   `local-files/local-data/firmware/us/a14/ALLUPD-NAVI.pkg`, confirmed 4,339,236,930 B — matches
   its hardcoded `OFFICIAL_SIZE`) down to the canonical **two-group** target
   (`NAVIHVOS`+`NAVILRFS`, header 0xd74, offsets `0x64`/`0xbf8`, total 3,710,090,770 B,
   version `TG1CMM160-980`), copying `NAVIHVOS` byte-for-byte, replacing only
   `NAVILRFS/Linux_rfs.img`, and recomputing `NAVILRFS/HASHLISTEX.DAT`'s CRC32 record.
   `validate_pkg.py` in the same directory independently re-derives and checks every structural
   invariant the task's "what proves the work done" section asks for (two groups in order, 19
   NAVIHVOS entries byte-identical, contiguous data to EOF, HASHLISTEX CRCs, rootfs match), and
   `gate_sim.py` replicates the on-unit soft_vup acceptance gates (G1–G8: header bounds, TOC,
   integ check, version-string gate, KEY_REVOKE absence, CRC32, signed-entry identity, CSV assy
   match). `local-files/local-data/ssh-pkg-68rg/build/validation.txt` is this exact tool's
   `ALL GATES PASS` output for the already-accepted wired-SSH package — the structural target to
   reproduce. FEAT-002 therefore **adapts `build_custom_pkg.py`/`validate_pkg.py`** (point them
   at this task's rootfs edits and new version string) instead of reconstructing a lost script
   from scratch.
4. **The bzImage/linux.config-untouched requirement is enforced by construction, not by
   discipline.** `build_custom_pkg.py` only ever replaces `NAVILRFS/Linux_rfs.img` and
   `NAVILRFS/HASHLISTEX.DAT`; every `NAVIHVOS` entry (which holds `bzImage`, `bzImage.sign`, and
   `linux.config_1..6` + `.sign`) is copied byte-for-byte from the official source and
   `validate_pkg.py`'s `validate_hvos_identity` fails loudly on any divergence. No code change is
   needed to satisfy "signed bzImage and linux.config remain byte-untouched" — FEAT-002 just
   needs to not touch the NAVIHVOS group and to run the existing validator.
5. **The driver rewrite's emulation precedent is targeted unicorn function harnesses, not a
   booted kernel/hwsim VM.** `wireless-carplay/verify_csr_ap_config.py` + `verify_beacon.py`
   already load `unifi_sdio.ko`'s stock build (sha256 `588a9fe3…eafb`) into Unicorn, walk
   `.rela.text` to resolve/stub externs (kernel calls like `strstr`/`strncmp` get trivial Python
   callbacks; `CSR_WIFI_HIP_LOG_ID` gets a dummy address; everything else resolves to its real
   section address), then call one function by ELF symbol with crafted register/stack state and
   assert on the resulting memory. `wireless-carplay/xbv/modecomb_emu.py` does the same pattern
   against `csr_wifi_application` for the `0x8042` validators. There is **no existing hwsim/mac80211
   VM harness** anywhere in the workspace (`headunit-emu/` has no `insmod`/`modprobe`/hwsim
   references). FEAT-001's new VIF-bring-up harness must follow the `verify_csr_ap_config.py`
   pattern against the documented VIF functions (`CsrWifiHipVifModeSetReq` .text `0x38bd9`,
   `CsrWifiHipPacketSchedulerVIFAssociate` .text `0xe0cb`, `CsrWifiHipInterfaceAddReq` .text
   `0x39eab` → `CsrWifiHipInterfaceRegisterInd` .text `0x26c7d`, `CsrWifiHipVifAddReq` .text
   `0x39ff3`) — this is new tooling, not a reuse of an existing driver-level emulator, but it
   reuses a proven methodology.
6. **A corrected understanding supersedes an earlier report.** `investigate-apstart-eopnotsupp/report.md`
   (earlier) states `CsrWifiRouterCtrlInterfaceAddReqHandler` "forwards the request to the
   firmware via `CsrWifiHipInterfaceAddReq`". `investigate-vif-disassociate/report.md` (later,
   full-body-walk verified) explicitly corrects this: `InterfaceAddReq` is **host-local netdev
   registration only** — no HIP send exists anywhere in that call chain. The firmware-side
   interface add is a *different*, still-undetermined wire signal (SME-prim `InterfaceAddReq`
   0x404/0x15, sigid unresolved — report Q6-B/GAP 3). The plan and report must use the corrected
   (later) reading throughout.

## Open decisions and their resolutions (recorded per the brief's instruction)

- **VIF/interface layout for boot-time AP bring-up:** use **tag 1, vifIndex 2, mode 3 (AP)**,
  leaving tag 0 (the production station interface, vifIndex managed separately) and the packet
  scheduler's 3rd slot (vifIndex ≤ 2 per the report) untouched. This is exactly the layout the
  report's Q6-C already specified and byte-counted (`InterfaceAddReq(tag=1)`,
  `VifAddReq(tag=1, vifIndex=2)`, `ModeSetReq(tag=1, mode=3)`); reusing a documented, already
  wire-format-verified layout is more reversible and better evidenced than inventing a new one.
  Rationale recorded in FEAT-001.
- **Delivery form of the driver change:** ship a **binary patch to the fielded Patch-A
  `unifi_sdio.ko`** (sha256 `320fb1bb…1079`), not a from-source rebuild — there is no driver
  source in this workspace (it is vendor binary-only, characterized entirely through
  disassembly), so "rebuilding" would mean writing a clean-room reimplementation, which is far
  higher risk and unverifiable against the real binary's behavior for the parts not being
  changed. The boot-time AP-VIF bring-up itself is **not** a code patch inside the `.ko` at all —
  per the report, every VIF-lifecycle action is driven by userspace RouterCtrl writes to
  `/dev/unifi0`, so "rewriting the driver" concretely means: (a) the existing 1-byte Patch C
  (file offset `0x28C42`, `0x74`→`0xEB`) applied on top of the already-fielded Patch A, so a
  second RouterCtrl client can open `/dev/unifi0` without evicting `proc_tel`, plus (b) a new
  small boot-time client binary that performs the documented `InterfaceAddReq`/`VifAddReq`/
  `ModeSetReq` write sequence and is wired to run automatically at wifi-on. The on-unit
  stock-vs-patched backup convention (`cp … .orig` before flashing) is preserved and documented
  in the report exactly as Patch A's and Patch C's own write-ups already specify.
- **0x8042 role-table config / `carplay.cfg` `vocoderInfo`:** ship as **config-file edits
  inside the package's `NAVILRFS` rootfs image** (the same debugfs-based ext4 edit mechanism
  `build_rootssh.py` already uses for the SSH payload), not as a boot script. The `0x8042` HCF
  record and `vocoderInfo` uncomment are static file content with a known target path and byte
  pattern (risk 2's "one uncommented line"); a boot script only adds a runtime failure mode and
  moot complexity for a static file edit debugfs can place directly. The AP-VIF bring-up
  **client invocation** (not the config) still needs an on-boot *trigger*, which is a systemd
  unit — minimal "glue", not where the policy content lives.

## Honest limits that must survive into the final report

- The driver rewrite guarantees that a packet-scheduler AP-mode VIF instance exists on tag 1 at
  boot/wifi-on and that `ModeSetReq(tag 1, mode 3)` will not hit the disassociate-0xFFFF path
  (because `VIFAssociate` on mode 3 creates the instance it would later need to tear down). It
  does **not** by itself guarantee the firmware accepts `AP_BSS_START`/`ApStartReq` on that
  interface — per Q6-D of the vif-disassociate report, whether the firmware's status-4/6 refusal
  is keyed on interface type (which tag-1 bring-up would fix) or on config content/personality
  (which it would not) is explicitly an on-car-only discriminator today. No XAP5 disassembler
  exists publicly and the one candidate alternative offline path (ptest PTDL/libptest.so) is now
  confirmed closed (finding 1 above). The report must say this plainly and route the
  discriminating test (report's Q6-A/Q6-B/Q6-C) to the next on-car session.

---

## FEAT-001 — WLAN driver rewrite (AP-VIF-at-boot) + emulation verification

See `FEAT-001-driver-rewrite.md` for the authoritative step list, acceptance criteria, and
verification commands. Summary: build and apply Patch C to the fielded Patch-A `unifi_sdio.ko`;
author a small static RouterCtrl client that performs the documented tag-1 AP-VIF bring-up
sequence; wire it to run at boot/wifi-on; build a new unicorn harness (following
`verify_csr_ap_config.py`'s pattern) that emulates `CsrWifiHipVifModeSetReq` and
`CsrWifiHipPacketSchedulerVIFAssociate`/`Disassociate` to prove the mode-3 bring-up creates the
VIF instance and never reaches the 0xFFFF disassociate-failure branch; write findings that state
exactly what was and was not proven.

## FEAT-002 — ALLUPD-NAVI.pkg two-group builder, shim integration, final report

See `FEAT-002-package-and-report.md`. Summary: rebuild the iAP2 shim from source with zig;
assemble the NAVILRFS rootfs edits (wired-SSH payload semantics + shim drop-in + AP-VIF boot
trigger + 0x8042/vocoderInfo config edits); adapt `build_custom_pkg.py`/`validate_pkg.py`/
`gate_sim.py` to build and validate the two-group package against the official stock source;
write the final report covering driver, package, decisions, honest limits, and next-car-session
steps; run the Kiro code-quality review over all authored code.

## Digest

| File | Block | Test | Verified today |
|---|---|---|---|
| `.agents/tasks/investigate-vif-disassociate/report.md` | whole doc (read-only source) | — | Read in full; is the authoritative, later-corrected account (supersedes `investigate-apstart-eopnotsupp/report.md`'s InterfaceAddReq claim). |
| `.agents/tasks/r2-hcf-patch-authoring/report.md` | ptest/XBV analysis section | — | Read; confirms the notification's PTDL file is the already-analyzed non-AP ptest build 1839. |
| `local-files/local-data/firmware-re/extract_libptest.py` | whole script | manual run | Ran it this session: extracted `libptest.so` (sha256 `8156d224…0cbd8`) from `local-files/hu-dump-2026-12-20/rootfs.tar.gz`; confirmed by symbol scan it is a live-SDIO bus-master tool, not an offline patch-injection path. |
| `wireless-carplay/xbv/xbv_tool.py` | `map`/`ptdl` subcommands | manual run | Ran `map --verbose` and `ptdl` against `ptest_unifi_93xx_a07_ptdl.xbv`; confirms build 1839, 27 PTDL records, no `0x8042`-shaped AP role-table writes. |
| `wireless-carplay/gr86_cp_ident_shim.c` / `.map` / `cpident.conf` | whole file | `wireless-carplay/verify_cp_ident_shim.py` (existing) | Read; `cpident.conf` already exists at the correct content; install path confirmed from the extracted stock `ipod-player.service`. |
| `root-ssh/build-ssh-package-v3/build_custom_pkg.py` | `build()`, `parse_source_header()`, `select_groups()`, `rebuild_hashlistex()` | none yet (FEAT-002 adapts it) | Read in full; confirmed `OFFICIAL_SIZE`/`OFFICIAL_SHA256` match the real stock pkg at `local-files/local-data/firmware/us/a14/ALLUPD-NAVI.pkg` (4,339,236,930 B). |
| `root-ssh/build-ssh-package-v3/validate_pkg.py` | `validate_structure()`, `validate_hvos_identity()`, `validate_hashlistex()` | self-contained CLI | Read in full; matches every structural requirement in the task's "what proves the work done" section. |
| `root-ssh/build-ssh-package-v3/gate_sim.py` | `main()` (G0–G8) | self-contained CLI | Read in full; replicates the soft_vup on-unit acceptance gates. |
| `wireless-carplay/verify_csr_ap_config.py` / `verify_beacon.py` | `decoder()` / `from_image()` | self-contained | Read in full; this is the unicorn-harness pattern FEAT-001's new VIF harness must follow. |
| `wireless-carplay/xbv/modecomb_emu.py` | `check()`, `CANDIDATES` | self-contained | Read; precedent for unicorn-validating a candidate config blob against the app's own validators. |

See `FEAT-001-driver-rewrite.md` and `FEAT-002-package-and-report.md` for the full per-file
digests of files each FEAT will create or modify.
