# GR86 emulator working instructions

Read [README.md](README.md) first. Start by verifying the extraction. Preserve this source ZIP as a clean reference. Treat all local material in `tmp/`, `US/` and `tools/qemu-win/runtime/` as private. Keep all generated files inside this workspace. Never move unrelated projects, previous machine state, firmware, pairing records, phone data, credentials, or raw captured data into a new handoff.

## Scope

The latest stock update test uses `images/prepare.py --model-fixture --qnx-events` with the release path and projection profile from the README. Use a fresh extraction for a different board profile. The test product is a non-unique receiver model. It does not assert which hardware is in any vehicle. Confirm each handoff, including the native service reading its settings and the stock manifest reader receiving the product. Investigate the configuration-switch failure separately from product matching. Earlier logs contained both mirror component finish markers followed by an error response and a false worker result. All such results are emulator observations.

Use TG1CMM A14. The main test is a stock QNX service boot, the Linux AIR Home UI and then the virtual projection link. Prefer original components and their readiness signals. Confine hardware substitutions to QEMU and the disposable board, display and network adapters. Preserve the service order. Reproduce one failure with observations before changing the board. Keep the visible output at 800 × 480 and use native QEMU input. The Windows switch panel is separate.

Only one operator owns the emulator at a time. Announce ownership before starting a pair and release it after verifying shutdown. Look for the workspace reservation, existing QEMU processes and Docker containers on this machine before launching from another extraction. Never clear another operator's reservation or kill unrelated instances. Other agents can review source and completed, sanitized reports. No real phone, radio, car, signing material or firmware write is required for the included tests.

## Useful entry points

- [QEMU](qemu/README.md) pins the two host builds. [Images](images/README.md) builds their private inputs from the owner's release. [Virtual tests](VIRTUAL.md) describes the simulated peer, receiver and profile chain.
- [Windows launcher](tools/graphics/start_a14_home.ps1) checks the selected profile and acquires the slot. [Supervisor](tools/graphics/probe_qnx_vmvga_emmc_dualpair.py) starts the isolated QNX and Linux pair. [WHPX](tools/graphics/run_pair_whpx.py) owns Linux VGA, input and temporary overlays.
- [QNX card](tools/graphics/prepare_qnx_base_card.py) builds the synthetic bank layout. [Two-bank test](tools/graphics/prepare_qnx_update_card.py) stages the private update disk. [Report](tools/graphics/a14_usb_update_report.py) produces counts from a stopped Linux log volume. The source archive and both USB drives remain read-only.

First check Home, a working tile and Back. In the USB profile, record enumeration, mount, manifest read, assembly match, mirror finish, update eligibility and installation as separate facts. A timeout is unknown. A guest mirror is internal redundancy. It does not establish a USB backup or rollback. Never infer installation from the initialization page or use a guessed product number. If model data is missing, record that fact and investigate the legitimate board input.

Report the last verified stage and exact first blocker. Keep raw logs and screenshots private. Use synthetic peers here. Real wireless CarPlay and head-unit testing require a separate authorized hardware setup. Leave wireless Android Auto for after physical CarPlay validation.
