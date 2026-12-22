# Platform architecture

The Denso CP1 head unit splits work between QNX vehicle services and a Linux infotainment guest. The subsystem map combines US v11 QNX and US v14 Linux evidence. The European unit supplied the field comparison. [Component symbol inventory](hu-functions-map.json)

## US A14 platform identification

| Property | Value | Evidence | Conf |
|---|---|---|---|
| Supplier / stack | Denso / ADIT "mel-automotive-adit", GENIVI 6, Yocto-based | `etc/os-release`, `etc/adit-distri-version.conf` | [V] |
| OS model | Type-1 hypervisor hosting QNX + Linux guests | `.pkg` sections `NAVIQRFS`/`NAVILRFS`/`NAVIHVOS`, `linux.config_*` | [V] |
| CPU | x86-64, Intel Atom "Apollo Lake" (Core i7-class scheduler profile `corei7-64`, PCI IDs `0x8086/0x5aXX`) | `etc/issue`, hypervisor `linux.config_1` PCI pass-through list | [V] |
| Linux kernel | 4.9.52, Intel i915 GVT-g graphics virtualization | `lib/modules/4.9.52-i915-gvt_qnx-gbee1507` | [V] |
| Build date | 2023-06-26 (`20230626131307`), Hotfix 1606 | `etc/version`, `os-release` | [V] |
| Distribution tag | ADIT GENIVI6 `inte-qnx_g27.5-G3-MC0` Hotfix 1606, Weston compositor, `corei7-64` | `os-release`/`issue`/`adit-distri-version.conf` | [V] |
| Storage | eMMC, single disk `/dev/hda` partitioned into QNX + Linux partitions | `hvImage_abl_emmc.img`, mount scripts, hv config | [V] |
| Archive variant | TG1CMM160-980 (= software "version 14", 2023–2024 GR86) | `.pkg` version tags; bulletin Table 1/2 | [V] |

## 1. Global view — dual OS + bridge [V]

The HU runs **two operating systems** side by side:

- **QNX host** runs cluster rendering, display routing, CAN and vehicle services. The radio UI runs in AIRPlayer under Weston in the Linux guest.
- **Linux (guest)** — rootfs v14 (ext4). Runs smartphone projection (Android Auto / CarPlay), application audio, telematics and user services.
- **QNX↔Linux bridge:** kernel modules `hydra_core.ko`, `hydra_proxy.ko`, `hydra_sdio.ko` (+ `service_bus.ko`, `heartbeat.ko`, `uart.ko`, `cdc_dcm.ko`, `sdio*`, `oska`, `net_adp`, `slot_shc/ushc`, `thfsplus`, `tntfs`, `unifi_sdio`) in `/lib/modules/denso/`, started by systemd units `hydra_core_load`, `hydra_proxy_load`, `hydra_sdio_load`, `service_bus_load`, `heartbeat_load`. The transport is SDIO.
- **CAN network hardware:** PCI serial port (`devc-serpci`, vid=0x8086 did=0x5aee) → `/dev/ser2` @ **921600 baud** → `devc-uartmid` multiplexer → `/dev/uart1`. The physical CAN↔UART bridge hangs off that serial port.

## 2. Boot chain (SLM) [V]

QNX uses **SLM** (System Launch Manager) with `etc/slm-config*.xml` files:

- `slm-config-uart.xml` (CAN chain): `uart-3` (devc-serpci) → `devc-uartmid` → `uart1` → **`CANMID_UART`** → `can-started` (touch `/dev/shmem/platform/can_started`) → `stc`, `vsi`. Also `WDP` (watchdog `on -p255r wdp`), `exfm`/`exfm-started`.
- `slm-config-all.xml` (32 components): `dlt-dir`, `pps`, `xm_uartbridge`, `mTouch`, `ButtonDispatcher`, `ButtonPublisherForFHI`, `TimeManager` (tmm), `sinf`, `psm`, `PRCM`, `PBM`, `dlt_rmt_server`, `dlt-daemon`, `pfs_backup` (LPDM), `slog2_dlt-adaptor-stdin`, `resource_monitor`, `slm_complete`, `meterready` (SlaveController), `druf`, `LocSNS`, `RoutingAdapterAMP`, `ivi.app_srv_diag.du` (diag_service), `acn`, `system_setting`, `beep`, `drl` (DiagRecorder), `qnx_soft_vup`, `cidlog`, `nfctouch`, `mdp`.
- `slm-config-animation.xml`: `ServiceBus` (service_bus), `ServiceManager` (service_manager), `BusProxy` (bus_proxy), `can_started`→`AnimationManager`, `meterready`→`windowrouter`.
- `slm-config-cam.xml`: `i2c-6` (ipu4), `DeviceService`.
- `slm/slm-config-hmi.xml`: `hmi` (`/opt/routercontroller/routercontroller`).
- **Linux:** systemd with **179 units**; targets `multi-user`/`late-services`/`basic`; `hydra_*_load`, `service_bus_load`, `heartbeat_load`, `SoftVup`, `MySubaruService`, `TravelLinkService`, `ViewManager`, `ShortcutService`, `DcmMuteService`, `a2dpplayer`, `androidauto`, `audioapp`, `audiomanager`, etc.

