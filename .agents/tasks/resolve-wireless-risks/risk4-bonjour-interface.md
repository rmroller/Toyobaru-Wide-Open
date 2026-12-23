# Risk 4 — Bonjour advertiser interface binding

**Verdict: RESOLVED — the stock `_airplay._tcp` advertiser binds all interfaces
(kDNSServiceInterfaceIndexAny); `BonjourAdvertiserSetInterfaceName` is never called anywhere in the
image, and no binding is needed. Interface selection is done entirely by the stock `mdnsd` through
the `mdnsd.conf` allowlist (`allowed cplay* wlan*`): `mdnsd` refuses to register non-matching
interfaces, and the Any-interface registration is then announced on every interface `mdnsd` did
register. The only requirement is plan step 3: the AP interface must be named `wlan*` (or `cplay*`)
when `mdnsd` registers it.** Demonstrated end-to-end on the emulator bench with the stock userspace:
`_airplay._tcp` appears on `wlan0` with zero advertiser configuration. [V]

Unit: gr-mrb-64, US 2023 GR86, SSH-enabled TG1CMM160-980 A14 image (installed string TG1CMM160-770,
see `reference/firmware/versions.md`). Basis: sha256-verified dump `local-data/hu-dump-2026-12-20`
(rootfs.tar.gz sha256 B00662E36D…), static analysis of extracted members under
`local-data/wireless-plan-extract/` (pyelftools 0.33 + capstone 5.x, scripts `bonjour_scan.py`,
`bonjour_disasm*.py`, `mdnsd_allow*.py` in that directory), and the additive emulator bench
`emulation/experiments/wireless-carplay/run_bonjour_bench.py`. Analysis date 2026-12-20; no hardware
touched. Tags: [V] verified, [I] inferred, [GAP] unknown.

Resolves risk 4 "Bonjour advertiser interface binding [GAP]" in
`.agents/tasks/plan-wireless-carplay-androidauto/report.md` ("Risks and open gaps" and plan step 6).

## 1 — The advertiser lives entirely inside the Apple core [V]

`bin/carplayd` and `lib64/libcarplay-plugin.so` import no Bonjour symbols (DT_NEEDED + .dynsym
scans). Only `lib64/libcarplay-plugin-core.so` (Apple AirPlayReceiver stack, sha256-listed member of
rootfs.tar.gz) exports the `BonjourAdvertiser*` API and imports `DNSServiceRegister` via
`libdns_sd.so`. The `_airplay` advertiser is therefore configured only by code inside the core, and
the whole question reduces to: what interface index does the core pass to `DNSServiceRegister`?

## 2 — `BonjourAdvertiserSetInterfaceName` is dead code in this image [V]

Raw e8/e9 xref scan of the core's executable segments, resolving PLT stubs:

- `BonjourAdvertiserSetInterfaceName` (0x302accc870): **zero call sites** in the entire core (and it
  is imported nowhere else). The name-based binding path in the register routine
  (`if_nametoindex` at 0x302accc4bc, taken only when the advertiser's name field at +0x4c is
  non-empty, 0x302accc390) is unreachable in practice.
- `BonjourAdvertiserSetInterfaceIndex` (0x302accc860, stores to advertiser field +0x48): exactly one
  call site, 0x302ad021e4, inside the `_airplay` advertiser setup function 0x302ad02100
  (`APAdvertiserInfoCreateAirPlayServiceName` → `SetDomain "local."` → `SetName` →
  `SetServiceType "_airplay._tcp."` → `SetInterfaceIndex` → `SetPort` → `SetTXTRecord` →
  `BonjourAdvertiserStart`, 0x302ad02136–0x302ad022cc).
- The register routine (0x302accc2e0) passes that field verbatim as `DNSServiceRegister`'s
  interfaceIndex argument (edx, 0x302accc39e → call at 0x302accc3da).

## 3 — The interface index is 0 (Any) in the stock configuration [V]

The value at 0x302ad021e4 is `dword [APAdvertiser+0x24]` (loaded 0x302ad02110). Tracing that field:

