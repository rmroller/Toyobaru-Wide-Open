# Phone projection and radio hardware

The US unit supports wired phone projection. Software benches exercised Bluetooth discovery, the Bluetooth co-agent and RFCOMM-to-gateway relay, the Wi-Fi credential handoff content, and receiver control. A complete wireless iPhone or Android projection session on this unit remains unverified.

## Radio identity and distribution

- [V] The official 2022 BRZ STARLINK manual `MSA5M2220A` identifies this CCU as FCC ID `HYQDNNS114` (Denso DNNS114) — the same Subaru/Denso platform and firmware used by the 2022–2024 GR86/BRZ unit. Source: https://techinfo.subaru.com/stis/doc/ownerManual/MSA5M2220A_STIS.pdf
- [V] FCC grants for `HYQDNNS114` (2020-05-25) certify: Bluetooth-class DSS 2402–2480 MHz, conducted peak 0.0005 W; 2.4 GHz WLAN DTS 2412–2462 MHz, conducted peak 0.0552 W; FM receiver 87.5–108 MHz. No 5 GHz/U-NII grant is listed. Source: https://fccid.io/HYQDNNS114

### 11.2 Correction: Wi-Fi hardware and driver ARE present

**Correction (supersedes the earlier inference that the unit lacked a functional Wi-Fi radio — an artifact of looking only in the standard `kernel/drivers/net/wireless` tree).** All [V]:

- The vendor driver lives in `lib/modules/denso/`: `unifi_sdio.ko` (CSR UniFi WLAN, ~914 KB), `hydra_sdio.ko`, `sdio.ko`, `sdio_uif.ko`; `csr_wifi_application`, `wifi_trim`, CSRC9xxx BGA trim profiles.
- `tel.service` explicitly Wants/After the Hydra/SDIO/`unifi_sdio_load.service` stack; `unifi_sdio_load.sh` loads `unifi_sdio`, while the hypervisor passes Apollo Lake SDIO PCI 0:30.0 to Linux.
- `wifi-setup.service` renames `mlan0`→`wlan0`; a second unused/backend config references `mwifiex_pcie`. The active Denso telematics path is the CSR UniFi/Hydra stack.

## Wireless CarPlay

The owner observed Bluetooth calls or audio with USB disconnected. CarPlay stayed closed. In the virtual tests, two BlueZ controllers paired, simulated radios exchanged IP traffic, and the receiver discovered a Bonjour advertisement and sent the connect request on two connections. The final authenticated iPhone session and projected screen remain unverified on the physical US unit. [Wireless CarPlay bench](../../../emulation/experiments/wireless-carplay/)

