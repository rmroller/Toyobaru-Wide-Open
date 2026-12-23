# Risk 2 — Wireless CarPlay config keys — RESOLVED

Every key the AirPlay core (`libcarplay-plugin-core.so`) and plugin (`libcarplay-plugin.so`)
read from `carplay.cfg` is enumerated below with read sites. The exact wireless delta is a
single line: uncomment `extended-features-1 vocoderInfo`. No other cfg key gates wireless;
the plan's implication that `disableBluetooth`/`bluetoothIDs` are cfg keys is corrected (they
are AirPlay session/control property names, never read from the cfg).

Basis: sha256-verified dump `local-data/hu-dump-2026-12-20` (MANIFEST.txt); analyzed binaries
`rootfs/lib64/libcarplay-plugin.so` + `libcarplay-plugin-core.so` (x86-64 ET_DYN). Both are
byte-identical to the v14 A14 bench image copies (sha256 20B4C92880… plugin, B19BC7D3A0…
core), so bench observations apply to the dump binaries. Tags: [V] verified, [I] inferred,
[GAP] unknown. Analysis scripts: `local-data/wireless-plan-extract/enum_config_keys.py`,
`enum_plugin_keys.py` (local-data, not committed). Bench tooling:
`emulation/experiments/wireless-carplay/cfg_trace.c`, `run_cfg_trace.py`, `trace_config_reads.py`.

## How config is read (mechanics) [V]

- The core imports exactly one config function: `AirPlayGetConfigCString` (dynsym UNDEF;
`AirPlayGetConfigItem` is not imported by anything in the rootfs). Its other AirPlay imports
are only `_AirPlayReceiverServerPlatformInitialize/Finalize`.
- `AirPlayGetConfigCString(key, out, outLen, err)` in the plugin (0x3897817fa0, 1136 B)
  prepends the literal `core-` (string ref at 0x38978180d7) and looks up `core-<key>` through
  the C++ `adit::carplay::IConfiguration::GetItem`; over-long values log
  `configuration value for core-%s is too long`.
- `AirPlayGetConfigItem` (0x3897818410, 726 B) looks the key up verbatim (no prefix). It is
  exported but has zero call sites and zero importers in the image — dead in this build.
- The plugin reads cfg itself via `IConfiguration::GetItem`/`GetNumber` (both defined inside
  the plugin, interposable). Indexed keys are built with the format `%s-%d` (refs
  0x3897822313, 0x3897822da2; iteration cap 1000, `too many configuration lines for %s`).
  Multi-line keys (audio-latency-micros, alsa-main-audio) repeat the same key.
- Constant strings in both binaries carry an 8-byte tag header (`56 07 01 00 ff ff ff 7f`)
  before the text; code references the tag start. Offsets below cite the instruction that
  loads the key; all resolved strings were validated against this pattern.

## Keys read by the core (libcarplay-plugin-core.so) [V]

All via `AirPlayGetConfigCString` → cfg key is `core-` + name. 11 call sites, 9 unique keys:

| Core key (cfg key) | Call-site vaddr(s) |
|---|---|
| keychain-Path (core-keychain-Path) | 0x302ac56b74 |
| clientOSBuildVersionMin (core-clientOSBuildVersionMin) | 0x302acec7b6 |
| firmwareRevision (core-firmwareRevision) | 0x302acecb03, 0x302aced6f6 |
| hardwareRevision (core-hardwareRevision) | 0x302acecb6b |
| manufacturer (core-manufacturer) | 0x302acecd2b |
| oemIconPath (core-oemIconPath) | 0x302acece5e |
| oemIconLabel (core-oemIconLabel) | 0x302acecef5 |
| model (core-model) | 0x302aced599, 0x302aced76e |
| deviceID (core-deviceID) | 0x302acee483 |

