# Hardware test procedure — stock-radio "Wireless iAP" registration (WRITTEN ONLY — do not run; no hardware access)

Style and hard rules follow `csr-codrive.md` §5 and risk5 §4. Purpose: deploy the step-8
redesign (register the Apple "Wireless iAP" SDP record inside the production CSR stack via the
in-`proc_tel` shim) on the physical unit and close the runtime [GAP]s: the live SDP set before
and after, the AAAM listener timing (FEAT-003 GAP-1), the live SPP channel value, the 0x5702/
0x5703 exchange, and the real iPhone session. Bench evidence first: `EVIDENCE.md`
(GR86_CSR_RECORD_VERIFIED, GR86_PROCTEL_SHIM_VERIFIED).

Preconditions: root SSH on the existing debug path (TCP/5657 on `eth_debug`, per the repo's
root-ssh docs) with `gr86-ssh-firewall.service` active — it re-inserts the TCP/5657 ACCEPT at
the head of INPUT every ~15 s, and nothing below flushes, reloads or restores the ruleset, so
the SSH path stays up throughout. Car parked, ignition in the same state used for previous SSH
sessions. A phone already paired to the HU over BT; a laptop with `sdptool`/`bluetoothctl` as
the peer; an iPhone for Phase B.

Hard rules for the whole test: no `modprobe -r`, no GPIO434 writes, no `ldattach` changes, no
`kns_wifi*.sh`, no writes outside `/dev/shm` except the single flagged install step in Phase B,
no edits to `/etc/network/ipt_rules.v4`, no `firewall.service` restart, no `iptables -F`/
`iptables-restore`. The SSH path is never touched.

The functional `gr86_wiap_shim.so` deployed below is the FEAT-002 bench shim
(`emulation/experiments/wireless-carplay/gr86_wiap_shim.c`, vehicle proven by
GR86_PROCTEL_SHIM_VERIFIED) plus the registration post from
`step-8-architecture.md`: read the live channel from the SPP instance state +0x2e, build the
message {u16, u16 app handle, u16 len @+8, record ptr @+0x10} with the 96-byte FEAT-001 record
(sha256 `4C18A2769C430EEB53675320D619DDD4573CD5E978E15213E67EB44F106940B8`), post via
`CsrBtSdMessagePut` (type 0x11e), stay inert on a nonzero 0x8009 cfm result. Its build is a
development step done off-unit; only the digest-pinned artifact is carried to the car.

## Phase A — read-only baseline (record everything to `/dev/shm/wiap-*`)

On the HU, right after key-on (note the time):

```
pidof proc_tel | tee /dev/shm/wiap-proctel.before
ps aux | grep -E 'proc_tel|iap2_service' | grep -v grep | tee /dev/shm/wiap-ps.before
getcap /usr/bin/proc_tel 2>&1 | tee /dev/shm/wiap-getcap.before
ls /sys/class/bluetooth/ | tee /dev/shm/wiap-sysfsbt.before
ss -x | grep -i aaam | tee /dev/shm/wiap-aaam-keyon
sha256sum /usr/lib64/libwcm.so | tee /dev/shm/wiap-libwcm.sha256
dmesg | tail -100 > /dev/shm/wiap-dmesg.before
```

From the laptop (already BT-paired to the HU):

```
sdptool browse <hu-bdaddr> | tee laptop-sdp-before.txt
```

Then connect the paired phone, let it settle, and on the HU:

```
ss -x | grep -i aaam | tee /dev/shm/wiap-aaam-connected
```

Expected: `getcap` empty or capabilities noted (the FEAT-002 shim bench recorded the in-guest
answer; this records the physical unit's); `/sys/class/bluetooth` empty (no HCI device —
production BT is hydra/PTAP, csr-codrive §1); the laptop browse shows the stock 16-record set
with **no** "Wireless iAP" record (risk3); the `ss -x | grep -i aaam` pair (key-on vs
phone-connected) shows when the `/tmp/AAAM_plugin_sock` listener and client appear — this
closes FEAT-003 GAP-1 (listener timing); `sha256sum` must equal
`66A79069DB2EADADA3E5646A5FBA23EFF1D34A8472CAD85BBAA02968F6822B9C` — stop if it does not.
Any other deviation (an hci device exists, a "Wireless iAP" record is already present) is a
finding — stop and record.

## Phase B — deploy the registration shim

B1 — stage to `/dev/shm` (only place writes are allowed before the flagged step): copy
`gr86_wiap_shim.so` and `wiap.conf` (drop-in content below) to `/dev/shm` via scp, and record
`sha256sum` of both into `/dev/shm/wiap-staged.sha256`.

```ini
[Service]
Environment=LD_PRELOAD=/usr/lib64/gr86_wiap_shim.so
```

B2 — **the single flagged install step** (the only writes outside `/dev/shm` in this whole
procedure):

```
sha256sum /usr/lib64/libwcm.so   # re-check: 66A79069DB2EADADA3E5646A5FBA23EFF1D34A8472CAD85BBAA02968F6822B9C
cp /usr/lib64/libwcm.so /dev/shm/libwcm.so.pristine   # digest-pinned backup before anything else
mkdir -p /etc/systemd/system/tel.service.d
cp /dev/shm/wiap.conf /etc/systemd/system/tel.service.d/wiap.conf
cp /dev/shm/gr86_wiap_shim.so /usr/lib64/gr86_wiap_shim.so
systemctl daemon-reload
```

Fallback variant (only if the bench/Phase-A getcap answer says LD_PRELOAD is masked by
AT_SECURE): no drop-in; instead install the digest-pinned patched libwcm built from
`/dev/shm/libwcm.so.pristine` (SerialPort record carrying the Apple UUID/name; the stack still
runtime-patches the channel) as `/usr/lib64/libwcm.so`, verifying the pristine backup digest
first and the patched digest after (`step-8-architecture.md`, fallback 2).

