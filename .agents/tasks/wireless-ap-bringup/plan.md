# Implementation Plan — wireless AP bring-up (plan steps 1–7), emulation only

Scope: steps 1–7 of `.agents/tasks/plan-wireless-carplay-androidauto/report.md` (Q5), tightened by
`.agents/tasks/resolve-wireless-risks/` (risk2: cfg delta is one line; risk4: `wlan*` name must exist
before `mdnsd` registers the interface; risk5: iwpriv sap path needs no module reload). Steps 8 and 10
are out of scope. No hardware access; no pushes. Everything long runs detached (Start-Process + poll)
because the Windows host kills foreground commands at ~2–3 min.

Key facts established during exploration:

- The hwsim/btvirt radio guest (`radio_bench.verify_radio_guest`) boots a Debian 5.10 kernel whose
  initramfs extracts only a fixed module set from the cached kernel .deb — **no netfilter modules**, so
  `iptables` cannot work there today. The same function already demonstrates the fix pattern: extra
  modules (`ext4`, `rfcomm`, …) are extracted from the cached .deb into a bench overlay initramfs. The
  new chain bench reuses that pattern and adds the netfilter modules itself; `radio-packages.json` and
  `radio_runtime.py` stay untouched.
- `verify_csr_ap_config.decoder(module)` takes raw module bytes, so the new generator can feed it the
  dump's own `unifi_sdio.ko` and reuse the whole Unicorn harness unchanged.
- `verify_discovery.py` already proves (in the radio guest) the lease against stock
  `cplay-dhcpd.conf` and a TCP connect to the receiver; `verify_bonjour.py` already proves the
  `_airplay._tcp` advertisement follows the `wlan0` name. The chain bench composes these proven pieces
  additively — it does not modify them.
- Firewall-vs-`tcf_network_manager` sequencing cannot run in the hwsim guest (no systemd there) and is
  not better in the 68RG podman emulator (its demonstrated milestone boots `init=/bin/sh` with manual
  service sequencing — see `.agents/tasks/emu-68rg/EVIDENCE.md`). The linux-hmi **factory runtime**
  (`local-data/emulation/linux-hmi/bench/factory`, documented [V] boot to `multi-user.target` with
  stock services) is the faithful, proven place for step 5. Decision: use it; record the 68RG rationale
  in EVIDENCE.md.

## Items

- [ ] 1. Create `generate_ap_profile.py` (step 1). New additive script in
      `emulation/experiments/wireless-carplay/`. Imports `decoder` and `DRIVER_HASH` from
      `verify_csr_ap_config`; reads the dump's `rootfs/lib/modules/denso/unifi_sdio.ko` from
      `local-data/hu-dump-2026-12-20`; asserts sha256 == DRIVER_HASH (dump driver byte-identical to the
      bench driver). Generates SSID `GR86-CarPlay` (no `,`/`=` — CSR strsep limit), channel 6
      (2.4 GHz; matches `cplay-hostapd.conf`), random 16-char passphrase via `secrets`; formats
      `ASCII_CMD=AP_CFG,…` with `hashlib.pbkdf2_hmac("sha1", …)` exactly as `verify_csr_configs` does;
      feeds it through the decoder and asserts the parsed state fields (SSID at 0x8d0/len 0x8f0,
      channel 0x8f2, preamble 0x895, clients 0x938, key at 0x90a) using the same offsets
      `verify_csr_configs` asserts. Writes the profile JSON + AP_CFG string to
      `local-data/wireless-ap-bringup/` (git-ignored; credentials stay out of docs) and prints sha256
      digests of both for citation.
      Files: `emulation/experiments/wireless-carplay/generate_ap_profile.py` (new)
      Verify: `& "d:\Downloads\Kiro WorkSpaces\.kiro\.venv\Scripts\python.exe" -B emulation/experiments/wireless-carplay/generate_ap_profile.py`
      exits 0 and prints the parser-accepted line plus digests (host-only, no QEMU; foreground-safe).

