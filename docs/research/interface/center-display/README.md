# Center display and factory applications

Director renders the center display with AIRPlayer and Weston. The physical US capture recorded surface 4097 on layer 3 at 1600 × 480. The compact Linux bench shows the left 800 × 480 area. The physical capture establishes compositor geometry. Panel pixel dimensions remain unverified.

## VIEW_MODE_VEHICLE_INFO

### 1. Overview

- **User-facing name**: "Driving Statistics" (`020-09503`) [V] — the home-menu tile `menuButtonsCarSetting2[1]` ("Driving Statistics") opens this app [V, HomeMenuPresenter].
- **Purpose**: vehicle status + maintenance screens. Car image with active-system icons (X-Mode, AVH, VDC…), warning-indicator list, maintenance schedule/notification settings (engine oil, oil filter, tires, schedule), date/distance editors.
- **Document class**: `VIEW_MODE_VEHICLE_INFO extends launcher.BaseApplication`, ctor `super(VehicleInfoApplicationConfig.getInstance(), VehicleInfoContextConfig)` [V].
- **SWF metadata**: `[SWF(width="1080", height="1192", backgroundColor="#ffffff", frameRate="60")]` [V] (design layout coordinates are 800x480 — dual coordinate spaces).

### 2. Architecture (skeleton — the standard module layout)

| Piece | Class | Notes |
|---|---|---|
| Document | `VIEW_MODE_VEHICLE_INFO` | persists last screen, handles launch intents |
| Context | `context/VehicleInfoContextConfig` (IConfig) | `mediatorMap.map(CARINF00X).toMediator(CARINF00XPresenter)` ×10 [V] |
| Scene DB | `database/scene/VehicleInfoSceneDatabase` | `{"VIEW_MODE_VEHICLE_INFO":{"DEFAULT":"CARINF001Scene"}, "CARINF001Scene":[{screenClass:CARINF001,layerLevel:0}], …}` [V] |
| Transition DB | `database/transition/VehicleInfoTransitionDatabase` | array of `{currentScene, actionType, validationClasses, targetScene:"APP@SCENEScene", animationClass}` [V] |
| Layer config | `database/layer/VehicleInfoApplicationConfig` | singleton [V] |
| Views | `view/CARINF001..013`, `EditMaintenance` + `*Design(_MS2)`/`DesignOption` | [V] |
| Presenters | `presenter/CARINF001..013Presenter`, `VehicleInfoPresenter`, `LongPress_t/_time` | [V] |
| Popups | `popup/CARINF014`, `CARINF015`, `NTIINF001`, `VehicleInfoPopup` (base, 243 l) | [V] |
| Utils | `util/VehicleInfoServiceAssistant` (singleton service registry), `util/data/VehicleInfo/ServiceEvent`, `ServiceOpsEvent`, `VehicleInfoHmiUtil`, `LocalLockoutRegulationManager`, `LogOutput` | [V] |
| Resources | `resource/allWords/VehicleInfo/*` (XLIFF), `resource/design/VIEW_MODE_VEHICLE_INFO/*` (ATF) | [V] |

### 3. Screens