## 3. CAN stack [V — deep RE]

The [CAN registration and delivery analysis](../../vehicle-data/can/README.md) includes the field trace and per-ID mask interpretation.

- **`CANMID_UART`** (daemon, 217 KB): sole linker of `libcanrcv.so`. Classes `UARTMessenger`/`SimpleReceiver`/`SimpleSender` (namespace `HCUPF::RMCANMiddle`); access to `/dev/uart1` via `devctl()`; transport ACK `ACK[ID:0x%03x, seq_no]`; logs raw 9-byte frames (`, RCV_FRAME[`) with M/S bit (bit 7 of byte 4). Notable imports: `DU_ClearDiagCode`, `iofunc_close_ocb_default`, `dispatch_unblock`, `timer_create`.
- **`libcanrcv.so`** (early, 72 KB, 73 exports): API `CANLIB_Set_rcv_bit_mask`, `CANLIB_Del_rcv_bit_mask`, `CANLIB_Set_rcv_data`, `CANLIB_Reset_fixed_data`, `CANLIB_Notify_DiagMask`, callbacks `CANLIB_cb_vehicle_parameter_confirm`, `CANLIB_cb_power_status`. **Static table of 21 CAN-IDs** @0xaae0 (closed RX set, cross-validated against the trace). Per-CAN-ID store (328 B record: +4 subscriber count, +8 array of 16×u32 AppIDs, +72 array of 16×u64 masks; max 16 subscribers/ID, error `fd over`). Per-message diagnostics (timers `diagCheckCounterFail`, `diagCheckNonArrivalFail`, `diagCountCheckSum`, `Canlib_rcv_can_decision_failure`, `diagFailRecoveryTimer`).
- **Registration model:** service → UART message to the daemon → daemon parses `(AppID, num, [(canid u16, mask u64)])` → `CANLIB_Set_rcv_bit_mask(appid, …)`. **AppID (0–17) = bus client identity** (= "fd" in the API), assigned by connection order. Mask = signal subscription bitmask (bit granularity within the 8 CAN payload bytes).
- **21 RX IDs:** 0x040, 0x048, 0x138, 0x139, 0x228, 0x241, 0x321, 0x322, 0x323, 0x325, 0x328, 0x32b, 0x345, 0x34a, 0x390, 0x393, 0x39a, 0x3ac, 0x651, 0x68d, 0x6fc. **3 TX:** 0x6B1, 0x6BA, 0x6BB (`registerInitialData`, ≈zeros).
- **Drivers:** v14 devc-uartmid, devc-serpci, devc-metermid and devc-i2cmid have ELF64 headers [V]. The v11 extraction failures alone do not establish file type.

## 4. Service container framework (`sc::`) [V]

All business functionality is packaged as **services** on a proprietary framework (`sc` = service container), in `libservice_container.so` (early, 1,826 exports): `sc::ServiceFacade`, `sc::SCManager`, `sc::BaseService`, `sc::BaseOperation`, `sc::_UserEventType`.

**Per-domain pattern** (each `lib<Domain>svcontainer.so`):
- `<Domain>ServiceService` (server side) + `<Domain>ServiceUser` (client side): same operations (`Initialize`/`Finalize` + domain ops).
- Each operation is also a **`Property`** (`<domain>_s.<Prop>` / `<domain>_u.<Prop>`, ~8–15 functions each: Get/Set/On/Notify…).
- Method vocabulary: `Notify*` (events), `*_Notification`/`*_Query`/`*_Instruct`/`*_Set`/`*_Default`/`*_Report`/`*_InProgress`/`*_Cancel`/`*_SubmitOrder` (RPC), `Get*`/`Set*` (state), `Push*`/`Play*` (actions), `Request_*` (requests).

