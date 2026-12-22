# Implementation Plan — QNX binary RE for GR86 emulator Stage-2

Heavy static-analysis task. Recover the real QNX mechanisms the emulator stands in for, write `.agents\tasks\qnx-re\findings.md`. No binary is executed; no git commit. Old `Toyobaru-Open-Headunit` untouched; extracted binaries read-only.

## Grounded facts from exploration (do not re-derive)

- All seven named binaries located (see Digest). CANMiddle is present as **`CANMID_UART`** at `local-files\local-data\qnx-extract\extract-boot\usr\bin\CANMID_UART` (217,264 B). (A 394-B shell wrapper of the same base name also exists under `headunit-emu\...\stock_boot_adapter\CANMID_UART` — ignore it; the ELF is the one in the extraction.)
- `MeterCore` [V]: stripped x86-64 PIE (`ET_DYN`, `EM_X86_64`), **no section headers**. Two `PT_LOAD` segments: text `vaddr 0x0..0x25c34` (flags r-x), RW data `vaddr 0x226848 filesz 0x6ca8 memsz 0x8d30 off 0x26848`. pyelftools `.get_section_by_name('.dynsym')` returns 0 symbols — iterate `DT_SYMTAB`/`DT_GNU_HASH` from the `PT_DYNAMIC` segment instead. The community table offset **0x327760 is NOT inside this binary's address space** (max memsz vaddr ≈ 0x22d578), so the 114-id table must be located **empirically**, not by trusting that literal. [qnx-decompile]
- Emulator already decodes the UART **TX** direction: `headunit-emu\tools\graphics\stock_boot_adapter\uartmid_peer.py` (`UartMidTxDecoder`) models HDLC framing — flag `0x7e`, escape `0x7d` (`^0x20`), address `0xff`, control `0x03`, CRC-16/X.25 poly `0x8408`, good residue `0xF0B8`, EXFM route byte `0x90`, 10/12-byte payloads. Its docstring cites `devc-uartmid` framing at `0x2dd0`/`0x27a0` and receive checks at `0x2910`/`0x2af0`. This is the **boot/power (EXFM)** path. The **switch-press RX framing and CANMiddle decode are the gap.** [V]
- The Phase-2 stand-in [V]: a WinForms **"GR86 Controls"** window (process `A14Panel`) with a **"Steering Wheel"** section exposing Up/Down/Left/Right/Select/Back buttons; each click drives a PPS page-cycle via `gr86_serial_rpc` (see `.agents\tasks\stage2-apps\p2-press.ps1`). This is the labeled page-cycle stand-in to replace with the real switch path.
- `canmid_observe.h` is a CANMiddle **init/lifecycle** tracer (IOC bindings, exfm register/get), **not** a switch-payload decoder — so the button→CANMiddle→MeterCore payload mapping is genuinely unrecovered.
- Tooling: `D:\Downloads\Kiro WorkSpaces\.kiro\.venv` has pyelftools 0.33, capstone 5.0.7, unicorn. Invoke `..\.kiro\.venv\Scripts\python.exe` by path (do not activate). Scripts go in `.agents\tasks\qnx-re\scripts\`. Two probe scripts already exist there (`_probe_sections.py`, `_probe_segments.py`).
- Provenance: tag every claim `[V]`/`[I]`/`[GAP]` and `[qnx-decompile]`. Local extraction + Linux dump outrank community docs; use Turbo/68RG docs only as a hypothesis to verify.

## Shared toolchain (used by several items below)

Build one reusable helper module `scripts\qnxelf.py` first: load a QNX PIE, expose LOAD segments, a `vaddr<->fileoff` mapper, a manual `DT_SYMTAB` dynamic-symbol reader (section access returns 0), a capstone x86-64 linear/recursive disassembler seeded from entry + init/fini arrays + symbol addrs, and a string/xref scanner. Every analysis item imports it.

- [ ] 1. Create `scripts\qnxelf.py`: QNX x86-64 PIE loader with segment list, addr↔offset mapping, manual dynamic-symbol enumeration (walk `PT_DYNAMIC` → `DT_SYMTAB`/`DT_STRTAB`/`DT_GNU_HASH`), a capstone `Cs(CS_ARCH_X86, CS_MODE_64)` helper, and a `find_pointers(target_lo, target_hi)` scanner over the RW segment for 8-byte LE pointers landing in the text segment.
      Files: `.agents\tasks\qnx-re\scripts\qnxelf.py`
      Verify: `..\.kiro\.venv\Scripts\python.exe .agents\tasks\qnx-re\scripts\qnxelf.py <MeterCore path>` prints segment table matching the grounded facts (text 0x0..0x25c34, RW at 0x226848) and a non-zero dynamic-symbol count.

### Goal 1 — Steering-wheel / MID switch wire-format (#1 unblock)

- [ ] 2. Analyze `devc-uartmid` (RX path) with `scripts\analyze_uartmid.py`: confirm the HDLC framing constants already in `uartmid_peer.py` against this exact ELF (framing at 0x2dd0/0x27a0, receive checks at 0x2910/0x2af0 — verify or correct), then disassemble the **receive/dispatch** side to recover how an inbound frame's route/opcode bytes are classified and where non-EXFM (switch) frames are routed. Record the frame layout for the switch/MID direction: address, control, route byte(s), payload offsets.
      Files: `.agents\tasks\qnx-re\scripts\analyze_uartmid.py`
      Verify: script runs clean against `extract-boot\usr\bin\devc-uartmid` and prints the confirmed framing constants + the RX route-classification code with annotated offsets; findings section drafted with `[V]`/`[I]` tags.

- [ ] 3. Analyze `CANMID_UART` (CANMiddle) with `scripts\analyze_canmid.py`: locate the UART→CAN decode path (thread/ctx cited by community docs: ApID CAN, ctx 2AAC, thread CANMID_UART — verify against strings/symbols in THIS ELF), recover how a decoded switch frame is turned into the message/id sent toward MeterCore/MIDDraw, and extract the switch-code table. Specifically identify the codes for MID page navigation: left/right/up/down/select/back / display-change.
      Files: `.agents\tasks\qnx-re\scripts\analyze_canmid.py`
      Verify: script runs against `extract-boot\usr\bin\CANMID_UART`; prints the decode routine, the outbound message id/format, and the navigation switch-code map (or a precise `[GAP]` naming the exact missing piece if a code can't be statically resolved).

- [ ] 4. Cross-reference MeterCore off-table ids 1–4 (SEND_CSTM_UNIT/XMODE_SW/ISS_SW/VDC_SW) and any switch/display-navigation MET id against the dispatch table from item 6, to tie the CANMiddle output (item 3) to the MeterCore entry point that moves MID pages. Write the **end-to-end switch path**: physical press → UART frame → CANMiddle decode → MET id/struct → page change.
      Files: `.agents\tasks\qnx-re\findings.md` (Goal 1 section)
      Verify: findings Goal-1 section states the concrete byte/struct wire format + id map with `[V]`/`[I]`/`[GAP]` and `[qnx-decompile]`, sufficient for the emulator to drive the real path.

### Goal 2 — MET dispatch table + handler structs

- [ ] 5. Locate the dispatch table empirically with `scripts\find_met_table.py`: scan MeterCore's RW segment (vaddr 0x226848..) for runs of 16-byte records whose `+8` field is a pointer into the text segment (0x0..0x25c34) and whose `+0` field is a small int data_id; find the run of ~110 contiguous entries with ids ~5–117. Report its real vaddr/fileoff in THIS binary (expect ≠ community 0x327760).
      Files: `.agents\tasks\qnx-re\scripts\find_met_table.py`
      Verify: script prints the table's vaddr, entry count, and first/last data_id; entry count ≈110 and ids span the documented range, confirming the 16-byte `{int data_id; pad; void* handler}` shape in this binary.

- [ ] 6. Dump all mappings with `scripts\dump_met_table.py` (imports item 5's locator): emit the full `data_id → handler vaddr` list (114 total incl. the 4 off-table ids) to `scripts\out\met_table.json`. For the high-value ids (nav/TBT 19/20/22, audio, volume, switch/display ids, the 10 previously-anonymous handlers 41–45/76/99–100/115–116) disassemble each handler to recover the expected argument struct / wire layout (field offsets, sizes, how it reads the MET payload).
      Files: `.agents\tasks\qnx-re\scripts\dump_met_table.py`, `.agents\tasks\qnx-re\scripts\out\met_table.json`
      Verify: `met_table.json` has 114 entries; findings Goal-2 section documents the table location + the key handler structs with `[V]`/`[I]`/`[GAP]` and `[qnx-decompile]`.

### Goal 3 — MIDDraw scene/field semantics

- [ ] 7. Confirm/extend the local MIDDraw static RE with `scripts\analyze_middraw.py` against the exact 47 MB `MIDDraw` ELF: verify the base_type 6/7/8 and interrupt_id 128–132 dispatch and the PPS field table, and resolve the TBT/nav black-page mechanism (which MET ids + the `/tmp/naviImage%d.png` consumption) into a reproducible recipe. Reference any prior MIDDraw RE notes already in the repo rather than redoing settled work.
      Files: `.agents\tasks\qnx-re\scripts\analyze_middraw.py`
      Verify: script runs against `extract-image3\usr\bin\MIDDraw` (stream/process in chunks — 47 MB); prints the confirmed base_type/interrupt_id dispatch and the naviImage path handling. (Large-file note: iterate segments, do not load whole file into one bytes object unnecessarily.)

- [ ] 8. Write the MIDDraw page recipes in findings Goal-3: for each drawn page (incl. the TBT/nav black page), the base_type, interrupt_id, PPS fields, and the exact MET ids + naviImage step that reproduce it.
      Files: `.agents\tasks\qnx-re\findings.md` (Goal 3 section)
      Verify: Goal-3 section gives reproducible per-page recipes, each claim tagged `[V]`/`[I]`/`[GAP]` and `[qnx-decompile]`.

### Goal 4 — App feed paths

- [ ] 9. Analyze `MeterService` + `libdispmet.so` with `scripts\analyze_feed.py`: recover the HU→cluster feed chain (`DISPLIB_Met_Send` → `/dev/MeterCom`) — the exported symbol, its message format, and how it reaches MeterCore. Then survey `basefs-swfs\` HMI SWFs and the Linux HMI to map how each center-display app's data reaches the HMI (which service-bus messages / PPS fields).
      Files: `.agents\tasks\qnx-re\scripts\analyze_feed.py`
      Verify: script resolves `DISPLIB_Met_Send` in `libdispmet.so` (dynamic symbols) and the `/dev/MeterCom` string in `MeterService`; prints the send format. Findings Goal-4 section maps per-app feed paths with tags.

### Synthesis

- [ ] 10. Write the **"Ready to fold into the emulator"** section of findings: for each goal, exactly what Stage-2 should change — specifically replacing the `A14Panel` "Steering Wheel" page-cycle stand-in (`p2-press.ps1` / `qemu_uartmid.py`) with the real switch frame + MET id path (items 2–4), and which MET ids/struct fields to feed for nav/TBT/audio/volume (items 6, 8), grounded in the feed map (item 9).
      Files: `.agents\tasks\qnx-re\findings.md` (final section)
      Verify: findings.md exists with all four goals addressed from the actual binaries, every claim tagged, scripts saved under `scripts\`, and a concrete fold-in list. No binary executed; no git commit; old SOURCE folder untouched.

## Digest

- `scripts\qnxelf.py` (new): shared loader/mapper/dynsym/capstone/pointer-scan. No existing test; verified by its own `__main__` printing MeterCore's segment table + dynsym count.
- `scripts\analyze_uartmid.py` (new): RX framing + route classification for `extract-boot\usr\bin\devc-uartmid` (33,506 B). Cross-checks constants in `headunit-emu\tools\graphics\stock_boot_adapter\uartmid_peer.py`. Verified by clean run + annotated offsets.
- `scripts\analyze_canmid.py` (new): CANMiddle decode for `extract-boot\usr\bin\CANMID_UART` (217,264 B). Verified by printing decode routine + nav switch-code map (or `[GAP]`).
- `scripts\find_met_table.py`, `scripts\dump_met_table.py`, `scripts\out\met_table.json` (new): empirical table locator + 114-entry dump for `extract-image3\usr\bin\MeterCore` (189,736 B; text 0x0..0x25c34, RW 0x226848). Verified: 114 entries, ids ~5–117 + off-table 1–4.
- `scripts\analyze_middraw.py` (new): base_type/interrupt_id/PPS + naviImage recipe for `extract-image3\usr\bin\MIDDraw` (48,297,720 B — stream in chunks). Verified by printing dispatch + naviImage handling.
- `scripts\analyze_feed.py` (new): `DISPLIB_Met_Send`→`/dev/MeterCom` chain from `extract-boot\usr\bin\MeterService` (5,554,528 B) + `extract-boot\usr\lib\libdispmet.so` (24,640 B); SWF survey of `basefs-swfs\`. Verified by resolving the symbol + device string.
- `findings.md` (new): the deliverable; Goals 1–4 + fold-in. Verified by the proof-of-done checklist in item 10.

Build/test note: there is no project build for this analysis task; "verify" means running each script against its named read-only binary with the venv python and getting the stated output. No binary under `qnx-extract\` is executed. No `git commit`.
