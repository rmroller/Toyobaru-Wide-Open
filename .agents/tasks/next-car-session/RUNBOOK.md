# Next car session runbook — R2 route a′ boot test (+ R1 probe) + CarPlay chain

Goal: verify the AP-capable `SupportedModeCombinations` (0x8042) config record enables
`AP_BSS_START` on the production unit, then run the full wireless-CarPlay chain.
Everything desk-side is prepared; this runbook is the entire on-car procedure.

Safety posture: the only persistent change is one config file (backed up first, rollback =
restore + reboot). The R1 mibtool GETs are read-only; the mibtool SET is RAM-only.
proc_tel/BT is never touched. The patched WiFi driver (Patch A) and the identification
shim persist on the rootfs from prior sessions.

## Kit (already staged)

- Bundle: `local-files\local-data\hardware-staging\car-session-r2-kit.tar` (112,640 B)
  - `mibtool` (sha256 D19153D1B819E37E11B3FA271DC2B0DF2D5F51AAFA1231433BCCAEAEF7337DAF)
  - `CSR_XXXXXXXX_subsys2_config2.hcf` (route a′, sha256 BF7EF507…; 238 B, parses/round-trips byte-exact)
  - `CSR_XXXXXXXX_subsys2_config2.hcf.orig` (sha256 7C0E805C…; the 224 B original, rollback reference)
  - `gr86_ap_answerer` (F6785F3D…), `ap-bringup.sh` (38C3CBE9…), `ap-profile.json` (6CBC0966…), `ap-cfg.txt` (EFD479AD…), `gr86-cplay-firewall.sh` (7B5C3F43…)
- SSH key: `local-files\local-data\ssh-pkg-68rg\build\gr86_ssh_key` (never print contents)

## Phase 0 — connect + state check

```powershell
$KEY = 'D:\Downloads\Kiro WorkSpaces\Toyobaru-Wide-Open\local-files\local-data\ssh-pkg-68rg\build\gr86_ssh_key'
ssh -i $KEY -p 5657 -o ConnectTimeout=60 root@192.168.3.55 "hostname; uptime; pidof proc_tel; pidof iPodPlayerCore.out; sha256sum /lib/modules/denso/unifi_sdio.ko; ls /usr/lib64/gr86_cp_ident_shim.so /etc/systemd/system/ipod-player.service.d/cpident.conf"
```

Expect: patched driver sha256 `320fb1bb…1079`, shim + drop-in present, proc_tel and
iPodPlayerCore alive. If eth_debug is down: it was made persistent by the user's other
workflow; if it still doesn't answer, enable over WiFi per repo memory (192.168.3.55/24,
two iptables ACCEPT lines).

Stage the kit:

```powershell
scp -i $KEY -P 5657 'D:\Downloads\Kiro WorkSpaces\Toyobaru-Wide-Open\local-files\local-data\hardware-staging\car-session-r2-kit.tar' root@192.168.3.55:/dev/shm/
ssh -i $KEY -p 5657 root@192.168.3.55 "mkdir -p /dev/shm/gr86-r2 && cd /dev/shm/gr86-r2 && tar xf /dev/shm/car-session-r2-kit.tar && rm /dev/shm/car-session-r2-kit.tar && chmod 755 mibtool ap-bringup.sh gr86-cplay-firewall.sh gr86_ap_answerer && sha256sum mibtool"
```

Expect mibtool sha256 `d19153d1…7daf`.

## Phase 1 — R1 probe (zero risk)

```
/dev/shm/gr86-r2/mibtool get 804f 8050 804d 804e 8054
/dev/shm/gr86-r2/mibtool get 8042 8021 8023
dmesg | grep -iE 'subsystem|firmware request|Unifi ready' > /dev/shm/dmesg-boot.txt; cat /dev/shm/dmesg-boot.txt
```

- `804f` should read **1885** (0x75d) — proves the softmac-1885 shadow patch is applied.
  `804d`/`804e` = chip ids; `8054` = SME build; `8050` = patch.
- `8042` = the production role table; decode per Q4 grammar in
  `.agents/tasks/r2-hcf-patch-authoring/report.md` (expect the station-only twin
  `11 03 03 f1 11 01` shape).
- dmesg: capture any `Subsystem = WLAN : … FW ROM Ver = N` and
  `firmware request file: CSR_4422XXXX_subsys2…` lines (GAPs 1 in the report).

**Optional live SET test** (RAM-only, settles config-gate vs personality without a reboot):

```
/dev/shm/gr86-r2/mibtool set 8042 11030ff311010203
/dev/shm/gr86-r2/ap-bringup.sh /dev/shm/gr86-r2/ap-cfg.txt && echo AP_BRINGUP_OK
iwconfig wlan0 2>&1 | head -4
```

