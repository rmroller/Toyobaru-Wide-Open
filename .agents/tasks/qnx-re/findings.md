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
The verified end-to-end path that selects the HU-drawn MID page is the
**meter-ECU channel**, not a MET id. The meter ECU decides the page and reports
it to the HU: **meter ECU -> `devc-metermid` on `/dev/MeterCom`
(`devctl 0xc0080602` receive) -> MeterCore `uart_recv` struct 0x22f360 bytes
`mml_transition_disp` (+0x184) and +0x187 -> MeterCore 0xcf0d looks the pair up
in table 0x2268c0 -> `base_type` -> MIDDraw base-page draw.** This is corrected
and detailed in Goal 4 (the `/dev/MeterCom` channel) and Goal 3 (the 0x2268c0
page table); the fold-in list item 4 states the same: the page decision reaches
the HU as `mml_transition_disp`, not as a MET id. `[V] [qnx-decompile]`

The `devc-uartmid` / `CANMID_UART` chain below is a **separate CAN/UART route**
that this analysis did not connect to MID page selection. CANMID_UART decodes
inbound frames and builds CAN ids, but no link from its decoded opcodes to a MID
page change (nor to a MET `data_id`) was recovered statically, so this whole
route stays `[I]`/`[GAP]`: **switch contact -> MID serial line -> `devc-uartmid`
(HDLC transport) -> `CANMID_UART` (CANMiddle UART<->CAN decode) -> [GAP: no shown
tie to page selection].** `[I] [qnx-decompile]`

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

**Inbound switch frame layout, recovered at the decode site 0x10947–0x10995** (the
`[CANID:0x%x%02x]` log format at vaddr 0x28e12 is assembled by the lea at 0x10950): `[V]`

| receive-buffer offset | meaning |
|---|---|
| `+0x80` | opcode byte: `movzx eax,[rsp+0x80]; test al,al; jns 0x10e60` tests bit7, then `and eax,0x7f; cmp al,0x20; je 0x10cd0` compares the low 7 bits against `0x20` |
| `+0x82` | CAN id low nibble group (`movzx ecx,[rsp+0x82]; and ecx,0xf`) |
| `+0x83` | CAN id high byte (`movzx r8d,[rsp+0x83]`, passed as `r8d` into the `%x%02x` format at 0x10947/0x10950) |

So CANMiddle builds the outbound CAN id string from two buffer bytes and then
branches on the opcode byte at +0x80. `[V] [qnx-decompile]`
(`scripts/analyze_canmid.py` prints the decode site 0x108c0–0x109d0 and both
branch targets; the `[CANID:0x%x%02x]` format lea at 0x10950 confirms the
assembly point.)

- **The bit7 test at +0x80 is not a nav-code flag.** The string adjacent to the
  CANID format at 0x28e12 is `::: M/S bit error, ms =` (0x28e23). Both arms of
  the +0x80 branch — the `jns 0x10e60` target and the fall-through after `cmp
  al,0x20` — immediately call a 2-argument compare helper `0x7610` (`edx=2`,
  `cmp eax,1`) and, on mismatch, assemble an error log via repeated string-append
  calls (`0x7190`) ending in `ERROR_CODE =` and `::: Pid =` with source-line
  immediates `0x29f`/`0x2c2`. These are error/assertion sites, so bit7 reads as a
  validity bit (consistent with the "M/S bit error" string), not a navigation
  flag. `[V] [qnx-decompile]`
- **`[GAP]` nav code map (left/right/up/down/select/back/display-change).** The
  disassembly at the decode site shows only the single `cmp al,0x20` on the
  masked +0x80 opcode and a `[rsp+0x84]` range check (`sub 1; cmp al,7; ja`)
  inside the 0x10cd0 arm; it does **not** contain a large case table of nav
  opcodes at this site. A numeric code -> nav-action mapping is therefore not
  recoverable here and would require following the `MessageHandler` dispatch
  that consumes these classified frames, which was not completed statically.
  What is missing precisely: the integer opcode constant for each of
  left/right/up/down/select/back/display-change, and the routine that turns a
  classified frame into an outbound message. `[GAP] [qnx-decompile]`

### Tie to MeterCore `[GAP] [qnx-decompile]`
No tie from the CANMID_UART route to MID page selection was recovered. The
page-selection path is the meter-ECU `mml_transition_disp` channel in the
overview above (verified in Goal 3/Goal 4), not a CANMiddle-produced MET id.
The off-table ids 1–4 (`SEND_CSTM_UNIT` / `SEND_XMODE_SW` / `SEND_ISS_SW` /
`SEND_VDC_SW`, confirmed as a descending name run at MeterCore rodata 0x1b270)
are **vehicle-setting switches** (custom-unit, X-mode, ISS, VDC); nothing in the
analysis links them to MID page navigation, so they are not "the switch-class
MET commands that change the page". The CANMiddle-opcode -> MET-`data_id`
correspondence, and any CANMiddle role in page changes, remain unresolved
pending the nav code map above. `[GAP] [qnx-decompile]`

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