None is wireless-related. The core's `bluetoothIDs`/`audioBufferMainAltWiFiMs`/`WiFiDirect`
strings are settings-dictionary/session keys handled in code, not cfg reads. `vocoderInfo` is
interpreted by the core at 0x302aceacaa (settings dict `vocoderInfo` → `sampleRate` at
0x302aceacc6) — that is where the cfg `extended-features` value takes effect.

## Keys read by the plugin (libcarplay-plugin.so, via IConfiguration) [V]

Read sites are the key-string load instruction (lea); GetItem/GetNumber call sites are in
`enum_plugin_keys.py` output (46 sites).

| cfg key | Read-site vaddr(s) | Notes |
|---|---|---|
| core-osInfo | 0x389780d893 | GetItem |
| core-playbackAllowed | 0x389780dcc7 | |
| core-rightHandDrive | 0x389780dfae | GetItem |
| core-oemIconVisible | 0x389780deec, 0x389780ef9d | |
| oemIcons (+ `path`) | 0x389780e289/0xe2ac/0xe653, 0x389780e6a8 | icon list |
| display-width | 0x389780b60f, verify pass 0x389780bdc6 | GetNumber default 800 |
| display-height | 0x389780b71c, 0x389780be4c | default 480 |
| display-width-millimeter | 0x389780b774, 0x389780be95 | default 800 |
| display-height-millimeter | 0x389780b7ce, 0x389780bee1 | default 480 |
| display-uuid | 0x389780b843, 0x389780bf52 | GetItem |
| display-fps | 0x389780b936, 0x389780c03a | default 30 |
| display-input | 0x389780b9ad, 0x389780bd4e | default 4 |
| display-primary-input | 0x389780bb5c, 0x389780c086 | default 1 |
| limited-ui-elements | 0x389780e032, 0x389780e1fa | indexed `-%d` |
| extended-features | 0x389780ea8c | indexed `-%d`; values forwarded to core |
| full-bleed | 0x389780e550 | |
| hid-language-supported | 0x389780db1a | |
| plugins | 0x3897816499 | indexed `-%d`; adapter .so list |
| ICarPlayDeviceAdapter | 0x389780ccdd | GetItem, value CCarplayAccessorDeviceAdapter |
| IControlAdapter | 0x389781528d | GetItem |
| IAudioOutAdapter | 0x389781ce8f | |
| IAudioInAdapter | 0x389781d40c | GetItem |
| IInputAdapter | 0x3897823f45, 0x38978240b4 | indexed `-%d` |
| mainaudio-in-compatibility-formats | 0x389781296e | GetNumber |
| mainaudio-out-compatibility-formats | 0x3897812997 | |
| mainaudio-out-media-formats | 0x3897812794 | |
| mainaudio-inout-telephony-formats | 0x389781280c | |
| mainaudio-inout-speech-formats | 0x38978127cc | |
| mainaudio-inout-default-formats | 0x389781284c | |
| mainaudio-out-alert-formats | 0x3897812713 | |
| mainhighaudio-out-media-formats | 0x3897812683 | |
| alt-audio-out-compatibility-formats | 0x389781290a | |
| alt-audio-out-default-formats | 0x3897812757 | |
| audio-latency-micros | 0x389781a5b4, 0x389781a6e4, 0x389781aa1f | multi-line |
| audio-out-system-latency-ms | 0x389781cf48 | not in stock cfg; read with default |
| enable-verbose-logging | 0x389781cf93, 0x389781d12b, 0x389782415c, 0x3897824211 | |

IVideoOutAdapter is present in plugin .rodata with the other adapter names.

## cfg keys NOT read by either binary in this build [V]

`core-seed`, `core-name`, `core-settingsIconPath`, `audio-threads-real-time-priority`,
`disable-real-time-priority-audio`, `aaclc-decoder`, `gstreamer-*`, `alsa-*`, `wl-touch-*` —
no references in plugin or core. `alsa-main-audio`/`alsa-alternate-audio` and `aaclc-decoder`
are verified read by their adapter plugins (`libcarplay-alsa.so`, `libcarplay-audio-codec.so`,
string presence); the remaining adapter-section keys are consumed by the `plugins-N` adapter
libraries at `carplay_InitConfiguration`, outside the two analyzed binaries.