**Bus:** `service_bus` (QNX broker, 82 KB; imports `name_open`, `dispatch_create`, `iofunc_attr_init_sized` — QNX message passing) + `bus_proxy` (1.9 MB, boost::asio/poll) + `service_manager` (237 KB). On Linux, `service_bus.ko` reproduces the bus on the guest side.

## 5. Vehicle data [V]

**`libVehicleInformationServicesvcontainer.so`** (553 KB, 1,137 exports) — the CAN→services distribution point. Components (each one with a property `Acc`…`VehicleSpeed`):
`Acc, Adim, BrakeHold, Bright, DrivingRegulation, DrivingStatus, ForcedDayMode, GsHvInfomation, HandlePosition, Ig, IgCan, Ill, LowFuelWarning, NightMode, Odometer, Pkb, `**`Rev`**`, ShiftPos, SteeringAngle, Test2Terminal, TestTerminal, VehicleSpeed`.

> **Finding (corrected 2026-12-17):** the service exposes a **`Rev`** component with full API (`vehicleinformationservice_s.Rev` 10 fn / `_u.Rev` 9 fn) — it is **reverse (bool)**, *not* engine RPM: `RevProperty::Setvalue(bool const&)` / `_Rev::Getvalue(bool&)` [V]. The earlier “revolutions” reading (and its 0x138 candidate) was wrong. Engine RPM is not distributed by this service; it circulates on the EC bus as CAN-ID `0x040` bytes 2–3 [V — collaborator multi-bus logging, feasibility §11]. Gear (`ShiftPos`) **is** confirmed as fed (consumed by androidauto/carplay). See `../can/2026-12-16-vehicle-data-app-feasibility.md`.

**`libVehicleParametersvcontainer.so`** (450 KB): `Param_Can`, `Param_Indata`, `Param_Meter`, `Param_Current_*`, `Stc_State`, `Data_CPRMKey`, `SetLineParam`, `SetMetAddParam`, `StartParamInit`, `GetParamCurrentIndata`. Per-domain vehicle parameters (CAN / in-data / meter).

**`libVehicleCustomizationsvcontainer.so`** (4.2 MB, 9,071 exports): `VehicleCustomizationService` — the whole **`DspInfo_*`** family (display/vehicle configuration: AlertVol, AlkLdw, AmbientLighting, AutoBrk, AutoDoorLock/Unlock, AutoLightSensitivity, AutoLockTime, Avh, CruiseControl*, CruiseLv, CurveDecel, DiagCanSupport, DirectionIndicatorOneTouch, Dms*, ELK, Eam_*, EmergencyFlashLamp, Fcti, FcwCstm, FrontCatch, FrontRun*, Goodbye, GreenLight, Isa_offset, Iss, Keyless*, LanePos, LdwMethod, MedMirAutoFold, …) + `DmsInfo_*`. It is the counterpart of `DspInfo_RevRpm` (configuration, not measurement — see feasibility §4).

**Support:** `stc` (182 KB, + `libstc_if.so`), `vsi` (99 KB, + `libvsi.so`), `libdispcan.so`, `libdispmet.so`, `libdispdiagcan.so`, `libsids_if.so`, `libdscm.so`. `system_setting` (2.2 MB) = CUS (customization) service, imports `SIDS_ReqModeIndividual`, `pdm_read`, `nativesc::vehicle_customization::Vehicle*`.

**Vehicle data flow:** CAN (21 IDs) → `CANMID_UART` daemon → service bus → `VehicleInformation`/`VehicleParameters` → (hydra/SDIO) → Linux (`androidauto_ps`/`carplay_ps` read `SENSOR_GEAR`, `i4gear`, `SENSOR_SPEED`, `SENSOR_PARKING_BRAKE`).

## 6. Meter / cluster [V]

`MeterCore` (early, 189 KB), `MIDDraw` (early, 48 MB — the cluster renderer), `MeterService` (basefs, 5.5 MB, 443 exports), `libMeterAppSvcsvcontainer.so` (`metersvc::MeterAppSvc`: `ECOgaugeAreaDisplayInformation`, `DispMetLayoutState`, `DispMetMapDispState`, `MeterEcuVersion`, `SetCstmUnitInfo`, `SetIssSWInfo`, `SetVdcSWInfo`, `SetXModeSWInfo`, `StatusAreaDisplayInformation`, `TBTInterruptDisplayChangeInformation`, …), `devc-metermid` (driver), `libdispcan`/`libdispmet`/`libdispdiagcan`. Cluster CAN: 0x321/0x323/0x3ac (apps 11, 15–17).

