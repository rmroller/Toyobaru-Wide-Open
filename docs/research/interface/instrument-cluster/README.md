# Instrument cluster

QNX runs the meter renderer. Linux applications and smartphone services supply structured guidance and media data through services. The cluster renderer owns the scenes and texture bank.

## Stock navigation guidance

### 1.1 Android Auto
Phone (AA nav) → `androidauto_ps` (Linux): `NavigationStatusEndpoint` (registerCallbacks/start/stop), states `EN_ANDROIDAUTO_NAVIGATION_STATE_ACTIVE/INACTIVE`, `EN_ANDROIDAUTO_STATE_NAVISTART` / `STOPNAVIGATIONGUIDANCE` / `WAITNAVISTATENOTICE`, `NotifyNavigationNextTurnInformation`, `distanceMeters = %d`, `SetNavigationFocus NATIVE/PROJECTED`, `getPopupList_mid` → service-bus events `nativesc::androidautoservice::NavigationState` + `_NextTurnInformation_t` → **`MeterService` (QNX)**: boost signal/slot subscriptions with `optional_last_value` (latest-value cache), `Android_naviNextTurnInfo IsValid` checks → cluster-bound outputs: PPS fields `aa_navi_guide_*` (status, icon flag, distance/unit, road name, connection — MIDDraw note §4b) and MET ids 19/20 (`SEND_AA_NAVIGATION_STATUS`, `SEND_AA_NAVIGATION_INFO_UPDATA`) over `/dev/MeterCom` → **`MIDDraw`** renders the TBT/IND scenes (embedded textures selected via the icon-flag field) → cluster display.

### 1.2 CarPlay
`carplay_ps` (Linux): `RouteGuideState: %d`, `carplayservice_.NotifyNavigationNextTurnInformation infoNo=%d`, a **`g_cp_tbt_meter_disp_on`** flag logged as «TBT Meter Disp ON», `eConnectionState/eTelephonyState/eVoiceRecognitionState/eNavigationState`, iAP2 device naming, navi-position validation, and — side finding — `VehicleAccelerometerData - NMEA PAACD sentences` → `nativesc::carplayservice` events (`ConnectionState(…NavigationState…)`, `_NextTurnInformation_t`) → `MeterService` (same subscriptions; `CarPlay_naviNextTurnInfo IsValid`) → PPS `cp_navi_guide_*` + MET id 22 (`SEND_CP_NAVIGATION_INFO_UPDATA`) → `MIDDraw`.

### 1.3 Stock nav (reference path)
`naviservice` events consumed by `MeterService`: `CURRENT_ROAD_INFO_REPLY`, `CURRENT_VEHICLE_POSITION`, `NEXT_GUIDANCE_INFO_REPLY`, `NAVISERVICE_ROUTE_GUIDE_STATE`, `NAVISERVICE_DISTRIBUTOR_NAVIGATION_CONDITION`; plus the `navi_imagepath` file channel (MIDDraw note §4c): a PPS string field naming an image path → `access(F_OK)` → libimg decode → resize into the TBT/TOP-class texture slot (fixed w/h from the embedded bitmap) → `glTexSubImage2D`. Stock, unauthenticated.

### 1.4 The display-control API (metersvc) [V catalog + ANE strings]
`MeterService` exposes `nativesc::metersvc::MeterAppSvcService` with `_DispMetMapDispState(MET_MAP_DISP_STATE_INFO)`, `_DispMetMapFpsState(MET_MAP_FPS_STATE_INFO)`, `_DispMetMapDispChangeFunctionPresent(…)` and a `SetMetMapDispState` op. The same API is packaged for HMI apps in the stock **ServiceContainer ANE** (catalog + `libHMIsvcontainer.so`, registration string `MeterAppSvc@MeterAppSvc`):