- [ ] 2. Re-run the cfg trace bench (step 7 evidence). Run
      `emulation/experiments/wireless-carplay/run_cfg_trace.py` detached (Start-Process, redirect to a
      report file, poll), preserve the guest log as `local-data/wireless-ap-bringup/cfgtrace-<date>.log`,
      and cite its sha256 in EVIDENCE.md. The bench already boots the v14 guest twice (stock cfg vs
      `extended-features-1 vocoderInfo` uncommented) and traces every cfg key read.
      Files: none modified (existing bench); new preserved log under `local-data/wireless-ap-bringup/`
      Verify: log contains `CFGTRACE_DONE` and both runs show identical key reads, matching the
      risk2 findings (prior pass: `cfgtrace-run13.log` sha256 549E203A90…).

- [ ] 3. Author the bring-up payload (steps 2–5, 7 artifacts) under
      `.agents/tasks/wireless-ap-bringup/payload/`:
      - `ap-bringup.sh` — target-side procedure (written procedure only; never run here):
        `iwpriv eth_wifi sapconfig "$(cat "$1")"`, `iwpriv eth_wifi sapstart`, then immediately
        `ip link set eth_wifi name wlan0` (rename before anything registers the interface — risk4
        caveat: this mdnsd build does not re-run the allowlist on rename); stop path `sapstop` +
        address flush. **No** modprobe/GPIO434/ldattach/`kns_wifi*.sh` steps (risk5: the iwpriv path
        needs no module reload).
      - `71-cplay-ap-net.rules` — udev rule paralleling `etc/udev/rules.d/70-wifi-net.rules` that
        names a distinct AP interface `wlan0` if the driver creates one at `sapstart` (which of the
        two the driver does is the documented emulation boundary; the script rename covers the
        same-device case).
      - `cplay-ap.service` — oneshot wrapper (`ExecStart=ap-bringup.sh <cfg path>`,
        `RemainAfterExit=yes`, `ExecStop=ap-bringup.sh stop`).
      - `cplay-ap-dhcpd.service` — stock `cplay-dhcpd.service` content with `After=` retargeted from
        the hostapd flow to `cplay-ap.service`, plus `ExecStartPre=/bin/mkdir -p
        /var/ADIT/persistent/carplay` before the stock `touch` of the leases file; keeps the stock
        read-only `dhcpd -cf /etc/hostapd/cplay-dhcpd.conf … -q wlan0` ExecStart (subnet 10.0.0.0/24,
        router/DNS 10.0.0.1, range .3–.253).
      - `gr86-cplay-firewall.sh` + `gr86-cplay-firewall.service` — parallel to the proven
        `gr86-ssh-firewall` pair: a `while true; sleep 15` loop applying the CarPlay block from
        `etc/network/ipt_rules.v4` idempotently (`iptables -C … || iptables -A …`): INPUT `wlan+` tcp
        5001,6030,7000; udp 5020,6000,6003,6011,6020,5353; icmp; DHCP 67/68; DNS 53; matching OUTPUT
        rules. Unit: `After=firewall.service tcf_network_manager.service
        tcf_smartphone_networkmanager.service network.target`, `Restart=always`, `RestartSec=5`.
      - `carplay-cfg-wireless.diff` — the one-line delta on `etc/pfcfg/carplay.cfg`:
        `-#extended-features-1  vocoderInfo …` → `+extended-features-1  vocoderInfo` (exactly the
        risk2 diff; nothing else).
      Files: the six payload files above (new)
      Verify: `wsl -d Ubuntu -- bash -n` on each `.sh`; `wsl -d Ubuntu -- systemd-analyze verify` on
      each `.service` (no directive errors); `wsl -d Ubuntu -- patch --dry-run` of
      `carplay-cfg-wireless.diff` against the stock cfg copy in
      `local-data/wireless-plan-extract/etc/pfcfg/carplay.cfg` succeeds.

