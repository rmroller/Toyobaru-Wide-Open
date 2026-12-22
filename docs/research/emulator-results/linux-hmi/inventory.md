# Factory service and view inventory

Counts vary with the boot phase and fixture. Installed services, running services and functional hardware tests are separate measurements.

The guest reported 184 service unit files and 71 loaded service units. 45 active, 7 failed, 19 inactive.

## Linux services

| Unit | Install state | Load state | Active state | Substate |
|---|---|---|---|---|
| `DcmMuteService.service` | static | loaded | active | running |
| `MySubaruService.service` | static | unobserved |  |  |
| `ShortcutService.service` | static | unobserved |  |  |
| `SoftVup.service` | static | unobserved |  |  |
| `TravelLinkService.service` | static | unobserved |  |  |
| `ViewManager.service` | static | loaded | inactive | dead |
| `a2dpplayer.service` | static | unobserved |  |  |
| `acpid.service` | disabled | loaded | active | running |
| `adobeair.service` | static | loaded | active | running |
| `androidauto.service` | static | unobserved |  |  |
| `asix_load.service` | static | loaded | active | exited |
| `atftpd.service` | disabled | unobserved |  |  |
| `audio-setup-loopback.service` | static | unobserved |  |  |
| `audio-setup-virtio.service` | static | loaded | failed | failed |
| `audio-setup-x86-broxton-gpmrb.service` | static | loaded | inactive | dead |
| `audio-setup-x86-virtualbox.service` | static | loaded | inactive | dead |
| `audioapp.service` | static | loaded | active | running |
| `audiomanager.service` | disabled | loaded | active | running |
| `auxbox_monitor.service` | static | unobserved |  |  |
| `blk-availability.service` | disabled | unobserved |  |  |
| `btaudio.service` | static | unobserved |  |  |
| `bus_proxy.service` | static | loaded | failed | failed |
| `carplay.service` | disabled | unobserved |  |  |
| `carplay_ps.service` | static | unobserved |  |  |
| `carplayroutingadapter.service` | static | unobserved |  |  |
| `cdc_dcm_load.service` | static | unobserved |  |  |
| `chg_perm_blockdev.service` | static | unobserved |  |  |
| `cleanup_coredump.service` | static | unobserved |  |  |
| `connectmanager.service` | static | unobserved |  |  |
| `cplay-dhcpd.service` | disabled | unobserved |  |  |
| `cplay-hostapd.service` | disabled | unobserved |  |  |
| `dbus-org.freedesktop.locale1.service` | bad | unobserved |  |  |
| `dbus-org.freedesktop.timedate1.service` | bad | unobserved |  |  |
| `dbus.service` | static | loaded | active | running |
| `ddfw.service` | static | unobserved |  |  |
| `deck_load.service` | static | unobserved |  |  |
| `def_checker.service` | static | unobserved |  |  |
| `dhcpd.service` | disabled | unobserved |  |  |
| `dhcpd6.service` | disabled | unobserved |  |  |
| `dleyna-renderer.service` | disabled | unobserved |  |  |
| `dleyna-server.service` | disabled | unobserved |  |  |
| `dlna-dbus-session.service` | static | unobserved |  |  |
| `dlt-logstorage-ctrl.service` | disabled | unobserved |  |  |
| `dlt-system.service` | static | loaded | active | running |
| `dlt.service` | static | loaded | active | running |
| `dm-event.service` | disabled | unobserved |  |  |
| `dmesg-daemon.service` | static | loaded | active | running |
| `dnsmasq.service` | disabled | unobserved |  |  |
| `drl.service` | static | unobserved |  |  |
| `drop_caches.service` | static | unobserved |  |  |
| `du.service` | static | unobserved |  |  |
| `dwc3-setup.service` | static | loaded | failed | failed |
| `early-devices-setup.service` | static | loaded | active | exited |
| `emergency.service` | static | unobserved |  |  |
| `emergency_firewall.service` | static | unobserved |  |  |
| `errmem.service` | enabled | loaded | active | running |
| `errmem_dumper.service` | static | unobserved |  |  |
| `exception-handler.service` | enabled | loaded | active | running |
| `excl.service` | static | unobserved |  |  |
| `exfm.service` | static | loaded | active | running |
| `externalinaudio.service` | static | unobserved |  |  |
| `firewall.service` | disabled | unobserved |  |  |
| `gr86-bench.service` | enabled | loaded | active | running |
| `gr86-hmi.service` | static | loaded | active | running |
| `gracenote.service` | static | unobserved |  |  |
| `heartbeat_load.service` | static | loaded | failed | failed |
| `hydra_core_load.service` | static | unobserved |  |  |
| `hydra_proxy_load.service` | static | unobserved |  |  |
| `hydra_sdio_load.service` | static | unobserved |  |  |
| `i2c-dev-setup.service` | static | loaded | active | exited |
| `iap2_service.service` | static | unobserved |  |  |
| `ifup_debug_monitor.service` | static | unobserved |  |  |
| `interruptvoiceservice.service` | static | unobserved |  |  |
| `ipod-player.service` | disabled | unobserved |  |  |
| `ipod.service` | static | unobserved |  |  |
| `ivs_routing_adapter.service` | masked | masked | inactive | dead |
| `jack.service` | disabled | unobserved |  |  |
| `jhi-dal-vm-reset.service` | static | loaded | failed | failed |
| `jhi-setup.service` | static | loaded | inactive | dead |
| `jhi.service` | enabled | loaded | inactive | dead |
| `kdump.service` | disabled | loaded | failed | failed |
| `key.service` | static | loaded | active | running |
| `late-services-helper.service` | static | loaded | active | exited |
| `linux_reset.service` | static | unobserved |  |  |
| `lvm2-lvmetad.service` | disabled | unobserved |  |  |
| `lvm2-monitor.service` | disabled | unobserved |  |  |
| `lvm2-pvscan@.service` | static | unobserved |  |  |
| `mdnsresponder.service` | disabled | unobserved |  |  |
| `modemediator.service` | static | unobserved |  |  |
| `mosquitto.service` | disabled | unobserved |  |  |
| `mount-data.service` | static | loaded | active | exited |
| `mount-gracenote.service` | static | unobserved |  |  |
| `mount-log.service` | static | loaded | active | exited |
| `mount-pdm.service` | static | loaded | active | exited |
| `mount-ramdisk.service` | static | loaded | active | exited |
| `mount-sdc.service` | static | unobserved |  |  |
| `mount-speech.service` | static | unobserved |  |  |
| `naviservice.service` | static | loaded | inactive | dead |
| `neard.service` | disabled | unobserved |  |  |
| `net_adp_load.service` | static | unobserved |  |  |
| `ntp.service` | disabled | loaded | active | running |
| `ntpd.service` |  | not-found | inactive | dead |
| `obex.service` | disabled | unobserved |  |  |
| `oska_load.service` | static | unobserved |  |  |
| `pas-daemon.service` | disabled | unobserved |  |  |
| `pdmd.service` | static | loaded | active | running |
| `postgresql.service` | disabled | unobserved |  |  |
| `ppp@.service` | disabled | unobserved |  |  |
| `pppd.service` | disabled | unobserved |  |  |
| `pppd_make.service` | static | unobserved |  |  |
| `prcm.service` | static | loaded | active | running |
| `prcm_ready_phase_starting.service` | static | unobserved |  |  |
| `radio.service` | static | unobserved |  |  |
| `radiopreset.service` | static | unobserved |  |  |
| `recovery_clientApp.service` | static | loaded | active | running |
| `rescue.service` | static | loaded | inactive | dead |
| `resource_monitor.service` | static | loaded | active | running |
| `sample_component1.service` | static | unobserved |  |  |
| `sample_component2.service` | static | unobserved |  |  |
| `sample_component3.service` | static | unobserved |  |  |
| `sdars.service` | static | loaded | inactive | dead |
| `sdc.service` | disabled | unobserved |  |  |
| `sdc_factory.service` | disabled | unobserved |  |  |
| `sdio_load.service` | static | unobserved |  |  |
| `sdio_uif_load.service` | static | unobserved |  |  |
| `serial-getty-ttySC0.service` | static | unobserved |  |  |
| `serial-getty@ttyS0.service` | masked | masked | inactive | dead |
| `service_bus_load.service` | static | loaded | active | exited |
| `service_manager.service` | static | loaded | active | running |
| `setup-createdir_cdump.service` | static | unobserved |  |  |
| `setup-gpio.service` | static | loaded | active | exited |
| `setup-uinput.service` | static | loaded | active | exited |
| `sinf.service` | static | loaded | inactive | dead |
| `slot_shc_load.service` | static | unobserved |  |  |
| `slot_ushc_load.service` | static | unobserved |  |  |
| `smp_affinity.service` | static | loaded | active | exited |
| `solidmv.service` | static | unobserved |  |  |
| `soundsetting.service` | static | loaded | active | running |
| `spi-dev-setup.service` | static | loaded | active | exited |
| `spimid.service` | static | unobserved |  |  |
| `srm.service` | static | loaded | active | running |
| `sshd.service` |  | not-found | inactive | dead |
| `sshd@.service` | static | unobserved |  |  |
| `sshd@0.service` |  | loaded | inactive | dead |
| `starlinkservice.service` | static | unobserved |  |  |
| `stc.service` | static | loaded | active | running |
| `sxedl.service` | static | loaded | active | running |
| `syslog.service` |  | not-found | inactive | dead |
| `sysmount-helper.service` | static | loaded | active | exited |
| `system-restart.service` | static | unobserved |  |  |
| `system_setting_service.service` | static | loaded | active | running |
| `systemd-bootchart.service` | disabled | unobserved |  |  |
| `systemd-halt.service` | static | unobserved |  |  |
| `systemd-journald.service` | static | loaded | inactive | dead |
| `systemd-modules-load.service` | static | loaded | inactive | dead |
| `systemd-poweroff.service` | static | unobserved |  |  |
| `systemd-reboot.service` | static | unobserved |  |  |
| `systemd-sysctl.service` | static | loaded | active | exited |
| `systemd-tmpfiles-setup.service` | static | loaded | active | exited |
| `systemd-udev-settle.service` | disabled | unobserved |  |  |
| `systemd-udev-trigger.service` | static | unobserved |  |  |
| `systemd-udevd.service` | static | loaded | active | running |
| `tcf_dcmbridge.service` | static | unobserved |  |  |
| `tcf_network_manager.service` | static | unobserved |  |  |
| `tcf_network_manager_prepared.service` | static | unobserved |  |  |
| `tcf_smartphone_networkmanager.service` | static | unobserved |  |  |
| `tcf_telematics_arbitrator.service` | static | unobserved |  |  |
| `tcf_telematics_utility.service` | static | unobserved |  |  |
| `tel.service` | static | unobserved |  |  |
| `tpm.service` | static | unobserved |  |  |
| `tty-console.service` | static | unobserved |  |  |
| `ttySC0.service` | static | unobserved |  |  |
| `uart_load.service` | static | unobserved |  |  |
| `unifi_sdio_load.service` | static | unobserved |  |  |
| `unlzma-air.service` | disabled | loaded | active | exited |
| `usb-setup.service` | static | loaded | failed | failed |
| `usb_monitor.service` | static | unobserved |  |  |
| `usr_systemctld.service` | static | loaded | active | running |
| `vlm.service` | static | unobserved |  |  |
| `voiceout.service` | static | unobserved |  |  |
| `volumedisplay.service` | static | unobserved |  |  |
| `vr.service` | static | unobserved |  |  |
| `vr_ddfw.service` | static | unobserved |  |  |
| `vrh.service` | static | unobserved |  |  |
| `weston.service` | masked | masked | inactive | dead |
| `wifi-setup.service` | disabled | unobserved |  |  |
| `zombie_killer.service` | static | unobserved |  |  |
| `zram.service` | disabled | loaded | inactive | dead |

