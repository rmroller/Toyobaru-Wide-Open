# r2-hcf-patch-authoring — R2 delivery format: hcf/XBV patch authoring for the GR86 WLAN AP role

Desk/binary analysis only; no hardware touched. All binaries treated as untrusted data.
Tags: [V] verified against binary evidence, [I] inferred, [GAP] unknown. Primary inputs:
`firmware-ap-enable/report.md` (R1–R4 route analysis), the six extracted hcf samples,
csr_wifi_application (sha256 6BEEFA8A…), hydra_core.ko (FF56F660…42FE), unifi_sdio.ko
(588A9FE3…EAFB), the dump inventory (hu-dump-2026-12-20).

## Summary answer

**The R2 route is fully buildable offline.** The unit's WLAN patch file
`CSR_4422XXXX_subsys2_patch0_fw000006EA.hcf` (403,456 B, sha256 21A3FCB4…) is an XBV1
container holding the *complete* WLAN personality — the `amberd03_a09_core_softmac_shadow_sdio_gcc
1885` shadow-RAM image (203 PTDL memory-write records) [V]. The production station function
runs this image over the ROM; the file on disk **is** the code that refuses `ApStartReq`
[I, strong]. XBV has no signatures or checksums anywhere [V]. Read **and** write tooling is
built and validated: parse→re-emit→sha256 is byte-exact on all six XBV samples
(`wireless-carplay/xbv/xbv_tool.py`), all seven config files round-trip byte-exact
(`xbv/hcf_config.py`), and a from-scratch XBV1 patch file builds and round-trips
(`xbv/xbv_writer_proof.py`).

Three further results reshape the plan:

1. **The config files are a decoded TLV that already provisions SME MIB PSIDs (0x80xx) to
   the WLAN NME at boot** [V — the shipped `CSR_XXXXXXXX_subsys2_config2.hcf` contains
   Dot11CountryString 0x8003, 80211dTrustLevel 0x801c, OperatingClasses 0x8097,
   CurrentOperatingClasses 0x8098, ScanDiscardCloakedSsids 0x80cd, BandSupportedBitmap
   0x80e4]. That makes a **zero-patch candidate**: add one record
   `(0x8042, a1 08 11 03 0f f3 11 01 02 03)` to that file (Q4, route a′).
2. **A verified AP-capable `SupportedModeCombinations` (0x8042) value was constructed and
   proven against the production validator code under unicorn emulation**:
   `11 03 0f f3 11 01 02 03` accepts "add AP with STA present" in both contexts; the
   station-only twin `11 03 03 f1 11 01` reproduces the production refusal [V —
   `xbv/modecomb_emu.py` running csr_wifi_application's own
   `MibEntryValid`/`TypeContextValid`/`ModeCombinationValid`].
3. **No public XAP5 disassembler exists** (checked: no Ghidra SLEIGH module, no binutils
   xap-elf upstream, Frankenstein is ARM, polypyus needs an underlying disassembler).
   Ghidra installation would not decode XAP5, so it was not installed. The status-6 code
   location is therefore a [GAP] resolvable by the one on-car readback session (or a future
   decoder), and the minimal patch is specified so it does **not** depend on that location
   (routes a′/a, Q4).

Corrections to the brief's premises: the on-unit patch file is softmac build **1885**
(2017-12-08, CL 2913479), not the app's embedded 1855 twin — they differ at 335,198 bytes;
the embedded arrays are unreferenced unit-test data [V]. Subsystem map is settled:
subsys0 = chip/PMU, subsys1 = BT, **subsys2 = WLAN NME**, subsys3 = **Audio** (its patch
targets ROM build 0xBB=187, patch id 0xC3=195 — both confirmed by the boot dmesg line) [V].
The 0x8042 "descriptor hits" reported in the earlier PSID hunt resolve as **pointer values
in the image's data-init fixup table**, not PSID references [V].

---

## Q1 — FORMAT [V]

### XBV1 container (subsys2 patch, ptest image, all four app-embedded images)

```
'XBV1' u32 total_size (= filesize-8)
chunks: [4cc][u32 len][payload][pad to even]      (RIFF; LIST holds 4cc subtype + children)
```

