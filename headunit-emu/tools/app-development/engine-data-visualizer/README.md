# Engine Data Visualizer — example custom HMI app

> **STATUS: EXAMPLE — compiles, NOT runtime-tested.**
> The SWF compiles (ZWS v21, also used by stock HU views) but has never run on a
> vehicle, bench or emulation. It is published as a worked example of how to build a custom
> `VIEW_MODE_*` app for the GR86/BRZ head unit. Treat every runtime behavior as `[GAP]`
> until someone loads it.

A custom vehicle-data view ("GR Motorsport Telemetry" racing layout) for the GR86 HU
(Adobe AIR 3.8 + Starling/Feathers/robotlegs, Director framework), plus a built-in car
parameter simulator so the UI can be exercised without a vehicle.

Unit / Firmware / Region: development on official GR86 v14 update image (US-market,
T41CMM162-480 family). A second build check used US TG1CMM160-980 stock libraries. Compatibility with other variants is unverified. `[V]` markers below refer to
what was verified against the v14 firmware artifacts (ANE ABC, stock app decompilation),
not to runtime behavior.

## What it shows

- **RPM arc with 28 shift LEDs** (green → amber → red → blue → purple), limiter band at
  7.4–8, cyan fill band, digital RPM readout. RPM has **no source in the ANE** — the arc
  is driven by the simulator only (native helper over CAN 0x040 is the planned real
  source, see `research/vehicle-data/can/`). `[V]` absence verified in the ANE property map.
- **Center column**: gear badge (ShiftPos enum), speed readout, odometer.
- **Left column**: raw TIRE parameter (PSI and bar in simulation), IG/ACC cells, LOW FUEL warning, STR ANG
  (steering angle).
- **Right column**: TRANS, AVH·HBA, CAN STATUS panel.
- **Bottom chip row**: OIL TEMP / WATER TEMP / OIL PRESS / FUEL / CLOCK — all marked
  `[GAP]` in real mode (no source in the ANE), filled with simulated values in sim mode.

Design previews (rendered from the same geometry the AS3 draws, not captures of the SWF):
`mockups/enginedata_gt_demo.png` (simulated data) and `mockups/enginedata_gt_inicial.png`
(cold start).

## Data sources

| Widget | Source | Marker |
|---|---|---|
| Gear badge | `vehicleinformation.ShiftPos` (enum UNKNOWN/PARK/REVERSE/NUTRAL/DRIVE/LOW) | `[V]` field exists; `[GAP]` AT-style enum on an MT car — verify what it delivers |
| Speed (raw on HU, km/h simulated) | `vehicleinformation.VehicleSpeed` | `[V]` field exists; `[GAP]` unit (km/h vs 0.1 km/h) |
| Odometer | `vehicleinformation.Odometer` | `[V]` |
| IG / ACC | `vehicleinformation.Ig` / `.Acc` | `[V]` |
| LOW FUEL | `vehicleinformation.LowFuelWarning` | `[V]` |
| STR ANG | `vehicleinformation.SteeringAngle` | `[V]` field exists; `[GAP]` unit/scale |
| TIRE / TRANS / AVH / HBA | `DiagCoreService.DU_VehicleParamInfoReq` → `reply.can_param` (one-shot) | `[V]` pattern copied from stock `VIEW_MODE_SERVICE_DIAG`; `[GAP]` raw-value semantics |
| RPM | — | `[GAP]` no ANE source; planned native helper over CAN 0x040 |
| Oil/Water temp, oil press, fuel % | — | `[GAP]` no ANE source (`DspInfo_VsmFavorite_*` in vehicle_customization are cluster display *settings*, not measurements) |

The presenter owns named service instances. It initializes them, attaches listeners and calls start. It subscribes vehicle properties on ACTIVE, removes listeners on teardown, and stops/finalizes the instances it started/initialized. Missing speed displays as `--`. The live speed and tire fields display raw values pending unit verification. Simulation labels its known model units.

## Built-in simulator

`src/sim/CarSimulator.as` — a pure-AS3 car parameter generator, wired into the presenter
(`EngineDataPresenter`):

- **Automatic fallback**: if `VehicleInformationService` is unavailable (`null` or
  `initialize() == -1` — typical in lab/emulation), the presenter starts the simulator at
  10 Hz and the view shows an amber badge `SIMULACIÓN · <reason>` (on-screen strings stay
  in Spanish, the device language). On a real HU with services → real data, no changes.
- **Forced mode**: set `FORCE_SIM:Boolean = true` in `CarSimulator.as` for test builds
  (useful when services exist but deliver no valid data).