## 7. Display / HMI [V]

`AnimationManager` (+ `libAnimationManagersvcontainer`: `CreateAnimationWindow`, `PlayAnimation`, `StopAnimation`), `windowrouter` (1.8 MB, 226 exports), `WindowProxy`, `ViewManager` (Linux), `LayerManagerControl` (Linux), `libLayoutControlServicesvcontainer` (`LayerConfiguration`, `SwitchLayer`), `libPopupServicesvcontainer` (`Add`, `Remove`, `PopupEventStatus`, `ButtonEventStatus`), `libDirectorServicesvcontainer` (`ActiveContentsList`, `FocusedMode`, `RequestMode`), `libModeMediatorServicesvcontainer` (`ConfirmMode`, `NotifyMode`, `ActiveModesList`, `ServiceStatus`), `libRouterControllerServicesvcontainer`/`libRouterApplicationServicesvcontainer` (`RequestMode`, `AppStatus`, `NotifyReady`), `libSVGVideo.so` (video windows `_VBlind_*`, `_VWBuilder_*`, `_svg*`), `mdp` (+`libmdp_emmc`), `ButtonDispatcher`/`ButtonPublisherForFHI`, `mTouchScreenEventInject`, `graphic-lockup-monitor`, `graphics-stress`, `gpuhighpri5`, `OpeningAnimation_CID`/`_Meter`.

## 8. Audio [V]

`SubAudioManager` (394 KB), `AudioManager` (Linux), `libAudioManagerRouting.so.1`/`libAudioManagerUtilities.so.1`, `audioapp_ps`, `a2dpplayer_ps`, `btaudio_ps` (+`libBTAudioSvcsvcontainer`: Play/Pause/TrackUp/Down/Notify*), `carpampl_ps`, `externalinaudio_ps`, `soundsetting_ps`, `beep` (+`libBeepSvcsvcontainer`: `Play`, `SetVolume`, `GetOnOff`, …), `libVolumeManagementsvcontainer` (volume arbitration: base/call/tel/DAB/CarPlay/RDS/voice/mute/`LimitMaxElectricCurrent`), `libVolumeDispsvcontainer` (volume popup, `NotifyVolumePopup_meter`), `RoutingAdapterAMP` (+`libRoutingAdapterAmpsvcontainer`: `DspVersionReq`, `ExternalAmpVersionReq`, `SpeakerCheckReq`), `DcmMuteService` (Linux) + `libdcmmute.so.1`, `mix_ctl`, `wave`/`waverec`.

## 9. Radio / media sources [V]

`libUsRadioSvcsvcontainer.so` (2.9 MB — AM/FM/HD-RDS: `AMFrequency`, `FMGenreFrequencyList`, `ChangeFrequencyHD`, `RDSMessage`, `Band`, `AutoStore`, …), `libDabSvcsvcontainer.so` (DAB: `DABFrequency`, `EnsembleList`, `DynamicLabel`, `DiagQoSInfo`, …), `libSdarsSvcsvcontainer.so` (4 MB — SiriusXM: `ChannelList`, `AlertList`, `ConstructSXMListDB`, …), `libDeckSvcsvcontainer.so` (CD/DVD: `CDDA_*`, `CDROM_*`, `DVDVideo_*`, `DVDVR_*`), `libSolidMVSvcsvcontainer.so` (USB media: `AudioPlay`, `NotifyMediaFilesExistsInfo`, `SetGracenotePriority`, …), `libIpodSvcsvcontainer.so` (iPod/iAP2: `GetCoverArt`, `NotifyDeviceConnectInfo`, …), Linux: `radio_ps`, `radiopreset_ps`, `gracenote_ps`, `ipod_ps`, `sdars_ps`, `solidmv_ps`.

## 10. Connectivity / smartphone [V]