- AP starts (wlan0 exists, Master mode, no `AP START failed`) → **config-gated; skip
  Phase 2 entirely**, go to Phase 3. (Value is RAM-only; re-run the SET after any reboot.)
- SET rejected (ioctl error), ignored, or `AP START failed : 95` persists → Phase 2.

## Phase 2 — route a′: config record boot test

On the unit, FIRST inspect the target path (real file vs symlink; where hydra serves from):

```
ls -la /lib/firmware/CSR_XXXXXXXX_subsys2_config2.hcf
sha256sum /lib/firmware/CSR_XXXXXXXX_subsys2_config2.hcf   # expect 7c0e805c… (orig)
```

If the on-unit file's sha256 ≠ 7C0E805C…: STOP — rebuild the a′ file from the on-unit
original (`python wireless-carplay\xbv\hcf_config.py set <on-unit-file> 8042
"a1 08 11 03 0f f3 11 01 02 03" <out>`) before continuing. If it's a symlink, write to
the resolved real path.

```
mount -o remount,rw /
cp /lib/firmware/CSR_XXXXXXXX_subsys2_config2.hcf /data/CSR_XXXXXXXX_subsys2_config2.hcf.orig
cp /dev/shm/gr86-r2/CSR_XXXXXXXX_subsys2_config2.hcf /lib/firmware/CSR_XXXXXXXX_subsys2_config2.hcf
sha256sum /lib/firmware/CSR_XXXXXXXX_subsys2_config2.hcf   # expect bf7ef507…
sync; reboot
```

Post-boot:

```
/dev/shm/gr86-r2/mibtool get 8042
# expect the new blob: 11 03 0f f3 11 01 02 03 (proves the config record landed)
/dev/shm/gr86-r2/ap-bringup.sh /dev/shm/gr86-r2/ap-cfg.txt && echo AP_BRINGUP_OK
iwconfig wlan0 2>&1 | head -4
```

Success: no `AP START failed`, `wlan0` appears (Master mode). Failure → rollback:

```
mount -o remount,rw /; cp /data/CSR_XXXXXXXX_subsys2_config2.hcf.orig /lib/firmware/CSR_XXXXXXXX_subsys2_config2.hcf; sync; reboot
```

…and report — next route is (a) byte-edit the 0x8042 default inside patch0
(guided by the GET value read in Phase 1).

## Phase 3 — AP chain + CarPlay test

```
ifconfig wlan0 10.0.0.1 netmask 255.255.255.0 up
mkdir -p /var/ADIT/persistent/carplay && touch /var/ADIT/persistent/carplay/dhcpd.leases
/usr/sbin/dhcpd -cf /etc/hostapd/cplay-dhcpd.conf -lf /var/ADIT/persistent/carplay/dhcpd.leases -q wlan0 &
nohup /dev/shm/gr86-r2/gr86-cplay-firewall.sh > /dev/shm/cplay-fw.log 2>&1 &
mkdir -p /dev/shm/gr86-install && cp /dev/shm/gr86-r2/ap-profile.json /dev/shm/gr86-install/
nohup /dev/shm/gr86-r2/gr86_ap_answerer > /dev/shm/answerer.out 2>&1 &
sleep 3; cat /dev/shm/gr86-ap-answerer.ready; cat /dev/shm/gr86_ap_answerer.log
```

Expect the marker file (answerer armed) — required by the ident shim's readiness probe.

User steps: pair the iPhone to the HU over Bluetooth (or reconnect), then watch for the
CarPlay offer. Expected chain (bench-proven pieces): BT iAP2 session → extended
identification (WirelessCarPlayTransportComponent, via the installed ident shim) →
0x5702 → 0x5703 (answerer hands GR86-CarPlay credentials) → phone joins the AP →
Bonjour `_airplay._tcp` → AirPlay session to :7000.

Live observation:

```
cat /dev/shm/gr86_ap_answerer.log          # 0x5702 arrival + 0x5703 reply
iwconfig wlan0                              # phone associated?
netstat -anp | grep 7000                    # carplayd session
```

## Rollback (whole test)

AP chain is runtime-only (dhcpd/firewall/answerer processes die on reboot; /dev/shm
clears). The only persistent artifact is the config file — restore per Phase 2 rollback.
The mibtool SET (if used) is RAM-only.

## If AP still refuses (status 6 persists after a′)

Next route (a): byte-edit the 0x8042 default inside
`CSR_4422XXXX_subsys2_patch0_fw000006EA.hcf` (size-preserving PTDL payload edit) — guided
by the Phase-1 GET value; search the merged image
(`wireless-carplay\xbv\` tooling) for those bytes. That is a desk task + one more boot
test, same rollback pattern.
