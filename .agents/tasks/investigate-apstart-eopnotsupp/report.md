# AP_BSS_START EOPNOTSUPP — why `iwpriv eth_wifi AP_BSS_START` fails with 95 on the production GR86 head unit

Unit: gr-mrb-64, US 2023 GR86, TG1CMM160-980 A14 image. Basis: desk analysis of the sha256-verified
driver `unifi_sdio.ko` (588A9FE31519CA41BB481A871ED90B71350569C4C1559E24AD0650D0FF89EAFB, the
original unpatched file; Patch A touched only byte 0x45DC5, outside every function analyzed here),
plus the live facts gathered on the real unit post-Patch-A (AP_SET_CFG success; AP_BSS_START → 95;
iwprivsdefs → 22; ip-link-up no change). No hardware was touched by this session. `.text` file
offset = `.text` offset + 0x64. Tags: [V] verified against binary/live evidence, [I] inferred,
[GAP] unknown.

## Summary answer

**The 95 is firmware-side, not driver-side.** [V] `sme_ap_start` has exactly two driver-side early
returns and both are −5 (−EIO). The −95 (−EOPNOTSUPP) can only come from
`convert_sme_error(status)` with **status = 6**, where status is the u16 the firmware returned in
`CsrWifiNmeApStartCfm`, deserialized from the wire and stored to `os_priv+0x564` by
`CsrWifiNmeApStartCfmHandler` → `uf_sme_complete_request`. Status 6 is the CSR SME result class
that this driver maps to −EOPNOTSUPP (mapping: 4→−EINVAL, 5→−EBUSY, 6→−EOPNOTSUPP, else −EIO).

**The failing request is sme_ap_start, not sme_ap_start's sibling sme_ap_stop** [V — by live
experiment]: `iwprivsapstart` logs the identical "AP START failed" string for both steps, but the
live `iwprivsdefs` test disambiguates them. `iwprivsdefs` rewrites only the driver-side stored AP
config (→ factory defaults "defaultsid"/ch6/open) and never touches the firmware's AP state; after
it, AP_BSS_START fails with **22** (firmware status 4, INVALID); after re-running AP_SET_CFG
(wpa2-psk config), it fails again with **95** (status 6, NOT_SUPPORTED). `sme_ap_stop` sends only an
interfaceTag — its result cannot depend on the stored config — so the config-dependent status proves
the stop step succeeds and the **start** step is what the firmware refuses.

**The firmware judges the config, then refuses the role.** With an incoherent/default config it
answers status 4; with a valid wpa2-psk config (the one sapconfig already MIB-SET into the chip
successfully) it answers status 6. No host-side condition can change this answer: there is no VIF
mode check, no association check, no second-interface check, and no sapconfig flag on the code path
(each theory is eliminated below, several both statically and by live test). The production firmware
build (fw 0x2C39, per the patch blob name) does not accept the AP role on the single station
interface it creates at boot. The only remaining in-chip routes are the userspace Test-Engine stack
with an AP-type interface add (untested firmware input — the one variant that could change the
answer if the refusal keys on interface type) and the kenpro/ptest firmware; both require stopping
the production proc_tel/hydra stack (BT/audio cost).

## Q1 — where 95 originates: the exact instruction chain

`iwprivsapstart` (.text 0x44322, file 0x44386) is a thin wrapper:

```
044335: rbx = [rdi+0x7c8]            ; os_priv (rdi = eth_wifi interface priv)
04435c: esi = [r13+0x7c0]            ; interfaceTag
044367: call sme_ap_stop             ; step 1
04436e: test eax,eax / je 0x443a0
044373: ...log "unifi%d: iwprivsapstart AP START failed : %d" (.rodata.str1.1:0x1850e,
         fmt file 0x64EA2), r8d = -eax  <-- branch A (stop failed); 95 means stop returned -95
0443a8: rdx = rbx+0x8d0              ; &os_priv->apConfig (the sapconfig-stored config)
0443b2: call sme_ap_start            ; step 2
0443bc: test r13d,r13d / je 0x443ec
0443c1: ...same fmt string, r8d = -r13d  <-- branch B (start failed); 95 means start returned -95
```

