# CSR co-drive verdict — can BlueZ share the CSR BT link with `proc_tel`?

**Verdict: NO — BlueZ cannot co-drive the CSR BT link while `proc_tel` runs, and no second HCI
channel exists anywhere in the dump.** The chip's BT subsystem is reached through exactly one
path: UART `ttyS1` owned in-kernel by the private hydra line discipline 19 (`uart.ko`), routed by
`hydra_core.ko`, and consumed in userspace exclusively by `proc_tel` over `/dev/ptap`. The UART
admits one line discipline at a time, the PTAP service registration for the BT subsystem is held
by `proc_tel` at startup, and no second UART, USB BT, htrans, or hydra-tap channel is present in
the image or the live inventory. Of the three candidate architectures, (A) hciattach co-drive is
refuted by the disassembly, (B) BlueZ full ownership works only at the cost of every phone
function, and (C) CSR-side SDP record registration has no caller and no external provisioning
path. The surviving deployment architecture is the FEAT-001 BlueZ co-agent on a **second,
independent radio** (btvirt on the bench; on hardware an added radio or a proven fallback), with
the FEAT-003 relay bridging its accepted RFCOMM fd into `proc_tel`'s `/tmp/AAAM_plugin_sock`
gateway — the production CSR path stays untouched. Analysis only; no bench, no hardware touched.

Unit: gr-mrb-64, US 2023 GR86, SSH-enabled TG1CMM160-980 A14 image (installed string
TG1CMM160-770, see `reference/firmware/versions.md`). Basis: sha256-verified dump
`local-data/hu-dump-2026-12-20` (rootfs.tar.gz sha256 B00662E36D…) and the same working extracts
in `local-data/wireless-plan-extract/` used by the risk findings; pyelftools 0.33 + capstone
5.0.7; analysis scripts kept (uncommitted) in `local-data/wireless-plan-extract/`
(`hydra_ldisc*.py`, `wcm_hcishim.py`, `wcm_transport.py`, `proc_tel_ptap.py`,
`ptap_open_path.py`, `sd_consumers.py`, `hydra_svc_attach.py`, outputs beside them). Analysis
date 2026-12-28. Tags: [V] verified, [I] inferred, [GAP] unknown.

Resolves plan step-8 scope item 3, sub-gap (a) "CSR co-drive" of
`.agents/tasks/resolve-wireless-risks/risk3-bt-advertisement.md` §6.

## 1 — BT ownership chain [V]

Every link below is read from the dump; no link is speculative.