Chunk semantics, verified against the `XbvChunk*::Read` disassembly in csr_wifi_application
(x86-64; evidence `app_xbv.txt`):

| chunk | payload | semantics |
|---|---|---|
| FAST | u16 | softmac images only (1854/1855/1885); absent from ptest. No reader class in app — tolerated by generic walk |
| VERF | u16 | format version (0) — `XbvChunkVerf::Read` 0x5d52e6 |
| FWID | u32 | target firmware id (0 in all samples) — `Fwid::Read` 0x5d55f2 |
| SLTP | u32 | GenericPointer of the SL table — `Sltp::Read` 0x5d5546 |
| VMEQ | u32+u16+u16 | version-match record — `Vmeq::Read` 0x5d588c; ptest value `(0x0401fd02, 0x00ff, 0x0044)` |
| FWDL | u32 dest + u16 data[] | full-image segment write — `Fwdl::Read` 0x5d53f6 |
| PTDL | 12 B hdr + u16 data[] | patch download record — `Ptdl::Read` 0x5d5738 |
| INFO | ICMT/ICOP/IBIN/IBIS (UTF-16LE), ICRO (ascii date) | build metadata |

**GenericPointer address model** [V, cross-validated]: `GP = space<<24 | offset20`. FWDL
dest is a raw GP. PTDL packs it scrambled:

```
PTDL: u32 flags (0 in all 212 observed records)
      u32 packedA = step_words<<16 | record_words,  record_words = (12 + data_bytes)/2
      u32 packedB = offset_lo16<<16 | space<<8 | offset_hi4
      u16 data[data_bytes/2]
```

Chained records advance `step_words = data_words − 1`, overlapping one word with the next
record [V — consecutive addresses step 2×step]. Cross-validation (ptest twins): PTDL
`(space 0x22, off 0x40, 164 B)` ≡ FWDL `GP 0x22000040, 162 B` (PTDL = FWDL + 2 bytes,
the chain word); all seven segments match, incl. spaces 0x10/0x11/0x21 [V]. The ptest
patch form ends with a space-0 8-byte record (apparent terminator; the 1885 patch has none
— optional [I]). PTDL `record_words`/`step_words` formulas reproduce all 212 records in
both files exactly [V].

**subsys2 patch chunk map** (403,456 B; full map `evidence/xbv_map_subsys2_patch_1885.txt`):
FAST(0), VERF(0), LIST/INFO (ICMT `Generated using ../../../mac/bin/mkpatch.py`, ICOP,
ICRO 2017-12-08), LIST/PTCH: FWID=0, nested LIST/INFO (IBIN `1885`, IBIS
`2017-12-08 12:09 amberd03_a09_core_softmac_shadow_sdio_gcc 1885 bfsw@camunxgrd213@2913479@v7_rel`,
ICMT `This is a Amber D03 Shadow RAM SDIO firmware image`), then **203 PTDL records**
into spaces 0x04 (1,980 B @0x1f680 — same SIF/register window the ptest record 1 writes),
0x10 (3,958 B), 0x11 (63,298 B), 0x20 (1,980 B), 0x21 (88 B), 0x22 (326,916 B contiguous
0x2fe–0x50001 — the main shadow RAM). Merged images: `evidence/` + `xbv/hcf_analyze.py`.

### Raw patch streams (subsys1 BT, subsys3 Audio) — contrast format

548 B BT (`CSR_4422666C_subsys1_patch0_fw00002C39.hcf`, 2A2C51C0…): `u32 rom_build
0x2C39`, `u16 0`, `u16 0x0110` (= the `0x01(subsys<<4|patchidx)` marker family also used
by config headers), then a record stream containing repeated ~12-byte hook blocks
`18 03 2b ff 0e ff 00 <u16 A: 0x18xx> <u16 B: 0x9exx/0xe2xx> 00` (≥15 instances —
patch-hook trampolines from ROM address A to patch code B [I]) and a trailer
`0e 00 a1 0c | 04 00 01 00 | 03 00 07 00 | 04 00 01 00` (patch-id table [I]).

