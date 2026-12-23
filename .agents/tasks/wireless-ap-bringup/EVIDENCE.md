# EVIDENCE — wireless AP bring-up (plan steps 1–7)

Unit: gr-mrb-64, US 2023 GR86, SSH-enabled TG1CMM160-980 A14 image (installed string TG1CMM160-770,
see `reference/firmware/versions.md`). Basis: sha256-verified dump `local-data/hu-dump-2026-12-20`,
the wireless-carplay QEMU benches (`emulation/experiments/wireless-carplay/`), and the resolved-risk
documents in `.agents/tasks/resolve-wireless-risks/`. Plan steps 8 and 10 are out of scope.
No hardware was touched; the payload under `payload/` is a written procedure, never executed here.
Tags: [V] verified, [I] inferred, [GAP] unknown. Raw logs, the AP profile and credentials live in
`local-data/wireless-ap-bringup/`; this file cites digests only — never raw keys or SSID+passphrase
pairs. `generate_ap_profile.py` mints a fresh random passphrase on every run, so the profile digests
below describe the files present on 2026-12-20 and change if the generator is re-run.

## Step 1 — Validate the AP_CFG string offline [V]

`emulation/experiments/wireless-carplay/generate_ap_profile.py` (new, additive) reads
`rootfs/lib/modules/denso/unifi_sdio.ko` out of the dump's `rootfs.tar.gz` (cached copy
`local-data/wireless-ap-bringup/unifi_sdio.ko`), asserts its sha256 against `DRIVER_HASH` from
`verify_csr_ap_config.py`, builds the production profile (SSID `GR86-CarPlay`, channel 6, WPA2-PSK,
key = lowercase hex of PBKDF2-HMAC-SHA1(passphrase, SSID, 4096, 32), `PREAMBLE=0`, `MAX_SCB=2`),
and feeds the `ASCII_CMD=AP_CFG,…,END` string through the bench Unicorn decoder.

Run 2026-12-20 (foreground, `.kiro` venv python, exit 0):

- dump `unifi_sdio.ko` sha256 588A9FE31519CA41BB481A871ED90B71350569C4C1559E24AD0650D0FF89EAFB ==
  DRIVER_HASH — the dump driver is byte-identical to the bench driver [V].
- Parser accepted the production AP_CFG string; SSID (0x8d0/len 0x8f0), channel (0x8f2), preamble
  (0x895), client limit (0x938) and WPA2 key (0x90a) verified at the same fixture offsets
  `verify_csr_configs` asserts [V].
- `local-data/wireless-ap-bringup/ap-profile.json` sha256
  6CBC0966476C996CB718B51A959A7B9BCA33CF344C8A8BFAADB7818C55FD0C4C; `ap-cfg.txt` sha256
  EFD479AD95D0F0255C2E744E4B7294CA3E6D1057E15EFDC32F826DCA01081E91 (git-ignored; credentials).

## Step 2 — SoftAP bring-up (procedure half)

Payload: `payload/ap-bringup.sh` + `payload/cplay-ap.service` (oneshot, `RemainAfterExit=yes`,
`ExecStop` runs the stop path; AP_CFG file at `/var/ADIT/persistent/carplay/ap-cfg.txt`).

Procedure: `iwpriv eth_wifi sapconfig "$(cat <ap-cfg-file>)"`, `iwpriv eth_wifi sapstart`,
then immediately `ip link set eth_wifi down && ip link set eth_wifi name wlan0 && ip link set
wlan0 up`. Stop path: `iwpriv wlan0 sapstop` plus an address flush. No modprobe, GPIO434, ldattach
or `kns_wifi*` steps — risk5 established the iwpriv sap path needs no module reload [V].

Proven: the AP_CFG grammar the script feeds `sapconfig` is accepted by the dump's own driver
(step 1, [V] via Unicorn re-execution). Not proven: the CSR AP runtime behavior itself — the
driver cannot run under hwsim or QEMU, so the benches substitute hostapd on a hwsim radio for the
AP [GAP]; whether the firmware accepts the AP role while the BT subsystem is active is the risk5
hardware procedure (written, not run) [GAP].

## Step 3 — Interface naming

