# Step 8 architecture (redesign): wireless CarPlay BT leg on the stock CSR radio

**Supersedes the second-radio design of `.agents/tasks/wireless-bt-handoff/`** (BlueZ co-agent
on a second controller + RFCOMM relay shim). The co-agent and relay shim remain bench fixtures
only; they are not part of the hardware architecture. Basis: `findings.md` (Q1–Q3) and the
FEAT-001 traces (`local-data/wireless-plan-extract/{sd_invoke_trace,spp_channel_trace,
conrq_trigger_trace}.out.txt`). Tags: [V] verified, [I] inferred, [GAP] unknown.

## Q4 diagram

```
iPhone ⇄ CSR combo radio ⇄ hydra (ldisc 19, ttyS1) ⇄ proc_tel (libwcm CSR Synergy)
  SDP: stock 16 records + registered "Wireless iAP" record
       (UUID 2d8d2466-e14d-451c-88bc-7301abea291a, RFCOMM ch = stock iAP SPP channel, traced 3 [I])
  RFCOMM accept: wcm_iap_Spp_Connect_Ind → libiapad cb table → RfcomGw_asynccom_conrq
       → WCP_asc /BTArbit/CP161 (0xf envelope) → RfcomGw gateway
       → /tmp/AAAM_plugin_sock (raw bytes) → libipod-iap2_bluetooth_plugin.so → iap2_service
  0x5702 → FEAT-004 answerer (colocated with iap2_service) → 0x5703 ← steps 1–7 AP profile
iPhone joins GR86-CarPlay AP (steps 1–7) → mDNS/_airplay._tcp → AirPlay/CarPlay session
```

## Component spec (every box tagged)

| Component | Tag | Spec | Evidence |
|---|---|---|---|
| CSR combo radio + hydra link | [V] | Unchanged stock path: ldisc 19 on ttyS1, `/dev/ptap`, `hydra_core.ko`; single owner proc_tel | csr-codrive.md §1 |
| Stock 16 SDP records | [V] | Unchanged; all RFCOMM channels runtime-assigned (baked 0) | risk3 §2, spp_channel_trace |
| "Wireless iAP" record (new) | [V bytes / I channel] | 96 bytes, sha256 `4C18A2769C430EEB53675320D619DDD4573CD5E978E15213E67EB44F106940B8`; factory-template semantics; channel = live SPP instance channel (traced 3 [I], read live at runtime) | spp_channel_trace.out.txt |
| Registration shim (new, in proc_tel) | [V mechanism / GAP vehicle] | Builds the scheduler message (u16, u16 app handle, u16 len @+8, record ptr @+0x10) and posts it via `CsrBtSdMessagePut` (type 0x11e) to the SD task queue; reads the live channel from the SPP instance state +0x2e before assembling; waits for the SD task to be up; constructor-only, minimal; on cfm type 0x8009 with nonzero result it logs and stays inert | sd_invoke_trace.out.txt; findings.md item 1 |
| Shim vehicle | [V] | Primary: LD_PRELOAD via `tel.service.d` drop-in — benched by FEAT-002: `getcap` empty, LD_PRELOAD honored (the AT_SECURE question under `AmbientCapabilities` is closed), constructor fired inside proc_tel. Fallback 1: `start_tel_service.sh` wrapper exporting LD_PRELOAD. Fallback 2: persistent patch to libwcm's static record table (no runtime code). Both fallbacks stay specified but unneeded | findings.md Q2; EVIDENCE.md item 7 |
| iAP SPP accept | [V] | Phone connects RFCOMM to the record channel; CM routes it to the SPP instance; `wcm_iap_Spp_Connect_Ind` @0x3016aae0d0 | spp_channel_trace.out.txt |
| Gateway attach (conrq) | [V] | Eager at aaam module start: `aaam_main_Loop` → `RfcomGw_main_start` → `RfcomGw_asynccom_init` → conrq → `WCP_asc_conn("/BTArbit/CP161")`; bdflg raised on the idev bdaddr event (`Aaam_idev_exec_Event` @0x3027c0969b → `setbdadd` @0x3027c102f7) | conrq_trigger_trace.out.txt |
| RfcomGw gateway + `/tmp/AAAM_plugin_sock` | [V] | Raw passthrough (0xf-byte WCP_asc envelope only), one socket client, ≤0x3f3/op | rfcomm-gateway-wiring.md §1–§5 |
| iAP2 BT plugin + iap2_service | [V] | Stock; consumes the raw session bytes | risk1, risk3 §3 |
| 0x5703 answerer (FEAT-004) | [V] | Unchanged: colocated with iap2_service, sourced from the steps 1–7 AP profile (digest-pinned); 68RG guarded-broker pattern remains the cited reference | credential-handoff.md |
| AP (steps 1–7) | [V / GAP firmware] | GR86-CarPlay, ch 6, WPA2, iwpriv SAP path (no proc_tel kill, no module reload); firmware AP-role acceptance under BT concurrency is the hardware GAP | risk5 §1–§4 |
| mDNS/AirPlay session | [V bench / GAP real iPhone] | Steps 1–7 AP chain + bonjour benches; real iPhone session open | projection README, EVIDENCE |

