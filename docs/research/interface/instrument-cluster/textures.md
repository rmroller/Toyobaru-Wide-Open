# MIDDraw texture bank

Offline extraction decoded all 25 stored bitmaps. See local-data/graphics/cluster-textures/ for the contact sheet and individual PNGs. Pixel orientation follows storage order. Scene assignment for each texture still needs runtime evidence.

## 1. TEXTURE STORAGE — embedded bank, RM structure walk [V]

### RM API resolved by string xref

The RM functions exist only as log strings; code xrefs to them (RIP-relative scan) pin the functions:

| String (vaddr) | Xref site | Function |
|---|---|---|
| `RMworld_get_reference is NULL!!!` 0x2413f8 | 0x16476e | RMworld_get_reference = **0x16bb21** (returns `[world+0x40][id]`) |
| `RMreference_get_texture_by_number NULL: texid=%d` 0x241498 | 0x1648b1 | RMreference_get_texture_by_number = **0x16b74c** (`[ref+0x10][texid*16+8]`) |
| `RMtexture_get_bitmap NULL: texid=%d` 0x2414d0 | 0x1648e8 | RMtexture_get_bitmap = **0x16262d** (returns `[texture+0x58]`) |
| `RMreference_get_text_area_by_number …` 0x241458 | 0x1647f5 | text-area path uses `[ref+0x0]` array via 0x16b7ac |
| `RMlanguageList_set_current %d` 0x2413d5 | — | multilingual text lists |

### RMworld (global at 0x2fde020, .data)

`[world+0]` = 13 references; name array `[world+0x48]` → strings at 0x11b1fd0+: `AUDIO BASIC DMS EYESIGHT IND INFORM OPENING SET TBT1 TOP WARNING DIAG OPENING1`. Each reference: `{+0x0/+0x8/+0x10/+0x18 = entry arrays (16-B entries), +0x28 = texture count, +0x2c = second count}`.

