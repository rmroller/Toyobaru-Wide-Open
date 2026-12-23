// Presenter (robotlegs StarlingMediator) — data wiring for the v5 visualizer.
// VERIFIED sources (FFDec over the GR86 v14 ServiceContainer ANE + stock apps):
//  - VehicleInformationService: ShiftPos, VehicleSpeed, Odometer, Ig, Acc, LowFuelWarning,
//    SteeringAngle (public fields confirmed in the ANE ABC).
//  - DiagCoreService.getInstance -> initialize -> start -> DU_VehicleParamInfoReq.call()
//    + "StatusUpdate" listener -> reply.can_param — pattern from VIEW_MODE_SERVICE_DIAG.
//  - RPM: does NOT exist in the ANE (native helper over CAN 0x040 pending) — the view's
//    setRpm() API is ready for when the helper exists.
//  - Simulation fallback: if the vehicle service bus is unavailable (lab/emulation), the
//    presenter drives the view from CarSimulator instead. See src/sim/CarSimulator.as.
package presenter {

    import flash.utils.Timer;
    import flash.events.TimerEvent;
    import model.service.basic.BaseOperation;
    import model.service.basic.ServiceContainerEvent;
    import model.service.basic.ServiceState;
    import model.service.basic.ServiceStatusEvent;
    import model.service.diagnamespace.diagcoreservice.DiagCoreService;
    import model.service.vehicleinformation.ShiftPosInfo;
    import model.service.vehicleinformation.vehicleinformationservice.VehicleInformationService;
    import robotlegs.extensions.starlingViewMap.impl.StarlingMediator;
    import sim.CarSimulator;
    import flash.events.Event;
    import view.EngineDataView;

    public class EngineDataPresenter extends StarlingMediator {

        [Inject]
        public var _view:EngineDataView = null;

        private static var nextInstance:uint = 0;
        private var _viInitialized:Boolean;
        private var _viStarted:Boolean;
        private var _coreInitialized:Boolean;
        private var _coreStarted:Boolean;
        private var _vi:VehicleInformationService = null;
        private var _core:DiagCoreService = null;

        // --- simulation mode ---
        private var _sim:CarSimulator = null;
        private var _simTimer:Timer = null;

        public function EngineDataPresenter() {
            super();
        }

        override public function initialize():void {
            // Simulation mode: forced in test builds, or automatic when the vehicle
            // service bus is unavailable (lab / emulation / desktop).
            if (CarSimulator.FORCE_SIM) {
                startSim("build FORCE_SIM");
                return;
            }
            // Own both service instances for this presenter lifetime.
            var client:String = "EngineData" + (++nextInstance);
            _vi = VehicleInformationService.createInstance(client);
            if (_vi == null) {
                trace("EngineData: VehicleInformationService no disponible — modo simulación");
                startSim("VI no disponible");
                return;
            }
            _viInitialized = _vi.initialize() == 0;
            if (!_viInitialized) {
                releaseServices();
                trace("EngineData: VI initialize() fallo — modo simulación");
                startSim("VI initialize fallo");
                return;
            }
            _vi.addEventListener(ServiceStatusEvent.SERVICE_STATUS, onServiceStatus);

            _vi.ShiftPos.addEventListener(ServiceContainerEvent.STATUS_UPDATE, onShiftPosUpdate);
            _vi.VehicleSpeed.addEventListener(ServiceContainerEvent.STATUS_UPDATE, onSpeedUpdate);
            _vi.Odometer.addEventListener(ServiceContainerEvent.STATUS_UPDATE, onOdoUpdate);
            _vi.Ig.addEventListener(ServiceContainerEvent.STATUS_UPDATE, onIgUpdate);
            _vi.Acc.addEventListener(ServiceContainerEvent.STATUS_UPDATE, onAccUpdate);
            _vi.LowFuelWarning.addEventListener(ServiceContainerEvent.STATUS_UPDATE, onFuelUpdate);
            _vi.SteeringAngle.addEventListener(ServiceContainerEvent.STATUS_UPDATE, onStrAngUpdate);

            _viStarted = _vi.start() == 0;
            if (!_viStarted) {
                releaseServices();
                startSim("VI start fallo");
                return;
            }

            // --- DiagCoreService (one-shot CAN parameter read) ---
            _core = DiagCoreService.createInstance(client);
            if (_core == null) {
                trace("EngineData: DiagCoreService no disponible (CAN strip sin datos)");
                return;
            }
            _coreInitialized = _core.initialize() == 0;
            if (!_coreInitialized) {
                trace("EngineData: diag initialize() fallo");
                return;
            }
            _core.addEventListener(ServiceStatusEvent.SERVICE_STATUS, onCoreServiceStatus);
            _coreStarted = _core.start() == 0;
            if (!_coreStarted) {
                trace("EngineData: diag start() fallo");
                return;
            }
        }

        override public function destroy():void {
            releaseServices();
            stopSim();
        }

        private function releaseServices():void {
            if (_vi != null) {
                if (_viInitialized) {
                    _vi.removeEventListener(ServiceStatusEvent.SERVICE_STATUS, onServiceStatus);
                    _vi.ShiftPos.removeEventListener(ServiceContainerEvent.STATUS_UPDATE, onShiftPosUpdate);
                    _vi.VehicleSpeed.removeEventListener(ServiceContainerEvent.STATUS_UPDATE, onSpeedUpdate);
                    _vi.Odometer.removeEventListener(ServiceContainerEvent.STATUS_UPDATE, onOdoUpdate);
                    _vi.Ig.removeEventListener(ServiceContainerEvent.STATUS_UPDATE, onIgUpdate);
                    _vi.Acc.removeEventListener(ServiceContainerEvent.STATUS_UPDATE, onAccUpdate);
                    _vi.LowFuelWarning.removeEventListener(ServiceContainerEvent.STATUS_UPDATE, onFuelUpdate);
                    _vi.SteeringAngle.removeEventListener(ServiceContainerEvent.STATUS_UPDATE, onStrAngUpdate);
                }
                if (_viStarted) _vi.stop();
                if (_viInitialized) _vi.finalize();
                VehicleInformationService.destroyInstance(_vi);
                _vi = null;
                _viStarted = false;
                _viInitialized = false;
            }
            if (_core != null) {
                if (_coreInitialized) {
                    _core.DU_VehicleParamInfoReq.removeEventListener("StatusUpdate", onCanParamsReply);
                    _core.removeEventListener(ServiceStatusEvent.SERVICE_STATUS, onCoreServiceStatus);
                }
                if (_coreStarted) _core.stop();
                if (_coreInitialized) _core.finalize();
                DiagCoreService.destroyInstance(_core);
                _core = null;
                _coreStarted = false;
                _coreInitialized = false;
            }
        }

        // ---------- simulation mode ----------
        private function startSim(reason:String):void {
            _sim = new CarSimulator();
            _simTimer = new Timer(100, 0);
            _simTimer.addEventListener(TimerEvent.TIMER, onSimTick);
            _simTimer.start();
            _view.setSimMode(true, reason);
            onSimTick(null);
        }

        private function stopSim():void {
            if (_simTimer != null) {
                _simTimer.removeEventListener(TimerEvent.TIMER, onSimTick);
                _simTimer.stop();
                _simTimer = null;
            }
            _sim = null;
        }

        private function onSimTick(e:TimerEvent):void {
            _sim.update(0.1);
            _view.setSpeed(_sim.speed);
            _view.setGear(gearName(_sim.gearPos));
            _view.setRpm(_sim.rpm / 8000.0, String(int(_sim.rpm)));
            _view.setOdo(_sim.odo);
            _view.setIg(_sim.ig);
            _view.setAcc(_sim.acc);
            _view.setFuelWarning(_sim.lowFuel);
            _view.setStrAng(Math.round(_sim.strAng));
            _view.setCan(Math.round(_sim.tire), _sim.trans, _sim.avh, _sim.hba);
            _view.setCanStatus(true);
            var now:Date = new Date();
            _view.setChips(
                String(int(_sim.oilTemp)), String(int(_sim.waterTemp)),
                String(Math.round(_sim.oilPress * 10) / 10),
                String(int(_sim.fuelPct * 100)) + "%",
                (now.getHours() < 10 ? "0" : "") + now.getHours() + ":" +
                (now.getMinutes() < 10 ? "0" : "") + now.getMinutes());
        }

        private function onServiceStatus(e:ServiceStatusEvent):void {
            if (e.serviceStatus != ServiceState.SERVICESTATUS_ACTIVE) {
                _view.setSpeed(NaN);
                return;
            }
            _vi.ShiftPos.subscribe(BaseOperation.OVERWRITEKIND_OVERWRITE);
            _vi.VehicleSpeed.subscribe(BaseOperation.OVERWRITEKIND_OVERWRITE);
            _vi.Odometer.subscribe(BaseOperation.OVERWRITEKIND_OVERWRITE);
            _vi.Ig.subscribe(BaseOperation.OVERWRITEKIND_OVERWRITE);
            _vi.Acc.subscribe(BaseOperation.OVERWRITEKIND_OVERWRITE);
            _vi.LowFuelWarning.subscribe(BaseOperation.OVERWRITEKIND_OVERWRITE);
            _vi.SteeringAngle.subscribe(BaseOperation.OVERWRITEKIND_OVERWRITE);
        }

        private function onCoreServiceStatus(e:ServiceStatusEvent):void {
            if (e.serviceStatus == ServiceState.SERVICESTATUS_ACTIVE) {
                // One-shot CAN parameter request (SERVICE_DIAG pattern)
                _core.DU_VehicleParamInfoReq.addEventListener("StatusUpdate", onCanParamsReply);
                _core.DU_VehicleParamInfoReq.call();
            }
        }

        private function onCanParamsReply(e:ServiceContainerEvent):void {
            var cp:* = _core.DU_VehicleParamInfoReq.reply.can_param;
            if (cp == null) {
                trace("EngineData: reply sin can_param");
                return;
            }
            _view.setCan(cp.tire_pressure, cp.transmission, cp.avh, cp.hba);
            _view.setCanStatus(true);
        }

        private function onShiftPosUpdate(e:Event):void {
            var p:* = _vi.ShiftPos;
            if (!p.isValid()) {
                _view.setGear("--");
                return;
            }
            _view.setGear(gearName(p.value));
        }

        private function onSpeedUpdate(e:Event):void {
            var s:* = _vi.VehicleSpeed;
            if (!s.isValid()) {
                _view.setSpeed(NaN);
                return;
            }
            // [GAP] unit of `speed` (km/h vs 0.1 km/h) — raw value, confirm on the bench.
            _view.setSpeed(Number(s.speed));
        }

        private function onOdoUpdate(e:Event):void {
            var o:* = _vi.Odometer;
            if (o.isValid()) _view.setOdo(o.value);
        }

        private function onIgUpdate(e:Event):void {
            var g:* = _vi.Ig;
            if (g.isValid()) _view.setIg(Boolean(g.value));
        }

        private function onAccUpdate(e:Event):void {
            var a:* = _vi.Acc;
            if (a.isValid()) _view.setAcc(Boolean(a.value));
        }

        private function onFuelUpdate(e:Event):void {
            var f:* = _vi.LowFuelWarning;
            if (f.isValid()) _view.setFuelWarning(Boolean(f.value));
        }

        private function onStrAngUpdate(e:Event):void {
            var s:* = _vi.SteeringAngle;
            if (s.isValid()) _view.setStrAng(Number(s.value));
        }

        // ShiftPosInfo enum [V]: UNKNOWN=0 PARK=1 REVERSE=2 NUTRAL=3 DRIVE=4 LOW=5.
        // ("NUTRAL" is the real ANE member, verified by compilation.)
        // [GAP] AT-style enum; the GR86 is MT — verify on the car what the service delivers.
        private function gearName(v:int):String {
            switch (v) {
                case ShiftPosInfo.PARK:    return "P";
                case ShiftPosInfo.REVERSE: return "R";
                case ShiftPosInfo.NUTRAL:  return "N";
                case ShiftPosInfo.DRIVE:   return "D";
                case ShiftPosInfo.LOW:     return "L";
                default:                   return "--";
            }
        }
    }
}