Names below are the recovered MET names from the MeterCore name chain 0x11096
(`scripts/out/middraw_recipes.json` → `metercore.met[*].name`); 115–117 have no
name in that chain and stay `[GAP]`.

| data_id | MET name | handler vaddr | note |
|---|---|---|---|
| 19 | SEND_AA_NAVIGATION_STATUS | 0x105b9 | thin dispatcher, calls 0x16c99/0xc2de |
| 20 | SEND_AA_NAVIGATION_INFO_UPDATA | 0x1062c | int32 -> global [rip+0x21d048] |
| 22 | SEND_CP_NAVIGATION_INFO_UPDATA | 0x107df | int32 -> global [rip+0x21ce99], redraw |
| 41 | REPLY_ROUTE_GUIDANCE_STATE | 0xf980 | 4-way config-gated |
| 42 | REPLY_GET_CURRENT_ROAD_INFO | 0xfa53 | |
| 43 | REPLY_GET_NEXT_GUIDANCE_INFO | 0xfae9 | |
| 44 | REPLY_GET_AA_NEXT_GUIDANCE_INFO | 0x10662 | |
| 45 | REPLY_GET_CP_NEXT_GUIDANCE_INFO | 0x10815 | copies 272-byte struct |
| 76 | SOCKET_SEND_NAVI_IMAGE_UPDATE | 0xfcff | int32 -> 0x16ae3 |
| 99 | SEND_CONNECTION_SERVICE_INFO | 0x10297 | |
| 100 | SEND_LAYER_CONFIGURATION | 0x10af6 | no-op stub |
| 115 | `[GAP]` unnamed | 0xfff1 | int32 -> setter 0x172a7; no name, no PPS field |
| 116 | `[GAP]` unnamed | 0x10013 | int32 -> setter 0x172ba; no name, no PPS field |

- **`[V]` per-id names for ids 5–114** are recovered from the MeterCore name
  chain at 0x11096 (FEAT-002), listed with their PPS fields in
  `scripts/out/middraw_recipes.json`. Off-table ids 1–4 are named from the
  separate rodata run at 0x1b270. **`[GAP]`** only ids 115–117 remain unnamed
  (no entry in the 0x11096 chain). `[V]/[GAP] [qnx-decompile]`

---

## Goal 3 — MIDDraw scene/field semantics and per-page recipes

Binary: `extract-image3/usr/bin/MIDDraw` (48,297,720 B, sha256 `5ea171e2…5519a63`).
It is byte-identical to `firmware/us/a14/extracted/qnx_fs/early/usr/bin/MIDDraw`,
the copy the earlier `emu-cluster-1to1` task analyzed, so that task's MIDDraw
addresses apply unchanged. `[V] [qnx-decompile]`
`scripts/analyze_middraw.py` reads the binary in seeks (relocations, code range
`0x154498..0x23e02d`, single rows); it never loads the 47 MB file at once. It also
reads the sibling MeterCore to tie every PPS field back to the MET id that writes
it, and writes `scripts/out/middraw_recipes.json`.

### Shared mechanics `[V] [qnx-decompile]`
- **PPS object.** MeterCore opens `/pps/pps_meter` (string 0x1d674) and fills it
  with `pps_encoder_*`. MIDDraw has no plain `/pps/pps_meter` string; the pieces
  `/pps/pps` (0x161ff4) and `@pps_met` (0x162156) are immediate operands, so the
  name is assembled on the stack. `[V]` strings, `[I]` assembly.
- **Field table.** MIDDraw has 401 rows at 0x2ffa240, 40 bytes each:
  `{char* name; int type (0=int, 1=string); …; int* int_dst @+0x18; char* str_dst @+0x20}`.
  There are 353 int fields and 48 string fields. All fields land in one state struct at
  **0x39e0d40**, confirmed because the page selector 0x1584f4 reads `ctx+0xa70`,
  which is the `interrupt_id` slot. Key offsets: `base_type +0x7c`, `interrupt_id +0xa70`,
  `display_num +0xa78`, `met_ign +0x20`, `powermode_type +0x18`, `screen_status +0x14`,
  `navi_condition +0xa4`, `navi_guide_state +0xa8`, `navi_guide_type +0xb0`,
  `navi_guide_icon +0xb4`, `navi_dist_unit +0xb8`, `navi_update_flag +0xbc`,
  `navi_imagepath +0x4c0` (string), `aa_navi_guide_status +0x5c0`,
  `cp_navi_guide_status +0x5c4`, `volume_value +0xa88`, `audiosource +0x1b54`.
- **Base pages.** The table at 0x2fdf2a0 has three 32-byte rows and is walked by
  0x156561. `base_type 6 -> BASIC (draw 0x15e724)`, `7 -> TBT1 (0x15f855)`,
  `8 -> AUDIO (0x15cb08)`. Any other `base_type` matches no row and draws no base
  page. `[V]`; "no row means nothing is drawn" is `[I]`.
