# SSH access packages

Two offline-built partial update packages open SSH on the Linux guest of the US GR86 head unit (Denso/ADIT 20SBR, Intel Apollo Lake). Both target the archived US v14 build `TG1CMM160-980`. All results are offline; no package has been presented to a physical unit.

| Observation | Environment | Result |
|---|---|---|
| v2 package | Offline QEMU edit + package rebuild, US v14 `TG1CMM160-980` | Key-only SSH for the unprivileged `adit-service` account over the USB-Ethernet `eth_debug` link on TCP 5657. Root login, empty passwords and password authentication disabled globally. |
| v3 package | Same offline method, supersedes v2 | Passwordless **root** SSH on TCP 5657 over both `eth_debug` and a `GR86-Debug` WiFi SoftAP (10.0.0.1/24). The v2 global key-only posture stays; an `sshd_config` `Match User root` block scopes the opening to root. The owner key is also installed for root key auth. |
| Package structure | Offline validators, both packages | Canonical two-group `NAVIHVOS,NAVILRFS` layout; only the Linux rootfs payload differs from the official package. All NAVIHVOS bytes byte-identical. Update-gate simulation passes for both candidate ASSY numbers against the physical unit's installed build. [V] |
| WiFi SoftAP mechanism | Archive + emulator, US v14 | hostapd/nl80211 is dead by construction in the stock kernel driver (no cfg80211/nl80211/wiphy symbols), so `wlan0` never exists. The CSR driver `unifi_sdio.ko` instead exposes iwpriv `sapconfig`/`sapstart` handlers from its `Nme-Ap` build. A boot unit feeds the driver's AP_CFG string and assigns the stock CarPlay DHCP pattern to `unifi0`. [V archive] |
| AP_CFG string acceptance | Unicorn emulator, real parser from the stock driver (digest recorded in the task build log) | The exact v3 AP_CFG string was accepted by the driver's own `store_ap_config_from_string` parser: SSID `GR86-Debug`, WPA2-PSK, channel 6, 4 clients. [V emulator] |
| Firewall and listener | Stock configuration, US v14 | No INPUT firewall policy (default ACCEPT) and `sshd.socket` binds `0.0.0.0:5657`, so no iptables change is needed for WiFi reachability. [V] |
| `unifi0` at boot | Stock unit graph | The interface is expected present at boot under the production `tel.service` chain; the SoftAP unit orders after the driver-load service. [I] |
| Hardware acceptance | — | Open. Whether the production radio firmware accepts an AP start while `proc_tel` owns the CSR stack, BT/AP coexistence, whether a separate AP netdev appears instead of `unifi0`, and end-to-end WiFi SSH are physical-bench questions. Offline validation proves nothing about hardware acceptance. [GAP] |

The SoftAP attempt deliberately runs alongside the stock `proc_tel` telephony stack so Bluetooth keeps working; if the radio rejects the AP, the boot unit fails without changing stock behavior.

Package digests, build commands, the full validation evidence, and the owner-defined WPA2 passphrase are recorded in the non-git v3 build report (`gr86-headunit-firmware/.agents/tasks/build-ssh-package-v3/report.md`); v2 in `build-ssh-package-v2/report.md`. No binaries, keys, or unit identifiers are reproduced here. Do not flash either package without a byte-exact eMMC backup and a documented recovery path.