172 B Audio (`CSR_4422XXXX_subsys3_patch0_fw000000BB.hcf`, 83C2E1B2…): `u32 rom_build
0xBB=187`, `u16 0`, `u16 0x0030`, **`u16 0x00C3 = 195` — the patch id reported by the boot
dmesg line `Subsystem = Audio : HW Ver = 8772 (0x2244): FW ROM Ver = 187 : FW patch Ver =
195`** [V — exact match], then XAP code blocks.

**Which format the frmsup accepts, per subsystem** [V from the samples themselves]:
configs are TLV everywhere; patches differ — subsys2 (WLAN) takes XBV1, subsys1/3
(BT/Audio) take the raw record stream. What determines it: the subsystem's own ROM frmsup
build (the WLAN NME frmsup implements the XBV/PTDL parser — the same record family the
ptest PT engine writes; BT/Audio frmsups use the legacy raw patch format).

### Who parses hcf on the host: nobody [V]

hydra_core.ko only opens and streams (`hydra_file_server_thread` 0xbf59,
`hydra_file_patch_open` 0x108e9, `hydra_file_config_open` 0x10a08 — disasm evidence
`hydra_disasm.txt`). unifi_sdio.ko contains zero `XBV1`/`PTDL`/`FWDL`/`.hcf`/`frmsup`
byte strings [V — full-binary scan]. csr_wifi_application parses XBV1 only in its
unit-test/ptest engine (`CUniTestEnginePtestFw::LoadXbv`/`ReadSlt`/`DownloadFirmware`);
its embedded `patches_*` XBV arrays have **zero** code references [V — RIP-relative xref
scan, `app_patch_xrefs.txt`]. Conclusion: the on-chip frmsup is the only XBV1 consumer on
the production path; host tooling we ship only needs to *write valid files*.

### Config TLV format (all `subsys%d_config%d.hcf`) [V]

```
u32 0x00000000
u16 0x0000
u16 marker = 0x0100 | (subsys<<4) | config_index     [0x0101, 0x0112, 0x0122, 0x0132 observed]
records: [u16 id][u16 len][data][pad to even]
```

Exact-consumption parses of all seven files (incl. trims) validate the format;
`xbv/hcf_config.py` round-trips all seven byte-exact [V]. Value encodings in record data:
bare bytes for scalars (e.g. 0x80e4 = `01`); `0xa1`-tagged octet strings
(`a1 <len> <bytes>`: 0x8003 Dot11CountryString = `a1 03 30 30 20` = "00 ", 0x8097
OperatingClasses = `a1 0b …`, 0x8098 = `a1 01 00`); `0x82`-tagged u16s in array records
(BT config; the 0x13a9/0x13ad pairs `01 82 12 d8` = element 1 → 0x12d8). The 0x13xx ids
on subsys2 are NME-internal keys — absent from the 190-entry SME PSID table [V].

---

## Q2 — THE 403KB WLAN PATCH, semantically [V/I]

**What it is**: the complete WLAN NME personality — `Amber D03 Shadow RAM SDIO firmware
image`, softmac build 1885, CL 2913479, v7_rel branch, generated by CSR's `mkpatch.py`
[V — IBIS/ICMT/IBIN]. It is not a delta: it overlays the chip's shadow RAM wholesale
(326,916 contiguous bytes in space 0x22 plus satellite spaces). The on-unit file is a
direct rebuild of the same a09 lineage as csr_wifi_application's embedded 1855 twin (both
203 PTDL records, same chunk skeleton, 12-byte size delta) but **not** byte-near: 335,198
byte diffs — different build, shifted addresses [V]. The embedded twins (1854/1855) are
unreferenced unit-test resources; production uses the /lib/firmware file [V].