| # | Link | Evidence |
|---|---|---|
| 1 | Boot attach: `ldattach -e2s 921600 19 /dev/ttyS1` (921600 baud, even parity, 2 stop bits, line discipline 19), then `stty -F /dev/ttyS1 crtscts`, then GPIO434 pulse 1→0→1 (chip reset/wake) | `rootfs/usr/bin/proc_tel_init.sh` sha256 5A10E54B…DBC5, read verbatim |
| 2 | Line discipline 19 = `uart.ko`, the private CSR hydra UART HCI ldisc — **not** `N_HCI` (15). See §2 | `rootfs/lib/modules/denso/uart.ko` sha256 E6010AFD…0918 |
| 3 | The ldisc terminates the UART byte stream inside the kernel hydra framework: `uart.ko` registers with hydra at open ("UART HIF LINE DISCIPLINE DRIVER REGISTERED WITH HYDRA FRAMEWORK", "UARTHIF:HYDRA REGISTRATION SUCCESSFUL") | `uart.ko` rodata strings |
| 4 | `hydra_core.ko` ("Qualcomm Hydra driver", QTIL) is the subsystem router: `SUBSYSTEM_TYPE_BT` string at file offset 0x14208 (`.rodata.str1.1`), plus AUDIO/CURATOR/GNSS/JANITOR/NFC/WLAN; it owns the PTAP char device (`ptap_fops`: `ptap_open/read/write/poll/release`, `ptap_class`, `ptap_device`) | `rootfs/lib/modules/denso/hydra_core.ko` sha256 FF56F660…42FE; modinfo |
| 5 | Live device nodes: `/dev/ptap` (240,0, `crw-rw-rw-`), `/dev/unifi0` (239,0), `/dev/unifiudi0` (239,1), `ttyS0`–`ttyS3` | dump `inventory/dev_full_ls.txt` |
| 6 | `proc_tel` statically carries the hydra userspace PTAP library and **exports** `hydra_ptap_open/read/write/close` + `hydra_mbuf_*` in its `.dynsym` | `rootfs/usr/bin/proc_tel` sha256 F30B33FE…37AD0 (risk 1), dynsym dump |
| 7 | `hydra_ptap_open` (proc_tel vaddr 0x407e2a) calls `open("/dev/ptap", O_RDWR)` — path string at file offset 0x99f0 (vaddr 0x4099f0), `mov edi, 0x4099f0` at 0x407e53, `call open` at 0x407e5d; open failure frees the handle and returns NULL | disassembly of 0x407e2a–0x407e8c |
| 8 | `libwcm.so` (CSR Synergy host stack) **imports** `hydra_ptap_open/read/write/close` and binds them to `proc_tel`'s exports at load; it registers with the kernel framework as a hydra service driver (`hydra_service_driver_register`, `hydra_isp_register`; failure log "ERROR: failed to open ptap device") | `rootfs-extras/usr/lib64/libwcm.so` sha256 66A79069DB2EADADA3E5646A5FBA23EFF1D34A8472CAD85BBAA02968F6822B9C (matches risk 3 pin) |
| 9 | Neither `proc_tel` nor `libwcm.so` contains the strings `/dev/ttyS1` or `/dev/ttyH` — userspace never opens the UART; the only openers of the serial link are the kernel ldisc | byte scan of both binaries |
| 10 | The Wi-Fi leg of the same chip is a different hydra subsystem on a different HIF: `hydra_sdio.ko`, live host events "SubsystemType = 0x2 (SUBSYSTEM_TYPE_WLAN)" | risk 5; dump `inventory/dmesg_tail500.txt` |
| 11 | Module ownership is guarded: `hydra-synergy-reload-modules` `check_unload()` aborts with "ERROR \<driver\> has N handles opened to it. Cannot unload driver." while any handle is open — `proc_tel`'s PTAP/hydra handles keep the stack loaded | `rootfs/usr/bin/hydra-synergy-reload-modules` sha256 F8A091B7…2A83; risk 5 §1 |

Ownership summary: `proc_tel` (`libwcm` CSR Synergy stack) → `hydra_ptap_*` → `/dev/ptap` →
`hydra_core.ko` → hydra UART HIF (ldisc 19, `uart.ko`) → `ttyS1` @921600 8E2 + RTS/CTS → CSR
combo-chip BT subsystem. One owner at every hop.

## 2 — Line discipline 19 identification [V]

Claim from the plan (expected, then unconfirmed): N_HCI is 15, so 19 is a private hydra/BCSP
ldisc. **Confirmed, and it is hydra, not BCSP:**

- `uart.ko` `.modinfo`: `alias=tty-ldisc-19`, `description=Bluetooth HYDRA UART driver ver 1.0`,
  `author=Qualcomm Technologies International, Ltd.`, `depends=oska,hydra_core`,
  `vermagic=4.9.52-i915-gvt_qnx-gbee1507 SMP preempt mod_unload modversions`.
- `uart.ko` `.init.text` disassembly: `mov edi, 0x13` at offset 0x3e (0x13 = 19), the ops struct
  stores at 0x43–0xb7 (ldisc magic 0x5403 = `TTY_LDISC_MAGIC`, then the `hci_uart_tty_*` entry
  points), and `call tty_register_ldisc` (relocation) at 0xbb. The kernel module alias
  `tty-ldisc-19` is what makes `ldattach … 19` resolve.
- ldisc ops table `hci_uart_ldisc`: `hci_uart_tty_open/close/read/write/poll/ioctl/receive/
  wakeup` — a full private tty line discipline with its own read/write threads feeding the hydra
  framework (`uart_hif_enqueue`, `hydra_uart_hif_protocol_send`), not an HCI-device registration.
