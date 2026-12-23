# Risk 5 — BT/AP coexistence on the CSR UniFi combo chip

**Verdict: RESOLVED-WITH-PROCEDURE.** Dump evidence refutes "fundamentally excluded": the stock BT/Wi-Fi
exclusion is a module-reload artifact of the factory kenpro test scripts, and CSR coexistence machinery
(Unity-3e+ hardware PTA, firmware CoexInfo PSIDs, driver `UNIFI_CFG_PERIOD_TRAFFIC` iwpriv channel) is
present at every layer. Whether the production WLAN firmware accepts the AP role while the BT subsystem
is active is firmware runtime behavior that a static dump cannot show, so final closure requires the
minimal runtime-only hardware test in §4 (procedure only — not run; no hardware was touched).

Unit: gr-mrb-64, US 2023 GR86, SSH-enabled TG1CMM160-980 A14 image (installed string TG1CMM160-770, see
`reference/firmware/versions.md`). Basis: root-SSH dump `local-data/hu-dump-2026-12-20` (sha256-verified
per MANIFEST.txt) and prior working extracts in `local-data/wireless-plan-extract/`. Analysis date:
2026-12-22. Evidence types: archive inspection of sha256-verified dump members, live-unit inventory
captured in the dump, Unicorn re-execution of the dump's own driver parser. Tags: [V] verified, [I]
inferred, [GAP] unknown.

Resolves risk "BT/AP coexistence [GAP]" in
`.agents/tasks/plan-wireless-carplay-androidauto/report.md` ("Risks and open gaps").

## 1 — What the stock exclusion actually is [V] + [I]

Refinement of the plan's claim "stock resolves BT/Wi-Fi contention by exclusion": the exclusion exists,
but the evidence says it is a **module-management requirement of the factory Wi-Fi test path**, not an
RF or firmware prohibition. Correction preserved: the earlier wording "resolves contention" overstated
what the scripts do.

- `usr/bin/kns_wifi.sh` / `kns_wifi1.sh` `kill -9` `proc_tel`, pulse GPIO434 (chip reset),
  `modprobe -r unifi_sdio`, reload the hydra stack (`hydra-synergy-reload-modules`), then start the
  kenpro test app `csr_wifi_application --wifi-on --wifi-address 00:02:5b:77:88:99` (fixed test MAC).
- The kill is required by the reload, not by the radio:
  `usr/bin/hydra-synergy-reload-modules` `check_unload()` aborts with `ERROR <driver> has N handles
  opened to it. Cannot unload driver.` while any handle is open. `proc_tel` holds hydra/PTAP handles
  (`/dev/ptap` 240,0; strings `hydra_ptap_open/close/read/write` at proc_tel 0xd7c2–0xd7f3, `/dev/ptap`
  at 0x99f0), and `kns_wifi1.sh` busy-waits on `lsof | grep unifi0` before killing it — i.e. the
  running BT stack also reaches the UniFi control device (`/dev/unifi0` 239,0 exists live,
  `inventory/dev_full_ls.txt`). [V for mechanisms; I that this fully explains the kill]
- The kns path is the *kenpro production-test* Wi-Fi mode (test MAC, `ptest_unifi_93xx_a07_ptdl.xbv`
  firmware, `unifi_sdio_load.sh` `kenpro_mode` parameter, build-path string
  `MR3_2404_mid_linux_tel_kns_wifi1_XM_build/.../synergy/wifi/7.1.12/` inside `csr_wifi_application`
  at ~0x399200). Nothing in it performs RF isolation; it re-initializes the chip to a clean test
  state. [V]
- The plan's AP path (`iwpriv eth_wifi sapconfig`/`sapstart`) uses private ioctls on the
  already-loaded production driver. It requires no module unload, no GPIO reset, no ldattach change —
  none of the things that force `proc_tel` to die in the kns flow. [V]

## 2 — Coexistence machinery present at every layer [V]