- **Read properties:** `DispMetMapDispStateProperty`, `DispMetMapFpsStateProperty`, `DispMetMapDispChangeFunctionPresentProperty` (the gate), `DispMetLayoutStateProperty`, `DispMetLayoutChangeFunctionPresentProperty`, `TBTInterruptDisplayChangeFunctionPresentProperty`, `StatusAreaDisplayInformationProperty`, `ECOgaugeAreaDisplayInformationProperty`, `MeterEcuVersionProperty`, `DispMetBoostPeakResetFunctionPresentProperty`.
- **Write ops:** `SetMetMapDispStateOps`, `SetTBTInterruptDisplayChangeInformationOps`, `SetMetLayoutStateOps`, `SetStatusAreaDisplayInformationOps`, `SetECOgaugeAreaDisplayInformationOps`, `SetCstmUnitInfoOps`, `SetIssSWInfoOps`, `SetVdcSWInfoOps`, `SetXModeSWInfoOps`, `SetBoostPeakResetInformationOps`, `ClearVolumeDisplayInformationOps`.
- **Struct types:** `MET_MAP_DISP_STATE_INFO(_FUNC)`, `MET_MAP_FPS_STATE_INFO`, `TBT_INTERRUPT_DISP_INFO_FUNC`, `MET_LAYOUT_STATE_INFO(_FUNC)`, `STATUS_AREA_DISP_INFO(_FUNC)`, `ECO_GAUGE_AREA_DISP_INFO(_FUNC)`, `CSTM_UNIT`, `ISS_OFF_SW`, `VDC_SW`, `XMODE_SW`, `MET_BOOST_DISP_STATE_INFO_FUNC`.
- **AA/CP nav also catalogued:** `androidautoservice/{NavigationState, NavigationStatusProperty, NavigationNextTurnInformationProperty, StopNavigationGuidanceOps, StopNavigationResult, AndroidAutoScreenStatusProperty, DispState, …}`, `carplayservice/{NavigationState, NavigationNextTurnInformationProperty, NaviNextTurnInformation_t, NaviGetNextGuidanceInfoOps, …}`.

## Cluster field vocabulary

MIDDraw maps ~200 PPS field names to 256-byte state buffers via a 40-byte-entry table (`{name_ptr, flag, ?, ?, state_buf}` @ vaddr ≈ 0x2dfaa40; buffers in .bss with 0x100 stride). `MeterCore`'s encode table carries the same vocabulary (598 field-like strings). Categories (representative fields, exact names as in binary):

