# Isolated emulator experiments

| Experiment | Entry point | Evidence |
|---|---|---|
| USB networking | [Hot-plug a generic NIC in a disposable QEMU guest](usb-network/test_usb_nic.py) | [Storage, NIC and accessory observations](../../research/connectivity/usb/README.md) |
| Wireless CarPlay | [Component and virtual radio bench](wireless-carplay/run_bench.py) · [Bonjour discovery check](wireless-carplay/run_discovery.py) · [AP chain bench](wireless-carplay/run_ap_chain_bench.py) · [Firewall re-apply bench](wireless-carplay/run_firewall_bench.py) · [SDP record bench](wireless-carplay/run_sdp_bench.py) · [Co-agent RFCOMM bench](wireless-carplay/run_coagent_bench.py) · [Gateway relay bench](wireless-carplay/run_relay_bench.py) · [AP credential bench](wireless-carplay/run_credential_bench.py) · [CSR record bench](wireless-carplay/run_csr_record_bench.py) · [proc_tel shim bench](wireless-carplay/run_shim_bench.py) | [Radio and projection results](../../research/connectivity/projection/README.md) |
| Service peers | [Local service-bus stand-in](service-bus/fake_bus.py) · [Slave controller emulator](service-bus/slc_emulator.py) | [Platform service architecture](../../research/platform/architecture/README.md) |

The connectivity runners use the local US A14 firmware inputs and the Linux HMI modules in this workspace. The wireless bench also uses the copied Zig toolchain, 7-Zip, QEMU, pyelftools, Unicorn 2.1.4 and the staged radio package cache. Results of guest simulation are recorded separately from tests on a physical unit.

## Run the wireless bench

From the repository root on the Windows host with the local A14 data and cross-toolchain, run the component and radio checks. An isolated Python environment supplies the two host dependencies. The bench uses disposable guest overlays.

```powershell
uv run --no-project --with unicorn==2.1.4 --with pyelftools python -B headunit-emu/experiments/wireless-carplay/run_bench.py
```
