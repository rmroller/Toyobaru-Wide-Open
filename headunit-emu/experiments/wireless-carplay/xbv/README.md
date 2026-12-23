# xbv/ — CSR XBV1/hcf patch-format tooling (R2 route)

Tools for reading and writing the head unit's CSR firmware patch/config files.
All read-only on their inputs; outputs go to explicit paths. Venv:
`D:\Downloads\Kiro WorkSpaces\.kiro\.venv\Scripts\python.exe`.

## xbv_tool.py — XBV1 container reader/writer

Format: `XBV1` + u32 size (filesize-8), then RIFF chunks `[4cc][u32 len][data][even pad]`.
LIST chunks carry a 4cc sub-type as their first 4 payload bytes.
Chunk semantics verified against `XbvChunk*::Read` disassembly in csr_wifi_application:

- `FAST` u16 / `VERF` u16 — version markers (FAST appears in softmac images only)
- `FWID` u32 — target firmware id
- `SLTP` u32 — GenericPointer to the SL table (space<<24 | offset20)
- `VMEQ` u32+u16+u16 — version-match record
- `FWDL` u32 destGP + u16 data[] — full-image segment write
- `PTDL` 12B header + u16 data[] — patch download record:
  `u32 flags; u32 packedA = step_words<<16 | record_words (=(12+databytes)/2);
   u32 packedB = off_lo16<<16 | space<<8 | off_hi4; u16 data[]`
  Consecutive chained records advance step_words (= data_words-1), overlapping one word.

```
python xbv_tool.py map <file> [--verbose]     # chunk map with decoded fields
python xbv_tool.py ptdl <file>                # PTDL record listing
python xbv_tool.py roundtrip <file>           # parse -> re-emit -> sha256 compare
python xbv_tool.py extract <file> <outdir>    # dump PTDL payloads
```

Round-trip validated byte-exact on: the on-unit 403,456 B subsys2 patch (build 1885),
the ptest xbv, and all four images embedded in csr_wifi_application.

## hcf_config.py — subsys%d_config%d.hcf reader/writer

Container: u32 0, u16 0, u16 marker `0x0100 | (subsys<<4) | cfgidx`, then TLV records
`[u16 id][u16 len][data][even pad]`. Values: bare bytes (scalars), `0xa1`-tagged
octet strings (SME MIB PSIDs 0x80xx), `0x82`-tagged u16s (arrays).

```
python hcf_config.py parse <file>
python hcf_config.py roundtrip <file>
python hcf_config.py set <file> <id-hex> <data-hex> [out]
```

Round-trip validated byte-exact on all seven on-unit config files.
To add the AP-capable SupportedModeCombinations PSID to the WLAN config:
`python hcf_config.py set CSR_XXXXXXXX_subsys2_config2.hcf 8042 "a1 08 11 03 0f f3 11 01 02 03" out.hcf`
(but keep the record length matching the 0xa1-tagged form: data = `a1 08` + 8 table bytes)

## modecomb_emu.py — 0x8042 validator emulation (unicorn)

Runs csr_wifi_application's own SupportedModeCombinations validators
(`MibEntryValid` 0x57758b, `TypeContextValid` 0x577652, `ModeCombinationValid`
0x577711 + helpers) against candidate table blobs. Verified the AP-capable table
`11 03 0f f3 11 01 02 03` (accepts AP add with STA present, both contexts) and the
station-only `11 03 03 f1 11 01` (refuses AP — production behavior model).

## default_hunt.py — in-image default search

Scans the merged shadow image for grammar candidates and emulates each. Results in
evidence/default_hunt.txt (1000 shape-valid candidates, all code-byte coincidences —
the real default is not identifiable by shape alone).

## Analysis drivers (evidence generators)

- `hcf_analyze.py` — embedded-image extraction, twin diff, PTDL merge, PSID hunt
- `psid_hunt.py` — PSID u16 cluster map + hex dumps
- `hydra_disasm.py` — hydra_core filename-ladder disassembly
- `app_xbv_disasm.py` / `app_patch_xrefs.py` — app XbvChunk readers / patch-array xrefs
- `sme_modecomb_disasm.py` — validator family disassembly
- `image_strings.py` — per-space string dump (1885 image is string-stripped)
- `xbv_writer_proof.py` — builds a synthetic XBV1 patch from scratch + round-trips it