## Corrections to the plan report

- **Correction:** the plan (Q2) listed `disableBluetooth`/`bluetoothIDs` as plugin "config
  keys". Both strings exist, but their only references are property-name compares in
  `Server::HandleControl`/property handlers (disableBluetooth at 0x389780c9c0 and
  0x38978143bd, bluetoothIDs at 0x389780d960; logs `Disable Bluetooth ID: %s`,
  `set Bluetooth ID: %s`). Neither is ever looked up in the cfg. There is no cfg switch for
  Bluetooth; the BT identity comes from the iAP2/proc_tel side.
- **Correction (minor):** `core-seed`, `core-name`, `core-settingsIconPath` in the stock cfg
  are dead entries for this build.

## carplay.cfg delta required for wireless [V]

```
 extended-features-0                     enhancedRequestCarUI  // leave commented ("Not Supports")
-#extended-features-1                     vocoderInfo           //Required when accessory supports CarPlay over wireless.
+extended-features-1                      vocoderInfo
```

That is the entire delta for these two binaries. Evidence it is sufficient on the cfg axis:
(1) complete call-site enumeration above contains no wireless transport, BT, or AP key;
(2) runtime trace (below) of stock cfg vs the wireless variant shows identical key reads at
server create/startServer — wireless adds no cfg dependency; (3) the wireless machinery
(Bonjour advertise, pair-setup/verify, iAP2-over-BT handoff) is activated through runtime
settings/control and the BT handoff (risks 1/3/5), not through carplay.cfg.

## Bench observation [V]

`run_cfg_trace.py` boots the v14 guest (libraries byte-identical to the dump), LD_PRELOADs
`cfg_trace.so` (interposes `IConfiguration::GetItem`/`GetNumber` +
`AirPlayGetConfigCString`), and creates/starts the AirPlay receiver via the proven
`verify_discovery.py` ctypes path, twice: stock cfg, then cfg with `extended-features-1
vocoderInfo` uncommented. Log: `local-data/wireless-plan-extract/cfgtrace-run13.log` (sha256
549E203A90…). Observed, both runs identically:

- `GetItem ICarPlayDeviceAdapter = "CCarplayAccessorDeviceAdapter"`, `GetNumber display-input
  = 2 (default 4)`, `display-width = 800`, `display-height = 480`,
  `display-width-millimeter = 152`, `display-height-millimeter = 91`, `display-uuid`,
  `display-fps = 30`, `display-primary-input = 1`
- `AirPlayGetConfigCString` → `GetItem core-deviceID = ""`, `core-firmwareRevision = "0.0"`,
  `core-model = "SUBARU-TBD"`, `core-keychain-Path = "/data"` (runtime-confirms the `core-`
  prefix mapping; remaining core keys fire later at advertisement/session setup per static
  sites)
- `server create rc=0`, `startServer rc=0`; no extended-features/plugins reads at this stage —
  those fire when carplayd applies the cfg property set and loads adapter plugins.

Observation boundary: stock `/bin/carplayd` cannot run standalone in the bench guest —
deterministic segfault at `CFRunLoopAddSource` with a NULL runloop (core+0x6adb1) even with
mdnsd running; production satisfies whatever initializes it (dlt.service/weston/iap2
ordering) and the fault is outside the config path. Adapter-plugin key reads
(gstreamer/alsa/wl-touch sections) therefore stay statically attributed [I for exact per-key
read sites inside adapter libs; V that the two analyzed binaries do not read them].

## Verdict

**RESOLVED** — complete enumeration with read sites above; wireless cfg delta is exactly one
uncommented line (`extended-features-1 vocoderInfo`); no hidden wireless/BT cfg keys exist.