Bench half (FEAT-002, chain bench `run_ap_chain_bench.py`): in the hwsim radio guest the HU AP
interface carries the `wlan0` name before `mdnsd` starts and before the receiver registers
`_airplay._tcp` — `chain verified the HU AP interface carries the wlan0 name before mdnsd starts
(risk4)`; the peer's phy is moved into its namespace and renamed `wlan0` with the same
`iw phy … set netns` + rename pattern as `start_discovery.sh --radio` [V]. Preserved log:
`local-data/wireless-ap-bringup/ap-chain-2026-12-20.log` sha256
260DEEA5DD44ADD15829661B5EADE15943432DF05F7146F966F35BD12E590D60.

Procedure half:

Payload: `payload/71-cplay-ap-net.rules` (parallels stock `70-wifi-net.rules`; names a distinct
driver-created AP interface `wlan0`, gated on `eth_wifi` already existing so the boot-time primary
device keeps its stock name) plus the immediate rename in `ap-bringup.sh` for the same-device case.

Basis: risk4 — this `mdnsd` build registers interfaces against the `mdnsd.conf` allowlist
(`allowed cplay* wlan*`) once and never re-checks on rename [V, bonjour bench], so the interface
must carry its `wlan*` name before `mdnsd` first registers it; the rename runs immediately after
`sapstart`, before anything else touches the interface. Which of the two cases the CSR driver
implements (AP on `eth_wifi` directly vs a distinct interface) is [GAP] — the payload covers both.

## Step 4 — IP + DHCP

Bench half (FEAT-002, chain bench): with the HU side at `10.0.0.1/24` on `wlan0` and the stock
`dhcpd -cf /etc/hostapd/cplay-dhcpd.conf -lf /var/ADIT/persistent/carplay/dhcpd.leases -q wlan0`
running, the associated peer obtained `10.0.0.3` via `udhcpc` — inside the stock range
10.0.0.3–.253 and recorded in the leases file (`discovery verified factory DHCP lease 10.0.0.3`,
`chain verified stock dhcpd lease 10.0.0.3 …`) [V]. Same preserved log as step 3 (sha256
260DEEA5…0D60).

Procedure half: `payload/cplay-ap-dhcpd.service` — the stock `cplay-dhcpd.service` with `After=`
retargeted to `cplay-ap.service` (dropping the hostapd-flow ordering) and
`ExecStartPre=/bin/mkdir -p /var/ADIT/persistent/carplay` added before the stock leases `touch`.
The stock ExecStart is unchanged (subnet 10.0.0.0/24, router/DNS 10.0.0.1, range .3–.253; ISC
dhcpd 4.3.4 installed [V, plan Q5]).

## Step 5 — Firewall

Payload: `payload/gr86-cplay-firewall.sh` + `payload/gr86-cplay-firewall.service`, parallel to the
proven `gr86-ssh-firewall` pair [V, hardware-proven re-apply pattern]. A `while true; sleep 15`
loop applies the CarPlay block from stock `etc/network/ipt_rules.v4` idempotently
(`iptables -C … || iptables -A …`): INPUT `wlan+` tcp 5001,6030,7000; udp
5020,6000,6003,6011,6020,5353; icmp; DHCP udp 67/68; DNS udp 53; and the matching OUTPUT rules.
Unit: `After=firewall.service tcf_network_manager.service tcf_smartphone_networkmanager.service
network.target`, `Restart=always`, `RestartSec=5` — sequenced after the tcf units because
`tcf_network_manager` can reload iptables over static rules [V, plan risks].

Bench half (FEAT-002, `run_firewall_bench.py`): factory runtime booted with the payload pair
installed and enabled via a pre-boot `init=/bin/sh` step, then the full stock systemd boot to
`multi-user.target` [V]. Recorded unit states: `firewall=inactive tcf_network_manager=inactive
tcf_smartphone_networkmanager=inactive gr86-cplay-firewall=active` — the tcf units exist in the
stock guest but do not run in the bench boot, so the clobber was simulated by deleting the block
directly [V, with that boundary]. The one-shot bench unit verified the block present after
settle, deleted all 10 rules, and observed the re-apply loop restore them within 20 s:
`GR86_FIREWALL_REAPPLY_VERIFIED` [V]. Preserved log:
`local-data/wireless-ap-bringup/firewall-2026-12-20.log` sha256
CE02003A9EB0598C034037EFF3827D6154BBC34FF752E7476951532560F341B5.