- **Nav / map (31):** `navi_condition`, `navi_guide_state`, `navi_guide_icon/type`, `navi_road_shield_icon`, `navi_road_name`, `navi_guide_point_name`, `navi_exit_num`, `navi_distance`, `navi_dist_unit`, `navi_update_flag`, `navi_imagepath`, `navi_vehicle_positon_valid` *(sic)*, `navi_vehicle_direction`, `navi_direction_icon/text`, `aa_navi_guide_status`, `cp_navi_guide_status`, `aa/cp_navi_guide_update_flag`, `aa/cp_navi_guide_next_turn_info_icon_flag`, `aa/cp_navi_guide_next_turn_distance(_unit)`, `aa/cp_navi_guide_next_turn_road_name`, `aa/cp_navi_connection_state`.
- **Temperatures / oil:** `tempseg_val` (gauge segments), `temp_icon`, `otemp_disp_sts` (outside temp), `tt_oiltemp_sts`, `tt_oillv_sts` (oil level), `tt_oilprss_sts` (oil pressure), `tt_ice_sts` (coolant/ice warning), `tt_rdifftmp_sts` (rear diff temp), `fuelseg_val` (fuel segments).
- **Tire pressure (TPMS, 11+):** `tpms_fl_va`, `tpms_fr_va`, `tpms_rl_va`, `tpms_rr_va` (per-wheel values), `tpms_state`, `tpms_unit`, `tpms_val_color`, `tpms_front_tire_color`, `tpms_rear_tire_color`, `tpms_sup`, `tpmsdisp_sup`, `rdiff_temp_sup`, `tt_tpms_sts` (warning).
- **Audio metadata (40):** per source — `tracktitleandroidauto`/`artistnameandroidauto`, `tracktitlecarplay`/`artistnamecarplay`, `tracktitlestarlink`/`artistnamestarlink`, `tracktitleipod`/`artistnameipod`, `tracktitlebta`/`artistnamebta`, `tracknamecdda`/`artistnamecdda`, `artistnamecdr`/`filenamecdr`, `tracknameusbaudio`/`filenameusbaudio`, `songnameradio`/`stationnameradio`/`am|fm*`, `songnamesxm`/`channelnamesxm`/`sxm*`, `carlife_songname`/`carlife_artistname`, `welink_songname`/`welink_artistname`; + `*valid` flags per source, `audiosource`, connect/play states (`*connectstate`, `*playstate`, `usbplaymode`, `btastreamingstate`…), `volume_icon/value/mute`.
- **Telltales (49 `tt_*`):** lights (lobeam/hba/beam/poslamp/ffog/rfog/turn_l/r), engine (chkeng/chg/ice/oiltemp/oillv/oilprss/dbelt), safety (bsdfail/bsdoff/fctb/srh/rab/ped_airbag/trac/vdc/v2v/avh/hdc/abs…), DMS (dmsact/dmsfail/dmshalt/dmsoff/dmsrcg/elkoff), doors (door/hood), tpms, washer, locator, gpf, re_alkboff, revredzone, clrsonar, spd, srf, autolv, iss, laneoff, lfw, pcr…
- **EyeSight / ADAS (95 `eye_*`):** lane lines/colors, sonar/radar (rader_fl/fr/rl/rr), target car, distances, ACC/cruise lamps, traffic sign recognition (tsr),ALK, RAEB, pre-crash, my-way, road shape, attention tollgate…
- **Speed / odo / trip / fuel:** `odo_val`, `trip_val`, `trip_disp_type_select_ab`, `odo_fail`, `odo_lock`, `dmspd_val`, `amspd_val`, `avsp_tripa/b_val`, `aven_tripa/b_val`, `ignondist_val`, `ignontm_hour/min_val`, `rng_val` (range), `instcnsp_val` (instant consumption), `iss_*` (start-time/save-fuel trip A/B), `si_mode`/`si_icon_state`, `gsi_up/down/sup` (gear shift indicator), `speed_limit`, `speed_limit_icon_type`, `inattention_distance(unit)`.
- **Config / support flags:** `dest`, `dest_vehicle`, `hdl_sup`, `epb_sup`, `adas_sup`, `tsr_sup`, `tja_sup`, `sidrive_sup`, `xmode_sup`, `eyesight_sup`, `mission_type` — these mirror the vehicle trim parameters (`STR_Param_Meter`: tpms, eyesight, iss, xmode, sidrive, dms, gsi, dab, smx, amp, camsys_info, sport_content, smt_rearview, …).
- **Screen / mode:** `screen_status`, `powermode_type`, `met_ign`, `interrupt_id`, `display_num`, `info_type`, `simple_mode`, **`map_mode`**, `midnew`, `transparency_type`, `base_type`, `vr_change_icon`, `phonestatus`, `tel*`/`carplaytel*` (phone fields), `dms_*` (driver monitoring), `sec_arm`, `sft_disp`, DRUF popup fields.
- **Units / misc:** `cstm_metunit`, `cstm_lang`, `datetime_format/hour/minute`, `eco_gauge_area`, `volume_*`.

## Display service chain

```
Linux side                          QNX side (cluster)
─────────                           ─────────────────
androidauto_ps ─┐                   MIDDraw  (early usr/bin, 48.3 MB)
carplay_ps     ├─ service bus ───►  MeterService (basefs; 30 svcontainer libs;
naviservice    │                    /tmp/naviImage%d.png; SocketTask ImagePathData)
vehicle stack  │                         │  Meter control service msg
(CAN→params)  ─┘                         ▼
weston/HMI (ANE apps) ──► MeterCore (early usr/bin, 189 KB)  ◄── exfm shm bridge (libexfmlib)
                                          │  pps_encoder_* → /pps/ppsH  (field vocabulary §1)
                                          │  107 SEND_* → MeterCom (devc-metermid)
                                          │  SOCKET_SEND_NAVI_IMAGE_UPDATE
                                          ▼
                                       MIDDraw: field table (~200 names → 256 B state buffers)
                                       + RM texture scenes (TBT1/TOP/IND/…) → cluster display
```