| Layer | Evidence | Location |
|---|---|---|
| BT firmware config lineage | Embedded PSKEY template in `csr_wifi_application`: `#coex_scheme = Unity-3e+` (&2480=0009), `coex_unity_3_bt_active` (&2483=0003 0001), `coex_unity_3_bt_status` (&2484=0005 0001), `coex_unity_3_wlan_deny` (&2485=0002 0001), `coex_unity_bt_periodic` (&2487), `coex_unity_express_timings` (&248a); link-controller keys `lc_combo_dot11_bt_timer_based = TRUE` (&22e4), `lc_combo_dot11_channel_pio_base = Unity-3e (20)` (&002a=0014), `lc_combo_dot11_periodic_pio_mask = 0001 0000 (BT_PERIODIC on BC7 PIO[0])` (&005c), `lc_combo_dot11_packet_priority` (&22e8) | offsets 0x361c00–0x362200 |
| WLAN firmware knobs | SME PSIDs `CsrWifiSmePsidCoexInfoHasBtDevice` (0x7d92a), `...HasTrafficData` (0x743ae), `...CurrentBlackoutDurationUs/Count/PeriodUs` (0x3c1a2/0x458d8/0x56c30); MIB triggers `CsrWifiSmeMib2TriggerCoexConfig` (0x6f666), `...CoexPowerConfig` (0x487cf); log category `CsrWifiSme.COEX.DIWEC` (0x28c818) | `usr/bin/csr_wifi_application` |
| Userspace config | `BoardProfileFile::ProcessCoexConfigValues` (0x5b467), board-profile key `CoexConfig` (0x39004f) with shipped default `CoexConfig=0, 1, 3, 4, 5, 0, 2` (0x388fb7), `CoexValidator` (0x38b911), per-module coex PSR files `psrfiles/m2107_coex.psr`, `m2399_coex.psr`, `m2501_coex.psr` (0x29ccea–0x29cd1a) | same binary |
| Kernel driver | `UNIFI_CFG: Failed to copy the coex info` (0x55ace); `UNIFI_CFG_PERIOD_TRAFFIC: Get/Set unifi_CoexInfoValue failed` (0x56d94/0x56e34) — the iwpriv channel by which a BT stack advertises periodic (SCO/eSCO) traffic to the Wi-Fi firmware; traffic-analysis APIs `CsrWifiHipTaConfigureReq`/`TaClassificationReq` (0x7ccf4/0x7afe2) | `lib/modules/denso/unifi_sdio.ko` sha256 588A9FE3… |
| Shared chip manager | `hydra_core.ko` carries `SUBSYSTEM_TYPE_BT` (0x14208) and the full PTAP service infrastructure; live dmesg shows hydra host events for `SUBSYSTEM_TYPE_WLAN` delivered over `hydra_sdio` while Wi-Fi is up | `lib/modules/denso/hydra_core.ko`; `inventory/dmesg_tail500.txt` |

Architecture read [I]: BT (CSR Synergy, subsystem 1 — its config lives in the `tel` domain,
`/data/tel/CSR_4422666C_subsys1_config3.hcf`) talks to the combo chip over hydra/UART (ttyS1, ldattach
ldisc 19, `/dev/ptap`); Wi-Fi (subsystem 3 — the unifi driver requests
`CSR_4422666C_subsys3_config2.hcf` at boot, dmesg 11.81s) talks over SDIO. Both subsystems share one RF
front end, and CSR's documented answer for exactly this is the Unity-3e+/DIWEC hardware-PTA plus
firmware traffic scheduling whose knobs are all present above. None of these mechanisms are
STA-specific; nothing in the dump ties any of them to interface mode.

## 3 — STA-mode BT+Wi-Fi concurrency is observed live [V]

From the dump's live inventory (unit running, owner-paired, USB disconnected):

- `unifi0: UniFi ready` at 11.89s; Wi-Fi QoS programmed (`CsrWifiHipQosControlReq`, 82.79s) and data
  aggregation active (`CSR_MLME_START_AGGREGATION_CONFIRM_ID`, 83s onward) while
  `proc_tel` (PID 1671), `btaudio_ps` (2320) and `a2dpplayer_ps` (2288) run
  (`inventory/dmesg_tail500.txt`, `inventory/ps_aux.txt`). BT handsfree/A2DP user-observed working in
  this state per the plan.
- The WLAN-subsystem FAULT host events (ID 0xc0) at 393s/852s occur during this concurrent operation;
  they recur without taking the link down and are logged at fault level by the stock system. Their
  relation, if any, to coexistence is [GAP]; they are recorded here so the hardware test can compare
  their rate with and without the AP active.

## 4 — Why the dump cannot close it, and the hardware test that does

Unresolvable statically [GAP]: (a) the patched WLAN firmware (`subsys1_patch0_fw00002C39.hcf` applied
over fw 0x2C39) is a black box — whether it accepts the AP-role MLME start while the BT subsystem is
active is runtime behavior; (b) whether the production BT PS store actually carries the Unity-3e+
PSKEYs of §2 (the template is in the maintenance app; only the 22-byte applied config
`subsys1_config3.hcf` is in the dump) and whether the module wires the coexistence PIOs; (c) RF
performance under concurrency is a measurement, not an inspection.

### Hardware test procedure — runtime only, no persistent writes, SSH path preserved