- [ ] 4. Create `.agents/tasks/wireless-ap-bringup/EVIDENCE.md` with a section per step 1–7 plus
      "Emulation boundaries" and "Final validation log" sections. Fill steps 1, 2, 7 now (generator
      output digests; bring-up procedure text and what is [V] vs [GAP]; cfgtrace log digest) and the
      procedure halves of 3–5; sections 3–6 bench evidence and the final log land in items 6–8.
      Follow repo conventions: [V]/[I]/[GAP] tags, digests not raw identifiers, raw logs/keys in
      `local-data/wireless-ap-bringup/`.
      Files: `.agents/tasks/wireless-ap-bringup/EVIDENCE.md` (new)
      Verify: every claim carries a tag and a cited artifact or digest; the CSR-driver boundary
      (AP itself not emulable; hostapd/hwsim substitutes) is stated in steps 2 and in "Emulation
      boundaries", including the considered-and-rejected 68RG podman option with the reason.

- [ ] 5. Build the end-to-end chain bench (steps 3, 4, 6 + validation target). New additive files in
      `emulation/experiments/wireless-carplay/`:
      - `run_ap_chain_bench.py` — mirrors `radio_bench.verify_radio_guest`'s boot path (cached radio
        runtime at `local-data/emulation/linux-hmi/bench`, kernel .deb hash-checked) but with its own
        overlay module set: the existing set **plus** netfilter modules extracted from the same cached
        kernel .deb (`x_tables`, `ip_tables`, `iptable_filter`, `xt_tcpudp`, `xt_multiport`,
        `nf_conntrack`, `xt_conntrack`; the runner fails loudly listing any missing member, same as
        `verify_radio_guest` does). Boots with `rdinit=/bench-init` where bench-init is the new
        `start_ap_chain.sh`; asserts the guest markers in the serial log like `run_bonjour_bench` does.
      - `start_ap_chain.sh` — `start_radio.sh` structure: insmod `/etc/modules` (hwsim `radios=2`)
        plus the overlay netfilter modules; mount the stock v14 rootfs from vda; chroot and exec the
        guest verifier; print `AP_CHAIN_EXIT=$?`.
      - `verify_ap_chain.py` — runs in the chrooted stock userspace; composes the proven pieces:
        (a) HU radio phy renamed `wlan0` **before** `mdnsd` starts (risk4 sequencing, same rename as
        `start_discovery.sh --radio`); (b) hostapd AP from the stock `cplay-hostapd.conf` template +
        generated psk (`verify_handoff.start_access_point` pattern — documented hostapd/hwsim
        substitute for the CSR AP); (c) `ip addr 10.0.0.1/24`, stock `dhcpd` with stock
        `/etc/hostapd/cplay-dhcpd.conf` and `/var/ADIT/persistent/carplay/dhcpd.leases`
        (`start_discovery.sh` pattern); (d) negative control: `iptables -P INPUT DROP` with no
        CarPlay block, peer with static 10.0.0.9/24 fails a TCP connect to 7000; (e) apply the
        CarPlay block by backgrounding the payload `gr86-cplay-firewall.sh` from item 3 (shipped in
        the bench tar); (f) `mdnsd`, then `AirPlayReceiverServerCreate` + `startServer` (ctypes
        pattern from `verify_bonjour.py`), asserting the new listening port is 7000 via
        `verify_discovery.listening_ports` (production listener is :7000 [V]); (g) peer namespace:
        `wpa_supplicant` associate (`verify_handoff.associate_station` pattern), `udhcpc` lease
        asserted against the leases file and 10.0.0.3–.253 (`verify_discovery.lease` pattern),
        `dns-sd -B _airplay._tcp` Add asserted (`verify_bonjour.py` pattern), then a plain
        `socket.create_connection(("10.0.0.1", 7000))`. One evidence line per hop +
        `GR86_AP_CHAIN_VERIFIED`. Contingency (documented in EVIDENCE.md): if the 5.10 radio kernel
        rejects the stock `-m state` match, the bench translates to `-m conntrack --ctstate` in the
        guest copy only and records the divergence; the payload script keeps the stock rule.
      Files: the three new bench files (new)
      Verify: run detached:
      `uv run --no-project --with unicorn==2.1.4 --with pyelftools python -B emulation/experiments/wireless-carplay/run_ap_chain_bench.py`
      (or the `.kiro` venv python) — log shows all four hop lines, `GR86_AP_CHAIN_VERIFIED`,
      `AP_CHAIN_EXIT=0`.

