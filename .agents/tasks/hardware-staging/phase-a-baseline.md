# Phase A — read-only baseline (hardware, 2026-12-21)

Captured on the physical unit (`gr-mrb-64`) per
`.agents/tasks/wireless-bt-stock-radio/hardware-procedure.md` Phase A, over the wired debug
path (`root@192.168.3.55:5657`, `eth_debug` enabled this session per the repo's manual-enable
procedure). Payload already staged to `/dev/shm/gr86-install/` (see `STAGING.md`), not yet
installed. No writes outside `/dev/shm`; Phase B (the single flagged install step) not run.

## Results

| Check | Command | Result | Tag |
|---|---|---|---|
| `proc_tel` PID | `pidof proc_tel` | `1692` | [V] |
| Process owner | `ps aux \| grep proc_tel` | `/usr/bin/proc_tel` running as **ivilinux**, not root | [V] |
| `iap2_service` | same | `/bin/iap2_service` PID 1282, root | [V] |
| LD_PRELOAD vehicle | `getcap /usr/bin/proc_tel` | **empty** — no file capabilities, `AT_SECURE` does not mask `LD_PRELOAD` | [V] |
| BT sysfs | `ls /sys/class/bluetooth/` | **No such file or directory** | [V] |
| AAAM listener at key-on | `ss -x \| grep -i aaam` | **empty** — `/tmp/AAAM_plugin_sock` not yet open | [V] |
| `libwcm.so` baseline digest | `sha256sum /usr/lib64/libwcm.so` | `66a79069db2eadada3e5646a5fba23eff1d34a8472cad85bbaa02968f6822b9c` | [V] |
| dmesg tail | `dmesg \| tail -100` | 100 lines captured, no fault signatures observed | [V] |

All raw outputs preserved on-unit at `/dev/shm/wiap-{proctel,ps,getcap,sysfsbt,aaam-keyon,
libwcm.sha256,dmesg}.before` (reboot-clean; not copied off-unit — no personal/device data in
them beyond process/BT state).

## Confirmations against prior research

- `getcap` empty matches the FEAT-002 bench answer (`GR86_PROCTEL_SHIM_VERIFIED`) — the
  LD_PRELOAD vehicle via `tel.service.d/wiap.conf` is viable on the physical unit, not just in
  the bench guest. Closes the bench-vs-hardware open question for the primary shim vehicle.
- `/sys/class/bluetooth/` absence matches `csr-codrive.md` §1 — no standard HCI device;
  production BT is hydra/PTAP via `proc_tel`, confirmed on hardware (not just from the dump).
- No AAAM listener at key-on is consistent with FEAT-003's finding that the socket is opened
  on a BT connection/module-start event, not unconditionally at boot — the exact trigger
  timing (listener-open vs first-client) remains open (FEAT-003 GAP-1), deferred below.
- `libwcm.so` digest **66a79069…B9C** matches the dump-derived pin in `hardware-procedure.md`
  Phase A exactly — the physical unit's running binary is byte-identical to the analyzed dump,
  confirming the RE basis for the shim's registration-message layout and the record bytes
  still applies to this exact unit, not just to the firmware image.

## Deferred item — laptop-side SDP browse

The procedure's `sdptool browse <hu-bdaddr>` step (laptop, before/after a phone BT-connects)
could not run: this session's Windows host enumerates no Bluetooth radio at all (PnP, WMI and
network-adapter queries all return nothing, despite `bthserv` running and the user confirming
the laptop has built-in Bluetooth hardware) — consistent with a managed-device policy
disabling the Bluetooth class rather than a hardware or driver fault, and not something to
pursue by escalating privileges on a managed laptop.

**Decision (user-confirmed): proceed without it for now.** The SDP-delta comparison (stock
16-record set before vs. the "Wireless iAP" record after Phase B's shim install) is
corroborating evidence for risk3/FEAT-001's dump-based conclusions, not a precondition for
assessing Phase B's safety — the safety-relevant baseline (process state, LD_PRELOAD
viability, no BT kernel device, digest pin) is fully captured above. Revisit with a working
SDP-capable peer (a phone-based SDP browser app is the likely path, not the laptop) before or
during Phase B, to capture the before/after delta the hardware procedure calls for.

## Status

Phase A baseline: **complete** except the deferred laptop-SDP-peer sub-step (tracked above,
not blocking). Phase B (install) has not been run and awaits separate explicit authorization
per the hardware procedure's own gating.

---

# Phase B/B5 — hardware execution and result (2026-12-21)

## B2 — install (executed)

