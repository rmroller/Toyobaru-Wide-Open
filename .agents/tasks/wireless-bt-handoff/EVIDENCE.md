# EVIDENCE — BT discovery + WiFi credential handoff (plan step 8)

Unit: gr-mrb-64, US 2023 GR86, SSH-enabled TG1CMM160-980 A14 image (see
`reference/firmware/versions.md`). Basis: sha256-verified dump `local-data/hu-dump-2026-12-20`,
the wireless-carplay QEMU benches (`emulation/experiments/wireless-carplay/`), and the resolved
risk documents in `.agents/tasks/resolve-wireless-risks/` (risk1 gateway socket, risk3 BT
advertisement, risk5 coexistence, risk6 MFi auth). Plan steps 9/10 are out of scope. No hardware
was touched; hardware steps exist only as written procedures in `csr-codrive.md` section 5 and
were never executed. Tags: [V] verified, [I] inferred, [GAP] unknown. Raw logs live in
`local-data/wireless-bt-handoff/` (git-ignored); this file cites digests only — never the AP
passphrase or the SSID+passphrase pair. Detail documents: `csr-codrive.md` (FEAT-002),
`rfcomm-gateway-wiring.md` (FEAT-003), `credential-handoff.md` (FEAT-004).

## Scope item 1 — BlueZ co-agent + btvirt bench (FEAT-001) [V]

`gr86_iap_agent.py` registers the recovered "Wireless iAP" SDP record verbatim (imported from
`verify_sdp_record.py`) plus the default Agent1 on stock BlueZ 5.41 and services the accepted
RFCOMM channel from the same GLib loop. Bench `run_coagent_bench.py` (btvirt pair, stock v14
userspace chroot): the peer browsed the record (Wireless iAP, UUID
2d8d2466-e14d-451c-88bc-7301abea291a, channel 18), both endpoints paired with **no bench-side
agent** (pairing served by the co-agent), the ACL link showed ENCRYPT, and a probe payload echoed
back two-way through the co-agent's `Profile1.NewConnection` fd. Markers
`GR86_COAGENT_RFCOMM_VERIFIED` + `COAGENT_BENCH_EXIT=0`.

Preserved logs (`local-data/wireless-bt-handoff/`):

- `coagent-guest.log` sha256 `5A5D7E17C27FEB56792801FF9649D880E9363CDDE7EF4DC8899CB32B88778ABF`
- `coagent-host.out` sha256 `41B8F74C20BC180486FB9E716AD555AC2BB111644EC6047A1AE8CF0CC28B3878`
- `coagent-host.err` empty, sha256 `E3B0C44298FC1C149AFBF4C8996FB92427AE41E4649B934CA495991B7852B855`

Key bench finding carried forward: stock BlueZ 5.41 opens the Profile1 RFCOMM server listener
only when the `Channel` option is passed to `RegisterProfile` — `ServiceRecord` alone registers
the SDP record with no listener [V].

## Scope item 3 (sub-gap a) — CSR co-drive verdict (FEAT-002) [V]

Docs-only verdict (`csr-codrive.md`): BlueZ **cannot co-drive** the CSR BT link while proc_tel
runs — single-owner chain end to end (ldisc 19 = uart.ko private hydra ldisc, not N_HCI; hydra
PTAP service registration is exclusive; no second HCI channel exists in the dump). Architecture A
(hciattach co-drive) refuted [V]; architecture B (BlueZ owns, proc_tel stopped) technically open
but product-hostile (kills HFP/A2DP/PBAP/MAP and the libaaam iAP2 gateway) [V]; architecture C
(register the Apple record into the CSR SDP set) has no caller in the dump [V absence]. The
surviving architecture is the FEAT-001 co-agent on a **second independent radio** + FEAT-003
relay. Written-only hardware procedure in `csr-codrive.md` section 5 (bash -n clean; never run).

Digests cited there: hydra_core.ko `FF56F660…5A42FE`, uart.ko `E6010AFD…AC0918`, libwcm.so
`66A79069…6822B9C`, proc_tel_init.sh `5A10E54B…789DBC5`.

