# sapconfig MIB gate — why AP_SET_CFG is rejected on the production build

Unit: gr-mrb-64, US 2023 GR86, TG1CMM160-980 A14 image. Basis: desk analysis of the
sha256-verified driver `unifi_sdio.ko` (588A9FE31519CA41BB481A871ED90B71350569C4C1559E24AD0650D0FF89EAFB,
byte-identical to the bench DRIVER_HASH) and rootfs extract in `local-data/wireless-plan-extract/`,
cross-checked against the live dmesg lines captured on the unit. No hardware was touched by this
session. Tags: [V] verified against binary/live evidence, [I] inferred, [GAP] unknown.

## Summary answer

The AP_CFG rejection is **not a firmware, PS-layout, kenpro-mode, or chip-personality gate**. It is a
defect in the production `unifi_sdio.ko` itself [V]:

- `iwprivsapconfig` sends a two-PSID MIB GET (0x8023 "htcap", 0x8021 "basiccap") and calls
  `validate_mibs` once per returned entry. The second call passes the byte offset of the second
  entry in `dl`, and the function computes `data + dl` — **but the emitted code then reads
  `*(u16*)data` (the first entry's PSID) instead of `*(u16*)(data + dl)`**. The offset is used only
  in a dead `!= NULL` check.
- Validate #1 requires `data[0] == 0x8023`; validate #2 requires `data[0] == 0x8021`. The response
  buffer is immutable between the two calls, so the pair is **unsatisfiable by construction** on
  this build, for any AP_CFG content and any firmware. The observed
  `Requested PSID: 8021 Received PSID: 8023` is validate #2 re-reading the first entry.
- The production firmware is not refusing anything: the MIB GET completed with success status and
  returned both entries in request order (proven by the live message itself — validate #1 passed).
- A **one-byte patch** fixes the read to what the code intended:
  **file offset 0x45DC5: `00` → `02`** (`movzx r8d, word [rax]` → `movzx r8d, word [rdx]`).
  All nine other `validate_mibs` call sites pass offset 0, so their behavior is byte-identical.
  No module signature, vermagic, or modversions obstacle exists.
- Non-factory AP bring-up without the kenpro kill/reload sequence is therefore plausible. After the
  patch, sapconfig performs a read-modify-write of MIB values the firmware itself just served; the
  only remaining unknown is runtime acceptance of the AP-role start signal by the production
  firmware [GAP — runtime only].

## Q1 — what sapconfig does after the parse, and what the PSID message means

Driver: `local-data/wireless-ap-bringup/unifi_sdio.ko`, ET_REL x86-64; `.text` sh_offset 0x64 (file
offset = .text offset + 0x64). Disassembly via
`emulation/experiments/wireless-carplay/sapconfig_mib_disasm.py` (new, additive; pyelftools +
capstone, relocation-annotated).

### iwprivsapconfig (.text 0x48469, file 0x484CD), sequence after store_ap_config_from_string succeeds

| .text off | Action | Evidence |
|---|---|---|
| 0x485d0 | `sme_ap_stop(priv, interfaceTag)` — stops any current AP role | call 0x485db; error string "AP STOP failed" .rodata.str1.1:0x1a33c |
| 0x48603–0x48632 | `CsrWifiMibEncodeGet(&mib, 0x8023, 0)` then `CsrWifiMibEncodeGet(&mib, 0x8021, 0)` — builds a 2-PSID GET, 0x8023 first | immediates `mov esi,0x8023` / `mov esi,0x8021` |
| 0x48645 | `sme_mgt_mib_get(priv, tag, &mib)` — sends signal 0x404 to `CSR_WIFI_NME_IFACEQUEUE`, waits 10 s, returns `convert_sme_error(firmware_status)` | sme_mgt_mib_get .text 0x43484: `mov word [rax+2], 0x404` (0x435c4), `mov esi,0x2710` (0x435f7), call convert_sme_error (0x43699); failure logs "Get htcap mib failed." (.rodata.str1.1:0x1a36a) — **not seen live** |
| 0x486a9 | `validate_mibs(0x8023, &mib, dl=0)` — PASS on hardware | `mov edi,0x8023; xor edx,edx` (0x486a2–0x486a4) |
| 0x486fa | `CsrWifiMibDecode(data, &out)` — decodes entry 1 (htcap); returns consumed length in `al` | decode .text 0x123a1; result kept in r15 |
| 0x48712 | `validate_mibs(0x8021, &mib, dl=al)` — **FAILS on hardware** | `mov edi,0x8021; movzx edx,al` (0x48703–0x4870c) |
| 0x4871b | on failure: log "iwprivsapconfig: MIB Error!!! validation failed" (.rodata.str1.1:0x1a39b), free, return −5 (−EIO) | matches live dmesg line 2 |

### validate_mibs (.text 0x45d16, file 0x45D7A) — the failing comparison

```
045d29: mov  rax, [rsi + 8]      ; rax = mib->data
045d2d: test rax, rax
045d30: je   no_data
045d32: cmp  dword [rsi], 0      ; mib->length == 0?
045d35: je   no_data             ; -> "No mib data or length.", return -61 (-ENODATA)
045d37: movzx edx, dl            ; rdx = caller offset (byte)
045d3a: add  rdx, rax            ; rdx = data + offset   <-- computed...
045d3d: jne  0x45d5e             ; ...but used only for this != NULL test (always true)
045d5e: movzx r8d, word [rax]    ; r8d = *(u16*)data     <-- reads data[0], NOT data[offset]
045d62: movzx ecx, di            ; ecx = requested PSID
045d65: xor  eax, eax
045d67: cmp  r8d, ecx
045d6a: je   0x45d89             ; match -> return 0
045d6c-84: log "unifi: validate_mibs: MIB Error!!! Requested PSID: %0.4X Received PSID: %0.4X"
                                 ; (fmt .rodata.str1.1:0x1907a, file 0x64A10) with
                                 ; (requested=ecx, received=r8d); return -5 (-EIO)
```

So concretely, `Requested PSID: 8021 Received PSID: 8023` is a **read-back check of a MIB GET
response**: the driver asked for entry PSID 0x8021 and compared it against the first u16 of the
response buffer — which is the first entry's PSID, 0x8023. It is neither a write-confirmation
mismatch nor a firmware/PS version comparison.

MIB entry layout (from `CsrWifiMibDecode`, .text 0x123a1): `[u16 psid LE][u16 value_len][value]`,
entry stride = `4 + round_up(len, 2)`; decode returns the stride and never writes the source buffer
(`CsrWifiMibDecodeOctetString`, .text 0x12218, is read-only on the source and stores a pointer into
it). The buffer is therefore identical at both validate calls.

**What would satisfy the check:** with the emitted code, `data[0] == 0x8021` — impossible, because
validate #1 already required `data[0] == 0x8023`. With the read corrected to `data[offset]`, the
check needs the second entry's PSID at `data[stride₁]` to be 0x8021 — which holds when the firmware
answers in request order. The live log itself proves it does: validate #1 passed, so `data[0]` is
0x8023 = the first-encoded PSID. (For the 7-byte htcap value that sapconfig later re-encodes,
stride₁ = 12.)

## Q2 — is the check gated by anything the host controls? No. [V]

- **kenpro_mode**: the module parameter (.bss 0xb8, `parmtype=kenpro_mode:int`) is referenced only
  in `csrWifiHipSdioInserted` (.text 0x3b5df — selects `CsrMemAllocDma` vs `CsrMemAlloc`, logs
  "Kenpro mode"/"Normal mode") and `halPrivFree` (.text 0x3b507). It is never read on the
  sapconfig/MIB/AP path. Loading with `kenpro_mode=1` changes only a DMA allocation flavor.
- **MIB file / trim config**: the driver reads no MIB file for this path. `--wifi-mib` is an option
  of `csr_wifi_application`, not of the driver; no `.mib`/`.psr` files ship on the unit
  (`/data/tel/` contains only `CSR_4422666C_subsys1_config3.hcf` (22 B, BT-side), two trim symlink
  placeholders, `sc_db.db`). `select_config.sh` only re-points trim symlinks.
- **Chip/VIF mode**: the per-netdev mode byte at `dev+0x8b0` gates the `giw*` handlers
  ("not permitted in Mode %d", e.g. unifi_giwrate .text 0x4623a: `test cl,cl; je` / `cmp cl,6; je`
  → reject modes 0 and 6) and sapconfig's optional auto-start (.text 0x4887c: start only when mode
  ∈ {3, 6}). It does **not** gate the MIB validation, which runs before any mode check. The live
  "not permitted in Mode 0" is the driver-side VIF mode NONE of idle eth_wifi — a driver state
  variable, not a firmware personality.
- **Firmware PS layout**: the production firmware's MIB served the GET: `sme_mgt_mib_get` returned
  0 (no "Get htcap mib failed"), and it returns `convert_sme_error(status)` (status 0 → 0;
  convert_sme_error .text 0x27714), so the firmware confirm carried success status for the request
  that contained both PSIDs. PSIDs 0x8021/0x8023 exist in the production MIB [V]; whether the
  response physically contains entry 2 (vs. firmware omitting it while reporting success) cannot be
  read out of the binary alone [I/GAP] — and does not need to be: patch A below fails safely in
  that case.
- **hcf blobs / ptest image**: the shipped `CSR_4422666C_subsys0_config1.hcf` (42 B,
  sha256 d61361d6…), `subsys3_config2.hcf` (100 B, a9ce870b… — small TLV PSKEY-style records) and
  `subsys1_patch0_fw00002C39.hcf` (548 B, 2a2c51c0… — code patch over fw 0x2C39) contain no MIB
  tables. `ptest_unifi_93xx_a07_ptdl.xbv` is **not shipped** on this rootfs (no .xbv anywhere in
  the extract; `csr_wifi_application --wifi-ptest-firmware` takes an external file), so a direct
  ptest-vs-production PS comparison is [GAP] — and irrelevant: the driver-side check fires on any
  response content, from any firmware.

## Q3 — csr_wifi_application: an AP path that bypasses the gate, but not via --wifi-on

Binary: `usr/bin/csr_wifi_application` (4 290 024 B, sha256 6beefa8a…, ET_EXEC, stripped `.symtab`,
7 560 dynsyms).

- It embeds the full CSR WFA Test Engine with a complete SoftAP API [V, dynsym]:
  `CsrWifiTeWfaStartAp`, `CsrWifiTeWfaApConfigCommitReqHandler`,
  `CsrWifiTeClCsrWifiTeWfaApSetSecurityCfmHandler`, `CsrWifiNmeApStartReq/Cfm/Ind` serializers,
  `CsrWifiTeWfaCsrWifiNmeApStartCfmHandler`, plus `CsrWifiNmeApStop*`.
- CLI surface (usage text at 0x28b8f2/0x28bd5c): `--wifi-on`, `--wifi-mib <file>` (repeatable),
  `--wifi-ptest` (+`--wifi-ptest-mib/-profile/-firmware`), **`--wifi-te` (Test Engine) and
  `--wifi-te-sock <port>` (default 9000)**. The AP API is reachable through the Test Engine socket
  protocol; `--wifi-on` alone issues no AP command — exactly what the live test observed.
- Its control path is its own userspace SME/NME stack over `/dev/unifiudi0` (UDI data) +
  `/dev/unifi0` (control) — the `CsrWifiRouterCtrl*` channel. It never enters the kernel iwpriv
  handler, so **it never touches validate_mibs**. The driver side speaks the same NME protocol
  family that the iwpriv path uses: handler-name strings `CsrWifiNmeApStartCfmHandler`
  (.rodata 0x1620) and `CsrWifiNmeApConfigSetCfmHandler` (.rodata 0x15e0) sit in the driver's
  message-dispatch table, and `sme_ap_start` sends signal 0x426 on `CSR_WIFI_NME_IFACEQUEUE`
  (.text 0x42e82). So the userspace AP path is a genuine alternative route to the same firmware
  AP machinery, minus the broken gate.
- Coexistence: live-confirmed passive — it attaches its UDI stack without disrupting proc_tel, BT
  audio, or the production eth_wifi state. `kns_wifi` (48 360 B, sha256 8e2d43d5…, present on this
  US rootfs) is a BT/scan tester (`WCM_bt_start`, `libptest`, `hydra_ptap_*`,
  `iwlist eth1 scan > /home/root/wifitest/ap_scan.log`), not a SoftAP tool, and does not drive the
  TE socket.
- Whether the production WLAN firmware accepts a `CsrWifiNmeApStartReq` (AP-role start) from either
  host path is runtime behavior that static analysis cannot settle [GAP]. What is settled: the
  firmware serves the AP-related MIB PSIDs and the iwpriv gate is the only proven blocker.

## Q4 — minimal next actions, ordered by disruption

### (a) One-byte module patch + normal reboot + stock iwpriv sequence  ← recommended

No BT kill, no firmware reload, no kenpro; proc_tel/hydra come back stock on a normal boot.

1. Verify the target: `sha256sum /lib/modules/denso/unifi_sdio.ko` must be
   `588a9fe31519ca41bb481a871ed90b71350569c4c1559e24ad0650d0ff89eafb`. Do not patch any other build.
2. Back up to persistent storage: `cp /lib/modules/denso/unifi_sdio.ko /data/unifi_sdio.ko.orig`.
3. **Patch A — correct the offset read:** file offset **0x45DC5: `00` → `02`**
   (`44 0f b7 00` → `44 0f b7 02` = `movzx r8d, word [rdx]`).
   Expected patched sha256: **`320fb1bbbfd0d07173440a3275a13fba5eff66e3d68c8885f23dadf4bab31079`**.
4. Reboot normally. Then the existing validated sequence:
   ```
   iwpriv eth_wifi AP_SET_CFG "ASCII_CMD=AP_CFG,SSID=<SSID>,SEC=wpa2-psk,KEY=<HEXKEY>,CHANNEL=6,PREAMBLE=0,MAX_SCB=2,END"
   iwpriv eth_wifi AP_BSS_START
   ```
   AP_BSS_START is required: sapconfig's built-in auto-start only fires in VIF mode 3/6 and
   eth_wifi idles in mode 0. `iwprivsapstart` (.text 0x44322) is gate-free: `sme_ap_stop` +
   `sme_ap_start` with the stored config.
5. Expected success signature in dmesg: `iwprivsapconfig: htcap:… basiccap:…` then
   `iwprivsapstart` with no "MIB Error". Then dhcpd/iptables per risk5 §4.
6. Rollback: copy the backup back, reboot.

Patch A is fail-safe under every firmware behavior: if the response ever lacked entry 2,
validate #2 now reads past the first entry, mismatches, and returns −EIO **before any MIB SET is
sent to the chip**. It also preserves validation for the nine other call sites (all pass offset 0;
`data+0 == data`, verified at .text 0x45ed1/0x460bc/0x46323/0x46633/0x46930/0x46c4a/0x46e20/0x47039
— each `xor edx,edx` immediately before the call).

Alternative **Patch B (not preferred):** force-pass the second validation at the call site —
file offset **0x4877D: `74` → `EB`** (`je +0x3e` → `jmp`), patched sha256
`36a3db5c2bd53f211de26c8ab076e327c59dc368e27c1da1ce65b26d21c355ba`. Same downstream path, but if
the response were malformed the subsequent decode would feed garbage basiccap into the MIB SET that
follows. Use only if Patch A is rejected for policy reasons.

### (b) csr_wifi_application Test-Engine route (no binary edit, more engineering)

`csr_wifi_application --wifi-on --wifi-te --wifi-te-sock 9000 &`, then drive the WFA TE socket
(ApConfigCommit → ApSetSecurity → StartAp) from a small client that must be written — the protocol
is the CSR sigma-style TE protocol; nothing on the unit speaks it today. Bypasses validate_mibs
entirely, coexists passively (live-verified), but is a protocol reimplementation effort and shares
the same runtime unknown (firmware AP-role acceptance).

### (c) kenpro firmware reload — confirmed unnecessary for this gate

The validate failure is in the driver, not the firmware personality, so the
kill-proc_tel / hydra reload / test-firmware sequence cannot fix it. Keep it only as the fallback
diagnostic if, after (a) or (b), the AP-start signal itself is refused at runtime
("AP Config failed" / "AP START failed" / a `CsrWifiNmeApStartCfm` error) — that outcome, not the
current one, would indicate a firmware-personality limitation, at the structural cost of BT.

## Q5 — predictions vs. the live option-1 results

All four live observations match what the binary predicts:

1. `csr_wifi_application --wifi-on` passive (no disruption, no AP) — predicted: without TE socket
   commands it takes no AP action; its UDI attach does not disturb the production stack.
2. AP_SET_CFG fails identically with the app running — predicted: the gate is inside the kernel
   iwpriv handler; no userspace process can satisfy or bypass it from outside that handler.
3. `iwprivswifioff/on` rejected — not compiled out: the handlers exist but are gated by the
   `disable_wifi_onoff_API` module parameter (.text 0x4415d; modinfo
   "Disables Wifi ON/OFF through SME API if this variable is set, (default = 0)"). The unit's
   running instance has it =1; the exact setter is not in the captured extract (not
   `/etc/modprobe.d/options.conf`) [minor GAP], but it is a module-parameter setting, not a build
   removal.
4. "unifi_giwrate: not permitted in Mode 0" — the driver-side VIF mode byte (`dev+0x8b0 == 0`
   NONE) of the idle eth_wifi interface; unrelated to firmware personality and not on the
   sapconfig failure path.

## Patch-analysis addendum (per user direction)

1. **Patch-site choice.** (a) Making `validate_mibs` always return 0 (e.g. `mov eax,0; ret` at
   .text 0x45d16) is the worst option: it weakens all ten call sites and deletes the ENODATA guard.
   (b) Force-passing the sapconfig call-site branch (Patch B, 0x4877D) is narrow but skips a real
   sanity check. (c) **Correcting the offset read (Patch A, 0x45DC5) is the right fix**:
   validate_mibs is a pure check that populates nothing (the decodes run separately, after
   validation), and with offset 0 callers unaffected it changes exactly one comparison. Forcing
   success without the data is not needed here — the data is present and decoded either way.
2. **Downstream of the gate.** On pass, sapconfig decodes entry 2 (basiccap, 5 B → `priv+0x8ba`),
   copies htcap (8 B → `priv+0x8ab`), logs "htcap:… basiccap:…", then `sme_ap_config`
   (.text 0x42f4f) builds a MIB SET — PSIDs 0x80a4, 0x80b1/0x80b2, 0x80a1, 0x80a5, 0x80ad
   (MAX_SCB), 0x803a (channel/width), **0x8023 htcap write-back** (7 B, 40 MHz bits adjusted),
   0x80a2, 0x80a3, **0x8021 basiccap write-back** (5 B, preamble bit adjusted), 0xc000–0xc004,
   0x809d — and sends it via `sme_mgt_mib_set`; then, only in VIF mode 3/6, `sme_ap_start`
   (signal 0x426 → `CsrWifiNmeApStartCfm`). These are read-modify-writes of values the firmware
   itself just served — symmetric, not a protocol-version mismatch. The 8023-vs-8021 line was never
   a firmware refusal. The only step whose runtime acceptance is unverifiable statically is the
   AP-role start confirm.
3. **Module integrity.** vermagic `4.9.52-i915-gvt_qnx-gbee1507 SMP preempt mod_unload
   modversions` matches the running kernel string exactly. `__versions` exists (CONFIG_MODVERSIONS)
   but its CRCs cover imported kernel symbols — editing the module's own `.text` does not touch
   them. No appended module signature (`~Module signature appended~` absent; file size 0xDF228);
   the unsigned stock module loads today, so the kernel does not enforce signatures. `depends=
   sdio,hydra_core,hydra_sdio,oska` unchanged. A one-byte `.text` edit cannot invalidate anything
   at load time.
4. Q1–Q5 scope preserved above; Ghidra/decompiler tooling was sanctioned but not needed — the
   relevant functions are small and the capstone disassembly is unambiguous at the byte level.

## Evidence index

| Claim | Artifact / location |
|---|---|
| validate_mibs defect | unifi_sdio.ko .text 0x45d5e (`44 0f b7 00`, file 0x45DC2), .text 0x45d37–0x45d3d |
| Failing call site | .text 0x48712 (`mov edi,0x8021; movzx edx,al` 0x48703–0x4870c); error branch 0x4871b |
| Format strings | file 0x649DE/0x64A10 (.rodata.str1.1:0x19046/0x1907a); "validation failed" .rodata.str1.1:0x1a39b |
| MIB GET signal/status | sme_mgt_mib_get .text 0x43484; signal 0x404 at 0x435c4; convert_sme_error .text 0x27714 |
| Encode order 0x8023→0x8021 | .text 0x48605 (`mov esi,0x8023`), 0x48628 (`mov esi,0x8021`) |
| All other validate callers pass offset 0 | .text 0x45ed1, 0x460bc, 0x46323, 0x46633, 0x46930, 0x46c4a, 0x46e20, 0x47039 (`xor edx,edx`) |
| kenpro_mode references only in probe/free | .text 0x3b5df (csrWifiHipSdioInserted), 0x3b507 (halPrivFree); .rodata 0xf78 |
| VIF mode gates | unifi_giwrate .text 0x4623a; sapconfig auto-start .text 0x4887c (`cmp al,3`/`cmp al,6`) |
| iwpriv command table | .rodata 0x1ed0/0x1ee8/0x1f00: 0x8bea "AP_SET_CFG", 0x8bec "AP_BSS_START", 0x8bee "AP_BSS_STOP" |
| Patch hashes | orig 588a9fe3…eafb; A (0x45DC5 00→02) 320fb1bb…1079; B (0x4877D 74→EB) 36a3db5c…55ba |
| vermagic / no signature | .modinfo "4.9.52-i915-gvt_qnx-gbee1507 SMP preempt mod_unload modversions"; sig magic absent |
| TE AP API | csr_wifi_application dynsyms CsrWifiTeWfaStartAp, ApConfigCommit, CsrWifiNmeApStart*; usage 0x28b8f2 |
| Driver NME AP handlers | .rodata 0x1620 "CsrWifiNmeApStartCfmHandler", 0x15e0 "CsrWifiNmeApConfigSetCfmHandler"; sme_ap_start signal 0x426 at .text 0x42e82 |
| Digests | csr_wifi_application 6beefa8a…; kns_wifi 8e2d43d5…; config1 d61361d6…; config2 a9ce870b…; patch 2a2c51c0… |
| Analysis tooling | `emulation/experiments/wireless-carplay/sapconfig_mib_disasm.py` (new, additive, read-only) |