- **`MeterCore` is the universal PPS/MeterCom encoder**: its table carries every category of §1 (navi 31, tt_* 49, eye_* 95, tpms 11, temp/oil 6, audio-meta 40, vehicle/routine 368+) and the 107 `SEND_*` message names (guidance, display control `SEND_MET_MAP_DISP_STATE`/`SEND_MET_LAYOUT_STATE`/`SEND_TBT_INTERRUPT_DISP_CHANGE`/…, audio meta per source, DRUF, telephone). `map_mode`/`simple_mode` are **not** in MeterCore — written by another agent [GAP; candidates: LayoutControl / ModeMediator services — ANE packages `mediator`, `viewmanager` exist].
- **`MeterService` is the QNX service-bus hub** (links 30 svcontainer libs: AndroidAuto, CarPlay, StarLink, NaviServices, MeterAppSvc, DrufRefre, LayoutControl, ModeMediator, VehicleCustomization, VolumeDisps, …). It logs `Android/CarPlay_naviNextTurnInfo[InfoNo(%d)]` + `IsValid`, gets `NaviRep_getNextGuideInfo[GuidIcon(%d)]`-style icon **indices**, writes `/tmp/naviImage%d.png` (QNX side) and pushes `SocketTask ImagePathData → MeterCore`.
- **Service-bus messages are JSON-encoded** [V]: the QNX svcontainer libs carry `encode_*_t(json_t*)` / `decode_*_t` symbol families (e.g. `NaviGetNextGuidanceInfoOps.encode_NaviNextTurnInformation_t`, `LayerConfigurationProperty.encode_LayerConfiguration`) — the bus payload format is inspectable at runtime.
- **Layout/mode plumbing** [V]: `layoutcontrolservice` lives in the **viewmanager** namespace (`nativesc::viewmanager::LayoutControlServiceService._LayerConfiguration`; `LayerConfigurationProperty` with `encode_LayerInformation/LayerConfiguration`, Set/Getconfiguration). `MeterService` subscribes to `_LayerConfiguration` (layoutcontrolservice) and `_ActiveModes` (modemediatorservice) and logs **«MapLayoutState cheange[%d]»** *(sic)*, «Map Layout Opration Valid Send Error», «Met Layout State Func Send Error» — it is the glue between HU layer/mode state and cluster layout messages.
- **Linux-side icon files:** `androidauto_ps` builds `/tmp/naviImage%d.png` from the AA next-turn callback (`navigationNextTurnCallback filename:%s`, unlinks stale files) — for the **HU** display; AA cluster arrows come from `InfoIconFlg` → `aa_navi_guide_next_turn_info_icon_flag` → embedded TBT textures. `carplay_ps`: TBT icons are indices (`icon=%d, ext_info=%d`); its `filePath=%s` strings belong to **cover art** (`/tmp/carplay/coverart`, `NotifyCoverArtInfo`). The CP struct `NaviNextTurnInformation_t.filePath` exists but its TBT wiring is [GAP].
- **Linux↔QNX bridge today:** `libexfmlib` (QNX) = shm/ioc bridge with HCUPF read/write locks — current payloads: reboot causes, power state, runtime (`EXFMLibShm_read_pwrstate`, `write_rptime`, `EXFM_registLinuxOnlyReboot`). **No file/image transfer observed**; `/tmp` visibility Linux↔QNX = [GAP]. The sanctioned bridge for app→cluster is the service bus (ANE → svcontainer → MeterService/MeterCore).

## Dispatch mechanics [V]

- **Dispatch table @ `0x327760`**: 16 B entries `{ int data_id; pad; void* handler }`,
  **110 entries** (ids 5–117), terminated by a sentinel with `data_id == 0x7a`.
- The name lookup lives in `FUN_00111096` (if/else chain `data_id → "SEND_*"`,
  ~100 xrefs to strings) — the names are for logging only; the real dispatch is the table.
- The data store is `pdmctrl_get_data/set_data` (`FUN_00113082`/`FUN_001131ba`):
  a global single-slot record with mutex (`_DAT_00327ea0` = expected id,
  `memcpy(dst, PTR_00327eb8, size_00327eb0)`); error `pdmdata_id=%d is not found!`
  when the id does not match.

## Receive chain [V]

`/dev/MeterCom` (string xref) → read loop → dispatch by `data_id` → handler
(the table above) → `pdmctrl` store → MIDDraw render.

## Full data_id → message table