- **Interrupt overlays.** The table at 0x2ffa020 has 104-byte rows and is looked up by
  0x156b62. `128 phone (0x15765f)`, `129 VR (0x157c55)`, `130 volume (0x157dc7)` and
  `132 nav (0x1570bc)` all draw into the INFORM scene. Any other non-zero id hits the
  fallback row 0x2ffa1c0, which selects the WARNING scene with no draw function.
- **Scenes loaded at init** (0x163d12 calls): WARNING, INFORM, BASIC, TBT1, AUDIO,
  DIAG. DMS, EYESIGHT, IND, OPENING, SET and TOP are never loaded.
- **MIDDraw reports the drawn page back to the meter ECU.** 0x161b26 calls
  `devctl(/dev/MeterCom fd, 0xc0080601, buf, 0xf0)`. Byte `+0x20` is 1 for
  base_type 7, 2 for base_type 8, and 0 otherwise. Byte `+0x22` is 2, 4, 8 or 1 for
  interrupt 128, 129, 130 or 132. This is the same 0xf0-byte DISPLIB buffer as in
  Goal 4: data at `+8+pos` with pos 0x18/0x1a, and mask bytes cleared at
  `+0x98/+0x9a`. `[V]` code, `[I]` meaning of the mask.

### Where `base_type` and `interrupt_id` come from (MeterCore) `[V] [qnx-decompile]`
- **No MET message sets `base_type`.** MeterCore 0xcf0d (log `basic_changed: %d -> %d`)
  reads two bytes from the meter-ECU receive struct at 0x22f360. Byte
  **+0x184 is `mml_transition_disp`**; byte +0x187 has no name in the field table.
  It looks the pair up in the table at 0x2268c0 (24-byte rows; 0x100 means "any"):

  | `mml_transition_disp` | recv byte +0x187 | base_type | on-enter callback |
  |---|---|---|---|
  | 0 | 0 | 0 (no base page) | – |
  | 1 | 0 | 0 (no base page) | – |
  | 1 | 1 | **7 TBT1** | 0xd00e |
  | 1 | 2 | **6 BASIC (compass)** | – |
  | 2 | any | **8 AUDIO** | – |

  On entering TBT1, 0xd00e calls 0xc2de or 0xbf09, which post a service message
  through 0x18067 (`MSG:send %s` -> POSIX mq `/core_service`). `[V]` call chain.
  `[I]` this is the nav-info request that MeterService answers with REPLY ids 41–45.
  `[I]` **The meter ECU, not the HU, decides which base page the HU draws.** It
  reports its choice as `mml_transition_disp` over `/dev/MeterCom`.
- **`interrupt_id` is arbitrated.** 0xad6b (log `interrupt_id: %d -> %d`) walks the
  table at 0x227020 (64-byte rows) in priority order 128, 132, 129, 130. A popup is
  shown when its *request* gate and its *enable* gate are both 1:

  | interrupt | request is set by MET id | enable getter | auto-clear |
  |---|---|---|---|
  | 128 phone | 66, 67, 74, 75 (call status/info, CarPlay call) | `intena_handsfree` | – |
  | 132 nav | 17 `SEND_ROUTE_GUIDANCE_INTERRUPT_MODE`, and only while base_type != 7 | `intena_tbt` | – |
  | 129 VR | 77, 78 (`SEND_VR_DISPLAY`, `SEND_VR_CHANGE_ICON`) | `intena_voice` | – |
  | 130 volume | 87 `SEND_VOLUME_DISPLAY` | `intena_volume` | 3000 ms |

  The enable bits are read through the pointer at 0x22f350. `[I]` They come from the
  meter ECU (`mml_intena`/`mml_intend`, recv bytes +0x185/+0x186).

### TBT / nav page and the "black page" `[V] [qnx-decompile]`
- **Stock path 0x15eddf** (script output: address, field, compare value):
  `dest` cmp 1 (0x15ee25), `navi_condition` cmp 2 (0x15ee75), `navi_guide_state`
  cmp 3 and cmp 4 (0x15eea6/0x15eeb5), `navi_update_flag` != 0 (0x15eec8),
  `navi_guide_icon` cmp 1 (0x15eef5), then `navi_imagepath`. If the path is non-empty
  and `strcmp` finds it differs from the cached copy at 0x300fc60, it is `strcpy`'d
  and loaded with **`0x164809(scene, texid 3, path)`**; texid 1 is loaded later.
  `navi_guide_type` cmp 1 (0x15f071) and `navi_dist_unit` 0..4 (0x15f104) pick the
  text and unit glyph. When `navi_guide_state` is 1 or 2, the function returns without
  drawing (0x15f2e5/0x15f2f8). Other states take the road-shield branch
  (`navi_road_shield_icon` cmp 1, 0x15f30b). `[V]` compares, `[I]` field meanings.