Written procedure only. **Do not run from this workflow.** Preconditions: root SSH on the existing
debug path (TCP/5657 on `eth_debug`, per the repo's root-ssh docs) with `gr86-ssh-firewall.service`
active — it re-inserts the TCP/5657 ACCEPT at the head of INPUT every ~15 s, and nothing below
flushes, reloads or restores the ruleset, so the SSH path stays up throughout. Car parked, ignition in
the same state used for previous SSH sessions. A phone already paired to the HU over BT, plus a laptop
or second phone as the Wi-Fi client.

Hard rules for the whole test: no `modprobe -r`, no GPIO434 writes, no `ldattach`, no
`kns_wifi*.sh`, no writes outside `/dev/shm` (tmpfs), no edits to `/etc/network/ipt_rules.v4`, no
`firewall.service` restart, no `iptables -F`/`iptables-restore`.

Generate the AP_CFG string offline first: `KEY` is the lowercase hex of
`PBKDF2-HMAC-SHA1(passphrase, SSID, 4096, 32)` — same construction as
`emulation/experiments/wireless-carplay/csr_ap_config.c` (`gr86_format_csr_ap_config`); the SSID must
not contain `,` or `=` (CSR `strsep` limitation). The string form below was re-verified against the
dump's own `unifi_sdio.ko` with the bench Unicorn decoder on 2026-12-22: the stock parser accepted
`ASCII_CMD=AP_CFG,SSID=GR86RISK5,SEC=wpa2-psk,KEY=<hex>,CHANNEL=6,PREAMBLE=0,MAX_SCB=2,END` [V].
Keep the real SSID/passphrase out of notes and transcripts (local-data only); `<HEXKEY>` below is a
placeholder.

**Phase 0 — baseline (record everything to `/dev/shm/risk5-*`)**

```
pidof proc_tel | tee /dev/shm/risk5-proctel.before
iwconfig eth_wifi 2>&1 | tee /dev/shm/risk5-iwconfig.before   # associated STA? note SSID/state
ifconfig eth_wifi | tee /dev/shm/risk5-ifconfig.before
dmesg | tail -100 > /dev/shm/risk5-dmesg.before
```

Start A2DP music from the paired phone and leave it playing for the whole test.

Expected disruption: `sapstart` on the production VIF will likely drop the existing STA association
(owner hotspot). This is runtime-only; stock software re-associates after `sapstop`, and a key cycle
restores everything regardless.

**Phase A — AP start with the BT stack running**

```
iwpriv eth_wifi sapconfig "ASCII_CMD=AP_CFG,SSID=<TESTSSID>,SEC=wpa2-psk,KEY=<HEXKEY>,CHANNEL=6,PREAMBLE=0,MAX_SCB=2,END"
iwpriv eth_wifi sapstart
iwconfig eth_wifi 2>&1 | tee /dev/shm/risk5-iwconfig.ap        # expect mode Master
ifconfig eth_wifi 10.0.0.1 netmask 255.255.255.0
iptables -A INPUT  -i eth_wifi -p udp --dport 67 --sport 68 -j ACCEPT
iptables -A OUTPUT -o eth_wifi -p udp --dport 68 --sport 67 -m state --state ESTABLISHED,RELATED -j ACCEPT
iptables -A INPUT  -i eth_wifi -p icmp -j ACCEPT
iptables -A OUTPUT -o eth_wifi -p icmp -j ACCEPT
: > /dev/shm/risk5.dhcpd.leases
dhcpd -4 -cf /etc/hostapd/cplay-dhcpd.conf -lf /dev/shm/risk5.dhcpd.leases eth_wifi
dmesg | tail -40 > /dev/shm/risk5-dmesg.sapstart
```

(`/etc/hostapd/cplay-dhcpd.conf` is stock — subnet 10.0.0.0/24, router/DNS 10.0.0.1, pool .3–.253;
referenced read-only. ISC dhcpd 4.3.4 is installed [V, plan Q5].)

Then, from the Wi-Fi client: scan for `<TESTSSID>`, join with the passphrase, confirm DHCP (check
`/dev/shm/risk5.dhcpd.leases` for the lease), and run a 2-minute `ping 10.0.0.1` while the BT audio
keeps playing.

BT-leg checks during those 2 minutes: `pidof proc_tel` unchanged; A2DP still audible; if practical,
one short HFP call. Note dropouts, and compare new `dmesg` lines against
`/dev/shm/risk5-dmesg.before` for a hydra fault storm (`SUBSYSTEM_TYPE_*` events with rapidly
incrementing `Occurrences`).

**Phase B — discriminator, only if `sapstart` fails in Phase A**

Stop the BT stack without touching modules or the serial link:

```
kill $(pidof proc_tel)          # verify: pidof proc_tel -> empty
iwpriv eth_wifi sapstart        # retry
```

If AP now starts, the exclusion is software-gated on the BT stack's driver handles, not on RF — the
plan then needs a BT-side workaround (BlueZ co-agent or sequenced handoff), and this risk's verdict
becomes "excluded at driver/firmware level". Restore BT by key off/on (nothing persistent was
written; do not attempt a mid-session `start_tel_service.sh` re-run — ldattach re-attach on the live
line discipline is unverified). If `sapstart` still fails with `proc_tel` dead, AP bring-up itself is
broken independent of BT — that moves the issue to plan step 2 (SoftAP bring-up), not coexistence.

**Teardown (Phase A path)**

```
kill $(pidof dhcpd)
iptables -D INPUT  -i eth_wifi -p udp --dport 67 --sport 68 -j ACCEPT
iptables -D OUTPUT -o eth_wifi -p udp --dport 68 --sport 67 -m state --state ESTABLISHED,RELATED -j ACCEPT
iptables -D INPUT  -i eth_wifi -p icmp -j ACCEPT
iptables -D OUTPUT -o eth_wifi -p icmp -j ACCEPT
iwpriv eth_wifi sapstop
ip addr del 10.0.0.1/24 dev eth_wifi 2>/dev/null
rm -f /dev/shm/risk5-*
pidof proc_tel; iwconfig eth_wifi 2>&1 | head -5   # confirm BT stack alive, STA state
```

Delete exactly the four appended rules (`-D` with the same spec); never flush. Confirm the SSH
session survived (it should — the 5657 path was never touched).

**Abort criteria** — run teardown immediately and record `dmesg | tail -100` if: `sapstart` returns
an error twice, `proc_tel` dies without being killed, dmesg shows a continuous hydra fault storm, or
BT audio drops and does not recover within ~10 s.

### Outcome mapping (what closes the risk)

| Observation | Conclusion |
|---|---|
| A: AP up, client associates + DHCP, BT audio/call stable 2 min, no fault storm | Risk closed [V]: AP+BT concurrency works on production firmware; plan proceeds as written |
| A: AP works but BT audibly degrades | Concurrency functional, RF-limited [V]: mitigation is channel choice + the §2 coex knobs (`UNIFI_CFG_PERIOD_TRAFFIC`, CoexConfig) — follow-up investigation |
| A fails at `sapstart`, B succeeds | Software-gated exclusion [V]: BT-side workaround required; verdict downgraded to "excluded at driver/firmware level" |
| A and B both fail at `sapstart` | Not a coexistence finding — re-route to plan step 2 (SoftAP bring-up) |

## 5 — Evidence index

| Claim | Artifact (sha256-verified dump members unless noted) | Reference |
|---|---|---|
| SoftAP iwpriv handlers + coex iwpriv channel | `rootfs/lib/modules/denso/unifi_sdio.ko` sha256 588A9FE31519…EAFB | sapstop 0x63e49, sapstart 0x63e8d, sapconfig 0x65c18, coex 0x55ace/0x56d94/0x56e34 |
| Unity-3e+ / DIWEC / CoexInfo machinery | `rootfs/usr/bin/csr_wifi_application` | §2 table offsets |
| BT stack holds hydra/PTAP + unifi handles | `rootfs/usr/bin/proc_tel` (0x99f0, 0xd7c2–0xd7f3); `kns_wifi1.sh` lsof loop; `hydra-synergy-reload-modules` `check_unload` | §1 |
| Device nodes live | `inventory/dev_full_ls.txt` | `/dev/ptap` 240,0; `/dev/unifi0` 239,0; `/dev/unifiudi0` 239,1 |
| STA+BT concurrency | `inventory/dmesg_tail500.txt`, `ps_aux.txt`, `ifconfig_a.txt` (`eth_wifi` present) | §3 |
| AP_CFG grammar accepted by dump driver | Unicorn decoder `emulation/experiments/wireless-carplay/verify_csr_ap_config.py` run against the dump's `unifi_sdio.ko`, 2026-12-22 | §4 preamble |
| Firewall/mDNS context for later phases | `etc/network/ipt_rules.v4` cplay block (`wlan+` only — the minimal test uses explicit `eth_wifi` rules instead of renaming); `etc/hostapd/cplay-dhcpd.conf`; `gr86-ssh-firewall.service` behavior per `reference/68rg/hp3721-68RG-71ef6e1/root-ssh/firmware-patch-ssh/README.md` | §4 |