- Only one other `ldattach` exists in the whole image: the factory scripts
  `opt/platform/carplay-smoketest.sh` / `carplay-demo.sh` run `ldattach -s 4000000 26 /dev/ttyS1`
  for gr-mrb-64. **No module in the dump provides ldisc 26** (modinfo scan of every `.ko` in the
  extracted rootfs finds only `uart.ko: tty-ldisc-19`), and the `uart_hif` module that
  `hydra-synergy-reload-modules` guards against is absent from the image entirely. [V for both
  absences; I: the ldisc-26 factory path is dead on this build like the rest of the factory
  wireless-CarPlay path per risk 3 §4; GAP: whether a kernel built-in could still provide 26 —
  no evidence for it]
- No use of `N_HCI` (15) or `hciattach` anywhere in stock startup. [V]

## 3 — HCI data path and the second-consumer question

### 3.1 How the host stack reaches the chip [V]

Down-link (TX), each edge observed in the disassembly:

`CsrBtHcishimAclDataReq` (0x3016ba4fc0) → wraps the request in a CSR scheduler message
(`CsrPmemAlloc`, `CsrHciAclDataReq_struct`) → `CsrHciAclDataReqHandler` (0x3016bf2e50) →
`CsrHciInsertAclHeader` builds the HCI ACL packet → `CsrTmBlueCoreTransportMsgTx` → hydra
transport glue → `hydra_ptap_write` → `write(/dev/ptap)` → `hydra_core.ko` PTAP routing →
ldisc 19 → `ttyS1`. Up-link is the reverse through `hydra_ptap_read` and the registered service
driver's receive callbacks.

`libwcm.so` also contains three **other** transport back ends — all dormant on this unit:

| Transport | Entry points | Device | Status on unit |
|---|---|---|---|
| hydra PTAP (active) | `hydra_service_driver_register`, `CsrSSDGetHydraService` | `/dev/ptap` | in use [V] |
| BCSP over UART/htrans | full `CsrAbcsp*` ABCSP stack, `CsrBluecoreTransportBcsp`, `CsrTmBlueCoreBcspInit`, `CsrHtransDrv*` | `/dev/bt_htrans` | node absent in live `/dev` [V]; unused [I] |
| USB | `CsrBluecoreTransportUsb`, `CsrUsbDrvStart/Configure` | `/dev/bt_usb` | node absent [V]; no BT HCI device on the USB bus (`inventory/lsusb.txt`) [V]; unused [I] |

The strings "# PSKEY_HOST_INTERFACE (BCSP)", "#BCSP 2000000 baud" and
"PSKEY_UART_CONFIG_BCSP, even parity, one parity bit, flow control enabled" are PSKEY
**config-template comments** inside `libwcm.so`, not evidence the production link speaks raw
BCSP — the production link is hydra-framed end to end (§1). [I]

### 3.2 Can a second consumer tap or duplicate the HCI traffic?

- **At the tty:** no. A tty carries exactly one line discipline at a time; ldisc 19 is attached
  by `proc_tel_init.sh` and consumes the byte stream in kernel space. No userspace process opens
  `ttyS1` (§1 row 9), so there is nothing to `TIOCGRANT`-style share, and a second attach attempt
  on the same tty fails `EBUSY` (platform behavior of `tty_set_ldisc`). [V for the mechanism, V
  platform behavior]
- **At PTAP:** `/dev/ptap` is world read-write (240,0) so any process *can* open it, but the
  useful operation is registering a service driver for the BT subsystem, and `proc_tel` holds
  that registration from startup. `hydra_core.ko` carries the duplicate-guard string "Service
  already attached" (0x1648c, `.rodata.str1.1`). [V for node, permissions, and the string; I for
  the exclusivity semantics — the guard's exact call site was not cross-referenced from the dump]
- **At the hydra framework:** the only tap-like mechanism found is a kernel-side test feature:
  `hydra_core.ko` has "sniffed queues" (log "hydra: no memory to sniff mbuf on queue %d/%04x %s")
  gated by the load-time module parameter `DisableSniff` ("disable sniffed queues for test").
  Switching it requires a module reload — prohibited by the hard rules and irrelevant to a
  runtime co-drive. No userspace sniffer API is visible in the dump. [V presence; GAP usability]