- **AA/CarPlay path 0x15f4f4** reads `aa_/cp_navi_guide_update_flag`,
  `*_next_turn_info_icon_flag` and `*_next_turn_distance_unit`, then loads texid 3.
- **Texture loader.** 0x164809 calls 0x167b28, which does `access(path)`,
  `img_lib_attach`, then `img_load_file` or `img_load_resize_file` (QNX libimg). On
  failure it logs `RMreference_get_texture_by_number NULL` or
  `RMtexture_get_bitmap NULL`.
- **`/tmp/naviImage%d.png` is not a MIDDraw string.** A chunked whole-file scan finds
  0 hits for `naviImage`. MIDDraw loads whatever path `navi_imagepath` holds.
  `navi_imagepath` (ctx+0x4c0) is read only in 0x15eddf, 0x15f4f4 and 0x18f668.
- **The producer is MeterService** (Goal 4). SocketTask 0x2415bc receives image bytes
  on a socket and formats `/tmp/naviImage%d.png` (index = base + counter). It writes
  the file with `open(0x301 = O_WRONLY|O_CREAT|O_TRUNC, 0644)` and `write`. It then
  sends a 1004-byte MET message `{int32 76; char path[1000]}`. In MeterCore, id 76
  `SOCKET_SEND_NAVI_IMAGE_UPDATE` (0xfcff -> 0x16ae3) copies at most 0x7f bytes into the
  `navi_imagepath` global 0x22d260 and clears bit 0 of the flag word 0x22dbb4.
- **The "black page"** is TBT1 selected (base_type 7) with a stock-path gate unmet.
  That happens when `navi_condition != 2`, when `navi_guide_state` is 1 or 2, or when
  `navi_update_flag` is 0. The AA/CP path with no texture also gives it.
  Live evidence matches: emu-cluster-1to1 shots n02, n04, n05 and n07 were black, and
  n01, n03 and n06 drew only the "mi" unit glyph. `[V meter]` (prior task).

### Per-page recipes `[qnx-decompile]`
"Real source" is what the firmware does. "Emulator write today" is the PPS stand-in
that reproduces the frame. MET ids come from the MeterCore handler-write map:
`[V]` static, depth-1 callee walk, names from the MeterCore name chain 0x11096.

| page | selector | real source | MET ids -> PPS fields | emulator write today | observed |
|---|---|---|---|---|---|
| Compass (BASIC) | base_type 6 | meter ECU `mml_transition_disp=1`, byte+0x187=2 `[V]` | 13 -> `navi_condition`(=2); 18 -> `navi_vehicle_direction`, `navi_direction_text/icon`, `navi_vehicle_positon_valid`, `speed_limit*` | `base_type 6; navi_condition 2; navi_vehicle_direction N` | drawn `[V meter]` |
| TBT1 turn arrow | base_type 7 | meter ECU `(1,1)` `[V]` | 13 `navi_condition`=2; 41 `navi_guide_state`=3/4; 15 `navi_distance`, `navi_dist_unit`, `navi_update_flag`; 16 `navi_update_flag`=1; 43 `navi_guide_icon`=1, `navi_guide_type`, `navi_guide_point_name`, `navi_exit_num`; 42 `navi_road_name`, `navi_road_shield_icon`; **76 `navi_imagepath`=`/tmp/naviImageN.png`** (file exists, PNG, path differs from the last one) | `base_type 7; navi_condition 2; navi_guide_state 3; navi_update_flag 1; navi_guide_icon 1; navi_dist_unit 1; navi_imagepath /tmp/naviImage0.png` | only "mi" `[V meter]`; arrow and text **[GAP]** |
| TBT1 black page | base_type 7 | same | any of: 13 with `navi_condition`!=2, 41 with state 1/2, `navi_update_flag` 0 | `base_type 7; navi_update_flag 0` | black `[V meter]` |
| TBT1 road-shield / map | base_type 7 | same | 41 `navi_guide_state` 0 or >=5; 42 `navi_road_shield_icon`=1; 76 image | as above with state 0 | black **[GAP]** |
| AA TBT | base_type 7 | same | 70 `aa_navi_connection_state`, `aa_navi_guide_status`; 19 `aa_navi_guide_status`; 21 `aa_navi_guide_next_turn_distance(_unit)`, `aa_navi_guide_update_flag`; 44 `aa_navi_guide_next_turn_info_icon_flag`, `..._road_name`; 76 image | `aa_*` fields | black **[GAP]** |
| CarPlay TBT | base_type 7 | same | 72 `cp_navi_connection_state`, `cp_navi_guide_status`; 23 distance/unit/update; 45 icon flag, road name; 76 image | `cp_*` fields | black **[GAP]** |
| AUDIO (per source) | base_type 8 | meter ECU `mml_transition_disp=2` `[V]` | 30 `audiosource` (0x4015 FM, 0x4016 AM, 0x4009 BT, 0x4004 USB, 0x400b AUX, 0x4024 CarPlay, 0x4023 AA, 0x4006 iPod `[V]` prior); then the source's ids from the Goal 4 feed map, e.g. 49 `fmfrequency`, 50 `fmradiostatus`, 46/48 AM, 31–35 BT, 54–59 USB, 97 AUX | `base_type 8; audiosource …; fmfrequency 93300` | drawn `[V meter]`; title/artist text **[GAP]** |
| Nav popup | interrupt 132 | MeterCore arbiter: MET 17 request, `intena_tbt`, base_type != 7 | 17; then the TBT fields above | `interrupt_id 132` + TBT fields | "mi" only `[V meter]` |
| Phone popup | interrupt 128 | MET 66/67/74/75 request, `intena_handsfree` | 66 `telcallStatus`; 67 `phonestatus`, `telcallerdisplay`, `tellabel`, `telfirstname/lastname/phonenumber`; 68 `telby`; 74/75 CarPlay call | `interrupt_id 128; phonestatus 1; telcallStatus 2..5` | drawn; caller name **[GAP]** |
| VR popup | interrupt 129 | MET 77/78 request, `intena_voice` | 78 `vr_change_icon` | `interrupt_id 129; vr_change_icon 1/2` | drawn `[V meter]` |
| Volume popup | interrupt 130 | MET 87 request, `intena_volume`, auto-clear 3000 ms | 87 `volume_icon`, `volume_mute`, `volume_value` | `interrupt_id 130; volume_value 13; volume_mute 2` | drawn `[V meter]` |
| WARNING | any other id | not produced by the MeterCore arbiter, which only emits 0/128/129/130/132 `[I]` | – | `interrupt_id 131` | generic frame `[V meter]` |
| Blank | – | `met_ign` is a uart_recv field (MeterCore name list at 0x1ddd4) `[V]`; `powermode_type` is set by pwrctrl (`pps: powermode_type set %d`) `[V]` | – | `met_ign 0` or `powermode_type 1/2` | black `[V meter]` |