The chain bench (step 6) additionally proves the same payload script applies the block in the
radio guest on the 5.10 kernel: all 10 `wlan+` rules present, including the two stock
`-m state --state ESTABLISHED,RELATED` OUTPUT rules — **no conntrack translation was needed**;
the bench kernel accepted the stock match [V].

Chain-policy follow-up: the re-apply loop restores rules, not policy. Direct parse of the dump's
tcf blob `local-data/wireless-plan-extract/etc/sysconfig/libiptc-so_set_replace.blob` (sha256
BB317E859CEE9CB07BEDD18DD243A8F6494D8109113F5D44DE30B1AE8A13FA1C) shows the tcf reload sets policy
itself — `:INPUT DROP`, `:FORWARD DROP`, `:OUTPUT ACCEPT` — and carries no `wlan+` rules [V]. The
re-applied ACCEPT rules therefore stay meaningful after a tcf reload; the unhandled case (a reload
resetting INPUT to ACCEPT) does not occur in the dump. Also noted in the payload comment.

## Step 6 — Bonjour

Resolved by risk4 [V]: the stock `_airplay._tcp` advertiser registers on
kDNSServiceInterfaceIndexAny with zero configuration; interface selection happens entirely in
stock `mdnsd` via the `mdnsd.conf` allowlist. The only requirement is the step-3 naming.

Bench half (FEAT-002, chain bench): the stock AirPlay receiver (`AirPlayReceiverServerCreate` +
`startServer`, raw API as in `verify_bonjour.py`) listened on exactly port 7000, and the peer
browsing `_airplay._tcp` from its namespace observed the `Add` of instance `CarPlay` via the
stock `mdnsd` on `wlan0` (`chain verified the peer resolved _airplay._tcp instance 'CarPlay' via
stock mdnsd on wlan0`) [V]. Same preserved log as step 3 (sha256 260DEEA5…0D60).

## Step 7 — Enable wireless in the CarPlay config [V]

Payload: `payload/carplay-cfg-wireless.diff` — exactly the risk2 one-line delta on
`etc/pfcfg/carplay.cfg` (`-#extended-features-1  vocoderInfo …` → `+extended-features-1
vocoderInfo`), verified with `patch --dry-run` against the stock cfg.

Bench re-run 2026-12-20 (`run_cfg_trace.py`, detached; guest libraries byte-identical to the dump
copies): `local-data/wireless-ap-bringup/cfgtrace-2026-12-20.log` sha256
1F81D70D93EFFABE010DBE026EAC68D808A53AA9C2B57E827351B64FF0D56F53, contains `CFGTRACE_DONE`. Stock
and wireless runs read the identical key sequence at server create/startServer
(`ICarPlayDeviceAdapter`, display-*, `core-deviceID`, `core-firmwareRevision`, `core-model`,
`core-keychain-Path`; `server create rc=0`, `startServer rc=0`) — the wireless cfg variant adds no
new key dependency, matching risk2's conclusion and the prior pass (`cfgtrace-run13.log` sha256
549E203A90…) [V].

## Emulation boundaries

- **CSR AP is not emulable**: the UniFi SoftAP driver cannot run under hwsim or QEMU; the benches
  substitute hostapd on a mac80211_hwsim radio for the AP itself and keep driver-level validation
  to the Unicorn parser harness (step 1).
- **Netfilter kernel version**: the radio-guest benches run netfilter on the Debian 5.10 radio
  kernel while the target runs 4.9; rule semantics verified on the bench may differ in match
  details (e.g. `-m state` vs `-m conntrack`). In the event the 5.10 radio kernel accepted the
  stock `-m state` match unchanged [V, ap-chain-2026-12-20.log]; no translation was needed.
- **carplayd launcher**: the stock `/bin/carplayd` does not run standalone in the bench guest
  (deterministic NULL-runloop fault outside the config path — risk2 boundary); the benches drive
  the same AirPlay core through its raw API instead.
- **68RG podman emulator considered and NOT used**: its demonstrated milestone boots `init=/bin/sh`
  with manual service sequencing (`.agents/tasks/emu-68rg/EVIDENCE.md`), while the linux-hmi
  factory runtime provides the full stock systemd boot that step 5's sequencing needs.
- Plan steps 8 (BT handoff) and 10 (coexistence policy) are out of scope for this task.

## Final validation log

FEAT-002, 2026-12-20. Two additive benches; both logs preserved under
`local-data/wireless-ap-bringup/` (git-ignored).