## HMI views

The running firmware filesystem contains 65 view SWFs.

The captured AIRPlayer surface contains the factory Home grid.

- `VIEW_MODE_ANDROIDAUTO.swf`
- `VIEW_MODE_ANDROIDAUTO_INT.swf`
- `VIEW_MODE_ANNIVERSARY_NOTIFICATION.swf`
- `VIEW_MODE_APPS.swf`
- `VIEW_MODE_AUDIO_AM.swf`
- `VIEW_MODE_AUDIO_ANDROIDAUTO.swf`
- `VIEW_MODE_AUDIO_BT.swf`
- `VIEW_MODE_AUDIO_CARPLAY.swf`
- `VIEW_MODE_AUDIO_COMMONSETTING.swf`
- `VIEW_MODE_AUDIO_DISC.swf`
- `VIEW_MODE_AUDIO_EXT.swf`
- `VIEW_MODE_AUDIO_FM.swf`
- `VIEW_MODE_AUDIO_INTERRUPT.swf`
- `VIEW_MODE_AUDIO_IPOD.swf`
- `VIEW_MODE_AUDIO_OTHERSOUND.swf`
- `VIEW_MODE_AUDIO_RADIO.swf`
- `VIEW_MODE_AUDIO_SXM.swf`
- `VIEW_MODE_AUDIO_USB.swf`
- `VIEW_MODE_BIRTHDAY_NOTIFICATION.swf`
- `VIEW_MODE_CARPLAY.swf`
- `VIEW_MODE_CARPLAY_INT.swf`
- `VIEW_MODE_CLOCK_SETTING.swf`
- `VIEW_MODE_DCM_CALL.swf`
- `VIEW_MODE_DROWSE_WARNING.swf`
- `VIEW_MODE_FACTORY_DIAG.swf`
- `VIEW_MODE_FOTA.swf`
- `VIEW_MODE_GOODBYE.swf`
- `VIEW_MODE_HF.swf`
- `VIEW_MODE_HF_CALLING.swf`
- `VIEW_MODE_HF_SETTING.swf`
- `VIEW_MODE_IMAGE_ADJUSTMENT.swf`
- `VIEW_MODE_INT_HF.swf`
- `VIEW_MODE_INT_MESSAGE.swf`
- `VIEW_MODE_MINI_AUDIO.swf`
- `VIEW_MODE_MINI_CAR_INFO.swf`
- `VIEW_MODE_MINI_DRIVE_MODE.swf`
- `VIEW_MODE_MINI_WEATHER.swf`
- `VIEW_MODE_MYSUBARU.swf`
- `VIEW_MODE_NOBEEP_SETTING.swf`
- `VIEW_MODE_NO_OPERATION_WARNING_FIRST.swf`
- `VIEW_MODE_NO_OPERATION_WARNING_SECOND.swf`
- `VIEW_MODE_PRECRASH_WARNING_FIRST.swf`
- `VIEW_MODE_PRECRASH_WARNING_SECOND.swf`
- `VIEW_MODE_PROFILE_SETTING.swf`
- `VIEW_MODE_QUICK_SETTING.swf`
- `VIEW_MODE_SCHEDULER.swf`
- `VIEW_MODE_SCREENOFF_AUDIOOFF_POPUP.swf`
- `VIEW_MODE_SCREENOFF_POPUP.swf`
- `VIEW_MODE_SCREEN_OFF.swf`
- `VIEW_MODE_SERVICE_DIAG.swf`
- `VIEW_MODE_SETTING.swf`
- `VIEW_MODE_SHORTCUT.swf`
- `VIEW_MODE_SLEEPNESS_WARNING.swf`
- `VIEW_MODE_SOFTWARE_KEYBOARD.swf`
- `VIEW_MODE_SOFTWARE_UPDATE.swf`
- `VIEW_MODE_SOFTWARE_UPDATE_DIAG.swf`
- `VIEW_MODE_SPLIT_AUDIO.swf`
- `VIEW_MODE_STARLINK.swf`
- `VIEW_MODE_STATUS_BAR.swf`
- `VIEW_MODE_SXMTRAVELLINK.swf`
- `VIEW_MODE_VEHICLESETTING.swf`
- `VIEW_MODE_VEHICLE_INFO.swf`
- `VIEW_MODE_VOLUME.swf`
- `VIEW_MODE_VR.swf`
- `VIEW_MODE_WIFI_SETTING.swf`