Both branches print the same string, so the log line alone cannot separate them; the live
config-dependence experiment (above) does: **branch B**.

`sme_ap_start` (.text 0x42de2, file 0x42E46; the brief's 0x42e82 is the signal-store inside it):

```
042df0: cmp qword [rdi+0x960], 0     ; smepriv valid?
042dfb: jne 0x42e29
042e0e: log "sme_ap_start: invalid smepriv" ; 042e1f: eax = 0xfffffffb (-5)   [early return 1]
042e36: call _sme_init_request       ; take SME semaphore, set os_priv+0x560 = 1 (pending)
042e3d: eax = 0xfffffffb; test edx,edx; jne 0x42f48                          [early return 2, -5]
042e4a: [rbx+0x5c8] = 0xf            ; pending-request discriminator for the Cfm handler
042e6d: [rax]    = 1                 ; wire msg: type 1 = AP_START
042e82: [rax+2]  = 0x426             ; wire msg: signal 0x426 (NME-AP family)
042e8e: [rax+4]  = CSR_WIFI_NME_IFACEQUEUE
042e7d: [rax+0x10] = interfaceTag    ; eth_wifi's tag = 0
042e9a: copy 0x21 bytes config       -> [rax+0x14]   (SSID block)
042eaa: copy 0x40 bytes config+0x28  -> [rax+0x38]   (security block)
042eb7-42ed9: zero [+0x78..0x90]     ; MAC-filter list + tail fields
042ee4: call CsrSchedMessagePutStringLog  ; ApStartReq -> firmware NME queue
042ef8: call _sme_wait_for_reply(10000 ms)
        ; can return 0, -5 (cancelled, state 4), -110/0xffffff92 (timeout,
        ;   logs "Timeout waiting for SME to reply"), -512/0xfffffe00; NEVER -95
042f00: r12d = word [rbx+0x564]      ; <-- firmware's Cfm status
042f2f: log "sme_ap_start <-- (r=%d status=%d)" (debug level, not emitted on unit)
042f43: call convert_sme_error(r12d) ; <-- the -95 is produced here
```

`convert_sme_error` (.text 0x27714, file 0x27778) — the exact instruction that mints −95:

```
02771a: cmp di, 4 ; 02771e: eax = 0xffffffea (-22)  ; je ret     status 4 -> -EINVAL
02772a: test di,di -> eax = 0                        status 0 -> 0
027731: cmp di, 5 ; 027735: eax = 0xfffffff0 (-16)  ; je ret     status 5 -> -EBUSY
02773c: eax = 0xffffffa1 (-95)                       <-- THIS LOAD, taken when...
027741: cmp di, 6 ; 027745: je ret                   ...status == 6 -> -EOPNOTSUPP
027747: eax = 0xfffffffb (-5)                        default   -> -EIO
```

How `os_priv+0x564` gets the firmware status (no driver-side source of 6 exists):

- `CsrWifiNmeApStartCfmDes` (.text 0x21b8b): `CsrWifiEventHeaderDes` (16 B header) then
  `CsrUint16Des` → struct+0x10 (interfaceTag), `CsrUint16Des` → **struct+0x12 = status, read from
  the wire buffer** (0x21be1–0x21bec).
- `CsrWifiNmeApStartCfmHandler` (.text 0x40fd9): 0x41001 `cmp dword [rdi+0x5c8], 0xf` (only
  completes the pending AP-start request), 0x4100a `movzx esi, word [rsi+0x12]`,
  0x41015 `call uf_sme_complete_request(priv, status, "CsrWifiNmeApStartCfmHandler")`.
- `uf_sme_complete_request` (.text 0x41570): **0x41624 `mov word [rbx+0x564], r13w`** — the only
  writer of +0x564 on this path (the only other writer, `uf_sme_cancel_request` 0x416c3, implies a
  cancelled wait, which returns −5 before the status is read).
- Dispatch: `CsrWifiRouterTransportDeserialiseAndSend` (.text 0x11d06: `cmp r8w, 0x426`) →
  `CsrWifiNmeApUpstreamStateHandlers` (.text 0x11914): message type word 0x8001 → ApStartCfmHandler,
  0x8002 → ApStopCfmHandler, anything else → "unhandled NME_AP message type 0x%.4X" (critical).

So: firmware replies ApStartCfm(status=6) → driver stores it verbatim → `convert_sme_error(6)` =
−95 → wrapper negates it for the log → "AP START failed : 95". No driver-side condition produces or
could produce this value.

## Q2 — what sme_ap_start actually requires before sending ApStartReq (signal 0x426)

Every early-exit branch in both functions, exhaustively:

`sme_ap_start` (.text 0x42de2):
1. 0x42df0 `os_priv+0x960 != NULL` (the SME-private block, established at SME init during wifi-on;
   satisfied — MIB GET/SET and scan work). Failure → −5 with "invalid smepriv".
2. 0x42e36 `_sme_init_request()` must return 0 (semaphore `down_interruptible` on os_priv+0x548;
   sets pending state os_priv+0x560=1). Failure → −5.
3. **Nothing else.** No read of the VIF mode byte (+0x8b0), no association/carrier check, no
   interface-count check, no "sapconfig ran this boot" flag. The config pointer it consumes
   (os_priv+0x8d0) is pre-filled by `uf_sme_wext_ap_set_defaults` at driver init ("defaultsid", ch 6,
   open) and overwritten by AP_SET_CFG — either way it is always non-NULL and always sent.

`sme_ap_stop` (.text 0x42cc9): identical two checks only.

`_sme_wait_for_reply` (.text 0x411c4) failure modes: −5 (cancelled), −110 (10 s timeout, would log
"Timeout waiting for SME to reply" at info level), −512. The observed immediate 95/22 with no
timeout line proves a Cfm arrived promptly each time. [V]

Preconditions that do **not** exist on this path: VIF mode (the sapconfig auto-start check at
.text 0x4887c for modes 3/6 is in `iwprivsapconfig`, not in `sme_ap_start`), station association,
a second interface, a prior NME `ApConfigSetReq` (the production driver's sapconfig does MIB SET
only — `sme_ap_config` .text 0x42f4f calls only `sme_mgt_mib_set` at 0x433ad; the
`CsrWifiNmeApConfigSetCfmHandler` at .text 0x4105f has **zero callers** in this build — the
ApStartReq carries the full config inline instead, which the protocol allows).

## Q3 — who writes the VIF mode byte (interface_priv+0x8b0): nobody, effectively

Exhaustive store scan (capstone over the whole .text, any addressing form, plus add/lea/imm scan
via `scan_disp.py`):

- **Only one store instruction exists in the entire driver**: `os_linux_wifi_off` .text 0x23f03
  `mov byte [r13+0x8b0], 0` — clears it on wifi-off. [V]
- It is zero at allocation regardless: `uf_alloc_netdevice` (.text 0x2bbe3) uses
  `alloc_etherdev_mqs(0xb88)` (kzalloc-backed) and never writes +0x8b0. [V]
- All other references are reads (the `unifi_giw*`/`unifi_siw*` wext handlers, and
  `iwprivsapconfig`'s mode-3/6 auto-start check at .text 0x4887c). No store with a non-zero value
  exists anywhere; no `lea`/`add` alias to +0x8b0 exists. [V]

The mode byte is therefore **vestigial in this production build**: it is 0 at boot and can never
become non-zero. The mapping in `unifi_giwmode` (.text 0x43ec0, jump table .rodata 0x1a40): byte
0/5 → ADHOC or INFRA keyed on an adhoc flag byte at os_priv+0x6ef (flag 0 → IW_MODE_INFRA — this is
why iwconfig shows "Managed" while the byte is 0); 1 → ADHOC; 2/7 → INFRA; **3/6 → MASTER (AP)**;
4 → unknown. The prior report's "mode 0 = NONE" reading stands (it is the unset/idle value).

**Can the host move eth_wifi out of mode 0 without kenpro? No.** [V] There is no code path — not
iwconfig association, not an iwpriv, not AP start — that writes a non-zero mode. And it does not
matter: `sme_ap_start` never reads the byte, and the 95 occurs with the byte at 0 with the firmware
Cfm as its only source. The "not permitted in Mode 0" wext rejections and the AP-start refusal are
unrelated.

## Q4 — AP start creates no VIF/netdev; a second interface is firmware-reported, not host-created

- `sme_ap_start`/`iwprivsapstart` contain no netdev or VIF creation — they send one message on the
  tag of the interface the ioctl arrived on (eth_wifi = tag 0). [V]
- `register_unifi_linux` (.text 0x3181e) pre-allocates netdev/private slots for tags **0, 1 and 2**
  at probe (`uf_alloc_netdevice` at 0x3186a; `uf_alloc_netdevice_for_other_interfaces` in the
  0x319c5 loop for tags 1,2 — tags >2 rejected at .text 0x2be0f). These slots are **not** registered
  with the kernel. [V]
- Registration happens only when the **firmware** reports an interface:
  `CsrWifiHipInterfaceRegisterInd` (.text 0x26c7d) → `uf_register_netdev` → `register_netdev`
  (0x26d4f), logging "unifi%d: Interface %d ready" (critical, visible in dmesg). The kernel name
  would be the alloc_etherdev default `eth%d` (userspace renames tag 0's to `eth_wifi`; a second
  would appear as a fresh `ethN`). The unit shows exactly one interface at boot → the production
  firmware only ever reports tag 0. [V]
- `CsrWifiSmeInterfaceAddCfmHandler` (.text 0x40f76) is an **empty stub** — the driver creates
  nothing on SME interface-add confirms. [V]
- The one host-triggerable add path is RouterCtrl from userspace:
  `CsrWifiRouterCtrlInterfaceAddReqHandler` (.text 0x26f9f) forwards the request to the firmware via
  `CsrWifiHipInterfaceAddReq` (0x2701b — its only caller) and answers the userspace client with a
  Cfm (type 0x801c). So the driver *can* relay `csr_wifi_application --wifi-add-interface` to the
  chip. The live run created nothing because the app's own SME/NME stack never completed its
  control handshake while the production hydra/proc_tel stack owns the chip (brief fact; the flag
  itself needs no `--wifi-te`, it needs the control channel, which the passive start never
  acquires) [V for the driver half, I for the app's internal handshake].
- Also telling: the driver's helper launch (`uf_run_unifihelper` .text 0x2edb6) tries to exec
  **`/usr/sbin/unififw %d %d`** — a binary that does not exist on the production rootfs. The
  kernel-driver AP path was built for a userspace companion the production image does not ship;
  AP Ind handling is likewise absent (any upstream NME-AP message other than Cfm types
  0x8001/0x8002 hits "unhandled NME_AP message type" at .text 0x11943). Even a hypothetical
  successful AP_BSS_START would leave the kernel driver with no AP lifecycle handling; the full
  SoftAP state machine lives in the userspace stack (csr_wifi_application), not in this driver's
  iwpriv path. [V]

## Q5 — is AP compiled into the production firmware at all?

The 95 is firmware-side (proven Q1), so this question is live. What is statically knowable:

- The production NME **parses and judges AP-start requests**: it returned status 4 (INVALID) for
  the default open config and status 6 (NOT_SUPPORTED) for the valid wpa2-psk config [V — live].
  That is a deliberated refusal of the AP **role**, not an unknown-signal drop and not a config
  syntax rejection. The request wire content it judged (per `CsrWifiNmeApStartReqSer` .text 0x2114d,
  matching the hand-packed layout in `sme_ap_start`): 16 B header, interfaceTag, 32-byte SSID
  block, security-mode byte with open/WPA-PSK(string|hex)/WEP(5|13-byte keys) variants, MAC-filter
  list (empty here).
- The shipped firmware-adjacent blobs carry no AP capability that could be toggled:
  `lib/firmware/CSR_4422666C_subsys0_config1.hcf` (42 B), `subsys3_config2.hcf` (100 B),
  `data/tel/CSR_4422666C_subsys1_config3.hcf` (22 B) are tiny TLV/PSKEY-style records;
  `subsys1_patch0_fw00002C39.hcf` (548 B) is a code patch over fw 0x2C39. No MIB/capability tables.
  [V — byte-level inspection this session]
- The full SoftAP feature exists in this firmware/driver family for certification testing: the
  driver carries complete NME-AP client machinery, and `csr_wifi_application` embeds the WFA
  SoftAP TE API (`CsrWifiTeWfaStartAp`, ApConfigCommit, …) — but the ptest firmware it pairs with
  (`ptest_unifi_93xx_a07_ptdl.xbv`) is **not shipped** on this rootfs [V — prior task], so whether
  the refusal keys on (a) interface type (station-only VIF created at production wifi-on) or
  (b) a chip/firmware personality with AP disabled outright cannot be settled from the driver
  alone. [GAP — runtime; testable via the TE InterfaceAdd(AP) route at BT cost, see Q6]

## Q6 — minimal next actions, ordered

1. **Confirm the failing step directly (one command, zero risk, optional — the evidence already
   proves it):**
   ```
   iwpriv eth_wifi AP_BSS_STOP
   ```
   `iwprivsapstop` (.text 0x442a1) logs a *different* string on failure
   ("unifi%d: iwprivsapstop AP STOP failed : %d", .rodata.str1.1:0x184c9). Expected: it succeeds
   (only the "iwprivsapstop" info line; stopping a never-started AP is accepted by this NME),
   which pins the 95 on `sme_ap_start` beyond the config-dependence proof. If it instead prints
   "AP STOP failed : 95", the refusal is family-wide — same conclusion, reached sooner.
2. **Stop spending effort on host-side variations — each is dead on evidence:**
   - VIF mode byte: no writer exists in the driver (Q3) and `sme_ap_start` never reads it (Q2).
   - Interface up/down: `sme_ap_start` has no state check; live `ip link set eth_wifi up` made no
     difference [V].
   - Config content: firmware already sees a valid config and answers 6; invalid config gets 4 —
     there is no config that yields 0 (Q1/Q5).
   - `iwprivssmedebug` is a compiled stub (.text 0x47bb2: `xor eax,eax; ret`) and the
     `unifi_debug`/`ps_debug` params do not gate the Cfm path — no extra logging is obtainable
     without reloading the module with `trace_levels` set, and none is needed.
   - Driver patching: the refusal is the firmware's answer, not a driver gate; there is nothing
     like Patch A here. Patching the driver to *ignore* the status would leave a dead config and
     no AP (and no Ind handling, Q4).
3. **The only remaining in-chip routes, both requiring the production stack to release the chip
   (proc_tel/hydra down → BT/audio down for the duration):**
   a. **csr_wifi_application full-control + AP-type interface add (tests hypothesis Q5-a).** With
      proc_tel/hydra stopped per the existing kenpro runbook, start the app so its own SME/NME
      stack actually takes control, add an **AP-type** interface (`--wifi-add-interface` reaches
      the firmware through the RouterCtrl handler proven in Q4), then drive
      ApConfigCommit → ApSetSecurity → StartAp over the TE socket
      (`--wifi-te --wifi-te-sock 9000`). Success signature: dmesg "unifi%d: Interface %d ready"
      for tag 1, a new `ethN` netdev, no ApStart refusal. Failure signature: the same status-6
      refusal on an AP-type interface — which would settle Q5-b (personality, no AP at all) and
      close the chip route entirely.
   b. **kenpro/ptest firmware (the build that carries SoftAP).** Requires the externally-sourced
      `ptest_unifi_93xx_a07_ptdl.xbv` (absent on the unit [GAP]) and the kenpro module-reload
      sequence (kenpro_mode=1; live EXFM shm byte 0x81 confirms normal mode today). Then AP start
      via the TE API — the iwpriv route is not functionally complete even on success (Q4).
4. **If BT/audio must stay up: the chip cannot provide the CarPlay AP role on this production
   image.** The decision then moves off-chip (e.g. an AP-capable USB Wi‑Fi adapter, or a
   phone-side hotspot topology) — outside this driver's reach.

### Corrections to the prior (sapconfig) report

- Q5.3 there inferred `disable_wifi_onoff_API=1` on the running instance. Live measurement says 0,
  and the gate at `iwprivswifioff` .text 0x4415d–0x44178 reads: `test ecx,ecx; jne proceed` — the
  ioctl is *enabled* only when the parameter is **non-zero**; with 0 it logs "IOCTL support to
  switch OFF wifi is disabled" and returns −5. The modinfo description ("Disables … if set") is
  inverted relative to the emitted code. Live behavior (refused with param 0) matches the binary.

## Evidence index

| Claim | Artifact / location |
|---|---|
| −95 ⇐ firmware status 6 | convert_sme_error .text 0x2773c (`mov eax, 0xffffffa1`), taken only on `cmp di,6`/`je` at 0x27741–0x27745 |
| Status source = wire | CsrWifiNmeApStartCfmDes .text 0x21be1 (u16 → +0x12); CsrWifiNmeApStartCfmHandler .text 0x4100a; uf_sme_complete_request .text 0x41624 (`mov [rbx+0x564], r13w`); only other writer uf_sme_cancel_request 0x416c3 |
| No driver-side −95/−22 | sme_ap_start .text 0x42de2–0x42f4e contains only 0xfffffffb immediates; _sme_wait_for_reply returns 0/−5/−110/−512 (.text 0x41314/0x4135d/0x4139c) |
| Failing step = start | iwprivsapstart branch B .text 0x443c1; live: iwprivsdefs → 22, AP_SET_CFG → 95; stop sends no config (sme_ap_stop .text 0x42d62, tag only) |
| ApStartReq on the wire | sme_ap_start .text 0x42e6d (type 1), 0x42e82 (signal 0x426), 0x42e8e (CSR_WIFI_NME_IFACEQUEUE); field map CsrWifiNmeApStartReqSer .text 0x2114d |
| Dispatch | CsrWifiRouterTransportDeserialiseAndSend .text 0x11d06 (0x426); CsrWifiNmeApUpstreamStateHandlers .text 0x11914 (types 0x8001/0x8002; "unhandled" at 0x11943) |
| No sme_ap_start preconditions | only checks: .text 0x42df0 (+0x960) and 0x42e36 (_sme_init_request); ApConfigSet unused (CsrWifiNmeApConfigSetCfmHandler 0x4105f, zero callers); sme_ap_config → MIB SET only (0x433ad) |
| Mode byte dead | sole store os_linux_wifi_off .text 0x23f03 (=0); alloc zeroed (uf_alloc_netdevice .text 0x2bbe3); giwmode table .rodata 0x1a40 (3/6→MASTER); sapconfig mode check .text 0x4887c |
| No VIF creation on AP path | register_unifi_linux .text 0x3181e (tags 0–2 pre-alloc, no register); CsrWifiHipInterfaceRegisterInd .text 0x26c7d (register_netdev 0x26d4f, "Interface %d ready" 0x26e5f); CsrWifiSmeInterfaceAddCfmHandler .text 0x40f76 (stub) |
| Userspace add route | CsrWifiRouterCtrlInterfaceAddReqHandler .text 0x26f9f → CsrWifiHipInterfaceAddReq 0x2701b (sole caller) |
| Helper missing | uf_run_unifihelper .text 0x2ee26/0x2ee4b "/usr/sbin/unififw"; absent from rootfs extract |
| Defaults content | uf_sme_wext_ap_set_defaults .text 0x4902e ("defaultsid" @os_priv+0x8d0 via 0x49043/0x49060, ch 6 @+0x890, len 8 @+0x8f0); iwprivsdefs chain .text 0x49203 → 0x4919d |
| iwpriv table | .rodata 0x1e40–0x1f10: 0x8be0 s80211ps, 0x8be1 g80211ps, 0x8be2 sdefs, 0x8be8 ssmedebug (stub .text 0x47bb2), 0x8bf6 swifioff, 0x8bfa swifion, 0x8bea AP_SET_CFG, 0x8bec AP_BSS_START, 0x8bee AP_BSS_STOP |
| wifi on/off gate inversion | iwprivswifioff .text 0x4415d–0x44198; modinfo "disable_wifi_onoff_API" |
| hcf blobs (hex-dumped) | config1 42 B, config2 100 B, config3 22 B, patch_fw00002C39 548 B; no AP/capability records |
| Digests | unifi_sdio.ko 588a9fe3…eafb (original, analyzed); patched 320fb1bb…1079 (irrelevant here); csr_wifi_application 6beefa8a…; tooling sapconfig_mib_disasm.py sha256:649A5BDF738C7C9E… (extended additively: memrefs/memwr/covered/rodump), scan_disp.py sha256:E66DAE46AA3F1D18… (new, additive) |
