# Credential handoff — who answers 0x5702 (FEAT-004, scope item 4)

How `RequestAccessoryWiFiConfigurationInformation` (0x5702) must be answered with the steps 1-7
AP credentials, who answers it on the stock path, and what the co-agent side must inject.
Tags: [V] verified from dump disassembly or bench, [I] inferred, [GAP] unknown. Offsets are file
offsets; prelinked vaddr = file offset + 0x302f000000 (libiapad/libaaam) or + 0x389f800000
(factory lib). Binaries (extracts under `local-data/wireless-plan-extract/`; ephemeral analysis
scripts `iapad_cbs*.py` with `*.out.txt` outputs in the same directory, uncommitted per
convention):

- `rootfs/usr/lib64/libiapad.so` sha256 `09A17C4A8373F74DAB61907A6993E44F86755657B6CCF9B8DD17EAF98E8C0622`
- `rootfs/usr/lib64/libaaam.so` sha256 `26071F406DF3C25D7C2AD10E61DD15807BC50A55F930F112D75B6A9E0D5831AC`
- `rootfs/lib64/libcarplay-test-iap2-session.so` sha256 `AE8CCCC8523B9A1AB0A7103B4EC2B4B12A5CC5D4F1446690068A9DC00CD9BA9F`
- AP profile `local-data/wireless-ap-bringup/ap-profile.json` sha256
  `6CBC0966476C996CB718B51A959A7B9BCA33CF344C8A8BFAADB7818C55FD0C4C`, `ap-cfg.txt` sha256
  `EFD479AD95D0F0255C2E744E4B7294CA3E6D1057E15EFDC32F826DCA01081E91` (git-ignored; SSID
  `GR86-CarPlay`, channel 6, WPA2-PSK per the wireless-ap-bringup EVIDENCE; passphrase never
  printed, digests only).

## 1. The four wireless callbacks in libiapad are trace-only stubs [V]

All four handoff callbacks plan Q2 lists are 42-byte stubs with identical bodies: log the
callback's own name with the `-->>` direction marker through libiapad's internal tracer
(edi = level 4, edx = source line, rsi = `"<callback name>"`, rcx = `"-->>\n"`), return 0.
No credential access, no message send, no app-callback forward.

| Callback | File offset (plan Q2 offset) | Body |
|---|---|---|
| `iapad_cb_iAP2RequestAccessoryWiFiConfigurationInformation_cb` | 0xc440 (Q2: 0x0498a) | trace + `return 0` |
| `iapad_cb_iAP2WiFiInformation_cb` | 0xc470 (Q2: 0x24360) | trace + `return 0` |
| `iapad_cb_iAP2WirelessCarPlayUpdate_cb` | 0xc080 (Q2: 0x247e0) | trace + `return 0` |
| `iapad_cb_iAP2BluetoothConnectionUpdate_cb` | 0xbea0 (Q2: 0x044e5) | trace + `return 0` |

**Correction preserved:** plan Q2's offsets (0x0498a etc.) do not match this extract's symbol
addresses; the symbol *names* match and sit at the offsets above (prelink base 0x302f000000).
The conclusion Q2 drew from them ("handoff callbacks compiled in") stands; "compiled in" means
*registered stubs*, not implementations.

The stub for 0x5702 is the exact handler the stock path registers with the iAP2 session library:
`iapad_evt_ntiIap2DevConnect` (the device-connect event builder) loads the stub's address from
the GOT (load site 0xe29d) into the session-callback table it builds on device connect [V].

## 2. Registration: nobody adds a wireless implementation [V]

- libaaam imports eight `IAPAD_*` symbols and calls `IAPAD_Init` once, from `Aaam_ipod_Open`
  (call site 0x2f3f8, prelinked 0x3027c0f3f8; `IAPAD_Init(3, <callback table in rbx>)`). The
  same function calls `IAPAD_SetDeviceEventNotification`, `IAPAD_SetEAPFilter`,
  `IAPAD_SendToApp`, `IAPAD_GetDeviceProperty`, `IAPAD_SetDeviceDetection`, `IAPAD_Deinit`.
- libaaam's `.rodata` contains **zero** wifi/wireless/ssid/passphrase/5702/5703 strings — the
  registered application callbacks cover telephony/audio, nothing wireless.
- Cross-lib symbol scan of every extracted `rootfs/lib64/*.so`, `rootfs/usr/lib64/*.so` and
  `proc_tel`: only `libipod-iap2-session.so` (the serializer itself: defines
  `iAP2AccessoryWiFiConfigurationInformation` + parse/fill/calc/free helpers) and the factory
  test lib (§3) carry `*WiFiConfiguration*` symbols. No production library imports the 0x5703
  sender [V absence across the extracted set].

