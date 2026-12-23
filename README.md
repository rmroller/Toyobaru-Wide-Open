# Toyobaru Wide Open

Toyobaru Wide Open is an owner-focused research and development project working toward end-user-friendly modification of Toyota GR86 and Subaru BRZ Denso head units. The project documents what is known, identifies what still needs validation, and keeps the work grounded in evidence rather than promising consumer-ready features that have not been demonstrated.

## Project status

This repository is technical research and component work, not an end-user modification package. It does not currently provide a supported installer, a complete recovery process, or a validated path to consumer-ready wireless projection, cluster customization, telemetry, or other modifications. Head-unit software and hardware vary by market, release, and vehicle. Any future end-user workflow must be reproducible, reversible where possible, and validated on the intended platform before it is presented as supported.

## Research and evidence

The [research index](docs/research/README.md) consolidates the project's public findings by platform, vehicle data, interfaces, connectivity, diagnostics, emulation, personalization, and applications.

Research documents label evidence as **[V] Verified**, **[I] Inferred**, **[E] External/unverified**, or **[GAP] Unknown**. When research conflicts about access, update packages, or emulator behavior, the existing **68RG** material in this repository takes precedence. See the [source register](docs/research/sources.md) for pinned source revisions and exclusions.

## Repository contents

- [`docs/research/`](docs/research/README.md) contains the living research summaries, evidence limits, and source provenance.
- [`headunit-emu/`](headunit-emu/README.md) contains technical emulator documentation. Its workflows require target-specific inputs and, for some checks, private lab material that is not part of this repository.
- [`root-ssh/`](root-ssh/firmware-patch-ssh/README.md) contains existing low-level 68RG research components. They are engineering references, not end-user instructions or supported modification procedures.

## Contributing research

Contributions should add sanitized, reproducible evidence with its method and source. Do not commit firmware or dump images, raw captures, credentials, keys, private identities, VINs, serial numbers, generated output, or uncommitted work from other repositories. Record unknowns and limitations alongside positive results.

## License
The project's own code and documentation are released under the [MIT License](LICENSE).

Third-party material is not covered by the MIT License and keeps its own terms. This includes:
- hp3721's [68RG](https://github.com/hp3721/68RG) repository, kept locally as a provenance snapshot under `docs/reference/68rg/` (not tracked), and the 68RG-derived code in `headunit-emu/` and `root-ssh/`. 68RG publishes no license.
- The Toyota T-SB-0110-24 Rev1 service bulletin PDF (`docs/reference/firmware/bulletins/`, not tracked).
- QEMU patches and QEMU-derived device code (`headunit-emu/qemu/*.patch`, `tools/graphics/sdio_lab/qemu_*.inc`): GPL-2.0-or-later.
- BlueZ-derived code (`tools/graphics/radio_peer/bluez_peer.c`): LGPL-2.1-or-later.
- The ivi-wm Wayland protocol (`tools/graphics/ivi-wm.xml`): Advanced Driver Information Technology, MIT-style notice in the file.
- The Cogent Embedded SDK container definition (`headunit-emu/paired-a14/sdk/Dockerfile`), subject to Cogent Embedded's license terms.
- Names, screenshots and analysis of Toyota, Subaru, Denso, CSR, Apple and BlackBerry QNX software, which remain the property of their owners.
The same paths under `headunit-emu/paired-a14/source-kit/` carry the same terms.
## Questions and credits

Use GitHub issues for questions or research discussion. This project acknowledges the original 68RG work and the community research sources recorded in the [source register](docs/research/sources.md).