Texture counts (`[ref+0x28]`): AUDIO 2, BASIC 2, DMS 3, EYESIGHT 2, IND 1, INFORM 4, OPENING 1, SET 1, TBT1 4, TOP 2, WARNING 3, DIAG 1, OPENING1 1 = **27 texture objects** (BSS, 0x60-B stride, e.g. AUDIO's at 0x301b660/0x301b6c0). DIAG and OPENING1 have `[ref+0x2c]=0` and no backing bitmap → **25 real bitmaps**.

### 25 static bitmap descriptors (table at 0x2ef7b00, 0x80-B entries) [V]

Layout: `+0x4 w (u32), +0x8 h (u32), +0xc format id (u8), +0xd mip count (u8), +0x10 pixel data ptr (u64)`. Full dump (script `work\bitmap_table.py`):

| # | format | size | data vaddr | bytes |
|---|---|---|---|---|
| 0,1,5 | RGBA8 | 272×480 | 0x251d20, 0x2d1520, 0x3b24e0 | 3×522,240 |
| 2 | ETC2_RGBA8 | 512×256 | 0x350d20 | 131,072 |
| 3 | RGBA8 | 69×22 | 0x370d20 | 6,080 |
| 4 | ETC2_RGBA8 | 512×512 | 0x3724e0 | 262,144 |
| 6 | ETC2_RGBA8 | 1024×2048 | 0x431ce0 | 2,097,152 |
| 7,8,10 | ETC2_RGBA8 | 64×128, 256×512 ×2 | 0x631ce0… | 8,192 / 2×131,072 |
| 9 | RGBA8 | 71×65 | 0x653ce0 | 18,464 |
| 11 | ETC2_RGBA8 | 31×226 | 0x678500 | 7,296 |
| 12,14 | RGBA8 | 44×44 ×2 | 0x67a180, 0xa7bfc0 | 2×7,744 |
| 13 | ETC2_RGBA8 | 2048×2048 | 0x67bfc0 | 4,194,304 |
| 15 | ETC2_RGBA8 | 512×512 | 0xa7de00 | 262,144 |
| 16 | ETC2_RGBA8 | 1024×2048 | 0xabde00 | 2,097,152 |
| 17 | ETC2_RGBA8 | 512×64 | 0xcbde00 | 32,768 |
| 18 | ETC2_RGBA8 | 1024×1024 | 0xcc5e00 | 1,048,576 |
| 19,24 | ETC2_RGBA8 | 256×256 ×2 | 0xdc5e00, 0x10ea4c0 | 65,536 / 23,360 |
| 20 | RGBA8 | 512×1024 | 0xdd5e00 | 2,097,152 |
| 21 | ETC2_RGBA8 | 512×128 | 0xfd5e00 | 65,664 |
| 22 | RGBA8 | 512×512 | 0xfe5e80 | 1,048,576 |
| 23 | RGBA8 | 67×67 | 0x10e5e80 | 17,984 |

Pixel byte ranges are contiguous (gap between consecutive data pointers == format×size, e.g. 2048×2048 ETC2_RGBA8 = (2048/4)²×16 = 4 MiB exactly). **Total ≈ 14.6 MB embedded in the executable segment (0x251d20–0x10ff000).** All mips=1.

### Format descriptor table (0x2cbf440, 10×24-B entries) [V]

Looked up by `bitmap.fmt` in the upload path (0x180ed2): `0=RGBA/U8, 1=RGB/U8, 2=RGBA/U4444, 3=RGBA/U5551, 4=RGB/U565, 5=LUMINANCE_ALPHA, 6=LUMINANCE, 7=RED/U8, 0x12=ETC2_RGBA8, 0x17=ETC2_RGB8`. Upload: `glTexImage2D` (call site 0x1724aa) for uncompressed, `glCompressedTexImage2D` (0x172519) for 0x12/0x17, in a mipmap loop (0x1723ec–0x172533). Only ids 0 and 0x12 are actually used by the 25 descriptors.

### No file-backed texture resources [V]

- Absolute-path strings in the whole binary are only IPC/sync: `/dev/screen/0/blt-%d` 0x240e7c, `/dev/shmem/platform/screen_initialized` 0x240eb0, `/dev/shmem/platform/firstMeterDrawing` 0x240f98, `/semMeterDraw` 0x240f52, `/dev/MeterCom` 0x24110d, `/pps/ppsH` 0x161ff4, plus build-time `C:/wtle/fontdata/` 0x23e043 (Monotype WorldType layout path, compiled in).
- Magic scan of all 48 MB: PNG/JPEG/GIF/BMP/DDS/KTX/PVR/ATF/PKM = **0 hits**. Fonts are also embedded (Monotype `WhiteSquare Font TC` 0x11eb525, `Ellipsis Font` 0x11ee36d; OpenType/CFF `OTTO` at 0x20a4a8, 0x2272e6, 0x1484534, 0x1b1dc66).
- The only file-I/O imports are: `open/read` (MeterCom, PPS, shmem), `fopen` ×4 — one is `/dev/shmem/platform/firstMeterDrawing` (0x16157b), the other three (`"rb"`, 0x1ac753/0x1ce916/0x1f172e with adjacent `fread`) sit inside the embedded Monotype font library's checksum-validated file loader (dead for fonts since they're compiled in), and `access`+`img_load_file`+`img_load_resize_file` — the navi image channel (Q4(c)).
- No resource files exist next to MIDDraw in the early tree (`early\usr\bin`: devc-i2cmid, devc-metermid, gpioUtil, gviftxInit, ham, MeterCore, MIDDraw, PDMD, PFS, tmd — binaries only).

## 2. TEXTURE FORMAT [V]

Raw pixel arrays, no container/headers: **RGBA8** (8 textures, incl. all three 272×480 strips and the 512×1024/512×512 color art) and **ETC2_RGBA8** (17 textures, incl. the 2048×2048 and both 1024×2048 gauge atlases). ETC2 sizes are block-padded ((w+3)/4·(h+3)/4·16 B; verified on the 31×226 outlier = 7,296 B). ETC2_RGB8 (0x17) and the 16-bit/palette formats exist in the descriptor table but are unused. Single mip level; the upload loop supports mip chains but none ship. Numbering: `texid` 0..n-1 per scene, bounds check `texid ≤ [ref+0x28]−1` in the lookup wrapper (0x164872–0x164886).

## 4. CLUSTER CONTENT PATH — how MIDDraw receives what to draw [V]

**(a) MeterCom data channel.** MIDDraw `middle_open`s `/dev/MeterCom` (0x24110d; driver devc-metermid) and a read thread `read()`s frames into a 0x5000-B buffer at 0x39e42e0 with 30 ms×3 → 100 ms → 1 s retry backoff (0x160604–0x1606a0). Producers: MeterAppSvc (`libMeterAppSvcsvcontainer.so` structures: layout, ECO gauge, units, telltales, TBT interrupt) via `libdispmet` `DISPLIB_Met_Send(id, data, cnt, hitCount)`. This is the sanctioned vehicle-data channel (~80 SEND_* ids per the MeterAppSvc catalog).