- `APAdvertiserCreate` (0x302ad02aa0) zeroes it (qword store at 0x302ad02aea covers +0x20–0x27).
- It is written only by the `APAdvertiser` SetProperty handler for key `interfaceIndex`
  (CFEqual against the inline constant "interfaceIndex" at 0x302ad38781, store at 0x302ad02898).
- `APAdvertiserSetProperty` has three call sites in the core; their keys resolve through GOT entries
  to the exported key globals (0x302af5e298/2a0/2b0 → constants "listeningPort"/"interfaceIndex"/
  "advertiserInfo"):
  | call site | key | purpose |
  |---|---|---|
  | 0x302aced9a3 | `advertiserInfo` | server installs the built APAdvertiserInfo |
  | 0x302aceda09 | `listeningPort` | server installs the AirPlay port, then SetMode(1) |
  | 0x302acee07e | `interfaceIndex` | only from the server's `interfaceName` property handler |
- The `interfaceIndex` writer (0x302acee07e) runs only when someone calls
  `AirPlayReceiverServerSetProperty` with key **"interfaceName"** (constant at 0x302ad34b16, CFEqual
  at 0x302acee02c): an empty string stores index 0 (Any); a non-empty string goes through
  `if_nametoindex` (0x302acee130) and stores that index.
- The string "interfaceName" occurs **nowhere** in `carplayd`, `libcarplay-plugin.so`, or
  `etc/pfcfg/carplay.cfg` (byte scans) — nothing in the stock image sets it. The advertiser therefore
  runs with interfaceIndex 0 = kDNSServiceInterfaceIndexAny. [V]

So the plan's worry inverts: there is no hidden interface binding to reproduce; the advertiser
already registers on all interfaces, and the stock unit constrains _where_ it is seen entirely in
`mdnsd`.

## 4 — `mdnsd` enforces the `mdnsd.conf` allowlist at interface registration [V]

`usr/bin/mdnsd` (mDNSResponder 625.41.2, Denso-patched; stock upstream has no `mdnsd.conf`) reads
`/etc/mdnsd.conf` (0x441a91) once from `SetupOneInterface`:

- Parser 0x440b81 loads the `allowed` list (key string 0x44597c) into the global list at 0x67e7e0
  and the `disallowed` list (0x442059) into 0x67e7d8 (calls at 0x4057e9/0x405800).
- Decision logic (0x40580c–0x405877): default allow; if the allowed list is non-empty and no entry
  matches the interface name → reject (jump 0x40594c); if any disallowed entry matches → reject.
  Accepted interfaces continue to registration and log `Registered interface %s` (0x40590a);
  rejected ones are never registered, so `mdnsd` neither advertises nor answers on them (the
  warning `Rejected %d packets because of interface mismatch`, 0x441c1d, is the receive-side
  consequence).
- The matcher (0x404b80) is a literal-prefix comparison where a `*` pattern byte matches any suffix
  — `wlan*` accepts `wlan0`, and nothing else in the stock naming (`eth0`, `eth_wifi`, `lo`)
  matches `cplay*`/`wlan*`.

`etc/mdnsd.conf` content: `allowed cplay* wlan*` (no `disallowed` list). [V]

Combined with §3: the Any-interface `_airplay` registration is announced on exactly the allowlisted
interfaces — no advertiser-side binding can or needs to happen.

## 5 — Bench: advertisement follows the interface name, zero config [V]

New additive bench `emulation/experiments/wireless-carplay/run_bonjour_bench.py` (guest:
`start_bonjour.sh` / `verify_bonjour.py`; reuses the discovery bench's guest, NIC pair and
DLT-context shim; no existing bench file modified). The bench boots the stock v14 userspace, starts
`mdnsd` plus `AirPlayReceiverServerCreate` + `startServer` (the raw API the stock `carplayd`
launcher drives), with the receiver-side NIC deliberately named **eth0** (outside the allowlist) and
a peer namespace browsing `_airplay._tcp` over its own `wlan0`:

1. While the receiver interface is `eth0`: no `_airplay._tcp` Add at the peer within 8 s —
   `bonjour verified no _airplay._tcp while the receiver interface is eth0 (outside the mdnsd.conf
   allowlist)`.