## Scope item 2 (sub-gap b) — RFCOMM↔gateway wiring + relay bench (FEAT-003) [V]

`rfcomm-gateway-wiring.md`: the `/tmp/AAAM_plugin_sock` hop is a raw byte stream (no header, no
registration, ≤0x3f3 per op, one client, force-close on new accept); the RFCOMM side carries a
0xf-byte WCP_asc envelope (types 3 send / 6 notification) with verbatim payload — raw passthrough
both ways [V]. No external-accept API exists into the gateway [V]. Chosen join: relay shim — the
co-agent owns a shim serving `/tmp/AAAM_plugin_sock` and pumps bytes raw between the plugin
client and its NewConnection fd; gateway-client injection and WCP_asc-side handoff rejected for
stated reasons.

Bench `run_relay_bench.py`: the stub plugin client received the verbatim 0x5702 request
(phone-RFCOMM → co-agent → relay → socket) and its verbatim 0x5703 reply was asserted back at the
peer; pairing served by the relay's default agent, ENCRYPT asserted. Markers
`GR86_GATEWAY_RELAY_VERIFIED` + `RELAY_BENCH_EXIT=0`.

Preserved logs:

- `relay-guest.log` sha256 `879DC66C0B5F516D4971A0067E877142A2F01428F465D0011F248A030B69257F`
- `relay-host.out` sha256 `CD9CA5E391DCC463956E65F9EA86C385FD4649CE1EB20F482B60BB33E796329B`
- `relay-host.err` empty, sha256 `E3B0C442…B855`

## Scope item 4 — Credential handoff mapping + AP-credential bench (FEAT-004) [V]

Answer map (`credential-handoff.md`): on the stock production path **nobody answers 0x5702** —
the registered libiapad handler
(`iapad_cb_iAP2RequestAccessoryWiFiConfigurationInformation_cb`, file offset 0xc440) is a 42-byte
trace-only stub, as are the other three wireless callbacks [V]; libaaam's `IAPAD_Init`
registration (from `Aaam_ipod_Open`) covers nothing wireless [V]; no production library imports
the 0x5703 sender [V absence across the extracted set]. The only stock 0x5703 sender is the
factory test lib's `iap2TestiAP2AccessoryWiFiConfigurationInformation`, which reads credentials
from a hostapd.conf-style file — test-only, dead on this build [V]. The co-agent side must
therefore inject the entire 0x5703 answer, sourced from the steps 1-7 AP profile.

Analysis inputs: libiapad.so sha256
`09A17C4A8373F74DAB61907A6993E44F86755657B6CCF9B8DD17EAF98E8C0622`, libaaam.so sha256
`26071F406DF3C25D7C2AD10E61DD15807BC50A55F930F112D75B6A9E0D5831AC` (matches risk1 pin),
libcarplay-test-iap2-session.so sha256
`AE8CCCC8523B9A1AB0A7103B4EC2B4B12A5CC5D4F1446690068A9DC00CD9BA9F`. Ephemeral analysis scripts
`iapad_cbs*.py` + `*.out.txt` in `local-data/wireless-plan-extract/` (uncommitted per
convention).

Bench `run_credential_bench.py` (stock v14 snapshot boot, adapter built by `run_bench.build`
unchanged, real `ap-profile.json` + `ap-cfg.txt` in the payload): the guest drove
`gr86_update_wifi_phone` + the stock 0x5702 dispatch and asserted the 0x5703 reply fields equal
the AP profile byte-for-byte (SSID, passphrase, security_type 0x02 WPA2, channel 6) and that
`gr86_format_csr_ap_config` output equals `ap-cfg.txt` byte-for-byte. Markers
`GR86_AP_CREDENTIAL_VERIFIED` + `CREDENTIAL_BENCH_EXIT=0`. The guest log prints sha256 digests
only; a leak check confirmed the passphrase appears in none of the preserved logs.

Preserved logs:

