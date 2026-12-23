// Car parameter simulator — exercise the UI without a vehicle.
// Generates a plausible driving cycle (ignition -> start -> accelerate/cruise/brake
// -> stop with AVH -> rev session up to the limiter) and derives the remaining
// parameters: gear-based RPM (fictitious 6MT), accumulating odometer, fuel + warning,
// oil/water temperatures, oil pressure, steering angle and CAN values
// (tire pressure, trans, AVH, HBA).
//
// Integration (EngineDataPresenter):
//  - CarSimulator.FORCE_SIM = true -> test builds (lab/emulation/desktop):
//      sed -i 's/FORCE_SIM:Boolean = false/FORCE_SIM:Boolean = true/' src/sim/CarSimulator.as && ./build.sh
//  - AUTOMATIC fallback: if VehicleInformationService is unavailable (null or
//    initialize() == -1) the presenter switches to simulation and the view shows the
//    amber badge "SIMULACIÓN · <reason>" (on-screen strings stay in Spanish, the
//    device language). On a real HU with services -> real data, no changes.
//
// Manual mode (prepared for future keyboard/touch control):
//    manual = true; setThrottle(0..1); setBrake(0..1); shiftUp(); shiftDown();
//
// [I] Fictitious calibrations (RPM ratios, consumptions, timings) — NOT real car data;
// they just make the UI move plausibly.
package sim {

public class CarSimulator {

    public static const FORCE_SIM:Boolean = false;

    // --- exposed state (read by the presenter on every tick) ---
    public var speed:Number = 0;        // km/h
    public var rpm:Number = 0;
    public var gearPos:int = 0;         // ShiftPosInfo enum (0=UNKNOWN..5=LOW)
    public var odo:Number = 48210;      // km
    public var ig:Boolean = false;
    public var acc:Boolean = false;
    public var fuelPct:Number = 0.42;   // fraction 0..1
    public var lowFuel:Boolean = false;
    public var strAng:Number = 0;       // degrees
    public var tire:Number = 36;        // PSI (raw value)
    public var trans:int = 0;
    public var avh:int = 0;
    public var hba:int = 0;
    public var oilTemp:Number = 20;
    public var waterTemp:Number = 20;
    public var oilPress:Number = 0;     // BAR
    public var phaseName:String = "OFF";

    // --- manual mode ---
    public var manual:Boolean = false;
    private var _throttle:Number = 0;
    private var _brake:Number = 0;
    private var _mtGear:int = 1;

    private var _t:Number = 0;
    private var _phaseT:Number = 0;
    private var _phase:String = "OFF";
    private var _target:Number = 80;
    private var _cruiseDur:Number = 8;
    private var _stopsSinceRev:int = 0;
    private var _revT:Number = 0;

    private static const IDLE:Number = 800;
    private static const REDLINE:Number = 7400;
    private static const ACCEL:Number = 10.5;        // km/h per second (~3 m/s²) [I]
    private static const BRAKE_D:Number = 18;        // km/h per second (~5 m/s²) [I]
    private static const FUEL_BURN:Number = 0.0005;  // fraction per second with engine ON (~3%/min) [I]
    // RPM per km/h by gear (fictitious 6MT) [I]
    private static const RATIO:Array = [0, 62, 44, 34, 28, 24, 21];

    public function CarSimulator() {
    }

    public function update(dt:Number):void {
        _t += dt;
        _phaseT += dt;
        if (manual) {
            updateManual(dt);
        } else {
            updateCycle(dt);
        }
        updateCommon(dt);
    }

    // ---------- automatic cycle ----------
    private function updateCycle(dt:Number):void {
        switch (_phase) {
            case "OFF":
                ig = false; acc = false; rpm = 0;
                if (_phaseT > 1) setPhase("IGN");
                break;

            case "IGN":
                acc = true;
                if (_phaseT > 1) {
                    ig = true;
                    setPhase("START");
                }
                break;

            case "START":
                // RPM climbs to idle; gear in N
                gearPos = 3;
                trans = 0;
                rpm = IDLE * Math.min(1, _phaseT / 1.2);
                if (_phaseT > 1.4) {
                    _target = 40 + Math.random() * 80;
                    setPhase("DRIVE");
                }
                break;

            case "DRIVE":
                gearPos = 4;
                hba = 0; avh = 0;
                speed = Math.min(_target, speed + ACCEL * dt);
                trans = mtGearFor(speed);
                rpm = movingRpm(speed);
                if (speed >= _target) {
                    _cruiseDur = 5 + Math.random() * 7;
                    setPhase("CRUISE");
                }
                break;

            case "CRUISE":
                gearPos = 4;
                avh = 0;
                hba = (speed > 90) ? 1 : 0;
                trans = mtGearFor(speed);
                rpm = movingRpm(speed);
                if (_phaseT > _cruiseDur) setPhase("BRAKE");
                break;

            case "BRAKE":
                gearPos = 4;
                hba = 0; avh = 0;
                speed = Math.max(0, speed - BRAKE_D * dt);
                trans = mtGearFor(speed);
                rpm = movingRpm(speed);
                if (speed <= 0) setPhase("STOP");
                break;

            case "STOP":
                // brief stop with AVH active (auto-hold)
                speed = 0;
                gearPos = 3;
                trans = 0;
                avh = 1;
                hba = 0;
                rpm = IDLE + 40 * Math.sin(_t * 2.3);
                if (_phaseT > 2) {
                    avh = 0;
                    _stopsSinceRev++;
                    if (_stopsSinceRev >= 3) {
                        _stopsSinceRev = 0;
                        _revT = 0;
                        setPhase("REV");
                    } else {
                        _target = 40 + Math.random() * 80;
                        setPhase("DRIVE");
                    }
                }
                break;

            case "REV":
                // static rev session: climbs to the limiter, holds, returns to idle
                speed = 0;
                gearPos = 1;
                trans = 0;
                avh = 0; hba = 0;
                _revT += dt;
                if (_revT < 3) {
                    rpm = 1000 + (_revT / 3) * 6200;          // -> 7200
                } else if (_revT < 4) {
                    rpm = 7200;
                } else if (_revT < 5.5) {
                    rpm = 7200 - ((_revT - 4) / 1.5) * (7200 - IDLE);
                } else {
                    rpm = IDLE;
                    _target = 40 + Math.random() * 80;
                    setPhase("DRIVE");
                }
                break;
        }
    }

    // ---------- manual mode (future keyboard/touch) ----------
    private function updateManual(dt:Number):void {
        ig = true; acc = true;
        var a:Number = _throttle * ACCEL - _brake * BRAKE_D;
        speed = Math.max(0, Math.min(240, speed + a * dt));
        _mtGear = Math.max(1, Math.min(6, _mtGear));
        rpm = (speed > 1)
            ? IDLE + speed * RATIO[_mtGear] + 25 * Math.sin(_t * 11)
            : IDLE + 60 * Math.sin(_t * 2.3);
        if (rpm > REDLINE + 100) rpm = REDLINE + 100;
        gearPos = (speed > 1) ? 4 : 1;
        trans = (speed > 1) ? _mtGear : 0;
        avh = (_brake > 0.5 && speed < 1) ? 1 : 0;
        hba = 0;
        phaseName = "MANUAL";
    }

    public function shiftUp():void { if (_mtGear < 6) _mtGear++; }
    public function shiftDown():void { if (_mtGear > 1) _mtGear--; }
    public function setThrottle(v:Number):void { _throttle = Math.max(0, Math.min(1, v)); }
    public function setBrake(v:Number):void { _brake = Math.max(0, Math.min(1, v)); }

    // ---------- common to all modes ----------
    private function updateCommon(dt:Number):void {
        // accumulating odometer
        if (speed > 0) odo += speed * dt / 3600;
        // fuel + warning
        if (ig) fuelPct = Math.max(0, fuelPct - FUEL_BURN * dt);
        lowFuel = fuelPct < 0.10;
        // temperatures (with engine ON they warm toward the plateau; OFF they cool)
        var oT:Number = ig ? 92 : 20;
        var wT:Number = ig ? 88 : 20;
        oilTemp += (oT - oilTemp) * dt * (ig ? 0.02 : 0.01);
        waterTemp += (wT - waterTemp) * dt * (ig ? 0.03 : 0.01);
        oilPress = ig ? 3.8 + 0.2 * Math.sin(_t * 0.7) : 0;
        // steering angle (oscillates while rolling)
        if (speed > 2) {
            strAng = 8 * Math.sin(_t * 1.6);
        } else {
            strAng *= 0.9;
        }
        // tire pressure (slow drift)
        tire = 34 + 2 * Math.sin(_t * 0.11);
        if (!manual) phaseName = _phase;
    }

    // MT gear derived from speed (shift points ~3800 rpm) [I]
    private function mtGearFor(s:Number):int {
        var g:int = 1;
        while (g < 6 && IDLE + s * RATIO[g] > 3800) g++;
        return g;
    }

    // RPM while moving, with engine jitter [I]
    private function movingRpm(s:Number):Number {
        var g:int = mtGearFor(s);
        var r:Number = IDLE + s * RATIO[g] + 25 * Math.sin(_t * 11);
        if (r > REDLINE + 100) r = REDLINE + 100;
        return r;
    }

    private function setPhase(p:String):void {
        _phase = p;
        _phaseT = 0;
        phaseName = p;
    }
}

}