**AP chain** (`run_ap_chain_bench.py`, radio guest: 5.10 hwsim kernel + stock v14 userspace in a
chroot; hostapd substitutes for the CSR AP — see Emulation boundaries). Preserved log
`ap-chain-2026-12-20.log` sha256 260DEEA5DD44ADD15829661B5EADE15943432DF05F7146F966F35BD12E590D60,
ends `GR86_AP_CHAIN_VERIFIED` + `AP_CHAIN_EXIT=0`. Hop evidence [all V]:

1. HU AP interface carries the `wlan0` name before `mdnsd` starts (risk4 sequencing).
2. hostapd AP `ENABLED`, SSID `GR86-CarPlay`, channel 6, WPA PSK from the FEAT-001 profile.
3. Stock AirPlay receiver listens on port 7000.
4. Peer WPA2-PSK/CCMP association to SSID `GR86-CarPlay`.
5. **Negative control**: with `iptables -P INPUT DROP` and no CarPlay block, the associated
   peer's TCP connect to `10.0.0.1:7000` timed out (packets dropped, not refused — the receiver
   was already listening).
6. The FEAT-001 payload `gr86-cplay-firewall.sh` applied the CarPlay block: 10 `wlan+` rules,
   including both stock `-m state` OUTPUT rules — no conntrack translation needed on the 5.10
   radio kernel (contingency not triggered; payload rule text unmodified).
7. Stock dhcpd lease `10.0.0.3` (range .3–.253) recorded in
   `/var/ADIT/persistent/carplay/dhcpd.leases`.
8. Peer resolved `_airplay._tcp` instance `CarPlay` (dns-sd `Add`) via stock `mdnsd` on `wlan0`.
9. Peer opened TCP to `10.0.0.1:7000` through the block.

**Firewall re-apply** (`run_firewall_bench.py`, linux-hmi factory runtime, full stock systemd
boot after a pre-boot install step). Preserved log `firewall-2026-12-20.log` sha256
CE02003A9EB0598C034037EFF3827D6154BBC34FF752E7476951532560F341B5, ends
`GR86_FIREWALL_REAPPLY_VERIFIED`. Evidence [all V]: unit states recorded (`firewall=inactive
tcf_network_manager=inactive tcf_smartphone_networkmanager=inactive gr86-cplay-firewall=active`
— the tcf units are present but inactive in the bench boot, so the clobber was simulated by
deleting the block); block present after settle; all 10 rules deleted; block restored within
20 s (re-apply interval 15 s).

Divergences recorded: none on rule semantics. Bench-only deviations from the FEAT-002 module
list: the chain guest also insmods `nf_defrag_ipv4`, `nf_defrag_ipv6` and `libcrc32c`
(insmod-time `depends=` of `nf_conntrack` on the 5.10 radio kernel), and the stock guest python
lacks `json`/`hashlib`, so the bench flattens the AP profile to key=value and derives the WPA
PSK on the host. Both affect only how the guest is provisioned, not what is proven.

Cross-FEAT corroboration re-run, 2026-12-20 [V]: all four benches re-run detached (host logs
`rerun-*.out` under `local-data/wireless-ap-bringup/`) reproduced every marker —
`run_ap_chain_bench.py` GR86_AP_CHAIN_VERIFIED + AP_CHAIN_EXIT=0 (host log sha256
0DA00ADB006DC292D7A4BE924CDB28D4B64ADBE5463B3582DD32044A1EE99D97), `run_firewall_bench.py`
GR86_FIREWALL_REAPPLY_VERIFIED (sha256 F0539B43F03217DE87B6281223C923BCCEED978AB562E78AC98B2652F8E30C6D),
`run_bench.py` BENCH_EXIT=0 + all five GR86_*_VERIFIED markers (sha256
1D0B236D0811927DDC201CFF8287ED43D73F0CC094115025B1B278BF2B02AD08), `run_bonjour_bench.py`
GR86_BONJOUR_INTERFACE_VERIFIED + BONJOUR_EXIT=0 (sha256
D6BFD8FE5C8DA1A41D6E3C8A2BDF9A04E7E63D8CDB5B96620B2931D7F004C9F1). The EXIT markers are guest
serial-log lines each runner asserts before printing its evidence lines, so the printed lines
above imply them; stderr carried only the usual benign QEMU usbnet warnings. The preserved
guest logs and digests cited above were re-hashed and still match this file.