- `credential-guest.log` sha256 `1E883250E09DF21141949B90329BD5E74622E1F49D74E138CE7E6AAAA6CA5197`
  (reply digest inside: 0x5703 payload sha256 `194ab5a2…f24e0f27`)
- `credential-host.out` sha256 `23DBFAC31E94A917FB7A39510EF08E48A289E87AE0024DF32019DEE16FE8849F`
- `credential-host.err` empty, sha256 `E3B0C442…B855`

## Closeout regression (FEAT-004, all detached) [V]

| Bench | Result | Preserved log digests (sha256) |
|---|---|---|
| `run_bench.py` | exit 0; BENCH_EXIT=0 + GR86_WIFI_REPLY_VERIFIED / GR86_IDENTIFICATION_RESPONSE_VERIFIED / GR86_WIFI_PHONE_VERIFIED / GR86_WIRELESS_HANDOFF_VERIFIED / GR86_DISCOVERY_VERIFIED | `closeout-bench-host.out` `1D0B236D0811927DDC201CFF8287ED43D73F0CC094115025B1B278BF2B02AD08`; `closeout-bench-host.err` `3E64BC63D4A66BB6A02DD47B63734319AD45D5353B45E89D348FDE40913096CB` (benign QEMU usbnet warnings only) |
| `run_bonjour_bench.py` | exit 0; GR86_BONJOUR_INTERFACE_VERIFIED + BONJOUR_EXIT=0 | `closeout-bonjour-guest.log` `851BBEB9E9F150DD269A41CCD801935D2605ADAE5595D09B88A4C4F89868FDB1`; `closeout-bonjour-host.out` `5085ACC5CD06B33CEE5024BDBBC71F0A417E82F540EABCBA3D37A71931C8BDCE`; `closeout-bonjour-host.err` `3E64BC63…3096CB` (same benign warnings) |
| `run_sdp_bench.py` | exit 0; GR86_SDP_RECORD_VERIFIED + SDP_BENCH_EXIT=0 | `closeout-sdp-guest.log` `207B237DBAFB1F42DCCFBF7DD1CEC24D039852585FDE8977A6FD22E5F98448AB`; `closeout-sdp-host.out` `3DA88F5868E01EF0F8CE434A6EADCFDDF206B40C3C5AC3189DF58107FD9DE569`; `closeout-sdp-host.err` empty `E3B0C442…B855` |
| `run_coagent_bench.py` | exit 0; GR86_COAGENT_RFCOMM_VERIFIED + COAGENT_BENCH_EXIT=0 | `closeout-coagent-guest.log` `FEA93D7516CE0F3F2E4E72CD8F1FFB7CDB0BDD832D99BA42ACE79587741D01E9`; `closeout-coagent-host.out` `036F001428123C4075D130EF2F5E0A566BEF048C909CB70BE5885029C043AC9E`; `closeout-coagent-host.err` empty `E3B0C442…B855` |

## Emulation boundaries

- **btvirt virtual controllers**: the co-agent/relay benches run BlueZ over two simulated
  controllers; the CSR RF, its link layer and the hydra/BCSP transport are not exercised. Pairing
  and RFCOMM behavior is BlueZ-side only.
- **proc_tel absent from the benches**: the gateway (`libaaam`) and plugin
  (`libipod-iap2_bluetooth_plugin.so`) sides are protocol stubs modeled from disassembly
  (FEAT-003 framing tables); their runtime behavior, the socket-path arbitration with the stock
  gateway, and the listener first-open timing remain [GAP] for hardware.
- **Credential bench proves answer content, not a session**: the 0x5703 reply is asserted against
  the stock serializer carrying the real AP profile; no real iPhone pair/session was run (risk6
  residual [GAP]). The AP profile digests describe the files present this run;
  `generate_ap_profile.py` mints a fresh passphrase if re-run.
- **CSR AP is not emulable** (carried from wireless-ap-bringup): the credential bench proves the
  answer carries the profile; it does not prove the CSR SoftAP runs with that profile.
- No hardware was touched at any point in this task.