No BlueZ, no bluetoothd, no relay shim, no second radio anywhere in the hardware path.

## Deployment sketch (written procedure only — never run here; style per csr-codrive.md §5 and risk5 §4)

Preconditions: root SSH on the existing debug path (TCP/5657 on `eth_debug`) with
`gr86-ssh-firewall.service` active; car parked; nothing below flushes or restores firewall
rules, touches modules, GPIO434, ldattach, or `kns_wifi*.sh`. All staging in `/dev/shm`; the
only persistent write is the single flagged install step (and its exact removal on teardown).

Drop-in content (`wiap.conf`):

```ini
[Service]
Environment=LD_PRELOAD=/usr/lib64/gr86_wiap_shim.so
```

Install (the one flagged write step):

```sh
sha256sum /usr/lib64/libwcm.so            # must equal 66A79069DB2EADADA3E5646A5FBA23EFF1D34A8472CAD85BBAA02968F6822B9C
cp /usr/lib64/libwcm.so /dev/shm/libwcm.so.pristine   # digest-pinned backup before anything else
mkdir -p /etc/systemd/system/tel.service.d
cp /dev/shm/wiap.conf /etc/systemd/system/tel.service.d/wiap.conf
cp /dev/shm/gr86_wiap_shim.so /usr/lib64/gr86_wiap_shim.so
systemctl daemon-reload
```

Fallback 1 (specified for the case LD_PRELOAD is ever masked by AT_SECURE on a future image;
the FEAT-002 bench settled the stock image: LD_PRELOAD is honored): no drop-in;
edit `start_tel_service.sh` to export `LD_PRELOAD=/usr/lib64/gr86_wiap_shim.so` before exec
(same backup discipline for the script).

Fallback 2 (no runtime code): patch libwcm's static record table in the pristine copy so the
SerialPort record carries the Apple UUID/name (channel stays runtime-patched by the stack
itself), install as `/usr/lib64/libwcm.so` after verifying the pristine backup digest.

Key cycle (or `systemctl restart tel.service` with the abort criteria of the cited templates).

Remove / restore (exact):

```sh
rm -f /etc/systemd/system/tel.service.d/wiap.conf /usr/lib64/gr86_wiap_shim.so
# fallback 2 only: cp /dev/shm/libwcm.so.pristine /usr/lib64/libwcm.so (verify digest after)
systemctl daemon-reload
# key cycle; verify BT phone functions return and the SSH session survived
```

## Persistence / reversibility statement

Persistence across reboots is the systemd drop-in (same persistence class as the installed
`gr86-ssh-firewall.service`) or, in fallback 2, the patched library — both are rootfs writes,
stated plainly, not hidden. Runtime reversibility is full: remove the drop-in or restore the
digest-pinned pristine libwcm and restart `tel.service` / key-cycle. The registered record
itself is RAM-only (findings.md item 1: no file persistence in the SD chain), so an unpatched
stack with the shim removed returns to the exact stock SDP set on the next `proc_tel` start.
Phone functions carry zero cost: `proc_tel` and the CSR stack keep running and the record is
additive. Residual stability risk: a shim crash kills telephony until `tel.service` restarts —
mitigated by keeping the shim constructor-only and minimal; fallback 2 carries no runtime code
risk at all. [V mechanism, I risk assessment]