**(b) PPS field channel.** MIDDraw opens a PPS object (`pps %s open ok fd=%d` 0x2412eb; `/pps/ppsH` 0x161ff4; override `-p PPS file path custom` in the getopt usage 0x240c78–0x240df6) and runs a dispatch loop (0x1621bb–0x1622a9) mapping ~200 field names (table 0x23f1ec–0x240b92) to state buffers via `pps_decoder_get_int/get_string`. Fields include all telltales `tt_*`, EyeSight `eye_*`, `dms_*`, `speed_limit*`, audio metadata, and the **AA/CarPlay guidance structures**: `aa_navi_guide_status`, `aa_navi_guide_update_flag`, `aa_navi_guide_next_turn_info_icon_flag`, `..._distance_unit`, `..._road_name`, `..._distance`, `aa_navi_connection_state` (+ `cp_` twins), 0x23f4df–0x23f692. Sanctioned route-guidance = set these fields from the Linux-side navi/AA services, exactly what stock software does.

**(c) `navi_imagepath` file channel — the file-backed texture exception.** PPS string field `navi_imagepath` (0x23f4d0) lands in a state buffer (+0x4c0); on change (strcmp/strcpy against a "currently loaded" buffer, e.g. 0x300f080), four call sites of the loader wrapper **0x164809** (0x15750b, 0x15ef76, 0x15f394, 0x15f68f — texid 1/2/3, scene refs per caller [I: TBT/TOP-class scenes]) run:
- `RMreference_get_texture_by_number` + `RMtexture_get_bitmap` → embedded bitmap's **width/height** (the slot's fixed geometry),
- **0x167b28**: `access(path,F_OK)` → `img_lib_attach` → `img_load_file` (probe) → `img_load_resize_file` (decode + resize to the slot dims, forced RGBA32, `size = w*h*4`) — i.e. **any QNX-libimg-decodable image file (BMP/GIF/JPEG/PNG…) at an arbitrary filesystem path**,
- result stored in the GL texture table at **0x39e9340** (240 B per scene = 10 slots × 24 B), uploaded with `glTexSubImage2D` (GL_TEXTURE_2D, function 0x167901) on the next frame.

**P5 input:** owner content reaches the cluster by **(c) directly** (drop an image file + set `navi_imagepath`/guidance fields — the stock, unauthenticated mechanism used for AA/CarPlay/navi maneuver icons; needs code execution on the QNX side to write the file and PPS attribute, e.g. via the committed debug-hook/updater pathway) and by **(a)/(b)** for everything data-driven (icon states, gauges, TBT text/flags). Replacing the fixed gauge faces/telltales themselves = the Q3 early.ifs rebuild. Both routes are real; (c) is zero-patch and should be tried first on a bench unit.

## Decoded texture IDs and observed content

Scene assignment per descriptor is **not statically determinable** [GAP]: the RMtexture objects that
bind scene texid → bitmap descriptor live in BSS (`[texture+0x58]` filled at runtime), and the report
establishes only per-scene texture-object counts. Resolving it needs either an xref walk of the
descriptor-table initialization code or a runtime dump on a bench unit. The `probable content` column
below is from visual inspection of the decoded PNGs [I]; scene hints derive from that content.

RM scene texture-object counts (report §1 [V]): AUDIO 2, BASIC 2, DMS 3, EYESIGHT 2, IND 1, INFORM 4,
OPENING 1, SET 1, TBT1 4, TOP 2, WARNING 3, DIAG 1, OPENING1 1 = 27 objects; DIAG and OPENING1 have no
backing bitmap → 25 bitmaps.