- [ ] 6. Build the firewall re-apply bench (step 5 faithful sequencing). New additive files in
      `emulation/experiments/wireless-carplay/`:
      - `run_firewall_bench.py` — prepares the factory runtime via `factory_runtime.prepare` (uses
        the existing `local-data/emulation/linux-hmi/bench` VM; raises with build instructions if
        absent, same style as `verify_radio_guest`), builds a payload tar with the two unit files +
        install/check scripts, boots with `BOOT + " gr86.factory=1 " + SYSTEMD + ' init=/bin/sh --
        -c "…install…; exec /sbin/init"'` so the boot after the pre-step is the full stock systemd
        sequence; asserts markers in the serial log. No virtual radios (no peer needed here).
      - `firewall_bench_install.sh` — copies `gr86-cplay-firewall.{sh,service}` (the item-3 payload,
        shipped in the tar) and `gr86-cplay-firewall-bench.service` into the snapshot overlay and
        enables both in `multi-user.target.wants` (factory-install.sh pattern).
      - `gr86-cplay-firewall-bench.service` + `firewall_bench_check.sh` — one-shot, ordered
        `After=gr86-cplay-firewall.service firewall.service tcf_network_manager.service
        tcf_smartphone_networkmanager.service`; records `systemctl is-active` of the tcf units and
        the iptables state as evidence, verifies the CarPlay rules are present after settle, deletes
        them (simulated tcf clobber), waits 20 s (re-apply interval 15 + margin), verifies they
        returned; prints `GR86_FIREWALL_REAPPLY_VERIFIED` to `/dev/console` and powers off.
      Files: the four new bench files (new)
      Verify: run detached with the same uv/venv invocation; log shows
      `GR86_FIREWALL_REAPPLY_VERIFIED` and the recorded tcf unit states.

- [ ] 7. Complete EVIDENCE.md: fill the bench halves of steps 3–6 from the item 5–6 logs (preserved
      under `local-data/wireless-ap-bringup/`, cited by sha256), and the "Final validation log"
      section: the associate → DHCP lease → `_airplay._tcp` resolve → TCP :7000 hop lines, the
      firewall negative control, and the explicit boundary statements (CSR AP not emulated; bench
      kernel 5.10 vs target 4.9 for netfilter; `carplayd` launcher itself doesn't run standalone in
      the bench guest — risk2 boundary; steps 8/10 out of scope).
      Files: `.agents/tasks/wireless-ap-bringup/EVIDENCE.md`
      Verify: each of steps 1–7 has a [V]-tagged emulation result or an explicit boundary statement;
      every preserved log is cited by path + sha256.

- [ ] 8. Regression + research index. Re-run the existing wireless-carplay benches detached:
      `run_bench.py` (expects `GR86_WIFI_REPLY_VERIFIED`, `GR86_IDENTIFICATION_RESPONSE_VERIFIED`,
      `GR86_WIFI_PHONE_VERIFIED`, `GR86_WIRELESS_HANDOFF_VERIFIED`, `GR86_DISCOVERY_VERIFIED`,
      `BENCH_EXIT=0`) and `run_bonjour_bench.py` (expects `GR86_BONJOUR_INTERFACE_VERIFIED`,
      `BONJOUR_EXIT=0`) to prove the additive changes broke nothing. Add the two new runners to the
      `emulation/experiments/README.md` table and update the "Wireless CarPlay" section of
      `research/connectivity/projection/README.md` with the new [V] bench evidence, keeping the
      existing correction style.
      Files: `emulation/experiments/README.md`, `research/connectivity/projection/README.md`
      Verify: both existing benches pass; `git diff` on the two READMEs shows only the added rows /
      evidence lines.

## Digest