- [V] AP chain bench (`run_ap_chain_bench.py`, hwsim radio guest, stock v14 userspace): a peer associated to the AP (hostapd substitute for the CSR AP), obtained a `10.0.0.3` lease from the stock dhcpd with the stock `cplay-dhcpd.conf`, resolved the stock receiver's `_airplay._tcp` via stock mdnsd on `wlan0`, and opened TCP to `10.0.0.1:7000` — with the CarPlay firewall block applied by the `gr86-cplay-firewall.sh` re-apply payload, after a DROP-policy negative control failed the same connect. Guest log sha256 260DEEA5DD44ADD15829661B5EADE15943432DF05F7146F966F35BD12E590D60 (raw log in local-data).
- [V] Firewall re-apply bench (`run_firewall_bench.py`, factory runtime, full stock systemd boot): the `gr86-cplay-firewall.service` re-apply loop restored the CarPlay block within 20 s after the block was deleted (simulated `tcf_network_manager` clobber; the tcf units are present but inactive in the bench boot). Guest log sha256 CE02003A9EB0598C034037EFF3827D6154BBC34FF752E7476951532560F341B5 (raw log in local-data).
- [V] Co-agent RFCOMM bench (`run_coagent_bench.py`, btvirt pair, stock BlueZ 5.41): a co-agent registering the recovered "Wireless iAP" SDP record (UUID 2d8d2466-e14d-451c-88bc-7301abea291a, channel 18) plus the default agent served pairing with no bench-side agent, and a probe payload echoed two-way over an encrypted RFCOMM link. Guest log sha256 5A5D7E17C27FEB56792801FF9649D880E9363CDDE7EF4DC8899CB32B88778ABF (raw log in local-data).
- [V] Gateway relay bench (`run_relay_bench.py`): the co-agent's relay shim serving `/tmp/AAAM_plugin_sock` (raw byte stream, modeled on libaaam's gateway) passed a verbatim iAP2 0x5702/0x5703 exchange between the peer's RFCOMM channel and a stub plugin client in both directions. Guest log sha256 879DC66C0B5F516D4971A0067E877142A2F01428F465D0011F248A030B69257F (raw log in local-data).
- [V] AP credential bench (`run_credential_bench.py`, stock v14 snapshot): with the real steps 1-7 AP profile loaded, the stock 0x5702 dispatch produced a 0x5703 reply whose fields equal the profile byte-for-byte (WPA2, channel 6), and the formatted AP_CFG equals `ap-cfg.txt` byte-for-byte; guest log prints digests only. Guest log sha256 1E883250E09DF21141949B90329BD5E74622E1F49D74E138CE7E6AAAA6CA5197 (raw log in local-data). The stock production path itself answers 0x5702 with nothing — the registered libiapad handler is a trace-only stub — so the answer must be injected by new software carrying the AP profile.
- [V] CSR record bench (`run_csr_record_bench.py`, Unicorn executing the dump's own libwcm.so): the traced registration entry (`CsrBtSdRegisterServiceRecordReqIdleState`/`...ReqSave`) embeds the assembled 96-byte "Wireless iAP" record (sha256 `4C18A2769C430EEB53675320D619DDD4573CD5E978E15213E67EB44F106940B8`) verbatim into SD task state and forwards it to `CsrBtCmSdsRegisterReqExtSend`; the busy path defers via `CsrMessageQueuePush`, and `CsrBtSdMessagePut` posts scheduler type 0x11e. `GR86_CSR_RECORD_VERIFIED`; log sha256 E3E735F8165A01B3F822A8FB1EDEFA3854D1459E06D3AAFE18253983FD3CBF11 (raw log in local-data).
- [V] proc_tel shim bench (`run_shim_bench.py`, factory runtime, full stock systemd boot): a constructor-only LD_PRELOAD shim installed via a `tel.service.d/wiap.conf` drop-in (`Environment=LD_PRELOAD=...`) fired **inside proc_tel** with the registration entry `dlsym`-visible, proc_tel alive and `tel.service` active; `getcap /usr/bin/proc_tel` is empty, so LD_PRELOAD is not masked by AT_SECURE (no file capabilities; `AmbientCapabilities` alone does not trigger it). `GR86_PROCTEL_SHIM_VERIFIED`; guest log sha256 DC9A22937603D5BE43B27771EE8DC8C54E74BE3D4D28B2DA0ACD5F0AD628FE32 (raw log in local-data).
- **Correction (supersedes the earlier statement that the bench co-agent + relay on a second radio is the mandatory substitute):** the redesigned step 8 registers the "Wireless iAP" record **inside the production CSR stack** (libwcm in proc_tel) via the LD_PRELOAD shim above — no BlueZ, no second radio (`.agents/tasks/wireless-bt-stock-radio/`, findings.md + step-8-architecture.md). The co-agent and relay shim (bullets above) remain bench fixtures only; they are not part of the hardware architecture. A real iPhone session remains unverified.

## Android Auto

The US GR86 image contains the USB transport library. The comparison Subaru CP1.5 image also contains a Wi-Fi transport and associated services. Driver and radio differences matter when comparing those systems. [Platform compatibility](../../../reference/compatibility/platforms.md)

## 1. hostapd/nl80211 has no driver to bind [V]

- The GR86's only radio driver is `lib/modules/denso/unifi_sdio.ko` (CSR UniFi over SDIO, ~914 KB). It contains **zero** cfg80211/nl80211/wiphy strings — it does not register with cfg80211, so `hostapd driver=nl80211` (as in the shipped `etc/hostapd/cplay-hostapd.conf`) has no driver to talk to.
- `CONFIG_CFG80211=m` and `mac80211.ko` ship, but `# CONFIG_MWIFIEX is not set` and no mwifiex module exists in the image. The nl80211-oriented plumbing (`wifi-setup.service`, `wifi-setup.conf` → `mwifiex_pcie`, `mlan0`→`wlan0` rename) targets a **Marvell** radio from Denso's unified codebase — compiled out on this build. `wlan0` never exists.
- **Correction to the §6bis inference:** "cfg80211/mac80211 present + cplay-hostapd.conf present ⇒ both support hostapd AP" does not hold — the presence of the cfg80211 *framework* is not a cfg80211 *driver*. Consequence: copying the CP1.5 hostapd configs/units (`aauto-hostapd.conf`, `aautowifi-hostapd.service`, `aautowifi-dhcpd.service`) onto the GR86 rootfs achieves nothing against this radio.

## 2. CSR AP mode exists only in proprietary userspace, at the cost of Bluetooth [V]

- The CSR chip's SoftAP lives in CSR's proprietary userspace stack (`csr_wifi_application`, SoftAP + NAT code present), not in the kernel driver.
- That stack is started **only** by the kenpro factory-maintenance scripts `kns_wifi*.sh`, and those first **kill the Bluetooth stack** (`proc_tel`) before reloading `unifi_sdio` — BT/WiFi contention on the single chip is resolved by exclusion, not coexistence.
- This also answers the supra-idrive6 open question (`2026-12-16-supra-idrive6.md`: "sustained AP operation coexisting with Bluetooth on one CSR chip needs independent confirmation"): the stock design's answer is **no coexistence** [V for the stock scripts; any non-stock coexistence scheme remains [GAP]].

## 3. No stock trigger starts any AP anyway [V]

- The only executable in the image referencing `cplay-hostapd`/`cplay-dhcpd` is Denso's factory `carplay-smoketest` (driven by `opt/platform/` smoketest scripts, nothing in the boot path). No systemd enablement link, socket, or D-Bus activation starts the AP services; no production binary (`carplay_ps`, `carplayd`, `libCarPlayServicesvcontainer.so`, `bluetoothd`, `connectmanager_ps`, `tcf_*`, `starlinkservice`) references them.
- The HMI Wi-Fi Hotspot UI ships (all languages, including the "Wi-Fi Hotspot is currently unavailable" failure string), but its backend component `telwifi` has **no binary, no systemd unit, and no IAS manifest** on this build — a name in the launcher startup lists only. (Matches §6bis: the GR86 wires `telwifi` at startup but the files were removed.)
- The active `etc/pfcfg/carplay.cfg` comments out the wireless extended features (`vocoderInfo`, "Required when accessory supports CarPlay over wireless"); CarPlay on this build is USB-only end to end, and no production binary implements the BT→AP credential handoff wireless CarPlay needs. Confirmed at the callback level: the libiapad handler registered for the 0x5702 WiFi-configuration request is a trace-only stub, and no production library imports the 0x5703 sender [V, `.agents/tasks/wireless-bt-handoff/credential-handoff.md`]. The bench co-agent + relay + injected answerer path (bullets above) is the substitute; a real iPhone session remains unverified.

[Projection on comparison platforms](comparison-platforms.md) traces receiver, audio and cluster roles on iDrive 6.
