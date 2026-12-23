# Build evidence — hardware-staging payload

Build and bench evidence for the hardware-staging payload (task: build + package only, no
hardware access). Raw logs: `local-data/hardware-staging/logs/` (git-ignored), cited by
sha256 below. Run date 2026-12-24, host .kiro venv python (pyelftools 0.33, unicorn 2.1.4),
zig cc from `local-data/tools/cross/ziglang/zig.exe`. Tags: [V] verified, [I] inferred,
[GAP] unknown.

## Target architecture [V]

`local-data/wireless-plan-extract/rootfs/usr/bin/proc_tel` ELF header: `ELFCLASS64`,
`ELFDATA2LSB`, `e_machine 0x3e (EM_X86_64)`, ET_EXEC — the head unit's Linux guest is
x86-64 little-endian (matches the prior RE: REX.W/movabs, x86-64 vaddrs, kernel string
"4.9.52-i915-gvt_qnx"). All native payload artifacts are built
`zig cc -target x86_64-linux-gnu.2.17` (glibc 2.17 floor, older than the stock image's).

## Builds [V]

| Artifact | Command (flags) | Verification |
|---|---|---|
| `gr86_wiap_shim.so` | `zig cc -target x86_64-linux-gnu.2.17 -O2 -fPIC -shared -fno-stack-protector -Wall -Wextra -Werror -Wl,-z,defs gr86_wiap_shim_functional.c -ldl` | Unicorn bench + factory boot below |
| `gr86_ap_answerer` | `zig cc -target x86_64-linux-gnu.2.17 -O2 -pthread -Wall -Wextra -Werror -Wl,--allow-shlib-undefined gr86_ap_answerer.c wifi_reply.c wifi_phone.c projection_identification.c <stock libipod-iap2-session.so> <stock libipod-iap2-interface.so>` | answerer guest bench below |
| `gr86_ap_profile_push` | `zig cc -target x86_64-linux-gnu.2.17 -O2 -Wall -Wextra -Werror gr86_ap_profile_push.c` | answerer guest bench below |

The 96-byte "Wireless iAP" record embedded in the shim was regenerated from the canonical
assembly (`verify_csr_record.wireless_iap_record`, FEAT-001 item 2 / spp_channel_trace.py)
and is sha256-pinned `4C18A2769C430EEB53675320D619DDD4573CD5E978E15213E67EB44F106940B8` in
source and re-verified byte-for-byte by both benches below. RFCOMM channel offset
correction vs the first build: the channel byte sits at **0x26** in the 96-byte record (its
uuid128 ServiceClassIDList shifts the stock SerialPort record's 0x18 field); the shim
patches 0x26 and reads the live value from 0x18 of the stock record's registered copy.

## New benches (this task, additive files only) [V]

| Bench | Marker | What it proves |
|---|---|---|
| `run_shim_registration_bench.py` (host, Unicorn) | `GR86_WIAP_REGISTRATION_VERIFIED`, `SHIM_REGISTRATION_BENCH_EXIT=0` | The built shim's constructor resolves the registration symbols; the post builds {u16 1, u16 app handle, u16 len 96 @+8, record ptr @+0x10} and posts `CsrBtSdMessagePut(sd_qid, msg)`; payload == pinned record with live channel at +0x26 (3 == pinned, 2 patched); the interposed SDS send posts once on the stock SerialPort record (channel/qid read live), forwards everything, stays one-shot, ignores its own record |
| `run_functional_shim_bench.py` (factory runtime) | `GR86_PROCTEL_SHIM_VERIFIED`, `SHIM_BENCH_EXIT=0` | The deployed functional artifact's LD_PRELOAD vehicle: constructor fired inside proc_tel under the `tel.service.d/wiap.conf` drop-in, proc_tel alive at multi-user.target |
| `run_answerer_bench.py` (v14 snapshot) | `GR86_ANSWERER_VERIFIED`, `ANSWERER_BENCH_EXIT=0` | The deployable answerer binary against the stock iap2 client stack: 0x81 hello, device registration 0x5703 sent / 0x5702+0x4e0d received, 0x5703 reply fields == startup profile, G86W update via the real push tool re-reads the profile file (regenerated profile invalidates stale answers), repeat push rejected as stale |

## Regression — full existing bench battery [V]

All pre-existing wireless-carplay bench runners re-run detached (driver:
`local-data/hardware-staging/run_battery.py`, per-bench logs in the same directory):

| Bench | Result | Log sha256 (logs/…) |
|---|---|---|
| `run_shim_registration_bench.py` (new, host Unicorn) | PASS `GR86_WIAP_REGISTRATION_VERIFIED` + `SHIM_REGISTRATION_BENCH_EXIT=0` | shim_registration_bench.log `C140666D96729DAA0194AAC330114FBEECAA40F9F708B6E9444363E1DE95AA08` |
| `run_functional_shim_bench.py` (new, factory boot) | PASS `GR86_PROCTEL_SHIM_VERIFIED` + `SHIM_BENCH_EXIT=0` (21 s) | run_functional_shim_bench.log `06DEA7EA64F699FBF1BAFF5FDEE680E7AFE5BCE43ED3FFDEACD614D51F64A656` |
| `run_answerer_bench.py` (new, v14 guest; final run after fixture/parser fixes) | PASS `GR86_ANSWERER_VERIFIED` + `ANSWERER_BENCH_EXIT=0` | answerer_bench_guest.log `943449D43231626753080CCB1CF0B1660340E009FD859E23B5CEB0EA94666581`, console run_answerer_bench2.log `2C0CB4D280D4C1316A58B48C5A6240E3E3EECB7C8EC33CCB9956382EB86EAB52` |
| `run_csr_record_bench.py` | PASS (log byte-identical to the FEAT-002 evidence pin) | run_csr_record_bench.log `E3E735F8165A01B3F822A8FB1EDEFA3854D1459E06D3AAFE18253983FD3CBF11` |
| `run_shim_bench.py` (existing, bench shim) | PASS `GR86_PROCTEL_SHIM_VERIFIED` (21 s) | run_shim_bench.log `58D76471F5EB28B534F8A7E9C56D29E6B5868A7A7D146407A73FFE3DE8D3B37C` |
| `run_bench.py` | PASS five GR86_* markers + `BENCH_EXIT=0` (74 s) | run_bench.log `6E326D8BF74628E6FC88053402951EB7EA9B0C450E13C53BE5E5AB31A21C9240` |
| `run_bonjour_bench.py` | PASS `GR86_BONJOUR_INTERFACE_VERIFIED` (40 s) | run_bonjour_bench.log `5181AA1A50C46345DF42DC8BF3C764A4294AC94DF170CFC1239E1DD991E4F4CA` |
| `run_sdp_bench.py` | PASS `GR86_SDP_RECORD_VERIFIED` (13 s) | run_sdp_bench.log `A838478D7210A8AA534EDA18850BBCD76FD711CC0638F468098673DA49845719` |
| `run_coagent_bench.py` | PASS `GR86_COAGENT_RFCOMM_VERIFIED` (14 s) | run_coagent_bench.log `261B012A82E5D7AAD7262E2A6C74D4C4231E2632E96630871B161F77125467EF` |
| `run_relay_bench.py` | PASS `GR86_GATEWAY_RELAY_VERIFIED` (24 s) | run_relay_bench.log `BEBB72DF7FFBDB097845243217B3DC9ECFCD282C1BF4264E6B2D63121578ABD9` |
| `run_credential_bench.py` | PASS `GR86_AP_CREDENTIAL_VERIFIED` (4 s) | run_credential_bench.log `E1A69D5ECDAD70737AA2B63EBCBE1BD48F4F9583CE09FA4C23B4515D56248C87` |
| `run_ap_chain_bench.py` | PASS `GR86_AP_CHAIN_VERIFIED` (29 s) | run_ap_chain_bench.log `0DA00ADB006DC292D7A4BE924CDB28D4B64ADBE5463B3582DD32044A1EE99D97` |
| `run_firewall_bench.py` | PASS `GR86_FIREWALL_REAPPLY_VERIFIED` (50 s) | run_firewall_bench.log `C3294014F96EA5E9AA368C61FC42E805916DF3FEA28FF64661AB4CDC24B1BAF6` |
| `run_session_bench.py` | PASS `SESSION_BENCH_EXIT=0` + required markers (40 s) | run_session_bench.log `2D4E365CB09122BF46A47DCF6ACB9C97EF367ED23D5AF09EEAFC9F091A815943` |
| `run_discovery.py` | PASS (24 s) | run_discovery.log `AEB475CBFDBC7A71A8EFD9A391B383E754ADEE1B35E52B7165CE2F452AC4B0D4` |
| `run_pair_bench.py` | PASS (34 s) | run_pair_bench.log `E34F4CF168E4B1DCECEEE6B864232C778E3A02481AE46C83BF24EEC0320563A4` |
| `run_carplayd_factory_bench.py` | PASS (138 s) | run_carplayd_factory_bench.log `5DBEDADF726026D73D1153BBFD8959430A9A565CAD149612B4AA38A2A3C7365D` |
| `run_cfg_trace.py` | PASS (13 s) | run_cfg_trace.log `2E81118F93664D3719FB712F819D41FC0CDE6AC871688A45C1B844B40AFC1FD8` |

Driver summary: `battery-results.txt` (sha256 `D9B82A5B2D6038C93D0C0138919FA71B0DE86E3782045F0E01A1A0631613BDA4`).
16 of 17 battery runs rc=0; the one rc=1 (`run_answerer_bench.py` first attempt) exposed a
real bug in the shipped answerer (channel parse rejected the generator's JSON whitespace)
plus two bench-fixture bugs (byte-string profile formatting, guest loopback down). All three
were fixed and the final run above passed with the shipped sources.

## Design decisions made in this task (documented, tagged)

1. **Answerer is native C** (not python): the stock guest python lacks json/hashlib
   (run_session_bench.py comment), so a python deployable could not parse the profile or
   compute digests on the unit. The answerer parses the generate_ap_profile.py JSON shape
   directly and never logs the passphrase. [V bench]
2. **Shim finds the live channel via interposition on `CsrBtCmSdsRegisterReqExtSend`**
   rather than walking to the SPP instance state: the stack patches the instance +0x2e
   value into record offset 0x18 of its registered SerialPort copy (spp_channel_trace), so
   the byte the shim captures IS the +0x2e value, and the stock registration doubles as the
   "SD/SPP tasks up" readiness signal. [V mechanism, I that the internal PLT call binds to
   the LD_PRELOADed interposer — standard global-scope semantics]
3. **SD-task qid is read live** from the cell the idle handler uses (libwcm file offset
   0x841c18, dladdr-derived base, bounds-checked); the registration post's app handle is
   the SD qid itself, so a rejection cfm (only emitted for malformed posts — ours is
   bench-proven well-formed) loops to a queue that drops the unknown 0x8009 sub-type. [I]
4. **Answerer attach ABI** reversed from libiapad's `iAP2ServiceInitialize` call site:
   `{5 notification callbacks}, {u32 id, char name[0x40]}` client info, SOCK_SEQPACKET to
   `/tmp/iAP2_Server`, 0x81 hello (0x50 bytes, fire-and-forget), 60×1 s connect retry,
   service struct `{fd, cb0..cb4}`. [V disassembly + bench]
5. **G86W update rendezvous (127.0.0.1:7083)**: 16-byte UPDATE {"G86W",1,2,rsvd,generation
   u64} → ACK {"G86W",1,3,status,rsvd,generation}; the push tool derives the generation
   from the profile file mtime; the answerer re-reads the file itself, so credentials never
   traverse the socket and a regenerated profile invalidates stale answers (monotonic
   guard). Loopback only. Simplification of the 68RG guarded-broker reference (cited, not
   ported). [V bench]
6. **Answerer device id defaults to 101** (the bench-proven value), overridable with `-i`;
   which device id the phone's BT session binds to on the live unit is a hardware
   observation (the stock path's libiapad device carries the trace-only stub). [GAP]

## Emulation boundaries (stated plainly)

- The Unicorn shim bench executes the built shim with libc/libdl stubbed; it proves the
  message build, record bytes, live-channel patch, qid read and one-shot guard. The SD
  task's processing below `CsrBtCmSdsRegisterReqExtSend` and the radio-side SDP database
  remain hardware observations (Phase B4 sdptool browse). [V path, GAP radio]
- The factory-boot shim bench has no CSR radio link; it proves the vehicle (constructor in
  proc_tel, stack stays alive with the interposition), not the SDP effect. [V vehicle]
- The answerer bench plays iap2_service over the documented 5-I protocol; it proves the
  binary's attach, registration, dispatch, reply content and update path against the stock
  client/session libraries. Live routing of the phone's 0x5702 to the answerer's device is
  the hardware phase's measurement. [V content/wiring, GAP routing]
