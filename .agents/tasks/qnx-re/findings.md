# QNX RE findings

Provenance tags: `[V]` verified against the named binary, `[I]` inferred from
code shape, `[GAP]` cannot reconstruct statically. Source tag `[qnx-decompile]`
marks every claim derived from the local qnx-extract binaries (these outrank the
Turbo/68RG community repos on any conflict).

All binaries analyzed read-only with the shared `scripts/qnxelf.py` loader
(manual PT_DYNAMIC symbol walk; capstone x86-64). No QNX binary was executed.

---

## Goal 1 — Switch / MID wire-format (UART frame -> CANMiddle decode -> MET id -> MID page)

### Physical path overview `[I] [qnx-decompile]`
A steering-wheel / panel switch press travels: **switch contact -> MID serial
line -> `devc-uartmid` (HDLC transport) -> `CANMID_UART` (CANMiddle, UART<->CAN
decode + routing) -> MeterCore MET message (`DISPLIB_Met_Send` / `/dev/MeterCom`)
-> MET dispatch table handler -> MIDDraw page change.** The two unresolved
semantic links (exact nav code numbers, off-table handler entry) are marked
`[GAP]` below.

### HDLC transport — `extract-boot/usr/bin/devc-uartmid` (text 0x0..0x60f4) `[V] [qnx-decompile]`
`scripts/analyze_uartmid.py` confirms the framing the emulator's TX decoder
(`uartmid_peer.py`) already cites, now verified on the RX side of this ELF:

| constant | value | occurrences in text |
|---|---|---|
| frame flag | `0x7e` | 10 |
| escape | `0x7d` (payload `^0x20`) | 10 |
| address | `0xff` | 12 |
| CRC-16/X.25 residue | `0xF0B8` | 1 |
| EXFM route tag | `0x90` | 5 (all struct offsets / unrelated — see GAP) |

- Framing writer at **0x27a0** (called by 0x2dd0): emits `flag 0x7e`, `addr
  0xff`, then byte-stuffs any `0x7d`/`0x7e` with escape `0x7d` and `^0x20`
  (`lea eax,[rsi-0x7d]; cmp al,1` then store). `[V]`
- Control byte `0x03` is loaded as `mov esi, 3` (decimal immediate at 0x2deb),
  not a `0x03` token — present, just not matched by an `0x` scan. `[V]`
- CRC is the byte-wise 0xFF-seed reflected loop at 0x2b20 (`mov eax,0xff; xor
  al,[rdx]; shr cx,8 ...`), i.e. poly 0x8408 implemented as a shift loop rather
  than a literal `0x8408` immediate. `[V]`
- RX de-stuffing at **0x2910**: reads buffer, drops on `0x7e`, applies `xor
  eax,0x20` for the byte after an escape. `[V]`
- **`[GAP]`** devc-uartmid is a *pure HDLC transport*: it does framing,
  escaping and CRC but performs **no EXFM-vs-switch route classification**. The
  `0x90` occurrences in this ELF are all struct field offsets (`[rdx+0x90]`),
  not a route-byte compare. Switch-vs-EXFM routing lives in CANMID_UART (below),
  which consumes the de-framed payload. `[I] [qnx-decompile]`

### CANMiddle decode — `extract-boot/usr/bin/CANMID_UART` (217KB, text 0x0..0x31b70) `[V] [qnx-decompile]`
This is the real CANMiddle C++ ELF (HCUPF namespace), not the 394-B shell
wrapper under headunit-emu. `scripts/analyze_canmid.py` confirms the community
context: `2AAC` ×1, `CANMiddle` ×5, `UART` ×16, `CAN` ×39, and RTTI type names
`CAN_UART_ReceiveMsgBuilder`, `CANReceiveDataFrame`, `CANSendDataFrame`,
`MessageBuilder`, `MessageHandler`, `RMCANMiddle`, `UARTMessage`, `SimpleReceiver`.

**Inbound switch frame layout, recovered at the decode site 0x10900–0x10990** (the
`[CANID:0x%x%02x]` log format at vaddr 0x28e12 is assembled here): `[V]`

| receive-buffer offset | meaning |
|---|---|
| `+0x80` | route/opcode byte: bit7 is a flag (`test al,al; jns`), low 7 bits are the code (`and eax,0x7f`), first branch compares `0x20` |
| `+0x82` | CAN id low nibble group (`movzx; and ecx,0xf`) |
| `+0x83` | CAN id high byte (passed as `r8d` into the `%x%02x` format) |

So CANMiddle builds the outbound CAN id from two buffer bytes and classifies the
payload by the masked 7-bit opcode at +0x80. `[V] [qnx-decompile]`

- **`[GAP]` nav code map (left/right/up/down/select/back/display-change).** The
  masked 7-bit opcode at buffer +0x80 feeds a large branch (`and eax,0x7f; cmp
  al,0x20; je ...` onward) whose individual case values are not backed by any
  literal strings or exported symbols in this stripped C++ binary. Recovering
  the numeric code -> nav-action mapping requires tracing that branch / the
  `MessageHandler` vtable dispatch, which was not completed statically. What is
  missing precisely: the integer opcode constant for each of
  left/right/up/down/select/back/display-change at buffer offset +0x80.
  `[GAP] [qnx-decompile]`