B3 — key off/on (stock boot re-runs `proc_tel_init.sh` and `tel.service`; do **not** restart
`tel.service` mid-session — ldattach re-attach on the live line discipline is unverified, per
risk5). After boot, read-only checks:

```
cat /dev/shm/gr86_wiap_shim.log | tee /dev/shm/wiap-shim-markers.before
pidof proc_tel | tee /dev/shm/wiap-proctel.after
```

(The stock image has no journalctl — its journal is DLT-bridged — so the shim appends its
marker to `/dev/shm/gr86_wiap_shim.log`; the syslog copy reaches DLT via dlt-system.)

Expected: the shim constructor marker with `comm=proc_tel` and
`CsrBtSdRegisterServiceRecordReqSave=VISIBLE`; `proc_tel` alive.

B4 — from the laptop: `sdptool browse <hu-bdaddr>` — expected new output: `Service Name:
Wireless iAP`, UUID `2d8d2466-e14d-451c-88bc-7301abea291a` in the ServiceClassIDList, and the
RFCOMM channel (expected 3 per the FEAT-001 trace [I]; the live value here is the authoritative
answer to the channel [GAP] — record it).

B5 — iPhone: pair from the iPhone's Bluetooth settings. Expected sequence: the phone connects
RFCOMM on the advertised channel (the stock accept leg raises `wcm_iap_Spp_Connect_Ind`, the
eager gateway attach of `conrq_trigger_trace.out.txt` is already up), the iPhone offers
CarPlay, sends the 0x5702 WiFi-configuration request, the FEAT-004 answerer replies 0x5703 with
the steps 1–7 AP credentials, and the phone joins the GR86-CarPlay AP. Observe read-only on the
HU:

```
ss -x | grep -i aaam | tee /dev/shm/wiap-aaam-iphone
iwconfig eth_wifi 2>&1 | tee /dev/shm/wiap-iwconfig.ap
```

Gateway traffic observation is via the gateway's own DLT logging level (the stock image has no
journalctl — its journal is DLT-bridged); raise/observe the AAAM/RfcomGw DLT context only, no
socket snooping, no injection.

A CarPlay session on the phone over the GR86-CarPlay AP closes the real-iPhone [GAP]. Note:
whether iOS accepts the record served from the production CSR SDP set is exactly what this
phase measures; a refusal at any step is a clean negative result, not a failure of the
procedure.

## Phase C — optional, only if Phase B fails and the reversed-iAP2 [GAP] hypothesis is chosen for test

Hypothesis (low value, per findings.md Q1): a reversed, HU-initiated iAP2 session (stock
`wcm_iap_Req_Iap_Connect`, client direction) might carry 0x5702/0x5703 without any SDP record.
Pair the phone, open Media → iPod/iPhone on the HU (the vendor's own documented user gesture),
and passively observe whether any 0x5702 arrives at the gateway — read-only, via the gateway's
own logging:

```
ss -x | grep -i aaam
```

plus the gateway's own DLT logging level as in Phase B5 (read-only observation only).

No packet injection, no socket writes, no shim changes. If no 0x5702 appears, the hypothesis
stays [GAP] and the record-registration path (Phase B) remains the design.

## Abort criteria

Run teardown immediately and capture `dmesg | tail -100` if: `proc_tel` dies or crash-loops
after the install step, BT phone functions (HFP/A2DP) drop and do not recover within ~10 s,
dmesg shows a hydra fault storm (`SUBSYSTEM_TYPE_*` host events with rapidly incrementing
`Occurrences`), the unit reboots, or the SSH session drops.

## Teardown / restore

```
rm -f /etc/systemd/system/tel.service.d/wiap.conf /usr/lib64/gr86_wiap_shim.so
# fallback variant only: cp /dev/shm/libwcm.so.pristine /usr/lib64/libwcm.so
#   then: sha256sum /usr/lib64/libwcm.so  (must equal the pristine digest)
systemctl daemon-reload
rm -f /dev/shm/wiap-*
```

Delete exactly what was added; never flush anything. Then key off/on: stock boot re-runs
`proc_tel_init.sh` and `tel.service`; the registered record is RAM-only, so the stock SDP set
returns on the next `proc_tel` start. Verify BT phone functions return and confirm the SSH
session survived (the 5657 path was never touched).

## Outcome mapping

| Observation | Conclusion |
|---|---|
| Phase A: no Wireless iAP record, no hci device, AAAM listener timing captured | Runtime-confirms risk3 absence + csr-codrive ownership; closes FEAT-003 GAP-1 [V] |
| B3: shim marker with `comm=proc_tel`, VISIBLE | LD_PRELOAD vehicle works on the physical unit (matches the FEAT-002 bench) [V] |
| B4: laptop browse shows Wireless iAP with the live channel | Record registered in the production CSR SDP set; channel [GAP] closed with the live value [V] |
| B5: iPhone pairs → CarPlay offer → 0x5702/0x5703 → AP join | Real-iPhone session [GAP] closed; step 8 end-to-end on stock radio [V] |
| B4 shows no record despite the constructor marker | Registration posted but rejected (cfm result) or SD-task timing — capture the shim log and the 0x8009 cfm result; record-table patch fallback |
| B3: no marker, getcap shows file caps | AT_SECURE masks LD_PRELOAD on the physical unit — use the patched-libwcm fallback variant |
| Phase C: 0x5702 observed on Media → iPod/iPhone | Reversed-iAP2 hypothesis upgraded; redesign around the stock client leg |