---

## Goal 4 — HU -> cluster feed chain and per-app feed map

`scripts/analyze_feed.py` covers `extract-boot/usr/lib/libdispmet.so`,
`extract-boot/usr/bin/MeterService`, the HU binaries that link libdispmet,
`basefs-swfs/` and `headunit-emu/linux-hmi`. It reuses `analyze_middraw.metercore_map`
for the MET id -> PPS map.

### Correction: two channels, and `/dev/MeterCom` does not carry app data `[V] [qnx-decompile]`
The plan assumed `DISPLIB_Met_Send -> /dev/MeterCom -> MeterCore`. The binaries show
two separate channels:

**A. App data -> HU-drawn cluster pane (MeterService -> MeterCore -> PPS -> MIDDraw).**
1. A native service (radio, BT audio, nav, …) publishes on the service container.
   MeterService links 30 `lib*svcontainer.so` service libraries.
2. MeterService builds a 1004-byte (0x3ec) MET message `{int32 data_id; payload[1000]}`.
   MsgPassingTask copies it to offset **+0x18 of a 1032-byte (0x408) buffer**; the
   first two u16 fields are 0. It sends with `MsgSend(coid, buf, 0x408, NULL, 0)`
   (site 0x2a368b) to the QNX name **`meter_msg_passing`**, with a 2 s
   `TimerTimeout` on send and reply. `meter_msg_passing` is also present in MeterCore
   (0x1b2c9).
3. MeterCore `msgctrl_thread` dispatches on `data_id` through the MET table at
   0x227760 (FEAT-001). The handler writes a global, and the PPS encoder publishes
   `/pps/pps_meter`, which MIDDraw reads.
4. The reverse direction is MeterCore `MSG:send %s` -> POSIX mq **`/core_service`**,
   which MeterService receives (0x2a3a54). `[I]` These are the NaviGet* requests that
   come back as REPLY ids 41–45.
- MeterService does **not** contain `/dev/MeterCom` (0 hits). `[V]`

**B. `/dev/MeterCom` = the HU <-> meter-ECU byte channel (devc-metermid).**
- `devc-metermid` (extract-image3) is the resource manager for `/dev/MeterCom`. Its
  usage text is "share a single UART port among different applications". It drives
  `/dev/ser3` through `libgmslSerializerLib` and logs a ~20 ms UART cycle.