## 3. Factory cross-reference: the only stock 0x5703 sender is test-only [V]

`libcarplay-test-iap2-session.so` exports `iap2TestiAP2AccessoryWiFiConfigurationInformation`
(0x120e0, 537 B). It reads the AP credentials out of a hostapd.conf-style file — the failure
message is assembled from immediates: `"Failed to extract WiFi credentials from hostapd.conf"`
(0x12230–0x122c3), with `wpa_passphrase=` / `wpa_passphrase` parser strings at rodata 0x155/0x1c1
— then builds and sends the 0x5703 reply through the stock session library. This is the
`carplay-smoketest -wl` factory path, dead on this build per plan Q2 (no `bluetooth.service`;
`cplay-hostapd` targets nl80211, which the CSR driver cannot serve per plan Q3). It is also the
source of the bench adapter's proven semantics (`wifi_reply.c`: security_type = 2 WPA2,
"Reported by the stock test library").

## 4. Answer map — inject vs answered

```
phone --0x5702--> co-agent RFCOMM ch18 --> relay shim --> /tmp/AAAM_plugin_sock
      --> libipod-iap2_bluetooth_plugin.so --> iap2_service dispatch
      --0x5703<-- ANSWERER (new software, adapter pattern) <-- AP profile (steps 1-7)
```

| Question | Answer |
|---|---|
| Who answers 0x5702 on the stock production path? | **Nobody.** The registered libiapad handler is a trace-only stub (§1); no production lib imports the 0x5703 sender (§2) [V]. The request is logged and dropped. |
| What does proc_tel already answer? | Nothing WiFi-related. proc_tel's role is transport: it carries the raw iAP2 bytes (CSR ↔ `/tmp/AAAM_plugin_sock` gateway, FEAT-003 framing) [V]. |
| What must the co-agent side inject? | The **entire 0x5703 answer**: an answerer colocated with iap2_service that registers the device profile with 0x5703 in sent-messages / 0x5702 in received (the bench adapter's `gr86_create_wifi_phone_device` semantics), holds the current AP profile (`gr86_update_wifi_phone`), and lets the stock dispatch + serializer emit the reply [V bench]. |
| Where does the AP profile enter? | The answerer loads the steps 1-7 profile (`ap-profile.json`, digest above) — the same profile the AP itself is brought up with, so the advertised credentials always match the running AP [I: deployment wiring; the profile files and their digests are [V]]. |
| Framing of the exchange | Per FEAT-003: raw iAP2 bytes on the socket hop; the 0x5702 request arrives at the gateway as a WCP_asc type-6 notification and the 0x5703 answer leaves as a type-3 send; neither side reframes content [V]. |

## 5. Broker-pattern reference (cited, not ported)

`reference/68rg/hp3721-68RG-71ef6e1/headunit-emu/tools/bench/live_wifi_credential.c` shows the
guarded credential-broker pattern for exactly this inject point: the AP owner serves credentials
to the answerer over a local TCP rendezvous (port 7083) with a `G86W` framed exchange — random
16-byte nonce per exchange, monotonically checked generation counter, selected-device routing
(`route == local_id`, broker drained only while the device stays selected), fixed-size
request/response/ack with strict field validation, ack-on-failure, and `clear_bytes` scrubbing of
every credential buffer. It informs how the AP owner (the steps 1-7 AP payload) should supply
credentials to the answerer at runtime so a regenerated profile invalidates stale answers
(generation guard) and a request is only answered for the device the phone actually selected.
It is a reference pattern only — not ported into this repo.

## 6. Bench proof (run_credential_bench.py)

The bench boots the stock v14 snapshot, loads the real `ap-profile.json` + `ap-cfg.txt` into the
guest, drives `gr86_update_wifi_phone` + the stock 0x5702 dispatch, and asserts the 0x5703 reply
fields equal the profile byte-for-byte (SSID NUL-terminated, passphrase NUL-terminated,
security_type 0x02 WPA2, channel) and that `gr86_format_csr_ap_config` output equals `ap-cfg.txt`
byte-for-byte. Guest log prints sha256 digests only. Markers `GR86_AP_CREDENTIAL_VERIFIED` +
`CREDENTIAL_BENCH_EXIT=0`; evidence and log digests in `EVIDENCE.md`.

What the bench proves: the answer *content* end-to-end through the stock serializer with the real
profile. What it does not prove: a real iPhone session (risk6 residual), proc_tel runtime
behavior (absent from the bench), and CSR RF (btvirt radios only). See EVIDENCE.md Emulation
boundaries.