| Scene | View / Presenter | Function [V from handlers/texts] |
|---|---|---|
| CARINF001 (DEFAULT) | `CARINF001` / `CARINF001Presenter` (1,008 l) | Car image + active-system icons. Subscribes `VehicleCustomization.DspInfo_VehicleParam_CarInfo/FfAwd/Support`, `DspInfo_VsmPreventative_{Xmode,Hdc,Avh,Vdc,SteeringAngle,PowerTrain}`, `DspInfo_VsmFavorite_Slope`, `VehicleInformationService.Ig`. Icon update per property [V]. |
| CARINF002 | `CARINF002` / `CARINF002Presenter` (1,247 l) | Warning-indicator status screen: `DspInfo_VsmAdvanced_{FrontViewMonitor,Hba,Pcr}`, `DspInfo_Eam_{Green,Red,Yellow}` (EAM = emergency/alert master?), `DspInfo_Srvd`, `DspInfo_AlkLdw`, `DmsInfo` [V]. |
| CARINF003 | `CARINF003` / (335 l) | Scrollable detail pages for indicators (btnNext/btnPrev, `enventScroll_UpdateHandler`) [V]; maintenance scroll [I]. |
| CARINF004 | `CARINF004` / (870 l) | "Maintenance" menu (texts: Engine Oil / Oil Filter / Tires / Maintenance Schedule + Last: km|miles). Buttons `btnEngineOil/btnOilFilter/btnTires/btnMaSetIc/btnResetting/btnDriSta`; `ClearMaintenanceInfo_OpsHandler` [V]. Deep-link target `CARINF004Maint` [V]. |
| CARINF005–008 | 4 near-identical presenters (423 l each) | Maintenance notification set per item: date + distance editors (`btnNDateInfo/btnNdr/btnUpdate`), `MaintenanceInfo_updateHandler`, unit distance from `SINF` [V]. |
| CARINF009 | (1,100 l) | Date editor: Year/Month/Day up-down buttons + Set [V]. |
| CARINF013 | (501 l) | Numeric keypad screen (buttons One..Nine/Eight digit click handlers + `btnSet`) [V]. |
| EditMaintenance | `EditMaintenance(+Design_MS2)` | Edit maintenance values (MS2 variant) [V]. |
| Popups | `CARINF014/015`, `NTIINF001` | Confirmation / notification popups via `VehicleInfoPopup` base [V]. |

### 4. Services & data (all via ServiceContainer ANE proxies)

Cited: `VehicleInformationService` ×22, `VehicleCustomization` ×9, `MaintenanceService` ×9, `SystemInformation` ×10, `VehicleParameter` ×5, `BeepSvc`, `ClockSetting`, `NaviService` [V import counts].

**Registration pattern — `VehicleInfoServiceAssistant` (singleton EventDispatcher)** [V]:
```
getVehicleParameter(): getInstance() → initialize()==-1? null : start()==-1? (finalize, null) : push to _vecServiceList
subscribe(listener, ow=0) → listener.subscribe(ow)
destroy() → _myself = null
```
Handlers wrapped in `ServiceEvent(service, "ServiceStatus", handler)` / `ServiceOpsEvent(property, "StatusUpdate", handler)` lists with remove-all on teardown [V].

**Data reads [V]:** VehicleSpeedProperty and ShiftPosProperty return a Boolean from `isValid()`. The separately defined ValidStatus enum uses 0 for valid and negative values for invalid states. Read the property only when its Boolean validity check succeeds.

**Maintenance ops** [V]: `MaintenanceService` properties `MaintInfo`, `MaintDist`, `DateInfo`, `MaintDate`; clear via `ClearMaintenanceInfo` ops.

### 5. Launch & session behavior

- Mode launch: `ModeRequestInfo("ModeOn","VIEW_MODE_VEHICLE_INFO", optionInfo)` from the home "Driving Statistics" tile [V].
- `launcherStartTransition(event)` [V]: reads `activeContentsMonitor.optionInfo`; if `"VIEW_INTENT_MAINTENANCE"` → `sceneTransitionFacade.action("CARINF004Maint")` (deep-link); else restores last screen via `StoreHmiScreenId.reply` ("SIDS" special value → `lastTransition()`) or `defaultTransition()`.
- **Intents observed**: `VIEW_INTENT_MAINTENANCE` [V].
- Driving lockout: `DrivingRegulation_updateHandler` + `LocalLockoutRegulationManager` on every presenter — screens disable interaction while driving [V].

## VIEW_MODE_FOTA

### 1. Overview

- **User-facing**: DCM (telematics) software-update confirmation popup. Text `220T-00084_1/3`: "A communication software update is available, the update takes **N minutes**. All Safety and Remote services …" [V]; buttons "Yes" (`220-00041`) / "Remind Me Later" (`220-00042`) [V].
- 1 scene, 1 view, 1 presenter — popup-style app launched by the system when a FOTA notice arrives [I launch].

### 2. Class inventory (complete, 11)