- **HU -> meter: `DISPLIB_Met_Send`** in libdispmet.so (0x17e0; Init 0x14d0, End 0x1c00,
  open 0x1fb0, which references `/dev/MeterCom` at 0x2006). The call is
  `DISPLIB_Met_Send(int snd_num, const item[snd_num], ctx*)`. Each item is 8 bytes,
  `{u8 id; u8 data; …}`, with id <= 0x3c. Each id is translated through
  `C_ConvertSndIdBytePos` (41 rows of `{int id; u16 pos; u8 mask}`) into a 0xf0-byte
  buffer: `data` goes to `+0x08+pos` and `mask` to `+0x80+pos`; the bytes
  `+0x80..0xef` are preset to 0xff. The buffer is sent with
  **`devctl(fd, 0xc0080601, buf, 0xf0, NULL)`**, up to 4 tries 20 ms apart. Sample
  rows: `3:0x44`, `4:0x50`, `18:0x42`, `36:0x34/mask 0xf8`, `49:0x6d/0xfe`; the full
  list is in the script output.
- The only binaries that NEED libdispmet.so are `extract-boot/{acn, stc, system_setting, tmm}`.
  MIDDraw uses the same devctl for its page report (Goal 3).
- **Meter -> HU:** MeterCore `metctrl_thread` calls `devctl(/dev/MeterCom, 0xc0080602, 0x198)`
  every 20 ms (emu-cluster-1to1 evidence 5.5). That receive fills the uart_recv struct
  0x22f360, which carries `mml_transition_disp` (+0x184), `mml_intena` (+0x185),
  `mml_intend` (+0x186), `met_ign`, `dest`, `vehicle_model`, `tft_size` and other
  fields. `[V]` names and offsets; `[I]` that the payload maps 1:1 onto the struct.
- **devc-metermid has a fake-UART debug mode** whose thread opens
  **`/pps/metdebug?wait,delta`** (name `metdebug` at 0x20b020, states
  AWAIT_OPEN/AWAIT_READ/READ_PROC, log `Tx[%03d] <- Rx[%03d]=0x%02X`). `[V]`
  **[GAP]** The command-line switch that enables it and the attribute format of the
  `metdebug` object are not recovered.

### Per-app feed map `[qnx-decompile]`
Chain: Director AIR SWF service package -> service container -> MeterService
`lib*svcontainer.so` -> MET id (MsgSend `meter_msg_passing`) -> `/pps/pps_meter` field.
Service libs, MET names and PPS fields are `[V]`. The app-to-lib grouping is
`[I]`: it is name-based (lib name and MET name tokens).

| app | Director SWF package (refs) | MeterService lib | MET ids | PPS fields (abridged) |
|---|---|---|---|---|
| Stock navigation | `navi` (998) | libNaviServicesvcontainer | 6, 12, 13, 14, 15, 16, 17, 18, 41, 42, 43, 76 | `navi_condition`, `navi_guide_state/icon/type/point_name`, `navi_exit_num`, `navi_road_name/shield_icon`, `navi_distance`, `navi_dist_unit`, `navi_update_flag`, `navi_imagepath`, `navi_vehicle_direction`, `navi_direction_text/icon`, `speed_limit(_icon_type)` |
| Android Auto | `androidauto` (182) | libAndroidAutoServicesvcontainer | 19, 20, 21, 44, 70, 71 | `aa_navi_*`, `androidautoconnectstate`, `tracktitle/artistnameandroidauto` |
| CarPlay | `carplay` (270) | libCarPlayServicesvcontainer | 22, 23, 45, 72, 73, 74, 75 | `cp_navi_*`, `carplayconnectstate`, `tracktitle/artistnamecarplay`, `carplaytel*` |
| FM/AM/HD radio | `usradio` (396) | libUsRadioSvcsvcontainer | 46–53, 114 | `amfrequency`, `fmfrequency`, `am/fmradiostatus`, `fmhdradioon`, `stationnameradio`, `songnameradio`, `*bank_no` |
| SiriusXM | `sdars` (606) | libSdarsSvcsvcontainer | 60–65 | `channelnamesxm`, `songnamesxm`, `sxmstatus`, … |
| DAB / DTV | `dab` (214) / `dtv` (308) | libDab/libDtv | 101–104 / 105–107 | `dab*`, `dtv_*` |
| Bluetooth audio | `btaudio` (102) | libBTAudioSvcsvcontainer | 31–35 | `btconnectstate`, `tracktitlebta`, `artistnamebta`, `btaplaystate`, … |
| iPod | `ipod` (190) | libIpodSvcsvcontainer | 36–40 | `ipodconnectstate`, `tracktitleipod`, … |
| USB audio/video | `solidmv` (168) | libSolidMVSvcsvcontainer | 54–59 | `usbconnectstate`, `usbdevicestate`, `tracknameusbaudio`, `usbplaymode`, … |
| CD/DVD | `deck` (374) | libDeckSvcsvcontainer | 79–86 | `cd*`, `dvd*` |
| AUX | `extin` (42) | libExtinSvcsvcontainer | 97 | `auxconnectstate` |
| Starlink / CarLife / WeLink | `starlink_app` / `carlife` / `welink` | libStarlink / libCarLifeApi / libWeLinkApi | 69 / 109–110 / 111–112 | `*starlink`, `carlife_*`, `welink_*` |
| Phone | `telephone` (980) | libTelephoneServicesvcontainer | 66, 67, 68 | `telcallStatus`, `phonestatus`, `telcallerdisplay`, `tellabel`, `tel*name`, `telby` |
| Voice recognition | `nms_voicerecognition(hmi)` | libVoiceRecognition(Hmi)svcontainer | 77, 78 | `vr_change_icon` (+ interrupt 129 request) |
| Volume popup | `voldisp` (34) | libVolumeDispsvcontainer | 87 | `volume_icon`, `volume_mute`, `volume_value` (+ interrupt 130) |
| Audio source | `mediator` (68) | libModeMediatorServicesvcontainer | 30 | `audiosource` |
| Driver attention (DRUF) | `drufla/drufdrows/drufrefre` | libDruf*svcontainer | 24–29 | `inattention_*` |
| Clock | `clocktime` (88) | libClockSettingsvcontainer | 11 | `datetime_format/hour/minute` |