- **A second HCI channel from the chip:** none visible. No second UART is in use (`ttyS0/2/3`
  nodes exist but nothing references them; the kernel command line has no serial console),
  `uart.ko` can create `/dev/ttyH*` virtual nodes but none exist in the live `/dev`, and PTAP
  routes by subsystem service — the chip exposes exactly one BT subsystem. [V for the absences,
  I for the routing model]

**Conclusion: HCI traffic cannot be tapped, duplicated, or independently consumed by a second
host while the production stack owns the link, as far as the dump shows.** [V for the mechanism
chain, I for the PTAP exclusivity semantics, GAP only for an undocumented hydra mirror mode]

## 4 — Verdict and the three candidate architectures

**Verdict: CSR co-drive by BlueZ is not possible on this unit while `proc_tel` runs.** [V]

### (A) BlueZ `hciattach` co-drive — REFUTED [V]

`hciattach` attaches `N_HCI` (or a vendor ldisc) to a tty. It cannot share `ttyS1` (one ldisc,
owned by hydra-19, §3.2), it speaks standard HCI framing while the production link is
hydra-framed (§3.1), and no second UART/USB/htrans HCI endpoint exists to attach to instead
(§3.2). Re-attaching `ttyS1` to `N_HCI` first requires detaching the hydra ldisc, which kills
the production link — that is architecture (B), not co-drive. Whether the chip firmware would
accept plain BCSP/H4 on the UART without the hydra host stack is [GAP] and moot for co-drive:
the production stack must stay alive. The stock unit does ship `hciattach`, `hcitool`,
`hciconfig`, `sdptool`, `hcidump` and `/usr/libexec/bluetooth/bluetoothd` [V from the rootfs
listing], so the §5 procedure can test the takeover variant non-destructively.

### (B) BlueZ full ownership with `proc_tel` stopped — viable but product-hostile [V for the cost]

Stopping the tel stack frees the UART for a BlueZ attach (test in §5 Phase B), but it removes:
HFP/A2DP/PBAP/MAP (all inside the CSR stack in `proc_tel`, risk 3 §1–2), and — decisive for this
plan — the `libaaam.so` RFCOMM↔socket iAP2 gateway serving `/tmp/AAAM_plugin_sock`, which the
wireless-CarPlay handoff terminates in (risk 1). With `proc_tel` down there is nothing left to
hand off to. Rejected for this product; documented because it is the fallback if phone functions
are ever sacrificed.

### (C) Register the Apple record in the production CSR SDP set — no provisioning path [V for absence]

`libwcm.so` exports the CSR SD server registration API `CsrBtSdRegisterServiceRecordReqIdleState`
and `CsrBtSdRegisterServiceRecordReqSave` (risk 3 §1). A scan of every ELF in the extracted
rootfs finds **no importer of any `CsrBtSdRegisterServiceRecordReq*` symbol** — no stock consumer
exists, confirming risk 3. The API is in-process CSR-scheduler message passing: a caller must
run inside `proc_tel`'s process and scheduler context; there is no IPC, socket, config file, or
cli hook in the dump by which an external program could ask `proc_tel` to register an extra
record. [V for the export/import facts, I for the in-process requirement from the API shape]
Even if reached (e.g. code injected into `proc_tel`), the accept leg exists (SerialPort record +
`wcm_iap_Spp_Connect_Ind` → AAAM gateway, risk 3 §3), so CSR-side registration is theoretically
the cleanest endpoint — but the injection requirement puts it outside any supportable deployment.
[GAP: whether the production-test `libptest.so` has a record-registration hook; not a deployment
path regardless]

### Surviving architecture (input to FEAT-003's deployment-architecture section)

`proc_tel` keeps sole ownership of the CSR link. The BlueZ co-agent (FEAT-001) serves the
"Wireless iAP" record on a **second, independent controller**, and the FEAT-003 relay bridges the
co-agent's accepted RFCOMM fd into `/tmp/AAAM_plugin_sock` (risk 1). On the bench the second
controller is btvirt (proven, FEAT-001). On hardware the second-radio source is the open item —
see the [GAP] list in §6; a USB BT dongle on the unit's USB host ports is the leading candidate
because it touches neither the CSR link nor any hard rule, but its enumeration/power behavior on
this unit is untested. [I for viability, GAP for hardware behavior]