| data_id | message | handler stack reservation (bytes) | in dispatch table |
|---|---|---|---|
| 1 | `SEND_CSTM_UNIT` | - | no |
| 2 | `SEND_XMODE_SW` | - | no |
| 3 | `SEND_ISS_SW` | - | no |
| 4 | `SEND_VDC_SW` | - | no |
| 5 | `SEND_ECO_GAUGE_AREA` | 384 | sí |
| 6 | `SEND_TBT_INTERRUPT_DISP_CHANGE` | 384 | sí |
| 7 | `SEND_STATUS_AREA_SETTING` | - | sí |
| 8 | `SEND_MET_LAYOUT_STATE` | - | sí |
| 9 | `SEND_MET_MAP_DISP_STATE` | - | sí |
| 10 | `SEND_SET_LANG` | - | sí |
| 11 | `SEND_DATE_TIME` | - | sí |
| 12 | `SEND_SPEED_LIMIT` | - | sí |
| 13 | `SEND_NAVIGATION_CONDITION` | - | sí |
| 14 | `SEND_ROAD_INFO_UPDATE` | - | sí |
| 15 | `SEND_DISTANCE_TO_GUIDANCE_POINT` | - | sí |
| 16 | `SEND_NEXT_GUIDANCE_INFO_UPDATE` | - | sí |
| 17 | `SEND_ROUTE_GUIDANCE_INTERRUPT_MODE` | - | sí |
| 18 | `SEND_CURRENT_VEHICLE_POSITION` | 336 | sí |
| 19 | `SEND_AA_NAVIGATION_STATUS` | - | sí |
| 20 | `SEND_AA_NAVIGATION_INFO_UPDATA` | - | sí |
| 21 | `SEND_AA_DISTANCE_INFO` | - | sí |
| 22 | `SEND_CP_NAVIGATION_INFO_UPDATA` | - | sí |
| 23 | `SEND_CP_DISTANCE_INFO` | - | sí |
| 24 | `SEND_DRUFLAINFO` | - | sí |
| 25 | `SEND_DRUFLAWARNINFO` | - | sí |
| 26 | `SEND_DRUFDOZEINFO` | - | sí |
| 27 | `SEND_DRUFDROWSINFO` | - | sí |
| 28 | `SEND_DRUFRESTINFO` | - | sí |
| 29 | `SEND_DRUFREFREINFO` | - | sí |
| 30 | `SEND_MODEMEDIATOR_MODE` | 384 | sí |
| 31 | `SEND_BTAUDIO_TRACK_INFO` | 416 | sí |
| 32 | `SEND_BTAUDIO_CONNECT_INFO` | - | sí |
| 33 | `SEND_BTAUDIO_SUPPORT_INFO` | - | sí |
| 34 | `SEND_BTAUDIO_STREAMING_STATE` | - | sí |
| 35 | `SEND_BTAUDIO_PLAY_STATE` | - | sí |
| 36 | `SEND_IPOD_FILE_INFO` | 416 | sí |
| 37 | `SEND_IPOD_CONNECT_INFO` | 288 | sí |
| 38 | `SEND_IPOD_ERROR_STATE` | - | sí |
| 39 | `SEND_IPOD_DEVICE_INFO` | - | sí |
| 40 | `SEND_IPOD_PLAY_STATE` | - | sí |
| 41 | `(no name in lookup)` | - | sí |
| 42 | `(no name in lookup)` | - | sí |
| 43 | `(no name in lookup)` | 304 | sí |
| 44 | `(no name in lookup)` | 304 | sí |
| 45 | `(no name in lookup)` | 304 | sí |
| 46 | `SEND_AM_FREQUENCY` | - | sí |
| 47 | `SEND_USRADIO_SONG_TITLE` | - | sí |
| 48 | `SEND_AM_INFO` | - | sí |
| 49 | `SEND_FM_FREQUENCY` | - | sí |
| 50 | `SEND_FM_INFO` | - | sí |
| 51 | `SEND_STATION_NAME` | - | sí |
| 52 | `SEND_HD_SETTING_STATUS` | - | sí |
| 53 | `SEND_TRAFFIC_INFO_FREQUENCY` | - | sí |
| 54 | `SEND_AUDIO_FILE_INFO` | 704 | sí |
| 55 | `SEND_VIDEO_FILE_INFO` | 704 | sí |
| 56 | `SEND_PLAYING_SELECTIONS` | - | sí |
| 57 | `SEND_USB_CONNECT_INFO` | 288 | sí |
| 58 | `SEND_USB_DEVICE_STATUS` | - | sí |
| 59 | `SEND_USB_LOADING_INFO` | - | sí |
| 60 | `SEND_SDARS_CHANNEL_NAME` | - | sí |
| 61 | `SEND_SDARS_SONG_TITLE` | - | sí |
| 62 | `SEND_SDARS_INFO` | - | sí |
| 63 | `SEND_SDARS_CHANNEL_INFO` | - | sí |
| 64 | `SEND_SDARS_NOTIFY_ADV_MESSAGE` | - | sí |
| 65 | `SEND_SDARS_IDCODE` | - | sí |
| 66 | `SEND_TELEPHONESERVICE_CALL_STATUS` | - | sí |
| 67 | `SEND_TELEPHONESERVICE_CALL_INFO` | 432 | sí |
| 68 | `SEND_TELEPHONESERVICE_PHONEBOOK_BY` | - | sí |
| 69 | `SEND_STARLINK_AUDIO_META_INFO` | 416 | sí |
| 70 | `SEND_ANDROIDAUTO_AUDIO_META_STATE` | - | sí |
| 71 | `SEND_ANDROIDAUTO_AUDIO_META_INFO` | 288 | sí |
| 72 | `SEND_CARPLAY_AUDIO_META_STATE` | - | sí |
| 73 | `SEND_CARPLAY_AUDIO_META_INFO` | 416 | sí |
| 74 | `SEND_CARPLAY_CALL_STATE` | - | sí |
| 75 | `SEND_CARPLAY_CALL_INFO` | 432 | sí |
| 76 | `(no name in lookup)` | - | sí |
| 77 | `SEND_VR_DISPLAY` | - | sí |
| 78 | `SEND_VR_CHANGE_ICON` | - | sí |
| 79 | `SEND_DECK_TRACK_INFO` | 416 | sí |
| 80 | `SEND_DECK_FILE_INFO` | 560 | sí |
| 81 | `SEND_DECK_CONNECT_INFO` | - | sí |
| 82 | `SEND_DECK_ERROR_STATE` | - | sí |
| 83 | `SEND_DECK_DISC_STATE` | - | sí |
| 84 | `SEND_DECK_FILE_LIST_INFO` | - | sí |
| 85 | `SEND_DECK_TITLE_INFO` | - | sí |
| 86 | `SEND_DECK_CHAPTER_INFO` | - | sí |
| 87 | `SEND_VOLUME_DISPLAY` | - | sí |
| 88 | `SEND_DMS_INFO_USER_CTRL_STATUS` | - | sí |
| 89 | `SEND_DMS_INFO_CURRENT_USER` | - | sí |
| 91 | `SEND_DMS_INFO_OPR_KIND` | - | sí |
| 92 | `SEND_DMS_INFO_USER_LIST` | - | sí |
| 93 | `SEND_DMS_INFO_STATUS_UPDATE` | - | sí |
| 94 | `SEND_DSP_INFO_DMS` | - | sí |
| 95 | `SEND_DSP_INFO_DMS_RECOG_SET` | - | sí |
| 96 | `SEND_GOODBYE_FNC_STATUS` | - | sí |
| 97 | `SEND_AUX_CONNECT_INFO` | - | sí |
| 98 | `SEND_NOTIFY_APL_START_INIT` | - | sí |
| 99 | `(no name in lookup)` | - | sí |
| 100 | `(no name in lookup)` | - | sí |
| 101 | `SEND_DAB_DABFREQUENCY` | - | sí |
| 102 | `SEND_DAB_SERVICENAME` | - | sí |
| 103 | `SEND_DAB_SERVICECOMPONENTNAME` | - | sí |
| 104 | `SEND_DAB_DABINFO` | - | sí |
| 105 | `SEND_DTV_DTVINFO` | - | sí |
| 106 | `SEND_DTV_PROGRAM_INFO` | 544 | sí |
| 107 | `SEND_DTV_CHANNEL_NUMBER` | - | sí |
| 109 | `SEND_CARLIFE_STATUS` | - | sí |
| 110 | `SEND_CARLIFE_MEDIA_DATA` | 288 | sí |
| 111 | `SEND_WELINK_STATUS` | - | sí |
| 112 | `SEND_WELINK_MEDIA_DATA` | 288 | sí |
| 114 | `SEND_BANKINFO_STATUS` | - | sí |
| 115 | `(no name in lookup)` | - | sí |
| 116 | `(no name in lookup)` | - | sí |
| 117 | `SEND_DAB_BANKINFO` | - | sí |

## Graphic assets

The early QNX image contains MIDDraw and its embedded bitmap descriptors. The [texture bank analysis](textures.md) records formats, dimensions and decode results. The [paired emulator](../../../emulation/paired-a14/README.md) provides a separate test of the native meter display.