`libCarPlayServicesvcontainer.so` (CarPlay projection: `CarPlayScreenStatus`, `NotifyAudioFileInfo`, `RequestMediaPlayOperation`, `KeyInput`, …), `libAndroidAutoServicesvcontainer.so` (Android Auto: `AndroidAutoScreenStatus`, `MediaPlaybackMetadata`, `NavigationStatus`, `EnableAOAP`, …), `libCarLifeApisvcontainer.so`, `libWeLinkApisvcontainer.so`, `libStarlinksvcontainer.so` (SDL/Starlink: `StartSdlApp`, `NotifySdlVrCommandFile`, `InitBrowser`, …), `libConnectionServicesvcontainer.so` (4 MB — BT/WiFi: `ConnectBtDevice_*`, `ConnectWiFiAPByWPS*`, `AppleDeviceConnect_Notification`, …), `libBluetoothAudioDeviceServicesvcontainer.so`, `libWifiHotspotServicesvcontainer.so`, `nfctouch`, `libSmartphoneServicesvcontainer.so`, `libTelephoneServicesvcontainer.so` (4.7 MB — telephony: `CallStatus_Notification`, `AnswerIncomingCall_Instruct`, `AutomaticPhonebookTransfer_*`, …), `libTelApplicationLauncherServicesvcontainer.so`, `libMessageServicesvcontainer.so` (messages/email). Linux: `connectmanager_ps`.

## 11. Camera / video [V]

`cam` (693 KB), `libCameraServicesvcontainer.so` (`GuidelinePosSet_Req`, `SetCamCstmRab`, `RCamDelayCtrl_Status`, …), `libCapturingServicesvcontainer.so` (`ImageQualityState`, `RequestScreenOff`), `libadv7280m-capture-decoder.so.1` (ADV7280M decoder), `libcapture-videosource-GmslDeserializer.so.1`, `libcapture-board-apollo-lake-fhi.so.1`, `libcam_if.so`, `DeviceService` (+`libDeviceService.so`), `i2c-6` (ipu4).

## 12. Diagnostics / DRUF (driver monitoring) [V]

`diag_service` (1.1 MB), `DiagRecorder`/`drl` (+`DiagRecorder_sshauto.sh`), `libDiagCoreServicesvcontainer.so` (`DU_*`: `DU_ActiveSPCheck_Req`, `DU_ClearSpecDevHistoryInfoReq`, `DU_MemoryClearNti`, `DU_VehicleParamInfoReq`, `Param_Can`/`Param_Indata`/`Param_Meter`, `Stc_State`, …), DRUF = *Driver Reminder/Warning*: `druf` (+`libdruf_common`/`libdruf_mdest`), `libDrufDrowsSvcsvcontainer` (drowsiness: `GetDrowsAlarmState`, `NotifyDoze`), `libDrufLASvcsvcontainer` (lane departure: `NotifyLACnt`, `NotifyLAWarn`), `libDrufRefreSvcsvcontainer` (rest/refresh: `NotifyRefre`, `NotifyRest`), `cidlog` (+`libcidlog.so`).

## 13. Navigation / localization [V]

`libNaviServicesvcontainer.so` (5.2 MB, 9,980 exports — the largest domain: `EnterDestination`, `RouteGuidanceInformation`, `CurrentVehiclePosition`, `DrawScreenBase`, `ConfigureEcoMileage`, `SpeedLimit`, …), `LocSNS` (139 KB), `RoutingAdapterAMP`, Linux `IVSRoutingAdapter`.

## 14. Telematics [V]

Linux: `MySubaruService` (+`.service`), `TravelLinkService` (+`.service`), `NodeStateManager`, `ShortcutService`, `libTelematicsUtilitysvcontainer.so` (`DCMDataToQNX`), module `cdc_dcm.ko`.

## 15. Voice [V]

`libVoiceRecognitionsvcontainer.so` (`Request_StartVoiceRecog`, `Notify_VoiceRecogResult`, `Request_TTS_Play`, `Notify_MicInputLevel`, …), `libVoiceRecognitionHmisvcontainer.so` (VR HMI: `Notify_VRPrompts`, `Request_CenterVR`, …), `sinf` (+`libsinf.so`, `SINF_LOG`).

## 16. Clock / time [V]

`libClockSettingsvcontainer.so` (`SetLocalTime`, `SetTimezoneID`, `GpsTimeAvailable`, `SystemTime`, `SummerTimeFunction`, …), `tmm` (+`libtmm.so`: `CLK_StartedServiceHandler`), `kns_rtc`.

## 17. Power management [V]