### Tie to MeterCore `[I] [qnx-decompile]`
CANMiddle's decoded switch message enters MeterCore as a MET message whose MET
`data_id` selects a handler in the dispatch table (Goal 2). The off-table ids
1–4 (`SEND_CSTM_UNIT` / `SEND_XMODE_SW` / `SEND_ISS_SW` / `SEND_VDC_SW`,
confirmed as a descending name run at MeterCore rodata 0x1b270) are the
switch-class MET commands; a display/page change then reaches MIDDraw. The exact
CANMiddle-opcode -> MET-`data_id` correspondence is unresolved pending the nav
code map above. `[GAP] [qnx-decompile]`

---

## Goal 2 — MeterCore MET dispatch table + handler structs

Binary: `extract-image3/usr/bin/MeterCore` (189736 B, stripped x86-64 PIE).
`scripts/qnxelf.py` self-check: text `0x0..0x25c34` r-x, RW `0x226848`, 101
dynamic symbols. `[V] [qnx-decompile]`

### Table location and shape `[V] [qnx-decompile]`
The community offset `0x327760` is outside this binary (max vaddr ~0x22d578).
`scripts/find_met_table.py` locates the real table empirically in the RW segment:

- **vaddr `0x227760`, fileoff `0x27760`** (one hex digit off the community value).
- Record layout: **16 bytes = `{ int32 data_id; int32 pad(=0); void* handler }`**.
- **110 on-table entries**, `data_id` 5..117 (not sorted; ids 5–9 are
  interleaved mid-table). Run terminates cleanly at 0x227e40 (`data_id=122`,
  handler=0). All 110 handler pointers land in the text segment.

### Full dump `[V] [qnx-decompile]`
`scripts/dump_met_table.py` writes `scripts/out/met_table.json`:
**114 entries = 110 on-table (ids 5–117) + 4 off-table (ids 1–4)**. Each entry
carries `data_id`, `handler_vaddr`, `table_vaddr`. Off-table ids 1–4 are named
from the rodata name run (`SEND_CSTM_UNIT`/`SEND_XMODE_SW`/`SEND_ISS_SW`/
`SEND_VDC_SW`); their handler vaddrs are **`[GAP]`** — ids 1–4 are not in the
contiguous table and their handlers were not located statically.

### Handler calling convention / argument struct `[V] [qnx-decompile]`
Every handler is `void handler(msg* rdi)`:
- It stores `rdi` (the MET message pointer) and reads its payload through the
  shared accessor **`0xe355`**, which does `mov rax,[rdi]; mov eax,[rax]` — i.e.
  the **message struct's +0 field is an int32 value/payload**. `[V]`
- Simple handlers (e.g. id 22 TBT @ 0x107df, id 115 @ 0xfff1, id 116 @ 0x10013)
  pull that int32 and forward it to a setter (`0x16edf`, `0x172a7`, `0x172ba`)
  then trigger a redraw (`0xc343`), often latching it to a global
  (id 22 -> `[rip+0x21ce99]`, id 20 -> `[rip+0x21d048]`). `[V]`
- id 45 @ 0x10815 copies a **272-byte struct (0x22 qwords, `rep movsq`)** out of
  the message — a large multi-field payload, not a scalar. `[V]`
- id 41 @ 0xf980 gates on four config getters (returns compared to 1/6) before
  acting — a conditional handler. `[V]`
- id 100 @ 0x10af6 is a **no-op stub** (stores rdi, returns). `[V]`

### High-value handler vaddrs `[V] [qnx-decompile]`
(full list in met_table.json → `high_value_handlers`)

| data_id | role (plan) | handler vaddr | note |
|---|---|---|---|
| 19 | nav/TBT | 0x105b9 | thin dispatcher, calls 0x16c99/0xc2de |
| 20 | nav/TBT | 0x1062c | int32 -> global [rip+0x21d048] |
| 22 | nav/TBT | 0x107df | int32 -> global [rip+0x21ce99], redraw |
| 41 | (was anon) | 0xf980 | 4-way config-gated |
| 42 | (was anon) | 0xfa53 | |
| 43 | (was anon) | 0xfae9 | |
| 44 | (was anon) | 0x10662 | |
| 45 | (was anon) | 0x10815 | copies 272-byte struct |
| 76 | (was anon) | 0xfcff | int32 -> 0x16ae3 |
| 99 | (was anon) | 0x10297 | |
| 100 | (was anon) | 0x10af6 | no-op stub |
| 115 | switch/display | 0xfff1 | int32 -> setter 0x172a7 |
| 116 | switch/display | 0x10013 | int32 -> setter 0x172ba |

- **`[GAP]` per-id semantic names.** MeterCore has no `data_id -> name` array;
  the `SEND_*` strings are referenced individually inside handler callees, so a
  complete numeric-id -> `SEND_*` label map is not recoverable without tracing
  every handler's callee chain. The off-table 1–4 names are the exception
  (recovered from the rodata name run). `[GAP] [qnx-decompile]`