2. After `ip link set eth0 name wlan0`: the peer sees the stock receiver's own advertisement —
   `bonjour verified _airplay._tcp 'CarPlay' appears on wlan0 with the stock advertiser (no
   interface binding)`.
3. `GR86_BONJOUR_INTERFACE_VERIFIED`, `BONJOUR_EXIT=0`.

Preserved logs: `local-data/wireless-plan-extract/bonjour-bench-host.log` and
`bonjour-bench-guest.log`.

Boundary note (same as the plan's): this bench uses usb-net NICs renamed to `wlan0`, so it proves
the userspace naming/mDNS path, not anything about the CSR driver.

## 6 — Consequence for the plan (step 3/6 wording) and one behavioral caveat

- Plan step 6's [GAP] closes: keep the `wlan0` rename (step 3); nothing else is required for
  Bonjour. `BonjourAdvertiserSetInterfaceName`/`interfaceName` need never be touched.
- Caveat observed on the bench [V, guest log]: this `mdnsd` build does **not** re-run the allowlist
  when an already-registered interface is renamed, and sends no prompt goodbye on rename or link
  down (no `_airplay._tcp` Rmv within 15 s of rename + link down; the registration goes stale until
  record expiry). Practical rule for step 3: the AP interface must carry its final `wlan*` name
  **before `mdnsd` first registers it** (rename before bringing it up, or restart `mdnsd` after
  renaming). In the plan's sequence `mdnsd` starts at boot and the AP interface only appears at
  `sapstart`, so renaming immediately after AP start — before/while `mdnsd` picks the interface up —
  is on the safe path; this is exactly what the bench exercised.

## 7 — Evidence index

| Claim | Artifact | Reference |
|---|---|---|
| Advertiser only in the core; carplayd/plugin import no Bonjour symbols | `rootfs/lib64/libcarplay-plugin-core.so`, `bin/carplayd`, `lib64/libcarplay-plugin.so` .dynsym/DT_NEEDED (`bonjour_scan.py`) | §1 |
| SetInterfaceName uncalled; SetInterfaceIndex single call site | raw e8/e9 + PLT xref scan (`bonjour_disasm.py` output): SetInterfaceIndex ← 0x302ad021e4; register call 0x302accc3da | §2 |
| Index = APAdvertiser+0x24, default 0, sole writer is `interfaceIndex` property | `APAdvertiserCreate` 0x302ad02aea; SetProperty handler 0x302ad02898; key constants 0x302ad38781/798/76a; GOT-resolved keys at 0x302aced9a3/eda09/ee07e (`bonjour_disasm4/5/6/10/11.py`) | §3 |
| `interfaceName` key unused in stock image | constant 0x302ad34b16 + CFEqual 0x302acee02c; byte scans of carplayd/plugin/`etc/pfcfg/carplay.cfg` find no occurrence | §3 |
| mdnsd allowlist parse + prefix-`*` matcher + reject path | `rootfs/usr/bin/mdnsd` 0x4057c6–0x40590a (parse calls 0x4057e9/0x405800, matcher 0x404b80, reject 0x40594c, "Registered interface %s" 0x40590a); `etc/mdnsd.conf` = `allowed cplay* wlan*` (`mdnsd_allow*.py`) | §4 |
| Advertiser start trigger | startServer → 0x302aced910 (callers 0x302aceea19 via ServerControl) → update routine 0x302ad02250 → setup 0x302ad02100 → `BonjourAdvertiserStart` 0x302ad022cc | §2 |
| Bench: blocked on `eth0`, advertised on `wlan0`, zero config | `run_bonjour_bench.py`, `start_bonjour.sh`, `verify_bonjour.py`; logs `wireless-plan-extract/bonjour-bench-host.log`, `bonjour-bench-guest.log` (`GR86_BONJOUR_INTERFACE_VERIFIED`, `BONJOUR_EXIT=0`) | §5 |
| No prompt withdrawal on rename/down | same guest log (`bonjour observed no prompt _airplay._tcp withdrawal …`) | §6 |