**Requested and applied at boot?** [I — strong circumstantial, one direct log line away
from V]: the file sits in /lib/firmware with the exact ISP request name the WLAN frmsup
must ask for (chip-id wildcard idx1 form, fw build 0x6EA); no host code parses or applies
it (Q1); the WLAN works as a station; the 403 KB can only be consumed by the on-chip
frmsup. The direct evidence — the boot `firmware request file: CSR_4422XXXX_subsys2…`
line and the `Subsystem = WLAN : … FW ROM Ver = N` line — is [GAP]: the dump's
dmesg_tail500 begins at 11.81 s (ring buffer had already wrapped; the var journal is
empty). On-car confirmation is two cheap reads (Q5/Q6).

**MLME architecture** (the `UNIFI_SOFTMAC_CFG: Not supported in this build` puzzle):
CSR "softmac" = the full 802.11 MAC/MLME implemented in firmware on the XAP CPU (as
opposed to a host-managed softmac). The disabled ioctl is the host-side softmac
configuration path — orthogonal to the on-chip softmac personality. So: MLME runs on-chip
inside this shadow image; the host SME (in the driver/proc_tel stack) makes high-level
decisions and talks HIP signals to the NME. That is how the station works today [I —
consistent with the IBIS build flavor, the ptest shadow family, and all live behavior].

**Where the status-6 AP refusal executes**: in the on-chip NME — i.e., in this shadow
image (or its ROM counterpart for paths the shadow does not override). The live evidence
(firmware deliberated over a valid config, then status 6) plus the host SME's secondary
0x8042 cache check put the authoritative decision on-chip [I — strong; the host driver is
not the gate]. **The file we can edit is the refusing personality.** The image is
string-stripped (release build; only the IBIS string survives in space 0x20) [V]. The
ptest image has zero 0x8042 references and no AP machinery — it is an RF-test personality,
not an AP donor [V].

---

## Q3 — PATCH-AUTHORING TOOLCHAIN [V]

All additive in `Toyobaru-Wide-Open\wireless-carplay\xbv\` (usage: `xbv/README.md`; venv
`D:\Downloads\Kiro WorkSpaces\.kiro\.venv`). Nothing existing was modified.

| tool | what | validation |
|---|---|---|
| `xbv_tool.py` | XBV1 chunk/PTDL reader + writer (`map`, `ptdl`, `extract`, `roundtrip`) | **byte-exact round-trip ×6**: on-unit 1885 patch (21A3FCB4…), ptest xbv (4F948F02…), all four embedded images |
| `hcf_config.py` | config TLV reader/writer (`parse`, `roundtrip`, `set`) | **byte-exact ×7**: subsys0_config1, subsys1_config2, subsys2_config2, subsys3_config2, trim-default/low/high |
| `xbv_writer_proof.py` | builds a synthetic XBV1 patch from scratch (FAST/VERF/INFO/PTCH with FWID + PTDL) | parses + round-trips + field-decodes [V]; PTDL header formula encoder included |
| `modecomb_emu.py` | unicorn emulation of the app's 0x8042 validators (0x57758b/0x577652/0x577711 + helpers) | discriminates station-only vs station+AP tables exactly as production code does [V] |
| `default_hunt.py` | in-image default search via emulator | evidence `default_hunt.txt` (all shape-valid hits are code-byte coincidences — documented) |
| analysis drivers | `hcf_analyze.py`, `psid_hunt.py`, `hydra_disasm.py`, `app_xbv_disasm.py`, `app_patch_xrefs.py`, `sme_modecomb_disasm.py`, `image_strings.py` | evidence files in `.agents/tasks/r2-hcf-patch-authoring/evidence/` |

**XAP5 disassembly**: no public decoder exists (searched: Ghidra SLEIGH modules, binutils
xap-elf upstream, seemoo-lab Frankenstein/polypyus, radare csr docs). Ghidra install is
sanctioned but would not decode XAP5 without a processor spec, so it was not installed.
Documented alternatives, in order of practicality: (1) obtain CSR's xap-elf binutils via a
Qualcomm ADK/xIDE-era toolchain mirror and port `opcodes` decode tables to Python;
(2) one on-car ptest readback session + differential analysis (needs no disassembler);
(3) write a decoder from XAP5 ISA documentation if a CSR XAP5 Programmer's Guide copy
surfaces. The minimal-patch plan (Q4) does not block on any of these.

---

## Q4 — THE MINIMAL AP PATCH

The 0x8042 grammar is now fully decoded from the production validator
(`evidence/sme_modecomb.txt`; confirmed against the caller
`CsrWifiSmeCheckSupportedModeRestrictions` 0x4fcc46):

```
byte[0]          = W1<<4 | W2                    field widths, each ∈ {1,2,4}
byte[1..W1]      = bitmap1 (BE); highest set bit index = group count G (≤7)
byte[1+W1..+W2]  = bitmap2 (BE): 2 bits per interface type;
                   bit(2t) = type t allowed in STA context, bit(2t+1) = allowed in AP context