| # | format | size | data vaddr | PNG | probable content [I] |
|---|---|---|---|---|---|
| 0 | RGBA8 | 272×480 | 0x251d20 | tex_00_272x480_RGBA8.png | ordered-dither gray pattern (gradient-dither overlay strip) |
| 1 | RGBA8 | 272×480 | 0x2d1520 | tex_01_272x480_RGBA8.png | vertical color-gradient ramps (cyan/magenta/yellow/green) |
| 2 | ETC2_RGBA8 | 512×256 | 0x350d20 | tex_02_512x256_ETC2_RGBA8.png | small text/number glyphs + black banner bar (TBT-class strip) |
| 3 | RGBA8 | 69×22 | 0x370d20 | tex_03_69x22_RGBA8.png | small green text label ("BATTERY"-class) |
| 4 | ETC2_RGBA8 | 512×512 | 0x3724e0 | tex_04_512x512_ETC2_RGBA8.png | gauge face: dial circles, tick arcs, "EST. EV" numerals, car icon |
| 5 | RGBA8 | 272×480 | 0x3b24e0 | tex_05_272x480_RGBA8.png | gray field with white/black rects (placeholder/mask strip) |
| 6 | ETC2_RGBA8 | 1024×2048 | 0x431ce0 | tex_06_1024x2048_ETC2_RGBA8.png | EyeSight atlas: lead-car icons, lane-departure lanes, steering-wheel overlays, "EYESIGHT-IS" curve labels → EYESIGHT scene |
| 7 | ETC2_RGBA8 | 64×128 | 0x631ce0 | tex_07_64x128_ETC2_RGBA8.png | small dark vehicle-icon variants |
| 8 | ETC2_RGBA8 | 256×512 | 0x633ce0 | tex_08_256x512_ETC2_RGBA8.png | app/menu icons (weather, snow, butterfly, radio, eco leaf, camera) → INFORM-class |
| 9 | RGBA8 | 71×65 | 0x653ce0 | tex_09_71x65_RGBA8.png | small rounded-rect + white gradient chip |
| 10 | ETC2_RGBA8 | 256×512 | 0x658500 | tex_10_256x512_ETC2_RGBA8.png | telltale column: HBA, ABS, BRAKE, steering, lamps → WARNING/IND-class |
| 11 | ETC2_RGBA8 | 31×226 | 0x678500 | tex_11_31x226_ETC2_RGBA8.png | narrow icon strip, small car/steering rows with tiny labels |
| 12 | RGBA8 | 44×44 | 0x67a180 | tex_12_44x44_RGBA8.png | solid white opaque square (fill/blank texture) |
| 13 | ETC2_RGBA8 | 2048×2048 | 0x67bfc0 | tex_13_2048x2048_ETC2_RGBA8.png | master telltale/warning atlas: seatbelt, DAW, PMET, BRAKE, ABS, TPMS, PARK, EyeSight cameras, lane graphics → WARNING scene |
| 14 | RGBA8 | 44×44 | 0xa7bfc0 | tex_14_44x44_RGBA8.png | solid black square w/ alpha (fill/blank texture) |
| 15 | ETC2_RGBA8 | 512×512 | 0xa7de00 | tex_15_512x512_ETC2_RGBA8.png | second telltale set, green/white scheme (BRAKE, ABS, oil, battery, tire, DAW) |
| 16 | ETC2_RGBA8 | 1024×2048 | 0xabde00 | tex_16_1024x2048_ETC2_RGBA8.png | Subaru six-star emblem animation frames (boot splash) → OPENING scene |
| 17 | ETC2_RGBA8 | 512×64 | 0xcbde00 | tex_17_512x64_ETC2_RGBA8.png | thin red/orange gradient level bars + tiny car glyph |
| 18 | ETC2_RGBA8 | 1024×1024 | 0xcc5e00 | tex_18_1024x1024_ETC2_RGBA8.png | TBT/navigation atlas: road/lane geometry, maneuver arrows, road signs, freeway diagram → TBT1 scene |
| 19 | ETC2_RGBA8 | 256×256 | 0xdc5e00 | tex_19_256x256_ETC2_RGBA8.png | soft green radial glow/highlight blob |
| 20 | RGBA8 | 512×1024 | 0xdd5e00 | tex_20_512x1024_RGBA8.png | UI chrome sheet: buttons, bars, corner pieces (dark/green/red/blue/amber) |
| 21 | ETC2_RGBA8 | 512×128 | 0xfd5e00 | tex_21_512x128_ETC2_RGBA8.png | unit/numeral glyph strip ("km/h", "MPH", digits, small icons) |
| 22 | RGBA8 | 512×512 | 0xfe5e80 | tex_22_512x512_RGBA8.png | large UI panels/bars, dark-blue + red accents → AUDIO/INFORM-class |
| 23 | RGBA8 | 67×67 | 0x10e5e80 | tex_23_67x67_RGBA8.png | speed-limit sign atlas: circular signs, "120/100/80/60/40" numerals, arrows |
| 24 | ETC2_RGBA8 | 256×256 | 0x10ea4c0 | tex_24_256x256_ETC2_RGBA8.png | fine greenish gradient grid/mesh (gauge arc gradient?) — see anomaly 3 |