| Class | Role |
|---|---|
| `VIEW_MODE_FOTA` (document) | `BaseApplication` ctor: `super(DcmModeFotaApplicationConfig.getInstance(), DcmModeFotaContextConfig)` [V] |
| `context/DcmModeFotaContextConfig` | `mediatorMap.map(dcmfta001View).toMediator(dcmfta001Presenter)` [V] |
| `database/scene/DcmModeFotaSceneDatabase` | single scene [V] |
| `database/transition/DcmModeFotaTransitionDatabase` | single Start transition [V] |
| `database/layer/DcmModeFotaApplicationConfig` | layer config singleton [V] |
| `view/dcmfta001View` (+`dcmfta001ViewDesign`) | `BaseScreen`: GeneralImage background + touch-guard, Label confirmation, 2 feathers Buttons [V] |
| `presenter/dcmfta001Presenter` | service lifecycle + handlers (116 l) [V] |
| `resource/allWords`, `resource/design` | XLIFF + ATF [V] |
| `utils/MySubaruLog` | log wrapper [V] |

View lifecycle [V]: `create()` (instantiate controls, `allWords.getString`, `_design.setProperty(); _design.addDisplayList()`, `_initializeStatus = true`), empty `show()/hide()/stateUpdate()`, `destroy()` → `_design.dispose()`. `updateConfirmMsg(n:int)` rewrites the label with the install time.

### 3. Service usage — canonical minimal cycle [V]

```
_mysbrservice = MySubaru.getInstance("viewModeFota") ?? MySubaru.createInstance("viewModeFota")
initialize() != 0 → log error, abort wiring
addEventListener("ServiceStatus", …)              // service-level status
FotaNoticeInfo.addEventListener("StatusUpdate", …) // property
start() != 0 → log error
on ServiceStatus == 2 (ACTIVE): FotaNoticeInfo.subscribe(0) → refresh
on StatusUpdate: if FotaNoticeInfo.isValid(): view.updateConfirmMsg(FotaNoticeInfo.install_time)
```
- Yes button → `IsDcmSoftUpdate.call(true)`; Remind-later → `IsDcmSoftUpdate.call(false)` [V] — **decision is pushed to the MySubaru/DCM service via ops call, the app holds no state**.
- Teardown (destroy): removeEventListener ×2 → `stop()` → `finalize()` → `destroyInstance()` → remove button listeners [V].
- `viewScreen.lockoutManager.functionEnabled = false` in `initialize()` [V].

### 4. Reusable patterns documented here

- **Minimal app footprint**: 11 classes / 9.4 KB is all that is needed for a functional popup-class app (confirmation + service push). No Assistant singleton — direct service use in presenter.
- **Decision-via-service**: user choices reported with `<Property>.call(value)` (synchronous ops), keeping the app stateless.
- **Service namespacing**: `getInstance("viewModeFota")` — each app passes its own username to the service instance (multi-instance `BaseServiceMulti` pattern) [V].

## Home-screen texture atlas

**Source [V]** US TG1CMM160-980 Linux rootfs, `Design_Home.atf`, SHA-256 `29dfe53fbed495cfd4befbc1683abd962906ab2743154d084c337fdecb2b78aa`. The EU reference unit runs a different build.

**Container [V]** Extended ATF v3, format 5, 2048 × 2048, twelve mip directory entries. Each level has four big-endian length-prefixed slots in DXT5, PVRTC, ETC1, ETC2 order. The stock base lengths are 0, 0, 0 and 4,194,304 bytes. ETC2 RGBA data begins at byte 32. The other eleven levels have empty slots. The declared container length is the file size minus twelve. [Independent format implementation](https://github.com/ruffle-rs/ruffle/blob/5269b189c332c66f336f10e6c4dcf40fb4790163/render/src/atf.rs#L143)

**Correction [V]** The initial decoder treated byte 16 as the first BC3 block. Its encoder reproduced the file size while changing the length field. Repeating that earlier comparison yielded RGBA MAE 6.7394 and PSNR 20.04 dB (RGB 18.80 dB). The published 31.6 dB and header-parity claims are withdrawn. Those measurements describe the old tools' interpretation of the pixels.

**Corrected round trip [V]** Decoding the stock ETC2 image, re-encoding it with the stock reference and decoding the result preserved the 16-byte header, the populated slot, the eleven empty levels and the 4,194,512-byte file size. Mean absolute pixel error by channel (R, G, B, A) was 1.336, 1.256, 1.339 and 0.254 on a 0–255 scale.

The [ATF tools](../../../tools/graphics/texture-atlas/) read and write test atlases offline. The [engine data visualizer](../../../tools/app-development/engine-data-visualizer/README.md) includes a simulator and rendered examples.