byte[1+W1+W2]    = maxSum<<4 | N                 maxSum = total-instance cap, N = entry count
byte[2+W1+W2]    = EW<<4 | S                     EW = entry width bytes (∈{1,2,4}), S = slot width bits
then N × EW bytes (BE each)                      explicit allowed simultaneous-combination bitmasks
```

Two gates run per VIF add [V from the caller]: `TypeContextValid(isAp, ctx, len, table)`
(bitmap2 gate; AP = type 1) then `ModeCombinationValid(isAp, existingTypeBits, len, table)`
(sum ≤ maxSum and a covering/exact combination entry).

**Verified table values** (unicorn against the production functions):

| blob | verdict |
|---|---|
| `11 03 03 f1 11 01` (station-only model) | MibEntryValid ✓; add STA ✓; **add AP refused** (comb=0, typectx=0 both contexts) — reproduces production behavior |
| **`11 03 0f f3 11 01 02 03` (AP-capable)** | MibEntryValid ✓; add STA ✓; **add AP with STA present accepted** (comb=1, typectx=1 both contexts) |

(sta_ap decode: W1=W2=1; bitmap1 0x03 → G=1; bitmap2 0x0f → types 0,1 both contexts;
maxSum 15, N 3; EW 1, S 1; entries {STA},{AP},{STA+AP}.)

### Route a′ — config-record (smallest delta, no patch file; TEST FIRST on-car)

Add one record to `CSR_XXXXXXXX_subsys2_config2.hcf`:

```
python xbv/hcf_config.py set CSR_XXXXXXXX_subsys2_config2.hcf 8042 "a1 08 11 03 0f f3 11 01 02 03" CSR_XXXXXXXX_subsys2_config2.hcf.new
```

Exact record bytes appended: `42 80 0a 00 a1 08 11 03 0f f3 11 01 02 03` (len 10, even).
Why this is enough: the file already provisions five other 0x80xx SME MIB PSIDs to the
WLAN NME through this exact record form [V]. Open risks [GAP]: the on-chip config parser
may not route 0x8042 to the MIB store, or the NME may (re)compute the table after config
application. Both resolve in one cold boot with the verification signature in Q5/Q6.
Rollback: restore the original 224-byte file (its sha256 is recorded in evidence) or
delete the added record; reboot.

### Route a — PTDL data patch (if a′ fails)

Replace the 0x8042 default inside the shadow image. Needs the default's address [GAP —
two ways, both cheap: (i) on-car `mibtool GET 0x8042` yields the production value, then
search the merged image for those exact bytes; (ii) ptest RAM readback + diff]. Then
either (1) byte-edit the value inside patch0's PTDL payload in place — size-preserving,
structure untouched (XBV has no integrity fields to update [V]); or (2) author a new
XBV1 patch with `xbv_writer_proof.py`'s encoder: one PTDL record,
`packedA = (data_words-1)<<16 | (12+len)/2`, `packedB = off_lo16<<16 | 0x22<<8 | off_hi4`,
data = the 8-byte sta_ap table. Delivery = same filename (Q5).

### Route b — code patch (if the table turns out computed, not stored)

Override the status-6 branch in the ApStart validation path. Location [GAP]: needs the
XAP5 decoder or the readback diff (Q3). Same PTDL delivery machinery as (a).

### Route c — moot

No separate AP-capable personality exists in our artifacts: the softmac image IS the
running personality; ptest carries no AP code [V]. Nothing to rename or redeliver.

---

## Q5 — FILENAME + DELIVERY SPEC [V]

**Subsystem map** (settled offline): subsys0 = chip/PMU (config1 42 B, config2 trims
114 B), subsys1 = BT (patch0 548 B raw fw 0x2C39, config2 176 B, config3 22 B
runtime-written in /data/tel), **subsys2 = WLAN NME** (patch0 403,456 B XBV1 fw 0x6EA,
config2 224 B), subsys3 = Audio (patch0 172 B raw fw 0xBB=187/patch 195, config2 100 B).
Evidence: dmesg `Subsystem = Audio` line [V], `patches_*subsys2*` symbol names + IBIS [V],
hydra host events `SUBSYSTEM_TYPE_WLAN = 0x2` [V], per-file headers [V].

**Name ladder** (hydra `get_patch_file_name_by_index` 0x103a2 + open loop 0x108e9;
config mirror 0x101d2/0x10a08 — `evidence/hydra_disasm.txt`): per chip request, hydra
probes ≤16 name variants, most specific first, first existing file served:

```
idx0  CSR_4422666C_subsys%d_patch%d_fw%08X.hcf      (exact chip id)
idx1  CSR_4422XXXX_…                                 (%04X nibble group wildcard — the shipped WLAN/Audio form)
…     per-nibble-group wildcards …
idx15 CSR_XXXXXXXX_…                                 (all-X)
(fw==0 requests use the parallel fwXXXXXXXX ladder)
fallback: subsys%d_patch%d_fw%08X.hcf / subsys%d_config%d.hcf  (plain, once per boot, flag-guarded)
```

**Target**: keep Denso's proven-served form — `CSR_4422XXXX_subsys2_patch0_fw000006EA.hcf`
(edit/replace patch0; do **not** rely on patch1 chaining: the patch index comes from the
chip's frmsup, and whether it iterates patch1… is [GAP] — the samples show patch0 only).
**NME ROM build = 0x6EA = 1770** [I — the filename convention requires the frmsup to
request its own ROM build; Denso shipped fw000006EA]. On-car confirmation: the boot
`Subsystem = WLAN : … FW ROM Ver = 1770` dmesg line (fallback source; absent from the
dump), and `mibtool GET 0x804f/0x8050` — note 0x804f reports the *running* build
(expect **1885** if the shadow patch is applied — itself the proof of application) while
the filename needs the ROM build.

**Verification signature** (proves request+apply at boot):
`firmware request file: CSR_4422XXXX_subsys2_patch0_fw000006EA.hcf size: 403456` in dmesg
(same format as the observed subsys3_config2 serve line at 11.81 s [V]), followed by
`Subsystem = WLAN : HW Ver = … : FW ROM Ver = 1770 : FW patch Ver = N : ID_STRING = …`
(the Audio analog is the observed line [V]); then `mibtool GET 0x804f` → 1885.

---

## Q6 — END-TO-END PLAN

Ordered sequence with signatures and rollback. On-car inputs genuinely required: the
mibtool GETs (0x804f, 0x8050, 0x8042) and one boot dmesg capture — everything else is
resolved offline. The ptest readback session is needed **only** if route a′ fails and
route a/b becomes necessary.

1. **Desk (done)**: tooling + validated writers; sta_ap blob verified; delivery spec.
2. **On-car probe (R1, zero risk)**: `mibtool GET 0x804f 0x8050 0x804d 0x8042`.
   Expect: 0x804f = 1885 (proves shadow patch applied), 0x8042 = the production table
   (decode per Q4 grammar; confirms the refusal's table semantics). Try
   `SET 0x8042 = 11 03 0f f3 11 01 02 03` then the existing AP_SET_CFG/AP_BSS_START chain
   — if AP starts, R1b suffices and R2 is unnecessary (report this outcome branch).
3. **Route a′ boot test**: write `CSR_XXXXXXXX_subsys2_config2.hcf.new` over
   `/lib/firmware/CSR_XXXXXXXX_subsys2_config2.hcf` (keep the original's sha256 on file),
   cold boot. Signature: the usual serve lines + `mibtool GET 0x8042` returns the new
   blob (proves the config record landed), then AP_BSS_START succeeds. Rollback: restore
   the 224-byte original; reboot. Nothing else is touched; BT/Audio paths untouched.
4. **Route a (fallback)**: locate the default (GET value → byte search in merged image),
   byte-edit patch0 in place (size-preserving), boot, same signatures. Rollback: restore
   the original patch0 file; reboot.
5. **AP chain**: existing flow — AP_SET_CFG (SSID GR86-CarPlay, wpa2-psk) → AP_BSS_START
   (patched driver, already fielded) → `ifconfig wlan0 10.0.0.1/24` → stock dhcpd
   (cplay-dhcpd.conf) → the scoped iptables rules → gr86_ap_answerer. Expected
   signatures: `ApStartCfm` status 0 (vs prior status 6), interface ready, beacons on
   air, peer association + DHCP lease (the bench-verified chain in
   wireless-ap-bringup/ap-chain-2026-12-20.log). BT coexistence: full preservation on
   a′/a (no proc_tel/ptest involvement).
6. **Package**: the ALLUPD-NAVI.pkg payload is the modified config (or patch0) file +
   the R1b service chain; NAVILRFS rootfs only, no kernel/module changes.

## Remaining GAPs (explicit)

1. Boot `Subsystem = WLAN` line + subsys2 serve line — not in the dump (ring-buffer
   wrapped; journal empty). Resolve on-car with one dmesg capture.
2. Whether the NME honors a config-record write of 0x8042 (route a′) — one cold boot.
3. Location of the ROM/image 0x8042 default and of the status-6 branch — needed only for
   routes a/b; resolvable by GET-value byte search or readback diff.
4. patch1 chaining (chip-side iteration) — do not rely on it; patch0 replacement is the
   proven slot.
5. XAP5 decoder — no public implementation exists; three documented paths forward (Q3).

## Evidence index

| claim | artifact |
|---|---|
| XBV chunk semantics | app disasm `evidence/app_xbv.txt` (Fwdl 0x5d53f6, Ptdl 0x5d5738, Sltp 0x5d5546, Vmeq 0x5d588c, Fwid 0x5d55f2, Verf 0x5d52e6) |
| PTDL↔FWDL GP model + record formulas | ptest twin comparison (this report Q1); `evidence/xbv_ptdl_subsys2_patch_1885.txt` |
| Round-trip validations | `xbv_tool.py roundtrip` ×6 (sha256s in report); `hcf_config.py roundtrip` ×7 |
| Writer proof | `evidence/synthetic_minimal_patch.hcf` + `xbv_writer_proof.py` output |
| Config parses | `evidence/config_CSR_*.txt` (4 files; trims parsed clean) |
| Route a′ artifact | `evidence/CSR_XXXXXXXX_subsys2_config2_with_8042.hcf` (238 B, parses + round-trips byte-exact; 0x8042 record at 0xe0) |
| 0x8042 grammar + verified blobs | `evidence/sme_modecomb.txt`; `xbv/modecomb_emu.py` run output (Q4 table) |
| Default hunt (null result documented) | `evidence/default_hunt.txt` (1000 shape-valid, all code coincidences) |
| Hydra name ladder | `evidence/hydra_disasm.txt` (get_patch_file_name_by_index 0x103a2, open loops 0x108e9/0x10a08, format strings .rodata 0x3a00–0x42c0) |
| Subsystem map | dmesg_tail500 (Audio 187/195); Audio patch header +8 = 0xC3; BT header +6 = 0x0110; symbol names va 0x69d0e0/0x6fef80 |
| Embedded twins + no code refs | `evidence/app_patch_xrefs.txt`; twin diff in `evidence/hcf_analyze_run1.txt` |
| Image string-stripped | `evidence/image_strings_space*.txt` |
| Digests | on-unit patch 21A3FCB4839153A3…; twin b19ed2ad…; 1854 54e25e9d…; ptest 4F948F02…/c74d0c15…; app 6BEEFA8A…; hydra_core FF56F660…42FE; configs D61361D6…/A9CE870B…/83C2E1B2…/2A2C51C0… |
