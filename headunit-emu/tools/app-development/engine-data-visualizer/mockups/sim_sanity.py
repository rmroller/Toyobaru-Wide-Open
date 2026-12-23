#!/usr/bin/env python3
# Sanity check of the CarSimulator cycle (compact mirror of src/sim/CarSimulator.as).
# Verifies invariants: phases, speed/rpm ranges, monotonic odo, fuel, AVH/HBA, REV.
import math
import random
random.seed(42)

IDLE, REDLINE, ACCEL, BRAKE_D, FUEL_BURN = 800, 7400, 10.5, 18, 0.0005
RATIO = [0, 62, 44, 34, 28, 24, 21]

def mt_gear(s):
    g = 1
    while g < 6 and IDLE + s * RATIO[g] > 3800:
        g += 1
    return g

def moving_rpm(s, t):
    r = IDLE + s * RATIO[mt_gear(s)] + 25 * math.sin(t * 11)  # jitter (approx)
    return min(r, REDLINE + 100)

class Sim:
    def __init__(self):
        self.t = 0.0; self.phase_t = 0.0; self.phase = "OFF"
        self.speed = 0.0; self.rpm = 0.0; self.gear_pos = 0; self.odo = 48210.0
        self.ig = False; self.acc = False; self.fuel = 0.42; self.low_fuel = False
        self.avh = 0; self.hba = 0; self.trans = 0; self.str_ang = 0.0
        self.target = 80.0; self.cruise_dur = 8.0; self.stops = 0; self.rev_t = 0.0
        self.oil_t = 20.0; self.water_t = 20.0; self.oil_p = 0.0; self.tire = 36.0
    def set_phase(self, p):
        self.phase = p; self.phase_t = 0.0
    def update(self, dt):
        self.t += dt; self.phase_t += dt
        ph = self.phase
        if ph == "OFF":
            self.ig = False; self.acc = False; self.rpm = 0
            if self.phase_t > 1: self.set_phase("IGN")
        elif ph == "IGN":
            self.acc = True
            if self.phase_t > 1: self.ig = True; self.set_phase("START")
        elif ph == "START":
            self.gear_pos = 3; self.trans = 0
            self.rpm = IDLE * min(1, self.phase_t / 1.2)
            if self.phase_t > 1.4:
                self.target = 40 + random.random() * 80; self.set_phase("DRIVE")
        elif ph == "DRIVE":
            self.gear_pos = 4; self.hba = 0; self.avh = 0
            self.speed = min(self.target, self.speed + ACCEL * dt)
            self.trans = mt_gear(self.speed); self.rpm = moving_rpm(self.speed, self.t)
            if self.speed >= self.target:
                self.cruise_dur = 5 + random.random() * 7; self.set_phase("CRUISE")
        elif ph == "CRUISE":
            self.gear_pos = 4; self.avh = 0
            self.hba = 1 if self.speed > 90 else 0
            self.trans = mt_gear(self.speed); self.rpm = moving_rpm(self.speed, self.t)
            if self.phase_t > self.cruise_dur: self.set_phase("BRAKE")
        elif ph == "BRAKE":
            self.gear_pos = 4; self.hba = 0; self.avh = 0
            self.speed = max(0, self.speed - BRAKE_D * dt)
            self.trans = mt_gear(self.speed); self.rpm = moving_rpm(self.speed, self.t)
            if self.speed <= 0: self.set_phase("STOP")
        elif ph == "STOP":
            self.speed = 0; self.gear_pos = 3; self.trans = 0; self.avh = 1; self.hba = 0
            self.rpm = IDLE + 40 * math.sin(self.t * 2.3)
            if self.phase_t > 2:
                self.avh = 0; self.stops += 1
                if self.stops >= 3:
                    self.stops = 0; self.rev_t = 0; self.set_phase("REV")
                else:
                    self.target = 40 + random.random() * 80; self.set_phase("DRIVE")
        elif ph == "REV":
            self.speed = 0; self.gear_pos = 1; self.trans = 0; self.avh = 0; self.hba = 0
            self.rev_t += dt
            if self.rev_t < 3: self.rpm = 1000 + (self.rev_t / 3) * 6200
            elif self.rev_t < 4: self.rpm = 7200
            elif self.rev_t < 5.5: self.rpm = 7200 - ((self.rev_t - 4) / 1.5) * (7200 - IDLE)
            else:
                self.rpm = IDLE; self.target = 40 + random.random() * 80; self.set_phase("DRIVE")
        # common to all modes
        if self.speed > 0: self.odo += self.speed * dt / 3600
        if self.ig: self.fuel = max(0, self.fuel - FUEL_BURN * dt)
        self.low_fuel = self.fuel < 0.10
        oT, wT = (92, 88) if self.ig else (20, 20)
        self.oil_t += (oT - self.oil_t) * dt * (0.02 if self.ig else 0.01)
        self.water_t += (wT - self.water_t) * dt * (0.03 if self.ig else 0.01)
        self.oil_p = 3.8 + 0.2 * math.sin(self.t * 0.7) if self.ig else 0
        self.str_ang = 8 * math.sin(self.t * 1.6) if self.speed > 2 else self.str_ang * 0.9
        self.tire = 34 + 2 * math.sin(self.t * 0.11)

s = Sim()
visits = []
max_rpm = 0; min_speed = 999; max_speed = 0
avh_ok = True; rev_seen = False; rev_peak = 0
prev_odo = s.odo; odo_mono = True
for i in range(1500):  # 150 s a 10 Hz
    s.update(0.1)
    max_rpm = max(max_rpm, s.rpm); max_speed = max(max_speed, s.speed)
    if s.speed > 0: min_speed = min(min_speed, s.speed)
    if s.avh == 1 and s.phase != "STOP": avh_ok = False
    if s.phase == "REV":
        rev_seen = True; rev_peak = max(rev_peak, s.rpm)
    if s.odo < prev_odo: odo_mono = False
    prev_odo = s.odo
    if i % 100 == 0:
        visits.append(f"t={s.t:5.1f}s phase={s.phase:6s} v={s.speed:5.1f} rpm={s.rpm:6.0f} "
                      f"gear={s.gear_pos} trans={s.trans} avh={s.avh} hba={s.hba} "
                      f"fuel={s.fuel*100:4.1f}% odo={s.odo:.3f}")
print("\n".join(visits))
print("---")
print(f"max_rpm={max_rpm:.0f} (expected <=7500, REV peak={rev_peak:.0f})")
print(f"max_speed={max_speed:.1f} (target<=120)  avh_ok={avh_ok}  rev_seen={rev_seen}  odo_mono={odo_mono}")
print(f"fuel final={s.fuel*100:.1f}%  low_fuel={s.low_fuel}  oil={s.oil_t:.0f}C water={s.water_t:.0f}C oilp={s.oil_p:.1f}")
assert max_rpm <= 7500, "RPM out of range"
assert max_speed <= 120.5, "speed out of range"
assert avh_ok, "AVH active outside STOP"
assert rev_seen, "never reached REV phase"
assert rev_peak > 7000, "REV did not reach the limiter"
assert odo_mono, "odometer not monotonic"
assert s.fuel < 0.42, "fuel did not decrease"
print("OK — cycle invariants verified (150 s simulated)")
