# firmware-ap-enable — desk analysis: routes to a working SoftAP on the production GR86 head unit

Unit: gr-mrb-64, US 2023 GR86, TG1CMM160-980 A14 image. Basis: desk/binary analysis only; no
hardware was touched by this session. All binaries treated as untrusted data. Tags: [V] verified
against binary/live evidence, [I] inferred, [GAP] unknown.

## Summary answer

**The AP-role refusal is a firmware-table gate, and there are three live routes past it — the
cheapest was invisible until this session: the production driver exposes generic MIB GET/SET
ioctls (`UNIFI_GET_MIB` = 0xc0087503, `UNIFI_SET_MIB` = 0x40087504) on `/dev/unifi0` with no
PSID allowlist and no validate_mibs gate [V].** The firmware's own role-capability table,
PSID 0x8042 `SupportedModeCombinations`, is not marked read-only in the SME's PSID descriptor
(byte2 = 0x03, no 0x80 flag, unlike the Version* family at 0x81/0x83) [V], so a MIB SET of an
AP-capable combination value followed by `AP_BSS_START` is the first thing to try on-car.

Key findings behind the ordered plan (Q8):

1. **PSID name→number table recovered in full** — 190 PSIDs decoded from 16-byte constant
   structures exported by `csr_wifi_application`; anchors validate (BasicCapabilities = 0x8021,
   HtCapabilities = 0x8023 exactly as the driver's sapconfig path uses). `SupportedModeCombinations
   = 0x8042`, the full Ap* config family (0x80a1–0x80b2, 0x809d, 0xc000–0xc004), Version*
   (0x804d–0x8055), CoexInfoHasBtDevice = 0x806a [V].
2. **sta.xbv replacement is a dead end** — the driver's entire firmware-download machinery is
   unreachable code in this build: `unifi_download` is a 13-byte stub, `unifi_fw_read_start` /
   `unifi_fw_read*` have zero callers in any section (incl. `.init.text`), and
   `CsrWifiHipRawSdioFirmwareDownload` is a "Not implemented" stub that also kills the driver's
   `unifi_putest_dl_fw*` ioctls [V]. Nothing ever calls `request_firmware("unifi-sdio-0/sta.xbv")`.
3. **The real firmware-patch vector is the hcf file the chip asks for by name at boot.**
   hydra_core runs an ISP FILE server (`hydra_file_server_thread`) that streams
   `CSR_XXXXXXXX_subsys%d_config%d.hcf` and `CSR_XXXXXXXX_subsys%d_patch%d_fw%08X.hcf` to the
   chip's on-ROM firmware supervisor [V]. Only the BT-side patch ships today
   (`subsys1_patch0_fw00002C39.hcf`, 548 B). A correctly named WLAN patch
   (`subsys3_patch0_fw<NME-ROM-build>.hcf`) dropped into `/lib/firmware` would be requested and
   applied by the same mechanism [V for the mechanism; GAP for the exact NME build number and the
   record-format details, both recoverable via the ptest readback in step R2].
4. **The production-test (ptest) shadow-RAM image is on the unit and is a full alternate
   personality**, embedded byte-for-byte in `csr_wifi_application` (offset 0x362640) alongside a
   full-image form (0x375bc0) and two *softmac* shadow-RAM images (1854/1855, v7_rel, ~400 KB
   each). It is installed into the chip's RAM by PTDL memory-write records and started via a PT
   command — volatile, gone on reset, and the download re-initialises the combo chip (BT dies for
   the duration) [V].
5. **The AP-role gate lives at role-start, not at config**: the production firmware accepted the
   full AP config MIB SET from sapconfig live, then refused `ApStartReq` with status 6
   (NOT_SUPPORTED) after judging the config [V — live]. The SME (both the in-driver copy and
   `csr_wifi_application`'s) validates new interface roles against the firmware-served 0x8042
   table (`CsrWifiSmeCheckSupportedModeRestrictions` → `CsrWifiPrivateIsModeCombinationValid`)
   [V]. If 0x8042 is firmware-writable, the refusal is **config-gated and host-fixable in RAM**;
   if not, it is **code-personality** and the fix is the hcf patch (R2) or shadow-RAM replacement
   (R3). The 0x8042 GET/SET test settles which, in one SSH session, with zero boot changes.

**Recommended order** (likelihood × speed ÷ risk; BT preservation weighted per the CarPlay goal):
**R1** MIB 0x8042 probe/set via the new ioctls (hours, zero risk, BT untouched) →
**R1b** if station-only and settable: boot-time MIB SET + existing AP chain, packaged as a
systemd unit → **R4** TE/AP-VIF hypothesis test via csr_wifi_application full control (one
evening, BT down during test) → **R2** hcf patch authoring against the NME ROM (the durable,
package-native firmware route the user prefers; needs one ptest readback session) →
**R3** shadow-RAM full replacement (fallback if hcf format resists; volatile, BT-hostile).

---

## Q1 — PSID number mapping [V]

### Method

`csr_wifi_application` (ET_EXEC x86-64, 7 560 dynsyms) exports 190 `CsrWifi*Psid*` STT_OBJECT
symbols, each a **16-byte constant descriptor**. Decoded layout, validated against
`CsrWifiSmeMib2EncodeDefinedPsid` (va 0x50c6a3, file 0x10c6a3, 373 B):

```
+0  u16  psid number
+2  u8   bit7: read-only/status flag; bits[5:4]: array dims; bits[3:0]: data type
         (0 = u8, 1 = u32 unsigned, 2 = s32 signed, 3 = octet string)
+3  u8   applicability class (0x00 general, 0x01 STA-family, 0x04 AP/P2P-family, 0x10 per-AC)
+4  u32  element/array metadata (0 for scalars; 0x401/0x301 for dim-1 arrays)
+8  u32  min (value or length; signed for type 2)
+12 u32  max
```

Validation of the field assignments, from the encode function: `movzx eax, word [rax+2];
sar eax,4; and eax,3` (dims), `and eax,0xf` (type) at 0x50c6f8–0x50c715; the value is range-
checked against `dword [psid+8]` (min) and `dword [psid+0xc]` (max) at 0x50c74d/0x50c763
(unsigned, `jb`/`jbe`), signed (`jl`/`jle`) for type 2, byte for type 0, length for type 3
(0x50c73e–0x50c7f7), then `CsrWifiMibEncode` (0x48df75) emits the varbind.

Anchor validation (exact match to the driver's sapconfig constants):

| Symbol | bytes 0–1 (LE) | PSID | expected |
|---|---|---|---|
| CsrWifiSmePsidBasicCapabilities (va 0x694bd0, file 0x294bd0) | `21 80` | **0x8021** | 0x8021 ✓ |
| CsrWifiSmePsidHtCapabilities (va 0x694bf0, file 0x294bf0) | `23 80` | **0x8023** | 0x8023 ✓ |

Cross-validation against the live-proven sapconfig MIB SET list (report 1, addendum): its PSIDs
0x80a1/0x80a2/0x80a3/0x80a4/0x80a5/0x80ad/0x80b1/0x80b2/0x803a/0x809d/0xc000–0xc004 map
one-to-one onto ApBeaconPeriodTu/ApCtsProtection/WmmEnabled/ApPhySupportedBitmap/ApDtimPeriod/
ApMaxConnections/ApSupportedRatesCount/ApSupportedRates/BeaconingChannelInfo/ApWpsEnable/
NmePsidApGroupkeyTimeout/ApStrictGtkRekey/ApGmkTimeout/NmePsidResponseTimeout/NmePsidRetransLimit
— every one an AP-class PSID. The firmware accepted this SET live [V], which already proved the
AP config family exists in the production MIB store.

### The requested name→number table (full 190-row table: `evidence/psid_table.txt`)

| PSID | Symbol | type | class | min | max |
|---|---|---|---|---|---|
| **0x8042** | CsrWifiSmePsidSupportedModeCombinations | 3 (octet str) | 0x01 | 0 | 0x2803 |
| 0x80ad | CsrWifiSmePsidApMaxConnections | u32 | 0x04 | 1 | 8 |
| 0x80a1 | CsrWifiSmePsidApBeaconPeriodTu | u32 | 0x04 | 1 | 0xffff |
| 0x80a4 | CsrWifiSmePsidApPhySupportedBitmap | u32 | 0x04 | 1 | 0xf |
| 0x806a | CsrWifiSmePsidCoexInfoHasBtDevice | u8 (0x80: status) | 0x00 | 0 | 1 |
| 0x804f | CsrWifiSmePsidVersionFirmwareBuild | u32 (0x81: status) | 0x00 | 0 | 0xffffffff |
| 0x8050 | CsrWifiSmePsidVersionFirmwarePatch | u32 (0x81) | 0x00 | 0 | 0xffffffff |
| 0x804d | CsrWifiSmePsidVersionChipId | u32 (0x81) | 0x00 | 0 | 0xffffffff |
| 0x8023 | CsrWifiSmePsidHtCapabilities | octet str (anchor) | 0x00 | 6 | 8 |
| 0x8021 | CsrWifiSmePsidBasicCapabilities | octet str (anchor) | 0x00 | 5 | 5 |
| 0x804e | CsrWifiSmePsidVersionChipVersion | u32 (0x81) | 0x00 | 0xffffffff |
| 0x8052 | CsrWifiSmePsidVersionRouterBuild | octet str (0x83) | 0x00 | 0xff |
| 0x8054 | CsrWifiSmePsidVersionSmeBuild | octet str (0x83) | 0x00 | 6–14 |
| 0x801f | CsrWifiSmePsidEnableStrictRules | u32 dims=1 | 0x01 | 0xffffffff |
| 0x8000 | CsrWifiSmePsidMacAddress | octet str | 0x01 | 6 | 6 |

The Psid constants are reached through a registry array of `{PsidStruct*, u64 storageMeta}` pairs
at va 0x693b80–0x6948a0 (file 0x293b80+; SupportedModeCombinations entry at va 0x693c60:
ptr → 0x694d80, meta 0x7000000300). The meta u64 packs a storage offset (hi u32; 0x70 for SMC)
and flags (lo u32) — it is the SME's MIB-cache map, not the PSID number itself.

### 0x8042 value semantics (what "AP-capable" means on the wire)

Decoded from `CsrWifiPrivateIsModeCombinationMibEntryValid` (0x57758b),
`CsrWifiPrivateIsModeCombinationValid` (0x577711) and helpers 0x576ece/0x576f51/0x576fd2/
0x5770aa/0x57713d/0x577204:

```
byte[0]        = W1<<4 | W2        field widths in bytes, each ∈ {1,2,4}
byte[1 .. W1]  = bitmap1 (big-endian), 2 bits per interface type; highest set bit = group count G
byte[1+W1 .. +W2] = bitmap2 (big-endian), per-type 2-bit capability pairs
byte[1+W1+W2]  = maxSum<<4 | ?
byte[2+W1+W2]  = T<<4 | S          T ∈ {1,2,4} (total-instance cap), S = slot width in bits
then S-bit slots × G                per-slot instance-count masks
```

Validity rules enforced: lengths > 5; W1, W2, T ∈ {1,2,4}; G ≤ 7; sum of requested instance
counts per slot ≤ maxSum; the requested type's 2-bit capability pair must be present in bitmap2.
The SME calls this from `CsrWifiSmeCheckSupportedModeRestrictions` (0x4fcc46) with
`(interfaceType u16, isAp u8)`, OR-ing `1 << vifType` for each existing VIF and rejecting the add
when the firmware's cached 0x8042 value (SME mib cache at sme+0x98 → entry ptr/len at +0xc0+0x70/
+0x78) doesn't cover the combination. **The same table exists inside the NME firmware** — the
live status-6 refusal is the firmware's own evaluation [I, fully consistent with the evidence].

Interface-type enum [I — from CSR uli convention; no static table found, all uses are via
runtime-built dispatch tables]: station = 0, AP = 1, then P2P/IBSS variants. Live discriminator:
MIB-GET 0x8042 (R1) and decode with the rules above; the station-only production value will show
exactly which type bits are set, making the AP bit position self-evident.

---

## Q2 — reading the live PSID values: the generic MIB ioctls [V]

### The method (new this session): `UNIFI_GET_MIB` / `UNIFI_SET_MIB` on /dev/unifi0

`unifi_ioctl` (.text 0x29f29, 0xd96 B) is the `unlocked_ioctl` of the file_operations at
`.data:0x2000` (owner/read/write/poll/ioctl/open/release = __this_module/0x29131/0x29c70/
0x28aa9/0x29f29/0x28b11/0x2b2c1 via .rela.data), which `uf_create_device_nodes` (.text 0x2ae87)
installs on **both** `/dev/unifi%d` (minor 2i) and `/dev/unifiudi%d` (minor 2i+1) — so the
ioctls work on `/dev/unifi0`. Dispatch (cmd in ebx):

| ioctl | body | function |
|---|---|---|
| **0xc0087503** | 0x2a325 | **UNIFI_GET_MIB** → `sme_mgt_mib_get(priv, tag=0, &mib)` (call 0x2a3e8; `xor esi,esi` = tag 0) |
| **0x40087504** | 0x2a25c | **UNIFI_SET_MIB** → `sme_mgt_mib_set` (call 0x2a310) |
| 0xc0087505 | 0x2a498 | UNIFI_CFG sub-dispatch → unifi_cfg_power/power_save/power_supply/packet_filters/get_info/wmm_qos/addts/delts/strict_draft_n/`unifi_cfg_set_ap_config` (0x2a617) + CoexInfo ("UNIFI_CFG_PERIOD_TRAFFIC") |
| 0xc0087506 | 0x2a635 | UNIFI_PTEST sub-dispatch → `unifi_putest_start` (0x2a696), `unifi_putest_dl_fw` (0x2a6c5), `dl_fw_buff`, gp_read16, cmd52* — **all dead**: they bottom out in `CsrWifiHipRawSdioFirmwareDownload` = "Not implemented" stub (.text 0x3cb11) |
| 0x40047501/2 | 0x2a0db/0x2a142 | UNIFI_GET/SET_UDI_ENABLE |
| 0x40067514 | 0x2a767 | (unifi_cfg_get_info family) |
| 0xc0087530 | — | "UNIFI_SOFTMAC_CFG: Not supported in this build" |

**Userspace protocol** (decoded from the GET body, .text 0x2a325–0x2a48f):

```
in : u32 reqLen        @ arg+0     (length of MIB varbind request)
     u32 maxOut        @ arg+4     (caller buffer limit)
     u8  varbinds[]    @ arg+8     (CsrWifiMibEncodeGet list: [u16 psid][u16 len][val]…)
out: u32 resultLen     @ arg+0
     u8  results[]     @ arg+4     (note: +4, overlapping maxOut)
```

Flow: `_copy_from_user` len (0x2a34e) and limit (0x2a379), `__kmalloc(len, 0x24000c0)` (0x2a39c),
copy request (0x2a3af), `sme_mgt_mib_get` → firmware, then `_copy_to_user` resultLen @arg+0
(0x2a46c) and data @arg+4 (0x2a480). Rejects only on null/zero-length result
("UNIFI_GET_MIB: MIB Error!!! validation failed" 0x2a3ff) or overflow of maxOut (0x2a446) —
**no PSID allowlist, no validate_mibs**. SET body is the mirror via `sme_mgt_mib_set` (0x2a2c5–
0x2a325). SET_MIB input layout: u32 len @+0, u32 unused/out @+4, varbinds @+8.

**Tool spec** (deliverable R1; ~150 lines of C, x86-64 static, same toolchain as the repo's
shims): `open("/dev/unifi0", O_RDWR)`; build varbinds `\x42\x80\x00\x00` (0x8042),
`\x4f\x80\x00\x00` (0x804f build), `\x50\x80\x00\x00` (patch), `\x4d\x80\x00\x00` (chip id),
`\x21\x80\x00\x00`, `\x23\x80\x00\x00`; `ioctl(fd, 0xc0087503, buf)`; print hex. SET:
`ioctl(fd, 0x40087504, buf)` with encoded values. Multiple opens of /dev/unifi0 are supported
(`unifi_open` allocates per-open fh slots; proc_tel holding it open does not exclude us)
[V — driver design; contention behavior itself is I].

**Why the RouterCtrl path is not needed** (and why csr_wifi_application's control handshake
stalls): the app's own SME/NME stack must acquire the driver's UDI/control plumbing
(UNIFI_SET_UDI_ENABLE + the RouterCtrl client handshake over /dev/unifi0), which contends with
the production stack already bound to it (proc_tel holds UniFi control handles — the
`lsof | grep unifi0` busy-wait in kns_wifi1.sh exists precisely because of that binding
[V — script]). The ioctl path bypasses all of it: it goes straight into the driver's in-kernel
SME, which already owns a working firmware channel (proven live by iwpriv sapconfig's MIB
GET/SET). RouterCtrl *does* relay MIB-free messages from any userspace client (its handlers
validate nothing — e.g. `CsrWifiRouterCtrlInterfaceAddReqHandler` .text 0x26f9f forwards
`(tag, type, flags)` to `CsrWifiHipInterfaceAddReq` at 0x2701b; `VifAddReqHandler` 0x2721c the
same), but reaching those handlers requires the UDI client attach that stalls while the
production stack owns the chip [V for the driver half; I for the app's internal stall point].

---

## Q3 — verdict: table-gated; config-fixable in RAM **if** 0x8042 is firmware-writable [V/I/GAP]

Evidence, weighed:

1. **The firmware deliberates.** Live: default/open config → ApStartCfm status 4 (INVALID);
   valid wpa2-psk config → status 6 (NOT_SUPPORTED). The request is parsed, judged, refused
   [V — live, report 2 Q1/Q5].
2. **AP config is fully present and accepted.** The same firmware accepted the 14-PSID AP MIB
   SET from sapconfig [V — live]. So the AP *data model* is not compiled out; the refusal is at
   the *role grant*, exactly the layer SupportedModeCombinations exists to gate.
3. **The SME's own descriptor does not mark 0x8042 read-only** (byte2 = 0x03; the 0x80 status
   bit set on Version*/CoexInfo*/Current*/MfpStatus is absent) [V]. Class 0x01 (same as
   MacAddress, which the host *does* set at init). → plausibly settable [I].
4. **Counter-evidence to weight honestly**: capability tables like this are typically computed
   by the firmware at boot from build options; a MIB SET may be rejected (or accepted and
   ignored) [GAP — settled only by the live SET test, which is R1]. The ptest firmware exists
   precisely because CSR ships test personalities for certification; the production build's ROM
   may hard-code station-only [GAP].
5. **The htcap/basiccap MIB values** (the only capability blobs the firmware already served)
   carry no AP/station role bit: 0x8021 (5 B, fixed len) and 0x8023 (6–8 B) are 802.11 PHY
   capability IEs (preamble/spectrum bits; HT MCS/40 MHz fields) — decoded layout from
   `CsrWifiMibDecodeOctetString` (driver .text 0x12218) and the SME descriptors (min 5/6, max
   5/8). They say nothing about the AP role; the role table is 0x8042 [V].

**Verdict**: the refusal is a **role-table gate** (0x8042) or a **code personality gate**; the
two are distinguished by one live SET. There is no evidence of a third mechanism (no VIF-mode,
association, or second-interface precondition exists anywhere on the path [V, report 2 Q2–Q4]).

---

## Q4 — ptest XBV format analysis [V]

File: `ptest_unifi_93xx_a07_ptdl.xbv` (79 228 B, sha256 4F948F02…36C7) — **byte-identical to the
blob embedded at file offset 0x362640 inside csr_wifi_application** (verified: same sha256).

### Container

RIFF-style: `XBV1` + u32 total size (0x13574 = filesize−8 ✓), then chunks `[4cc][u32 len][data]`
(even-padded):

```
VERF (2 B)         = 00 00                     format version
LIST/INFO          ICMT "Generated using ../../mac/bin/xbv2patch.py  Converted from ptest.xbv"
                   ICOP "Copyright © 2016 Cambridge Silicon …" (UTF-16)
                   ICRO "2016-05-06 09:17:35"
LIST/PTCH (78 896 B)
  FWID (4 B)       = 0                         target firmware id (0 = any/unspecified)
  LIST/INFO        IBIN "1.8.3.9";  IBIS "2016-05-06 09:17 amberd03_ptest_shadow_gcc 1839
                        bfsw@camunxgrd271@2547603@v7_radio_dev"
                   ICMT "This is a Amber D03 Shadow RAM firmware image"
                   ICRO "2016-05-06 09:17:33"
  27 × PTDL        patch download records (0x10 … 0xfa0 B each; 78 212 B total payload)
```

**No signature or cryptographic checksum anywhere** — VERF + INFO + FWID + PTDL only [V].

### PTDL record (from `XbvChunkPtdl::Read` 0x5d5738 + ctor 0x5d5664)

```
u32 flags            (0 in all 27 records)            → this+0x30
u32 packedA          bits[11:0]  → field +0x34        record-class counter/length-class
                     bits[27:16] → field +0x36        sub-type (1, 3, 0x51 observed)
                     bits[31:28] → field +0x3d
u32 packedB          (b>>16) + ((b<<16) & 0xf0000)    → field +0x38 = target address
                     b>>8 (u8)                        → field +0x3c = address space/attrs
u16 data[(recLen−12)/2]                               code/data to write
```

Example (record 1 @0x320): header `00 00 00 00 | 08 00 01 00 | 01 04 80 f6`, data
`08 00 a2 72` → address field 0xf680, class counter 8, subtype 1 [V for field positions; I for
the exact unit semantics of +0x34/+0x36 — the consumers are the PT stream writers].

### What it is, and install semantics

It is a **complete firmware replacement for the chip's shadow RAM** ("Amber D03 Shadow RAM
firmware image", ptest build 1839, CL 2547603, v7_radio_dev) — not a delta against ROM. The
27 PTDL writes overlay the on-chip code/data RAM; nothing touches flash; **volatile — every
chip reset reverts to ROM** [V, from the image class and the absence of any flash programmer in
the path]. The full-image twin (mkxbv form, 78 690 B, `LIST/FW` + SLTP + 7 FWDL segment
records, embedded at 0x375bc0) carries VERS/VAND/VMEQ version-match metadata and the same IBIS
[V].

Delivery (from `CUniTestEnginePtestFw::DownloadFirmware` 0x5a4a08): ChipConnected →
`CSRC9xxxSetup` (0x5a7d06: PT register pokes at GenericPointers 0x1e870/0x1e85a/0x1ebe8 —
PMU/XAP control — plus xtal trim) → chunk walk (0x5a573a: VMEQ version check via SlTable, then
PTDL writes through the PT stream) → IBIS stored → ready-magic read-back (`PtReadVerify`
expects **0xfabc**, 0x5a4c4c) → `SetStartAddresses` (0x5a4e82) → start command 0x1000 with
args {0xa1, entry, 0, 0} via the command mailbox (RunCommand → PtWriteBlockVerify at
this+0xc0 + RunCommandNoWait, 0x5a4132) [V]. **Volatile RAM overlay, started in place.**

### Bonus images embedded in csr_wifi_application [V]

| file off | size | identity |
|---|---|---|
| 0x29d0e0 | 401 030 | patch XBV, `amberd03_core_softmac_shadow_sdio_gcc 1854` (2016-08-31, v7_rel) — symbol name `patches_A07_subsys2_patch0_fw0000063D_hcf` |
| 0x2fef80 | 403 444 | patch XBV, `amberd03_a09_core_softmac_shadow_sdio_gcc 1855` (2016-08-31, v7_rel) — symbol name `patches_A09_CSR_XXXXXXXX_subsys2_patch0_fw000006EA_hcf` |
| 0x362640 | 79 228 | = shipped ptest file (patch form) |
| 0x375bc0 | 78 690 | ptest 1839 full image (FWDL segments) |

The two ~400 KB images are **softmac shadow-RAM firmware for the WLAN subsystem (subsys2 patch
equivalents, fw 0x63D / 0x6EA)** — full alternate NME personalities from the release branch,
on the unit today, inside the app. (Caveat: the production driver says "UNIFI_SOFTMAC_CFG: Not
supported in this build" — a softmac firmware moves MLME duties into host code the driver may
not fully provide [I]; the ptest image, a same-family build of the running ROM line, is the
safer personality donor.)

---

## Q5 — ptest route feasibility [V/I]

### Transport and preconditions

- csr_wifi_application's ptest engine talks to the chip through the **PT (production-test)
  stream**: `CPtStreamRemote`/`pttrans_*` over `/dev/ptap` (strings at file 0x39bc48/0x3b1ba3;
  internal `hydra_ptap_write/close` client code) — the **same hydra pass-through device
  proc_tel uses for BT** [V]. `CSRC9xxxLoadPtestViaPtap` is a stub (0x5a889a, returns 0), so
  loading does not ride PTAP-data; but chip memory access (PtRead/Write) and command mailbox do
  use the ptap/hydra transport [V for stubs/strings; I for exact stream binding].
- **proc_tel must be stopped first** — both for /dev/ptap contention and because
  `CSRC9xxxSetup` + the download reset and re-init the whole combo chip (PMU writes, XAP stop/
  start) — the BT domain goes down with the WLAN one [V for the chip-wide reset mechanics; I
  for the exact handle conflict]. The factory kns flow does exactly this
  (kill proc_tel → GPIO434 reset → module reload → app) [V].
- **What survives**: nothing on-chip — the shadow RAM holds ptest until the next reset;
  reboot (or the kns GPIO reset + module reload) restores ROM. **proc_tel can be restarted
  after** only if the ptest image's BT domain still speaks the Synergy BT host protocol —
  the image is the WLAN-side production-test personality; its BT-domain behavior is [GAP]
  (kns_btout.cfg exists on the unit, suggesting the BT side has its own test mode [I]).
  For the CarPlay goal this route is therefore a **diagnostic**, not an endpoint [I].
- **TE command sequence** (app side, once ptest runs or with the ROM stack under app control):
  the WFA TE socket (default port 9000, `--wifi-te --wifi-te-sock`) serves the AP command
  family: `CsrWifiTeWfaApConfigCommitReqHandler` (0x65291a → MIB SET of EnableStrictRules/
  0x8021/0x8023 via signal 0x404, or direct ApStart when the TE role byte is 3),
  `CsrWifiTeWfaApSetSecurityReqHandler` (0x650cd9), `CsrWifiTeWfaStartAp` (0x6521c8 →
  `CsrWifiNmeApStartReq`, signal 0x426). Confirm format: type 0x8002 Cfm frames
  (e.g. 0x41e ApConfigCommitCfm) with a status pointer [V]. The socket protocol is the binary
  CSR TE framing driven by the message tables `CsrWifiTeWfaApMessages` (0x7ac160) /
  `CsrWifiTeClTeWfaApStateHandlers` (0x7a6dc0); a client tool must mirror the serializers in
  `CsrWifiTeSockHandler` (0x46b1e) — a defined work item, sized by those tables [V for the
  pieces; GAP for the byte-level spec until the table walk is done].

### Exact on-car sequence (diagnostic run — from the factory flow + this analysis)

```
kill $(pidof proc_tel)                 # BT down from here
echo 0 > /sys/class/gpio/gpio434/value # chip reset (kns order: config, modules, reset)
./select_config.sh
modprobe -r unifi_sdio
./hydra-synergy-reload-modules -p /dev/ttyS1 -b 921600
/usr/bin/unifi_sdio_load.sh            # modprobe unifi_sdio (kenpro bit from EXFM)
gpio434 1/0/1 pulse per kns_wifi1.sh
csr_wifi_application --wifi-ptest \
    --wifi-ptest-firmware /lib/firmware/ptest_unifi_93xx_a07_ptdl.xbv \
    --wifi-ptest-profile /lib/firmware/unitest_profile_CSRC9xxx_Cust_BGA.txt \
    --wifi-te --wifi-te-sock 9000
# expected: chip PT handshake, 27 PTDL writes, ready-magic 0xfabc, "firmware started";
# then TE client: ApConfigCommit → ApSetSecurity(wpa2) → StartAp
# success signature: new netdev registers ("unifi%d: Interface %d ready"), AP beacons on air
```

Rollback: `kill` the app, GPIO434 reset, `modprobe -r unifi_sdio` + reload via the kns script
tail, restart proc_tel (or key-cycle — nothing is written anywhere) [V — all steps from
kns_wifi1.sh / hydra-synergy-reload-modules, only the app's ptest flags added].

---

## Q6 — sta.xbv replacement route: **dead in this build** [V]

- The only requester is `CsrWifiFirmwarePatchAcquire` (.text 0x2eca1): `scnprintf("unifi-sdio-%d/%s",
  card_id, "sta.xbv")` → `request_firmware` → verbatim `CsrPmemAlloc` copy. **No header,
  version, or signature validation of any kind** (0x2ecfb–0x2ed69; failure just logs "Firmware
  file not available" at info level and proceeds with ROM).
- **But the entire consumer chain is unreachable code**: exhaustive relocation scan (all
  sections incl. `.rela.init.text`/`.rela.exit.text`/`.rela.data`) finds **zero** references to
  `unifi_fw_read_start` (0x3b17a — the sole caller of PatchAcquire), `unifi_fw_read` (0x3b322),
  `unifi_fw_read_stop`, `unifi_fw_open_buffer`, `unifi_fw_close_buffer`. `unifi_download`
  (0x559) is a 13-byte `return 0` stub. So dropping a file at
  `/lib/firmware/unifi-sdio-0/sta.xbv` changes nothing — it is never requested [V].
- The driver-side ptest download is equally dead: `CsrWifiHipRawSdioFirmwareDownload`
  (.text 0x3cb11) logs "Not implemented" and returns −1, killing `unifi_putest_dl_fw`
  (0x2e713) and `unifi_putest_dl_fw_buff` (0x2e8d4) (both otherwise accept an arbitrary buffer/
  filename with only a length check) [V].
- **Corrections to prior claims**: (a) lead B ("a file placed at /lib/firmware/sta.xbv WOULD be
  downloaded") is wrong for this build — wrong path *and* unreachable code. (b) Any plan relying
  on driver-mediated firmware replacement must first resurrect the download FSM (driver patch —
  possible but strictly harder than the hcf route, which needs no driver change).
- Where AP-capable NME images exist today, if a delivery channel is built: the three embedded
  shadow-RAM images in csr_wifi_application (Q4), the on-unit ptest file, and ROM readback +
  repack (Q7/R2). No other Denso/CSR automotive image in the project catalog carries CSRC9xxx
  NME firmware [V — catalog search this session].

---

## Q7 — hcf patch format and authoring [V/GAP]

### Who consumes hcf files

Not any host parser. hydra_core (sha256 FF56F660…42FE) only **opens and streams** them:
`hydra_file_server_thread` (.text 0xbf59) services on-chip ISP FILE requests;
`hydra_file_patch_open` (0x108e9) / `hydra_file_config_open` (0x10a08) build names via
`get_patch_file_name_by_index` (0x103a2) / `get_config_file_name_by_index` (0x101d2) from the
format families `CSR_%02X%01X%01X%04X_subsys%d_patch%d_fw%08X.hcf` (+15 wildcard-X variants for
don't-care chip-id nibbles) and plain `subsys%d_patch%d_fw%08X.hcf` / `subsys%d_config%d.hcf`
(.rodata.str1.1 0x3c70–0x42c0). **No module imports the open/read functions except hydra_core's
own file server** (import scan across all 16 denso .ko) — the **on-chip ROM firmware supervisor
parses and applies the records** [V]. Live: at 11.81 s the chip asked for
`CSR_4422666C_subsys3_config2.hcf` (100 B) during WLAN bring-up (dump dmesg_tail500) [V].

### The one shipped patch sample

`CSR_4422666C_subsys1_patch0_fw00002C39.hcf` (548 B, sha256 2A2C51C0…8986):

```
+0  u32  target ROM build = 0x00002C39  (matches filename fw00002C39)
+4  u16  0x0000
+6  …    patch record stream (XAP code blocks + patch-slot metadata), 542 B
```

The stream is **not** a host-side TLV (both u8/u8 and u16/u16 TLV walks overrun the file
[V — computed]); record semantics live in the on-chip frmsup. Repeated structures (e.g.
`18 0N 2b ff 0e ff 00 …` blocks at +0x2a/+0x35/+0x4a/+0x6a/+0x75/+0xd3/+0xeb/+0x14a/…) look
like patch-hook trampolines [I]; a trailer at +0x216 (`0e 00 a1 0c 04 00 01 00 03 00 07 00
04 00 01 00`) resembles a patch-id table [I].

### What authoring needs

1. **Which subsystem is 0x2C39 — correction to the earlier reports.** The 548 B patch is
   *subsys1*; WLAN boot requests *subsys3* config, and hydra host events call WLAN
   SUBSYSTEM_TYPE 0x2. So the shipped patch is the **BT-side** patch and 0x2C39 is the BT ROM
   build [I — strong circumstantial, from file namespaces]. **The NME (WLAN) ROM build is not
   established by any artifact** [GAP]: prior reports' "NME = 0x2C39" was an unsound inference.
   It is readable live as PSID 0x804f VersionFirmwareBuild via the R1 tool (or from the
   early-boot "Subsystem = WLAN : … FW ROM Ver = N" dmesg line; the dump's tail500 kept only
   Audio: ROM 187/patch 195).
2. **The record format**: derive from (a) the 548 B sample, (b) the NME ROM itself — readable
   via ptest `PtReadBlockVerify` (0x5a7454; the ptest toolkit has full chip-memory read/write
   + SPI access: CXapHelper/CCuratorHelper, Q5), and (c) the frmsup code inside that ROM that
   parses hcf (it requested the file; the parser is in the ROM image) [I]. An XAP5
   disassembler (Ghidra processor or small custom decoder) is the tooling step; sanctioned and
   not yet installed.
3. **The patch hook point**: the NME's ApStartReq handler that emits status 6. Locating it =
   find the ApStart dispatch in the ROM readback (signal 0x426 on the NME queue; wire layout in
   driver `CsrWifiNmeApStartReqSer` .text 0x2114d) and either override the status-6 branch or
   the mode-combination table pointer [I]. Alternatively the patch can simply *replace the ROM
   0x8042 default* if the table lives in patchable data [I].
4. **Delivery**: drop `CSR_4422666C_subsys3_patch0_fw<NMEbuild>.hcf` into `/lib/firmware`
   (matching the chip-id mask, likely the all-X wildcard form `CSR_XXXXXXXX_…`). The chip asks
   for `patch0`, then iterates `patch1…` while files exist (`get_patch_file_name_by_index`
   iterates an index) — so **adding a file needs no flash write, no driver change, and survives
   every boot**; rollback = delete the file [V for the naming/iteration mechanism; I for
   patch1-chaining — worth testing].

---

## Q8 — ordered execution plan

End goal per user direction: one ALLUPD-NAVI.pkg (two-group NAVIHVOS+NAVILRFS) delivering
wireless CarPlay + SSH on 5657 over both eth_debug (existing, must not regress) and the new AP.
Route preference: firmware patch/replacement over ptest over PS-only. Each route below names
its package-installable payload.

### R1 — MIB 0x8042 probe/set (hours; zero risk; BT untouched) — DO FIRST

On-car via existing SSH (TCP 5657, eth_debug):

1. Build `mibtool` (x86-64 static) per Q2 spec. No unit changes.
2. `GET 0x804f/0x8050/0x804d/0x804e/0x8054` → record the **NME ROM build** (needed for R2's
   hcf filename) and chip ids. Expected: dmesg-silent, immediate return; cross-check 0x804f
   against 0x2C39 to resolve the subsystem attribution (Q7.1).
3. `GET 0x8042` → decode per Q1 semantics. Read out exactly which type bits the production
   table grants. Also `GET 0x8021/0x8023` (sanity — must match the sapconfig values).
4. `SET 0x8042` = the read value with the AP type bit added (per Q1 encoding) →
   `iwpriv eth_wifi AP_BSS_START` (config already MIB-SET by sapconfig).
   - AP starts → **config-gated; done**: goto R1b.
   - SET rejected or ignored / still status 6 → personality; goto R4.
5. Rollback: nothing written; MIB values are RAM-only and revert at next wifi-on [V].

**Package payload if it works**: `/usr/sbin/mibtool` + a systemd unit (After unifi ready) that
runs `mibtool set 0x8042 <blob>` before the AP chain. Plus the R-common payload below.

### R1b — productionize the RAM-only config route

`gr86-ap-mode.service`: mibtool SET → existing `AP_SET_CFG` (SSID GR86-CarPlay, wpa2-psk) →
`AP_BSS_START` → `ifconfig eth_wifi 10.0.0.1/24` → dhcpd (`/etc/hostapd/cplay-dhcpd.conf`
stock) → the four scoped iptables rules from risk5 §4 → start `gr86_ap_answerer` with the AP
profile. SSH: sshd already binds the 5657 listener; extend the gr86-ssh-firewall re-apply loop
to also ACCEPT on the AP interface (its current eth_debug rule stays byte-identical). BT
coexistence: **full preservation** — proc_tel/hydra never touched; Unity-3e+ PTA knobs
(CoexInfo PSIDs incl. 0x806a HasBtDevice, UNIFI_CFG_PERIOD_TRAFFIC) remain available if A2DP
degrades (risk5 §2/§4) [V].

### R4 — AP-type-interface hypothesis test (one evening; BT down during test)

Purpose: settle whether the refusal keys on the *station* VIF type even when the table would
allow AP (personality vs. interface-type). Using R1's GET first makes this sharply
interpretable.

```
kill proc_tel; csr_wifi_application --wifi-on --wifi-te --wifi-te-sock 9000
# app SME takes control (no production stack now) → TE client (to be written per Q5):
#   add AP-type interface (RouterCtrl InterfaceAdd type=AP [I: type value — confirm from
#   0x8042 bitmap or try 1]) → ApConfigCommit → ApSetSecurity → StartAp
```

Outcomes: AP starts on AP-VIF → table/type gate, and R1's SET (or a host-side AP-VIF flow)
suffices — go back to R1b variant. Status 6 even on AP-VIF → hard personality → R2. BT:
proc_tel dead for the session; restart after (app exits cleanly; key-cycle fallback) [V for
mechanics; I for type enum].

### R2 — hcf patch authoring (the durable firmware route; days; one BT-down session for readback)

1. **Readback session** (BT down): ptest start per Q5, then `PtReadBlockVerify`-class reads of
   the WLAN subsystem ROM (the ptest toolkit's CPtStream covers full chip memory + SPI
   [V]); dump NME ROM + its MIB defaults. Also grab the boot dmesg "Subsystem =" lines on the
   next stock boot for the version table.
2. **Desk (no hardware)**: XAP5 disassembly (Ghidra into local-data/tools — sanctioned);
   locate the ApStartReq (signal 0x426) handler and the status-6 site; locate the ROM 0x8042
   table/default and the frmsup hcf parser (it must exist in-ROM; use the 548 B sample as the
   format Rosetta Stone).
3. **Author** `CSR_4422666C_subsys3_patch0_fw<build-from-R1>.hcf`: minimal patch that (a)
   rewrites the 0x8042 default to include AP, or (b) patches the refusal branch to accept.
4. **Test**: file into `/lib/firmware`, cold boot, watch hydra file-server serve it
   ("firmware request file: …patch0…" in dmesg), then R1b's chain. Rollback: delete file,
   reboot [V for serving mechanics; I for format until (2)].

**Package payload**: the .hcf file in the NAVILRFS `/lib/firmware` + R1b's service chain.
This is the most package-native option: the unit's stock boot *asks* for the file by name.

### R3 — shadow-RAM full replacement (fallback; volatile; BT-hostile)

If hcf authoring stalls but the ptest image proves AP-capable (R4/R2 readback shows its 0x8042
grants AP): deliver the ptest (or a trimmed derivative) via csr_wifi_application at boot with
proc_tel kept down, then TE-StartAp. Costs BT permanently → breaks the iAP2 handoff unless the
ptest BT domain still serves proc_tel [GAP]. Not recommended except as proof; listed for
completeness [I].

### BT coexistence summary per route

| route | BT impact | CarPlay-compatible? |
|---|---|---|
| R1/R1b | none — production stack untouched | yes — use Unity-3e+/CoexInfo knobs if A2DP degrades (risk5) |
| R4 | down during the test session only | diagnostic |
| R2 | none after authoring (readback session is BT-down) | yes |
| R3 | down permanently (likely) | no (unless ptest BT domain cooperates [GAP]) |

### Cross-cutting notes for the package builder

- Keep the existing SSH payload byte-identical (5657 key-only + firewall re-apply); AP adds
  only an interface-scoped ACCEPT for the AP netdev inserted by the same loop.
- All 19 NAVIHVOS entries stay stock; signed bzImage/linux.config untouched; HASHLISTEX CRC-32
  reproduced. All payload above is NAVILRFS rootfs files + systemd units — no kernel/module
  changes required on the R1/R1b/R2 paths (driver already patched for Patch A in the field;
  that byte is outside every function re-analyzed here).
- `gr86_cp_ident_shim` drop-in, `carplay.cfg` vocoderInfo, and `gr86_ap_answerer` integrate
  unchanged once the AP interface exists.

---

## Evidence index

| Claim | Artifact / location |
|---|---|
| Psid descriptor layout + encode semantics | csr_wifi_application `CsrWifiSmeMib2EncodeDefinedPsid` va 0x50c6a3/file 0x10c6a3 (disasm this session); 190 descriptors decoded in `evidence/psid_table.txt` |
| Anchors 0x8021/0x8023 | descriptor bytes at file 0x294bd0/0x294bf0 |
| 0x8042 = SupportedModeCombinations; class 0x01, not read-only | descriptor file 0x294d80; registry entry file 0x293c60 |
| 0x8042 value grammar | CsrWifiPrivateIsModeCombination(MibEntry)Valid 0x577711/0x57758b + helpers 0x576ece–0x57743c; consumer CsrWifiSmeCheckSupportedModeRestrictions 0x4fcc46 |
| UNIFI_GET_MIB/SET_MIB ioctls + buffer protocol | unifi_sdio.ko `unifi_ioctl` .text 0x29f29; GET body 0x2a325 (sme_mgt_mib_get @0x2a3e8, tag 0 @0x2a3e3); SET body 0x2a25c (call @0x2a310); fops .data:0x2000 (+0x2048); device nodes uf_create_device_nodes 0x2ae87 ("unifi%d" 0x2aefd, "unifiudi%d" 0x2afa5) |
| RouterCtrl relays arbitrary InterfaceAdd/VifAdd | CsrWifiRouterCtrlInterfaceAddReqHandler .text 0x26f9f (→CsrWifiHipInterfaceAddReq 0x2701b); VifAddReqHandler 0x2721c (→CsrWifiHipVifAddReq 0x2728e) |
| sta.xbv path dead | PatchAcquire .text 0x2eca1 (request_firmware @0x2ed29, no validation); zero-relocation scan for unifi_fw_read* across all sections (this session); unifi_download stub 0x559; RawSdio stub 0x3cb11 ("Not implemented" .rodata.str1.1:0x15ad2) |
| ptest ioctls dead | unifi_putest_dl_fw 0x2e713 / dl_fw_buff 0x2e8d4 → RawSdio stub; dispatch from unifi_ioctl 0x2a6c5/0x2a696 |
| XBV1 container + PTDL layout | chunk walk (this session, `evidence/csrapp*.txt`); XbvChunkPtdl::Read 0x5d5738; ctor 0x5d5664; FWDL/Sltp/Vmeq/Fwid Reads 0x5d53f6/0x5d5546/0x5d588c/0x5d55f2 |
| ptest image identity + byte-identity | IBIS/ICMT strings (this session); sha256 4F948F02…36C7 both standalone and embedded @0x362640 |
| Install semantics | DownloadFirmware 0x5a4a08; CSRC9xxxSetup 0x5a7d06 (GenericPointers 0x1e870/0x1e85a/0x1ebe8); ready magic 0xfabc @0x5a4c4c; start cmd 0x1000 args {0xa1,…} @0x5a4d8e; RunCommand 0x5a4132; volatile (shadow RAM) |
| Embedded alternate images | XBV @0x29d0e0/0x2fef80 (softmac 1854/1855, IBIS strings; symbols `patches_A07…63D_hcf`/`patches_A09…6EA_hcf` va 0x69d0e0/0x6fef80); @0x375bc0 full ptest (FWDL) |
| TE AP API + socket | dynsyms CsrWifiTeWfaApConfigCommitReqHandler 0x65291a / ApSetSecurity 0x650cd9 / StartAp 0x6521c8 / ApMessages table 0x7ac160; ApConfigCommit MIB SET (0x801f,0x8021,0x8023) @0x652a53–0x652a89; usage text file 0x28b8f0–0x28bff8 |
| hcf serving mechanism | hydra_core.ko hydra_file_server_thread .text 0xbf59; hydra_file_patch_open 0x108e9 / config_open 0x10a08 / read 0x10aee; name formats .rodata.str1.1 0x3a00–0x42c0; get_(patch|config)_file_name_by_index 0x103a2/0x101d2; sole-consumer proof via import scan of all denso modules |
| hcf sample header | bytes +0..5 = `39 2c 00 00 00 00` (fw 0x2C39) [V]; record stream un-TLV-able [V — computed] |
| Subsystem naming / live requests | dump dmesg_tail500.txt 11.81 s "firmware request file: CSR_4422666C_subsys3_config2.hcf"; "Subsystem = Audio … FW ROM Ver = 187"; SUBSYSTEM_TYPE_WLAN = 0x2 host events |
| Digests | unifi_sdio.ko 588A9FE3…EAFB; csr_wifi_application 6BEEFA8A…1139; ptest xbv 4F948F02…36C7; patch hcf 2A2C51C0…8986; hydra_core.ko FF56F660…42FE; hydra-synergy-reload-modules F8A091B7…2A83 |
| New tooling (additive, read-only) | emulation/experiments/wireless-carplay/{psid_map.py CC60C704…1716, psid_table.py C3698218…7AAC, csrapp_analyze.py B74FAC4B…E420, csrapp_disasm.py CA8FC350…1A6B, csrapp_disasm2.py C47C6514…B47C, hydra_hcf_analyze.py 5D210EA1…6415, hydra_parser_analyze.py 7F7B53B7…0E99}; evidence: .agents/tasks/firmware-ap-enable/evidence/ |

## Remaining GAPs (explicit)

1. NME (WLAN) ROM build number — read live via R1 (0x804f) or early-boot "Subsystem = WLAN"
   dmesg line.
2. Whether the firmware honors MIB SET of 0x8042 — the R1 live test.
3. Interface-type enum value for AP — resolves from the R1 0x8042 decode, or trial during R4.
4. hcf record-stream semantics — from NME ROM readback + the 548 B sample (R2 step 2).
5. Ptest image's BT-domain protocol compatibility with proc_tel — only matters for R3.
6. TE socket byte-level framing — walk `CsrWifiTeWfaApMessages` (0x7ac160) and
   `CsrWifiTeSockHandler` (0x46b1e) when the R4 client is built.