## 5 — Hardware test procedure (WRITTEN ONLY — do not run; no hardware access)

Style and hard rules follow risk 5 §4. Purpose: close the §6 runtime [GAP]s — confirm
single-ownership at runtime and test whether the chip accepts a non-hydra HCI attach at all.
Preconditions: root SSH on the existing debug path (TCP/5657 on `eth_debug`, per the repo's
root-ssh docs) with `gr86-ssh-firewall.service` active; nothing below flushes, reloads or
restores iptables, so the SSH path stays up. Car parked, ignition in the same state used for
previous SSH sessions. A phone already paired to the HU over BT; a laptop with
`bluetoothctl`/`sdptool` as the peer.

Hard rules: no `modprobe -r`, no GPIO434 writes, no `ldattach` changes (single flagged exception
in Phase B2 below), no `kns_wifi*.sh`, no writes outside `/dev/shm`, no edits to
`/etc/network/ipt_rules.v4`, no `firewall.service` restart, no `iptables -F`/`-restore`, SSH path
preserved.

**Phase 0 — baseline (record to `/dev/shm/csr-*`)**

```
pidof proc_tel | tee /dev/shm/csr-proctel.before
pidof ldattach | tee /dev/shm/csr-ldattach.before
ps aux | grep -E 'proc_tel|ldattach|bluetoothd' | grep -v grep | tee /dev/shm/csr-ps.before
lsmod | grep -E 'hydra|uart' | tee /dev/shm/csr-lsmod.before
ls -l /dev/ptap /dev/ttyS1 | tee /dev/shm/csr-dev.before
ls /sys/class/bluetooth/ | tee /dev/shm/csr-sysfsbt.before
hciconfig -a 2>&1 | tee /dev/shm/csr-hciconfig.before
dmesg | tail -100 > /dev/shm/csr-dmesg.before
```

Expected: `proc_tel` + `ldattach` PIDs present; hydra/uart modules loaded; `/sys/class/bluetooth`
empty; `hciconfig -a` prints nothing. These baseline outputs alone confirm production has no HCI
device (plan Q4) at runtime.

**Phase A — proc_tel running, non-intrusive reads only**

```
command -v hcitool hciconfig hciattach sdptool hcidump | tee /dev/shm/csr-tools
ls -l /proc/$(pidof ldattach)/fd 2>/dev/null | tee /dev/shm/csr-ldattach-fds
hcitool dev 2>&1 | tee /dev/shm/csr-hcitool-dev
hciconfig hci0 2>&1 | tee /dev/shm/csr-hci0
sdptool browse local 2>&1 | tee /dev/shm/csr-sdp-local
```

Expected: tools all present; ldattach holds an fd on `/dev/ttyS1`; `hcitool dev` lists no
devices; `hciconfig hci0` → "No such device"; `sdptool browse local` → connection refused (no
bluetoothd). Any deviation (an hci device exists, an fd on ttyS1 held by something else) is a
finding — stop and record.

**Phase B — discriminator: can anything else drive the CSR radio? (escalating; stop at the first
answer)**

B0 — expected-failure probe (no state change):

```
hciattach /dev/ttyS1 bcsp 921600 2>&1 | tee /dev/shm/csr-b0-hciattach
```

Expected: failure with `Device or resource busy` (can't set line discipline — ldisc 19 owns the
tty). This is the runtime confirmation of §3.2's single-ldisc ownership. If it *succeeds*, stop:
the dump analysis is wrong in an interesting way; record everything.

B1 — stop the tel stack (safe sequence; restore is by key cycle, do **not** restart mid-session —
ldattach re-attach on the live line discipline is unverified, per risk 5):

```
kill $(pidof proc_tel)
sleep 2
pidof proc_tel | tee /dev/shm/csr-b1-proctel   # expect empty
```

B2 — the one flagged exception to the hard rules: detach the hydra ldisc by killing the ldattach
daemon (`ttyS1` returns to `N_TTY`). No module is unloaded, no GPIO is touched, nothing
persistent is written; stock boot re-runs `proc_tel_init.sh` and restores everything on the next
key cycle.

```
kill $(pidof ldattach)
sleep 1
pidof ldattach | tee /dev/shm/csr-b2-ldattach  # expect empty
```