| File | Change (block) | Covering test | Verified today |
|---|---|---|---|
| `emulation/experiments/wireless-carplay/generate_ap_profile.py` | new; reuses `decoder()` / `DRIVER_HASH` (verify_csr_ap_config.py lines 17, 22–104) and the fixture offsets asserted in `verify_csr_configs` (lines 107–129) | its own run (item 1) | harness imports work: `.kiro` venv has unicorn 2.1.4, pyelftools 0.33, capstone 5.0.7 (ran); `verify_beacon.py` passes today (ran: Beacon+ProbeRes codec verified) |
| `emulation/experiments/wireless-carplay/run_ap_chain_bench.py` (+`start_ap_chain.sh`, `verify_ap_chain.py`) | new; boot path copied from `radio_bench.verify_radio_guest` (radio_bench.py lines 13–54), guest patterns from `start_radio.sh`, `start_discovery.sh` (`--radio` branch), `verify_discovery.lease` (lines 108–123), `verify_discovery.listening_ports` (lines 60–73), `verify_handoff.start_access_point`/`associate_station` (lines 56–103), `verify_bonjour.py` browse pattern | itself (item 5); regression: `run_bench.py`, `run_bonjour_bench.py` (item 8) | radio runtime cached at `local-data/emulation/linux-hmi/bench/radio-c178537d7df297f9` (present); radio kernel .deb carries no netfilter modules (checked `radio-packages.json` module list) — overlay must add them; existing benches not re-run during planning; last recorded passes: `GR86_BONJOUR_INTERFACE_VERIFIED` (`bonjour-bench-host.log`), cfgtrace-run13 sha256 549E203A90… |
| `emulation/experiments/wireless-carplay/run_firewall_bench.py` (+`firewall_bench_install.sh`, `firewall_bench_check.sh`, `gr86-cplay-firewall-bench.service`) | new; factory prep via `factory_runtime.prepare` (factory_runtime.py lines 84–118), unit-enable pattern from `guest/factory-install.sh` lines 5–12, boot via `firmware_vm.boot` (firmware_vm.py lines 44–69) | itself (item 6) | factory runtime present at `local-data/emulation/linux-hmi/bench/factory`; `ipt_rules.v4` CarPlay block lines read verbatim from the extract (INPUT/OUTPUT `wlan+` multiport, DHCP 67/68, DNS 53); `gr86-ssh-firewall.{service,sh}` re-apply pattern read (`iptables -C ‖ -I`, `Restart=always`, `After=tcf_*`) |
| `.agents/tasks/wireless-ap-bringup/payload/*` (6 files) | new; source material: `cplay-dhcpd.service` / `cplay-dhcpd.conf` / `70-wifi-net.rules` / `ipt_rules.v4` (all read from `local-data/wireless-plan-extract/…`), `gr86-ssh-firewall` pair (read from `reference/68rg/hp3721-68RG-71ef6e1/root-ssh/firmware-patch-ssh/payload/`), risk2 one-line cfg diff | item 3 checks (bash -n, systemd-analyze verify, patch --dry-run); the firewall pair is the test subject of item 6 | source files read; `cplay-dhcpd.service` confirmed to have no hostapd dependency itself (`After=syslog.target network.target`) — retarget is to `cplay-ap.service` |
| `.agents/tasks/wireless-ap-bringup/EVIDENCE.md` | new; sections per step 1–7 + boundaries + final log | review step | conventions taken from risk4/risk5 docs (tags, digests, local-data) |
| `emulation/experiments/README.md` | add rows for the two new runners to the experiment table | item 8 git diff | current table read (USB networking / Wireless CarPlay / Service peers rows) |
| `research/connectivity/projection/README.md` | extend "Wireless CarPlay" section with new [V] bench lines | item 8 git diff | section read; existing correction style noted |

Not touched (deliberately): `radio-packages.json`, `radio_runtime.py`, `firmware_vm.py`,
`factory_runtime.py`, all existing bench scripts — every new component is additive alongside them.
Build/test commands: benches run via
`uv run --no-project --with unicorn==2.1.4 --with pyelftools python -B <runner>` from the repo root
(README-documented) or the `.kiro` venv python (unicorn 2.1.4/pyelftools 0.33 verified importable);
anything longer than ~2 min must run detached via Start-Process with redirected output.