- **HMI side.** The Director AIR SWFs are `swf_1eb2e0_FWS_v21` (14.8 MB) and
  `swf_e80000_FWS_v14` (3.6 MB). Each references 63 `model.service.<pkg>` packages
  through `ServiceContainer.ane` and `libHMIsvcontainer.so`. In the emulator, the
  Linux HMI reaches the same bus as `/dev/service_bus` (`linux-hmi/README.md` line
  104, `guest/console.sh`; `guest/firmware-hmi.py` registers a `svcontainer`
  listener). `[V]` strings. `[I]` The SWF never addresses MeterService or MeterCore;
  both the HMI and MeterService subscribe to the same native services.
- The 9 carved `*_CWS_*` copies are not zlib streams; each has a byte-identical-size
  `*_FWS_*` twin, and the script surveys that twin instead. `[V]`

---

## Ready to fold into the emulator

Every item below is grounded in the Goal 1–4 evidence above `[qnx-decompile]`. Each
item carries its own `[V]`/`[I]`/`[GAP]` tag.

The emulator's cluster data and page control are a set of direct PPS writes:
`gr86_serial_rpc --meter-set` and `cluster-page.ps1`. The Steering Wheel buttons are
the Phase-2 stand-in: the **A14Panel "GR86 Controls" window, Steering Wheel section,
clicked by `.agents/tasks/stage2-apps/p2-press.ps1`**, which drives a PPS page cycle.
The virtual UART peer `headunit-emu/tools/graphics/stock_boot_adapter/qemu_uartmid.py`
models only the devc-uartmid EXFM boot frames.

### Goal 1: switch press -> page change
1. **Replace the page-cycle stand-in with the meter-ECU page bytes.** Up/Down/Left/Right
   in A14Panel (p2-press.ps1 -> `cluster-page.ps1 -Next/-Prev`) should stop writing
   `base_type`. The page the HU draws is chosen by MeterCore 0xcf0d from meter-ECU
   receive bytes `mml_transition_disp` (+0x184) and +0x187, using the table at
   0x2268c0: `(1,2) -> 6 compass`, `(1,1) -> 7 TBT`, `(2,*) -> 8 audio`,
   `(0,*)/(1,0) -> none`. A button press should produce the next
   `(mml_transition_disp, +0x187)` pair. `[V]` table. **[GAP]** The car's cycle order
   and which physical switch advances it belong to the meter ECU firmware, which is not
   in the dump.
2. **Feed the bytes on the real channel, in this order of fidelity:**
   (a) a meter-ECU peer behind devc-metermid (`/dev/ser3` over GMSL, 0xc0080602 receive).
   No emulator peer exists for that port today. `qemu_uartmid.py` is the devc-uartmid
   EXFM port and should stay boot/ACC only.
   (b) devc-metermid's built-in fake UART fed from **`/pps/metdebug`**. **[GAP]** The
   enable switch and the attribute format are unknown.
   (c) Fallback, as today: write `base_type` 6/7/8 to `/pps/pps_meter`, but label it
   as standing in for `mml_transition_disp`.
3. **Select/Back.** MIDDraw has no select action. Back (popup dismiss) belongs to the
   MeterCore interrupt arbiter. Enable bits `intena_*` and end bits come from meter-ECU
   bytes `mml_intena`/`mml_intend` (+0x185/+0x186) `[I]`. Keep `interrupt_id 0` as the
   fallback until (a) or (b) works.
4. **The CAN/UART switch path stays a [GAP].** The `CANMID_UART` opcode map (FEAT-001)
   is still unresolved, and FEAT-002 found no link from it to page selection. The
   page decision reaches the HU as `mml_transition_disp`, not as a MET id. `[I]`