B3 — non-hydra attach attempt (the real unknown):

```
hciattach /dev/ttyS1 bcsp 921600 2>&1 | tee /dev/shm/csr-b3-bcsp
hciconfig -a 2>&1 | tee /dev/shm/csr-b3-hciconfig
```

Expected outputs, either of which is a clean result:
- `Device setup complete` + `hciconfig` shows `hci0` with a BD address → the chip accepts plain
  BCSP without the hydra stack; continue to B4.
- `Initialization timed out` (or no hci0) → the chip requires the hydra host stack; BlueZ has no
  native path to this radio, co-drive is dead in both directions; skip B4.

If BCSP times out, one variant is worth a single retry before concluding:

```
hciattach /dev/ttyS1 any 921600 2>&1 | tee /dev/shm/csr-b3-any
```

B4 — only if an hci0 appeared: serve the FEAT-001 record and browse it from the laptop.

```
hciconfig hci0 up
hciconfig hci0 -a | tee /dev/shm/csr-b4-hci0-up
/usr/libexec/bluetooth/bluetoothd -n -d > /dev/shm/csr-b4-bluetoothd.log 2>&1 &
cp gr86_iap_agent.py verify_sdp_record.py /dev/shm/
python3 /dev/shm/gr86_iap_agent.py > /dev/shm/csr-b4-agent.log 2>&1 &
```

(`gr86_iap_agent.py` and its import dependency `verify_sdp_record.py` come from
`emulation/experiments/wireless-carplay/`, copied to `/dev/shm` — the only place writes are
allowed. Stock BlueZ is 5.41 per FEAT-001; the agent registers the "Wireless iAP" record and a
default NoInputNoOutput agent.)

From the laptop: `sdptool browse <hu-bdaddr>` — expected success output contains `Service Name:
Wireless iAP`, the Apple UUID `2d8d2466-e14d-451c-88bc-7301abea291a` in the ServiceClassIDList,
and RFCOMM `Channel: 18`; then `bluetoothctl pair <hu-bdaddr>` should complete through the
co-agent's agent. Note for the record: while the tel stack is stopped, HFP/A2DP from the paired
phone are dead — that silence is the measured cost of architecture (B).

**Abort criteria** — run teardown immediately and capture `dmesg | tail -100` if: `proc_tel` dies
before Phase B1, the B0 probe unexpectedly succeeds, dmesg shows a hydra fault storm
(`SUBSYSTEM_TYPE_*` host events with rapidly incrementing `Occurrences`), the unit reboots or
the SSH session drops.

**Teardown**

```
kill %2 2>/dev/null            # co-agent, if started
kill %1 2>/dev/null            # bluetoothd, if started
hciconfig hci0 down 2>/dev/null
kill $(pidof hciattach) 2>/dev/null
rm -f /dev/shm/csr-* /dev/shm/gr86_iap_agent.py /dev/shm/verify_sdp_record.py
```

Delete exactly what was added; never flush anything. Then key off/on: stock boot re-runs
`proc_tel_init.sh` (ldattach 19 + GPIO434 sequence) and `tel.service` (`proc_tel`); verify BT
phone functions return. Confirm the SSH session survived (the 5657 path was never touched).

**Outcome mapping**

| Observation | Conclusion |
|---|---|
| Phase A: no hci device, ldattach holds ttyS1 | Runtime-confirms dump ownership analysis [V] |
| B0 `EBUSY` with ldisc 19 attached | Runtime-confirms single-ldisc exclusivity → (A) co-drive impossible while stock runs [V] |
| B3 BCSP or `any` attach succeeds, B4 record browses + pairs from laptop | Chip can run non-hydra HCI: takeover architecture (B) is technically feasible at the documented phone-function cost |
| B3 all variants time out | Chip requires the hydra host stack: no BlueZ path to the CSR radio under any ownership model → second-radio is the only hardware deployment option |
| B2 kill of ldattach wedges the tty or the unit | Restored by key cycle; recorded as a hard blocker for any on-unit BlueZ experimentation |

## 6 — [GAP] list carried into FEAT-003 / FEAT-004