Root `/` was mounted `ro` in production boot (not documented in `hardware-procedure.md` —
written assuming a writable `/etc`/`/usr`). Remounted `rw` live
(`mount -o remount,rw /`) with user sign-off, re-checked the `libwcm.so` baseline digest
first (unchanged, `66a79069…b9c`), backed it up to `/dev/shm/libwcm.so.pristine`, then
installed `/etc/systemd/system/tel.service.d/wiap.conf` and `/usr/lib64/gr86_wiap_shim.so`
(both digests matched the manifest) and `systemctl daemon-reload`. **Procedure correction**:
Phase B2 must document the `ro`→`rw` remount as a precondition on this unit's actual boot
state; `/etc/fstab` carries no explicit `/` entry (mount options come from elsewhere, not
fstab), so the stock default could not be predicted from fstab alone.

## B3 — key cycle and shim verification (executed, confirmed [V])

A physical key-off/on did **not** reboot the Linux guest (uptime, `tel.service`
`ExecMainStartTimestamp`, and `proc_tel` PID all unchanged after the user's first cycle,
and `/` came back already `rw` — inconsistent with a fresh boot against the stock `ro`
default). A software `reboot` issued over the existing root SSH session produced a confirmed
fresh boot (`/` back to `ro`, new `ExecMainStartTimestamp`, new PIDs). **Procedure correction**:
a physical key cycle on this unit is not guaranteed to restart the Linux guest; a verified
restart needs either a longer power-off than attempted here or a software `reboot`.

Post-reboot, `/dev/shm/gr86_wiap_shim.log` shows the LD_PRELOAD vehicle fired in every child
of `tel.service` (as expected, since `Environment=` in a drop-in is inherited process-wide),
staying `HIDDEN`/inert everywhere except inside `proc_tel` itself:

```
GR86_WIAP_SHIM_CONSTRUCTOR comm=proc_tel pid=1757 CsrBtSdRegisterServiceRecordReqSave=VISIBLE
GR86_WIAP_SHIM_FUNCTIONAL sds_send=RESOLVED sd_put=RESOLVED pmem_alloc=RESOLVED libwcm_base=RESOLVED
```

All four symbols resolved inside `proc_tel` — this reproduces `GR86_PROCTEL_SHIM_VERIFIED`
from the FEAT-002 bench on the physical unit [V]. Whether the record it attempted to register
was actually accepted into the live SDP set was not directly observed (the planned `sdptool
browse` peer check remained unavailable — no laptop BT radio; see deferred item above).

## B5 — iPhone pairing (executed, result: NEGATIVE for the shim's intended path)

User paired an iPhone to the head unit via its native Bluetoota pairing UI (PIN shown on
both the HU and the phone, user confirmed match). Result on the phone: paired, "Connected",
shown as a car-stereo device with Contacts and Phone options available (HFP + PBAP profile
connections completed).

**Observed on the Linux guest during and after this pairing: no corresponding activity.**
- `dmesg` tail: zero Bluetooth-related lines; only SSH connection and NTP-restart noise.
- `/dev/shm/gr86_wiap_shim.log`: line count unchanged (60 lines, identical tail) before vs.
  after pairing — `proc_tel` took no new branch through the shimmed functions.
- `proc_tel` (PID 1757): CPU/RSS essentially unchanged across the pairing window.
- `/pdm/BTA/0/IMMEDIATE_deviceinfo.pers` and `/pdm/BTA/1/IMMEDIATE_deviceinfo.pers`: stat
  timestamps (`2026-02-24`, `2026-01-28`) both predate this session; `find -newer` against a
  pre-pairing marker file found zero modified files under `/pdm`, `/tmp`, or `/var`.
- `/tmp/AAAM_plugin_sock` (symlinked into `/var/volatile/tmp/`) does have a listening entry
  and a connected-client entry in `/proc/net/unix`, both owned by `proc_tel` (PID 1757,
  confirmed via `fuser`) — but this was unchanged before vs. after the pairing attempt, so
  it is not evidence the pairing event reached this socket; it reflects the gateway's
  steady-state self-connection, not phone traffic. (Correction to the Phase A check: the
  unit's BusyBox has no `ss` applet — the planned `ss -x | grep aaam` probes silently
  no-op'd throughout this session; `netstat -anp` plus `/proc/net/unix` are the working
  substitutes.)

**Conclusion [V, hardware-confirmed]**: on this 2023 unit, the standard BT pairing handshake
and the HFP/PBAP profile connections an iPhone makes on "Connect" are NOT visible to, and
apparently not mediated by, `proc_tel`/`libwcm` on the Linux guest — contradicting
`csr-codrive.md`'s working assumption that production BT ownership (pairing included) sits
entirely in the Linux guest's hydra/`proc_tel` stack. The dump-based RE (SD registration
entry points, `CsrBtSdMessagePut`, the 96-byte record) may still be structurally correct for
*something* `libwcm.so` can do, but this hardware test gives no evidence it is on the live
path for an actual phone's pairing/connection flow, and no evidence the registered record
(if it was even accepted — unconfirmed) is advertised where an iPhone's wireless-CarPlay
offer logic would see it.