### Goal 2: MET ids
5. **Use the recovered MET id -> name map.** The MeterCore name chain 0x11096 names
   ids 5–114; off-table ids 1–4 (`SEND_CSTM_UNIT`/`SEND_XMODE_SW`/`SEND_ISS_SW`/
   `SEND_VDC_SW`) are named from the separate rodata run at 0x1b270 (FEAT-001); ids
   115–117 stay unnamed. Together these resolve the FEAT-001 "per-id semantic names"
   [GAP] for 1–114. The 5–114 map (with PPS fields) is in
   `scripts/out/middraw_recipes.json` (`metercore.met[*].name`, `.pps_fields`). The community offset 0x327760 is the
   Ghidra image base 0x100000 plus the real vaddr 0x227760. `[V]` arithmetic.
6. **Inject app data as MET messages** instead of PPS writes, when a guest helper is
   available. Send `MsgSend(name_open("meter_msg_passing"), buf, 0x408)` with `buf+0x18`
   = `{int32 data_id; payload}`. This exercises MeterCore's handlers, PPS encoder,
   interrupt arbiter and 3 s volume auto-clear, none of which direct PPS writes reach.
   **[GAP]** Payload layouts beyond `+0 int32` (FEAT-001 accessor 0xe355), the id 76
   path string, and the 272-byte id 45 struct are not decoded.

### Goal 3: pages
7. **Nav/TBT recipe.** Keep the TBT1 field set in `cluster-page.ps1 tbt-stock`:
   `base_type 7; navi_condition 2; navi_guide_state 3|4; navi_update_flag 1;
   navi_guide_icon 1; navi_dist_unit 0..4`. Write a **new** `navi_imagepath` value
   each time, because MIDDraw only reloads when `strcmp` sees a change. Point it at a
   real PNG at `/tmp/naviImage<N>.png`; that path is MeterService's MET 76 contract.
   Do not send the full TBT item set back to back with the 132 popup; see the
   degradation note in prior evidence 4.7. `[V]` gates and strcmp, `[I]` sequencing advice.
8. **Check the guest's libimg codec set before treating the arrow as a renderer
   bug.** MIDDraw loads the path with `img_load_file`. `extract-image3` and
   `extract-boot` have no `img.conf` or `img_codec_png.so`. `extract-real` has
   x86-64 `/etc/system/config/img.conf` and `/lib/dll/img_codec_png.so`. Stage them in
   the QNX guest and confirm `RMtexture_get_bitmap NULL` disappears from slog. `[I]`
   This is the leading candidate for the TBT-image [GAP]; the ETC2 texture limit
   (prior 4.2) is the second.
9. **Popups follow the arbiter.** Nav popup 132 is suppressed while base_type is 7.
   Volume 130 should auto-clear after 3000 ms. Add both behaviors to the switcher so
   it matches MeterCore. `[V]`

### Goal 4: feed per app
10. **Nav/TBT.** MET 13, 41, 42, 43, 15, 16, 76 (plus 17 for the popup and 18 for the
    compass) map onto the PPS fields in the Goal 3 table. Source service: NaviService.
    `[V]` ids and fields, `[I]` service grouping.
11. **Audio.** MET 30 `audiosource`, then the per-source ids (FM 49/50/51/47, AM 46/48,
    BT 31–35, USB 54–59, iPod 36–40, AUX 97, CarPlay 72/73, AA 70/71). On the Linux side
    these mirror the same service packages the Director SWF uses (`usradio`,
    `btaudio`, `solidmv`, …), so the emulator's offline audio/radio services
    (`linux-hmi/guest/offline_audio.py`, `linux-hmi/radio_runtime.py`) are the right upstream for a
    MeterService-shaped feeder. `[I]`
12. **Volume.** MET 87 `{volume_icon, volume_mute, volume_value}`; the interrupt
    request fires 130 with `intena_volume`. `[V]`
13. **Phone and VR.** MET 66/67/68 (popup 128) and 77/78 (popup 129). `[V]`
14. **HU -> meter-ECU settings** (not drawn by MIDDraw) go through `DISPLIB_Met_Send` ->
    `devctl 0xc0080601` on `/dev/MeterCom`, from acn, stc, system_setting and tmm. The
    emulator needs a `/dev/MeterCom` sink only if those apps block on devctl failures.
    `[I]`

### Consolidated [GAP] list after FEAT-002
- Meter-ECU page-cycle order and which physical switch advances `mml_transition_disp`
  (meter ECU firmware not in the dump).
- Name of uart_recv byte +0x187 (the base page sub-selector).
- devc-metermid fake-UART enable switch and `/pps/metdebug` attribute format.
- Exact `MsgSend` header semantics in the first 0x18 bytes of the 0x408 buffer, beyond
  the two zero u16 fields.
- Per-id MET payload layouts other than the int32 accessor and the id 76 path.
- TBT arrow/map/text rendering in the emulator (libimg codec candidate above; ETC2
  second).
- AUDIO track/station/artist text and caller-name rendering (prior evidence 4.4/4.5).
- CANMID_UART nav opcode map and the CAN opcode -> MET id link (carried from FEAT-001).
- MeterCore off-table ids 1–4 handler entry points (carried from FEAT-001).