`PRCM` (+`libprcm.so`, `libprcm_cpp.so`, `libPRCMConfig.so`: `PRCM_Conf_actionBoot`/`actionShutdown`/`actionReqHardRest`…, `libPRCMRecovery.so`), `psm` (+`libpsm.so`, `libPSM_Manifest.so`), `exfm` (+`libexfmlib.so`), `PDMD` (+`libPDMDBackup.so`, `libPDMDConfig.so`: `PDMD_Conf_actionResponsePdmInitialize`…), `PFS`, `hvShutdown`, `WDP` (watchdog), `libpps_object.so` (616 exports — PPS objects), `libpdm.so` (`loadPDMDataStore`), `libexfmlib`.

## 18. Personalization / update [V]

`libPersonalizeServicesvcontainer.so` (profiles: `CurrentProfile`, `DriverProfileInfo`, `ModifyProfile`, `BirthdayInfo`, …), `libPersonalizeQNXsvcontainer.so` (`CurrentProfileNumber`), `libFactoryDataResetsvcontainer.so` (factory reset: `StartInitialize`, `PiiStatus`, `NotifyInitStatusPii2Met`), `libQMVUPServicesvcontainer.so` (QNX update: `Qmvup_start_update`, `Qmvup_nti_softupd`, …), `libMirrorServicesvcontainer.so` (QNX mirror: `Qmvup_update_mirror`, `Qmvup_nti_mirupdate`), `qnx_soft_vup`, Linux `SoftVup.service`.

## 19. DLT logging [V]

`dlt-daemon`, `dlt_rmt_server`, `dlt-receive`/`dlt-convert`/`dlt-control`/`dlt-logstorage-ctrl`/`dlt-get-hplog`/`dlt-adaptor-stdin`, `libdlt.so.2.16.0` (279 exports), `slog2_dlt-adaptor-stdin`. Denso record format (fixed 43 B header, u32 LE seconds @+4 — HU clock unreliable across boots): detailed in `tools/dlt/` and in the `gr86-radio-firmware` skill. Contexts `DN_<domain>.<n>.dlt` (CANMID_AP, CANMID_LIB, DISP, MET_APP, CPAA, IPOD, TEL, …).

## 20. Hardware / utilities [V]

`kns_ad`, `kns_fan`, `kns_gpsant`, `kns_rtc`, `kns_softver`, `kns_subport`, `kns_mcmport`, `kns_qnxinport` (KNS hardware utilities), `i2cget`/`i2csend`/`i2csendrecv`/`i2cset`/`i2csetspeed`, `gpioUtil`/`gpioDefaultSettingUtility`, `uartRead`/`uartSend`, `xm_uartbridge`, `LPDM`, `PBM`, `showmem`, `freqinfo`, `ham`/`hamctrl`/`libham.so.2`, `tmd`/`libtmd.so`, `gviftxInit`/`libgvifTxLib.so.1`, `libreceiver.so`, `libwaltham.so.0`, `libev.so`, `libpiiclient.so`, `libhdcplib.so.1`, `libabsLayer.so.1`, `expr`/`sed`/`printf` (busybox-like), `cpuUsageChk`, `emmcErase`, `blackapp`, `libboost_system.so`.

## 21. Linux (guest) side [V]

**`_ps` services** (platform services): `androidauto_ps`, `carplay_ps`, `radio_ps`, `radiopreset_ps`, `a2dpplayer_ps`, `audioapp_ps`, `btaudio_ps`, `carpampl_ps`, `connectmanager_ps`, `externalinaudio_ps`, `gracenote_ps`, `ipod_ps`, `sdars_ps`, `solidmv_ps`, `soundsetting_ps`.
**Daemons/services:** `AudioManager`, `DcmMuteService`, `DiagRecorder`, `IVSRoutingAdapter`, `LayerManagerControl`, `MySubaruService`, `NodeStateManager`, `ShortcutService`, `TravelLinkService`, `ViewManager`.
**Kernel modules `denso`:** `hydra_core`, `hydra_proxy`, `hydra_sdio`, `service_bus`, `heartbeat`, `uart`, `cdc_dcm`, `sdio`, `sdio_uif`, `oska`, `net_adp`, `slot_shc`, `slot_ushc`, `thfsplus`, `tntfs`, `unifi_sdio`.
**systemd:** 179 units; `opt/platform` = smoketests; `opt/ias/bin/tpm-tools`.

## Reading the symbol inventory

The digest covers 200 paths. Extraction reported 134,020 export records across 180 paths, including data and compiler-generated names. The remaining 20 file types are unresolved. [Firmware tools](../../../tools/README.md)