## QNX components

The 8 supplied SLM configurations name 70 distinct components. Their runtime state is unverified.

| Component | SLM configuration |
|---|---|
| `AnimationManager` | `basefs/etc/slm-config-animation.xml` |
| `BusProxy` | `basefs/etc/slm-config-animation.xml` |
| `ButtonDispatcher` | `basefs/etc/slm-config-all.xml` |
| `ButtonPublisherForFHI` | `basefs/etc/slm-config-all.xml` |
| `CANMID_UART` | `basefs/etc/slm-config-uart.xml` |
| `DeviceService` | `basefs/etc/slm-config-cam.xml` |
| `LPDM` | `basefs/etc/slm-config-all.xml` |
| `LocSNS` | `basefs/etc/slm-config-all.xml` |
| `MeterService` | `basefs/etc/slm-config-all.xml` |
| `PBM` | `basefs/etc/slm-config-all.xml` |
| `PRCM` | `basefs/etc/slm-config-all.xml` |
| `PRCM_SYSTEM_REBOOT_CHECKED` | `basefs/etc/slm-config-all.xml` |
| `RoutingAdapterAMP` | `basefs/etc/slm-config-all.xml` |
| `ServiceBus` | `basefs/etc/slm-config-animation.xml` |
| `ServiceManager` | `basefs/etc/slm-config-animation.xml` |
| `SlaveController` | `basefs/etc/slm-config-all.xml` |
| `TimeManager` | `basefs/etc/slm-config-all.xml` |
| `WDP` | `basefs/etc/slm-config-uart.xml` |
| `WindowRouter` | `basefs/etc/slm-config-animation.xml` |
| `acn` | `basefs/etc/slm-config-all.xml` |
| `beep` | `basefs/etc/slm-config-all.xml` |
| `can-started` | `basefs/etc/slm-config-uart.xml` |
| `can_started` | `basefs/etc/slm-config-animation.xml` |
| `cidBacklight` | `early/etc/slm-config-i2c.xml` |
| `cidCommSts` | `early/etc/slm-config-i2c.xml` |
| `cidlog` | `basefs/etc/slm-config-all.xml` |
| `devc-uartmid` | `basefs/etc/slm-config-uart.xml` |
| `dlt-daemon` | `basefs/etc/slm-config-all.xml` |
| `dlt-dir` | `basefs/etc/slm-config-all.xml` |
| `dlt_rmt_server` | `basefs/etc/slm-config-all.xml` |
| `drl` | `basefs/etc/slm-config-all.xml` |
| `druf` | `basefs/etc/slm-config-all.xml` |
| `exfm` | `basefs/etc/slm-config-uart.xml` |
| `exfm-started` | `basefs/etc/slm-config-uart.xml` |
| `gviftxInit` | `early/etc/slm-config-i2c.xml` |
| `hmi` | `basefs/etc/slm/slm-config-hmi.xml` |
| `i2c-4` | `early/etc/slm-config-i2c.xml` |
| `i2c-5` | `early/etc/slm-config-i2c.xml` |
| `i2c-6` | `basefs/etc/slm-config-cam.xml` |
| `i2cmid` | `early/etc/slm-config-i2c.xml` |
| `io-audio_mcbsp` | `basefs/etc/slm-config-platform.xml` |
| `ipu4` | `basefs/etc/slm-config-cam.xml` |
| `ivi.app_srv_diag.du` | `basefs/etc/slm-config-all.xml` |
| `mTouch` | `basefs/etc/slm-config-all.xml` |
| `mdp` | `basefs/etc/slm-config-all.xml` |
| `meterready` | `basefs/etc/slm-config-all.xml`, `basefs/etc/slm-config-animation.xml` |
| `nfctouch` | `basefs/etc/slm-config-all.xml` |
| `pfs_backup` | `basefs/etc/slm-config-all.xml`, `early/etc/slm-config-i2c.xml` |
| `pfs_sync_backup` | `basefs/etc/slm-config-all.xml`, `early/etc/slm-config-i2c.xml` |
| `pps` | `basefs/etc/slm-config-all.xml` |
| `psm` | `basefs/etc/slm-config-all.xml` |
| `qnx_soft_vup` | `basefs/etc/slm-config-all.xml` |
| `resource_monitor` | `basefs/etc/slm-config-all.xml` |
| `sinf` | `basefs/etc/slm-config-all.xml` |
| `slm_complete` | `basefs/etc/slm-config-all.xml` |
| `slog2_dlt-adaptor-stdin` | `basefs/etc/slm-config-all.xml` |
| `stateMonitor` | `early/etc/slm-config-i2c.xml` |
| `stc` | `basefs/etc/slm-config-uart.xml` |
| `syslink_daemon` | `basefs/etc/slm-config-platform.xml` |
| `system_setting` | `basefs/etc/slm-config-all.xml` |
| `tmd` | `early/etc/slm-config-i2c.xml` |
| `tmd-started` | `early/etc/slm-config-i2c.xml` |
| `tmd_started` | `basefs/etc/slm-config-animation.xml` |
| `uart-2` | `basefs/etc/slm-config-all.xml` |
| `uart-3` | `basefs/etc/slm-config-uart.xml` |
| `uart0` | `basefs/etc/slm-config-uart.xml` |
| `uart1` | `basefs/etc/slm-config-uart.xml` |
| `usb` | `basefs/etc/slm-config-platform.xml` |
| `vsi` | `basefs/etc/slm-config-uart.xml` |
| `xm_uartbridge` | `basefs/etc/slm-config-all.xml` |
