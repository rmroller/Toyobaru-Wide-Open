# Copy coverage

This workspace was assembled from the local GR86 materials on December 19, 2026. The [source index](research-sources.md) identifies the reports and passages used in each consolidated topic. The local file map at `local-data/provenance/file-map.csv` records the source and destination of individual copied files, including large inputs.

| Source collection | Where the material went |
|---|---|
| Firmware research and agent notes | Architecture, filesystems, projection, vehicle data, cluster assets, diagnostics and the version matrix. Firmware inputs and raw evidence live under `local-data/`. |
| Three Toyobaru checkouts | Overlapping reports became topic pages. The findings-sync checkout supplied the corrected tools and reference data. The display checkout supplied the Linux HMI launcher, guest sources and native meter integration. |
| Portable emulator | The paired A14 source kit, pinned patches and offline verification suite are together under [emulation/paired-a14](../../emulation/paired-a14/README.md). |
| USB Ethernet evidence review | The isolated QEMU experiment, historical observations, service bulletin and USB findings. |
| CP1CCU diagnostic export and review | Raw Linux/QNX artifacts stay local. Hardware identity, compositor geometry and retained-crash observations are consolidated in research and reference. |
| Windows emulator shortcuts | Repository-relative PowerShell launchers replace links into the old workspace. The paired bench still uses its staged runtime. |

The copy excludes old Git histories, duplicate checkouts, superseded narrative drafts, transient build runs, and exploit-development or access-bypass material. The Windows directory copies include regular files. The A14 filesystem images retain the original guest filesystem structure. Build-cache symbolic links, transient runtime directories, and diagnostic-export empty directories are outside the file map. Historical screenshots, logs and program outputs retain their original contents.

Copied files were compared byte-for-byte by SHA-256 before changing working paths. The relocation changed tool defaults, local launchers, the copied VM input manifest and the backing-file references in two copied overlays. The portable source distribution retains its own integrity manifest.

## Source revisions and attribution

The three local checkouts were at the following revisions. Imports include the local working files at copy time.

| Checkout | Revision |
|---|---|
| Toyobaru-findings-sync | 91b10f230346 |
| Toyobaru-vm-display | d44171967b2c |
| Toyobaru-Infotainment-Turbo | abd3e73a53aa |

Toyota’s service bulletin supplies the US update ladder. Subaru’s STARLINK manual and Denso’s FCC filing identify the radio. The project used QEMU for emulation, Adobe AIR tools and FFDec for the interface, and filesystem/symbol inspection for the platform inventory. The [projection comparison](../../research/connectivity/projection/comparison-platforms.md) and [CAN research](../../research/vehicle-data/can/README.md) identify their external projects and community sources. The original source kit and third-party tools retain their included notices.

## Verification on the receiving workspace

- Compared 20,087 copied files (13.66 GiB) against the source files using SHA-256 before adapting working paths.
- Checked 179 relative Markdown links, parsed the Git-visible Python files and verified that Git excludes every file under the local data directory.
- Booted the relocated Linux HMI bench, checked the 800 × 480 stock compositor image and captured the factory Home grid on surface 4097.
- Ran the 17 HMI, DLT and ATF regression tests successfully.
- Verified the paired kit’s 400 listed source files and ran its 441-test suite on both hosts. Windows skipped 58 platform-dependent tests and Ubuntu skipped 22. Both suites passed. The previously staged paired runtime passed check-only validation.
- Re-ran the wireless CarPlay component and simulated-radio bench. Pairing, IP connectivity, discovery and reconnect checks passed. This run used virtual peers.