- **Cycle** `[I]` fictitious calibrations: OFF → IGN (ACC→IG) → START (idle ramp, N) →
  DRIVE (random target 40–120 km/h, ~10.5 km/h/s) → CRUISE (5–12 s, HBA if >90 km/h) →
  BRAKE (~18 km/h/s) → STOP (2 s, AVH=1) → every 3rd stop a static REV session
  (1000→7200→idle, shows off the shift LEDs and limiter band). RPM derived per gear
  (fictitious 6MT ratios, shift points ~3800 rpm) + sine jitter; odometer accumulates;
  fuel burns ~3 %/min (LOW FUEL below 10 %); oil/water temps warm toward 92/88 °C;
  steering angle oscillates ±8° while rolling; tire pressure drifts 32–36 PSI.
- **Manual mode** (prepared for future keyboard/touch control): `manual = true` +
  `setThrottle(0..1)` / `setBrake(0..1)` / `shiftUp()` / `shiftDown()`.

Logic sanity-checked with a Python mirror of the cycle (`mockups/sim_sanity.py`, 150 s
simulated: phase order, RPM ≤ 7200, AVH only during STOP, monotonic odometer, fuel burn,
temperature warm-up). The AS3 itself has NOT been run anywhere yet.

## Framework constraints discovered (worth knowing before writing views)

Verified by probe-compilation against `director_fw.swc` (FFDec extraction of
`Director20FHI.swf`), 2026-12:

- `starling.display.Shape` and `starling.graphics.Graphics` **do not resolve** — the
  vector-drawing route is a dead end even though the method names appear in the Director
  ABC strings. All drawing here uses `starling.display.Quad` (panels = border quad +
  inset fill quad; arc LEDs = rotated quads with pivots; badges = nested quads).
- Available and verified: `Quad`, `Sprite`, `DisplayObject`, `TextField`, `Event`.
- Stock Starling exposes `hAlign`. Left labels use left alignment and centered labels use a fixed field centered on their anchor.
- Presenter ↔ view: any view field the presenter touches must be PUBLIC (or use setters)
  — private fields give "inaccessible property" at amxmlc time.

## How to build

Prerequisites (no local paths are hardcoded; everything comes from env vars):

1. **AIR SDK 32 compiler** (free): `https://airdownload.adobe.com/air/win/download/32.0/AIRSDK_Compiler.zip`
   + JDK ≥ 11 (also works with Java 25, with a benign Guava warning). Export `AMXMLC`.
2. **`ServiceContainer.ane`** from the HU firmware (`usr/etc/hmi_contents/extdir/`),
   unpacked. Export `ANE` pointing at the directory.
3. **`director_fw.swc`** — the Director framework (Starling/Feathers/robotlegs/BaseScreen)
   extracted once with FFDec:
   `java -jar ffdec.jar -swf2swc director_fw.swc /path/to/Director20FHI.swf`. Export `FRAMEWORK_SWC`.

Then:

```sh
AMXMLC=/path/to/amxmlc ANE=/path/to/ServiceContainer.ane FRAMEWORK_SWC=/path/to/director_fw.swc ./build.sh
```

Output: `VIEW_MODE_ENGINEDATA.swf` — ZWS v21 (LZMA), the same format as 21 of the HU stock
views. The TG1CMM v14 build retained the SDK external libraries and appended the stock Director and service libraries, producing an 8,689-byte SWF. The compiler reported eight missing dependencies of the reconstructed Director popup class. Runtime testing remains open. Forced-sim build: flip `FORCE_SIM` in `src/sim/CarSimulator.as` and rebuild.

## Build scope

The example supports offline simulation. Integration with the stock application menu remains unverified.

## Tree

```
tools/app-development/engine-data-visualizer/
├── README.md                     this file
├── build.sh                      build script (env-var driven, see How to build)
├── VIEW_MODE_ENGINEDATA-app.xml  AIR descriptor (modeled on the HU stock app.xml files)
├── src/
│   ├── VIEW_MODE_ENGINEDATA.as       document class (BaseApplication entry)
│   ├── context/                      robotlegs mediator mapping
│   ├── database/                     app config + scene/transition registries
│   ├── presenter/                    service wiring + simulator tick
│   ├── sim/CarSimulator.as           car parameter simulator
│   ├── view/EngineDataView.as        v5 racing layout (Quad/TextField only)
│   └── resource/                     empty AllWords/Assets (text-only view)
└── mockups/
    ├── render_gt.py                PIL preview renderer (same geometry as the AS3)
    ├── sim_sanity.py               Python mirror of the simulator cycle (invariants)
    └── enginedata_gt_{demo,inicial}.png
```