1. **Second-radio source on hardware** — the co-agent needs a real HCI controller and none exists
   on the unit. Leading candidate: USB BT dongle on the unit's USB host ports (enumeration,
   power budget, boot-time availability untested). Blocks any on-hardware deployment of step 8.
   [GAP → hardware / FEAT-003 deployment architecture]
2. Whether the chip firmware accepts non-hydra HCI (BCSP/H4) on the UART when the hydra stack is
   detached — §5 Phase B answers it. [GAP → hardware]
3. PTAP duplicate-service semantics: the "Service already attached" guard string exists, but the
   exact rejection path and whether any mirror/sniff mode is reachable from userspace is
   unresolved (sniff queues are kernel-side, `DisableSniff` load param). [GAP, low value]
4. Whether any kernel built-in provides ldisc 26 (factory scripts) — no module does; irrelevant
   to deployment unless the factory path is revived. [GAP, low value]
5. Whether `libptest.so` (CSR production-test lib) exposes an SDP-record registration hook that
   could provision the Apple record into the CSR set without code injection. [GAP, low value —
   even if present it is a test path, not a supported deployment]

## 7 — Evidence index

| Claim | Artifact | Reference |
|---|---|---|
| Boot attach line + GPIO434 sequence | `rootfs/usr/bin/proc_tel_init.sh` sha256 5A10E54BDBB672646C81ACB7ECB6EB8FFCE4D2E97B6BA29235031C253789DBC5 | §1 |
| ldisc 19 = hydra UART driver | `rootfs/lib/modules/denso/uart.ko` sha256 E6010AFD449CA8429637930020FCDC6D93D43B6D917403920E7E487DF8AC0918; `.modinfo` `alias=tty-ldisc-19`; `.init.text` `mov edi,0x13` @0x3e → `tty_register_ldisc` @0xbb | §2 |
| Subsystem model + PTAP device + sniff param + duplicate guard | `rootfs/lib/modules/denso/hydra_core.ko` sha256 FF56F6608E40A1DE7F5A3DAB7E9C60CAFF86AB3E1F63559629BB98905A5A42FE; `SUBSYSTEM_TYPE_BT` @0x14208; "Service already attached" @0x1648c | §1–§3 |
| proc_tel exports PTAP API; opens `/dev/ptap` O_RDWR | `rootfs/usr/bin/proc_tel` sha256 F30B33FE51AC6F6517FD8A258BAD76AE5C724CBCE978B867A092D623BAD37AD0 (risk 1); `hydra_ptap_open` @0x407e2a, path @0x99f0 | §1 |
| HCI shim → transport → PTAP; dormant BCSP/USB transports; no ttyS1/ttyH strings; SD API exports without consumers | `rootfs-extras/usr/lib64/libwcm.so` sha256 66A79069DB2EADADA3E5646A5FBA23EFF1D34A8472CAD85BBAA02968F6822B9C (= risk 3 pin); `CsrBtHcishimAclDataReq` @0x3016ba4fc0, `CsrHciAclDataReqHandler` @0x3016bf2e50 | §3–§4 |
| check_unload handle guard | `rootfs/usr/bin/hydra-synergy-reload-modules` sha256 F8A091B745266C2710CACBCAD5D977849BCC9A5C6B0DE66386AD9D92FADC2A83 | §1 |
| Live nodes, permissions, no bt_htrans/bt_usb/ttyH*, USB bus contents | dump `inventory/dev_full_ls.txt`, `inventory/lsusb.txt`, `inventory/dmesg_tail500.txt`, `inventory/proc_cmdline.txt` | §1, §3 |
| BlueZ userspace present on unit | dump `rootfs.tar.gz.list.txt`: `usr/libexec/bluetooth/bluetoothd`, `usr/bin/{hcitool,hciconfig,hciattach,sdptool,hcidump}` | §4(A), §5 |
| iAP2 gateway endpoint for the relay | risk 1: `libaaam.so` sha256 26071F406DF3C25D7C2AD10E61DD15807BC50A55F930F112D75B6A9E0D5831AC serves `/tmp/AAAM_plugin_sock` | §4(B), surviving architecture |
| Record the co-agent serves | risk 3 §4–§5; FEAT-001 bench (`GR86_COAGENT_RFCOMM_VERIFIED`) | surviving architecture |