**This is a [GAP], not a disproof of the whole architecture** — plausible explanations not
yet distinguished:
1. Pairing/HFP/PBAP on this unit is QNX-owned end-to-end, with the Linux guest's BT bits
   handling a different function (e.g. only wireless CarPlay's own iAP2-over-BT leg, which
   was never exercised because no CarPlay session was attempted — the iPhone connected as a
   plain car-stereo Bluetooth device, not via a CarPlay prompt).
2. `proc_tel`'s BT role may only activate for specific requests (e.g. the iAP2 accessory
   advertisement), not for baseline HFP/PBAP, so this test exercised the wrong code path to
   observe the shim's target behavior at all.
3. The `/pdm/BTA` persistence may be QNX-side-authoritative with the Linux-guest copy stale
   or write-only from a different trigger (e.g. ignition-off flush) not captured in this
   session's window.

**Next step implied, not yet taken**: determine whether attempting a CarPlay-specific
discovery (opening the car's own CarPlay/iPod-iPhone UI, or watching for the HU to offer
CarPlay from the phone side) produces any Linux-guest activity, since that is the actual
code path step 8 depends on — plain HFP/PBAP pairing was not a valid substitute test for the
shim's intended trigger and this session does not demonstrate the shim's record is
reachable by a real iPhone CarPlay negotiation.

## B5 continued — CarPlay-specific discovery (executed, result: NEGATIVE, decisive)

After the plain-pairing result above, tested the actually-relevant path: the user checked
the iPhone's own CarPlay discovery (not just Bluetooth settings) for this car. **Result: the
car does not appear under CarPlay discovery at all.**

Unit-side, across this entire discovery attempt:
- `/dev/shm/gr86_wiap_shim.log` grew by 12 lines, but every new line is `comm=sh` (generic
  shell helper invocations, e.g. periodic `wifi_trim`-style housekeeping) — zero new
  `comm=proc_tel` constructor firings. The shim did not re-enter its functional branch.
- `dmesg` shows only `unifi0` WiFi-driver QoS/session-stop chatter (consistent with the
  `eth_wifi` station link to the test iPhone's hotspot flapping) — no Bluetooth or iAP2
  activity of any kind.
- `/tmp/AAAM_plugin_sock` listener/client state in `/proc/net/unix` unchanged from before.
- `proc_tel` (PID 1757) still the same process, no new CPU/RSS jump.

**Conclusion [V, hardware-confirmed, decisive for this unit as currently configured]**:
nothing about the iPhone's CarPlay discovery process engages `proc_tel`, `libwcm`, the
shimmed registration path, or any Linux-guest BT/iAP2 component observed in this session.
The negative evidence is consistent across three independent signals (phone-side: not
listed under discovery; dmesg: silent; shim log: no functional re-entry) — this is not a
timing or observability gap, it is a real absence of any attempted interaction on the paths
instrumented here.

This reframes risk3/FEAT-001's conclusion. The dump-based analysis showed PRODUCTION code
paths that *could*, in principle, register and serve a "Wireless iAP" SDP record — but this
hardware test shows the piece that is supposed to *consume* that record (iOS's CarPlay
discovery logic, deciding whether to offer this car as a CarPlay destination) is not even
probing this unit's Bluetooth or iAP2 stack when CarPlay discovery runs. Two live hypotheses,
undistinguished by this session:

1. **iOS's CarPlay-eligibility gate is BLE-based, not classic-BT-SDP-based** — a materially
   different discovery mechanism than the classic BT SDP model `step-8-architecture.md` and
   all downstream work assumed. If so, registering a classic SDP record inside `proc_tel`
   is necessary but not sufficient, or possibly irrelevant, and the real gap is a BLE
   advertisement (iBeacon-like or a GATT service) that nothing in the researched stack emits.
2. **The car genuinely never advertises CarPlay capability over BT at all on this build**,
   classic or BLE, and wireless CarPlay eligibility is gated by something orthogonal
   entirely (e.g. only ever offered through the HU-initiated Wi-Fi-Direct/AWDL path, a
   config flag nobody has found yet, or a per-region/per-trim enablement outside this
   firmware's reachable state).

**This is a [GAP] that blocks step 8 as currently designed, not a disproof that wireless
CarPlay is achievable on this unit** — it means the next research step is identifying what
iOS's CarPlay discovery actually listens for (classic SDP browse vs BLE advertisement vs
something else), likely by packet-capturing the iPhone's own BT/BLE radio during a discovery
attempt against a KNOWN-WORKING wireless CarPlay receiver, rather than continuing to push on
the `proc_tel`/libwcm SDP-registration path without evidence it is the path iOS checks.

## Teardown status

Pending — see the user for go-ahead before running teardown commands.
