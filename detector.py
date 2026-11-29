"""Intrusion detection for the tank: a few rules plus an anomaly model.

Rules catch the obvious stuff (auto mode turned off, level out of range and
still moving the wrong way). The model is a Local Outlier Factor trained on
normal operation only, using [level, change in level, pump state]. It flags
readings that don't look like anything normal control produces, e.g. the tank
filling at 50 L/s with the drain shut. It has to flag 2 readings in a row
before it alerts, so one noisy sensor value can't set off an alarm.

I started with an Isolation Forest but it missed a lot of the drain attacks
(see evaluate.py), so I switched to LOF.

Live mode, polling the PLC:  python -m aquaguard.detector
"""

from __future__ import annotations

import argparse
import time

import numpy as np
from sklearn.neighbors import LocalOutlierFactor
from sklearn.pipeline import Pipeline, make_pipeline
from sklearn.preprocessing import StandardScaler

from aquaguard import config
from aquaguard.tank_sim import WaterTank

Alert = dict

# Normal control overshoots a setpoint by up to one scan (~50 L) before the
# pump switches, so give the rules some margin past that.
RULE_MARGIN = 80.0

# LOF settings, tuned with evaluate.py
N_NEIGHBORS = 35
CONTAMINATION = 0.001
ML_CONFIRM_READINGS = 2

# train on runs starting at different levels so it sees every part of the cycle
TRAIN_START_LEVELS = range(300, 801, 25)
TRAIN_STEPS_PER_RUN = 300


def ml_features(level: float, delta: float, pump_on: bool) -> list[float]:
    """Features for the model (auto mode is left out on purpose, the rules handle it)."""
    return [level, delta, int(pump_on)]


def generate_normal_data(steps: int = TRAIN_STEPS_PER_RUN,
                         start_levels=TRAIN_START_LEVELS,
                         noise: float = config.SENSOR_NOISE_L,
                         seed: int = 0) -> np.ndarray:
    """Record normal operation under automatic control, with sensor noise."""
    rows = []
    for i, start in enumerate(start_levels):
        tank = WaterTank(level=float(start), sensor_noise=noise, seed=seed + i)
        prev = tank.read_level()
        for _ in range(steps):
            tank.control()
            tank.step(config.SCAN_INTERVAL_S)
            level = tank.read_level()
            rows.append(ml_features(level, level - prev, tank.pump_on))
            prev = level
    return np.array(rows)


def train_model(seed: int = 0) -> Pipeline:
    """Train LOF on normal data only.

    Features are scaled first, otherwise level (hundreds of L) would swamp
    delta (tens of L/s) in the distance calculation.
    """
    model = make_pipeline(
        StandardScaler(),
        LocalOutlierFactor(n_neighbors=N_NEIGHBORS, novelty=True,
                           contamination=CONTAMINATION),
    )
    model.fit(generate_normal_data(seed=seed))
    return model


def rule_check(level: float, delta: float, pump_on: bool, auto_mode: bool) -> str | None:
    """Return the name of the first rule that fires, or None."""
    if not auto_mode:
        return "auto_control_disabled"
    if level > WaterTank.HIGH_SETPOINT + RULE_MARGIN and delta > 0:
        return "above_max_and_rising"
    if level < WaterTank.LOW_SETPOINT - RULE_MARGIN and delta < 0:
        return "below_min_and_falling"
    return None


class Detector:
    """Stateful two-layer detector: rules plus a confirmed ML anomaly signal."""

    def __init__(self, model: Pipeline, confirm: int = ML_CONFIRM_READINGS) -> None:
        self.model = model
        self.confirm = confirm
        self._ml_streak = 0  # consecutive readings the model has flagged

    def ml_flags(self, level: float, delta: float, pump_on: bool) -> bool:
        """Raw model verdict for one reading (True = anomalous)."""
        x = np.array([ml_features(level, delta, pump_on)])
        return bool(self.model.predict(x)[0] == -1)  # -1 means "outlier"

    def analyze(self, level: float, delta: float, pump_on: bool,
                auto_mode: bool) -> tuple[bool, Alert | None]:
        """Run both layers on one reading.

        Returns (is_attack, alert); alert is None for a normal
        reading and otherwise records which layer fired and the plant state.
        """
        self._ml_streak = self._ml_streak + 1 if self.ml_flags(level, delta, pump_on) else 0
        ml_anomaly = self._ml_streak >= self.confirm
        rule = rule_check(level, delta, pump_on, auto_mode)

        if not (ml_anomaly or rule):
            return False, None

        if rule and ml_anomaly:
            detected_by = "rule+ml"
        elif rule:
            detected_by = "rule"
        else:
            detected_by = "ml"

        return True, {
            "rule": rule or "ml_anomaly",
            "detected_by": detected_by,
            "severity": "high",
            "level": round(level, 1),
            "delta": round(delta, 1),
            "pump_on": bool(pump_on),
            "auto_mode": bool(auto_mode),
        }


def main() -> None:
    """Monitor the live PLC and print an alert (and one report) per incident."""
    from pymodbus.client import ModbusTcpClient

    from aquaguard.incident_reporter import build_incident_report

    parser = argparse.ArgumentParser(description="Monitor the PLC for attacks.")
    parser.add_argument("--host", default=config.PLC_HOST)
    parser.add_argument("--port", type=int, default=config.PLC_PORT)
    args = parser.parse_args()

    print("Training anomaly model on normal plant behavior...")
    detector = Detector(train_model())
    print("Model trained. Monitoring plant (Ctrl+C to stop)...\n")

    client = ModbusTcpClient(args.host, port=args.port)
    if not client.connect():
        raise SystemExit(f"Could not reach the PLC at {args.host}:{args.port}.")

    prev = None
    in_incident = False
    try:
        while True:
            level = client.read_holding_registers(address=config.REG_LEVEL, count=1).registers[0]
            pump = client.read_coils(address=config.COIL_PUMP, count=1).bits[0]
            auto = client.read_coils(address=config.COIL_AUTO, count=1).bits[0]
            delta = 0 if prev is None else level - prev
            prev = level

            is_attack, alert = detector.analyze(level, delta, pump, auto)
            if is_attack:
                print(f"  ALERT  {alert}")
                # only one report per incident, not every second
                if not in_incident:
                    print("  --- incident report ---")
                    print(build_incident_report(alert))
                    print("  -----------------------")
                in_incident = True
            else:
                print(f"  ok     level={level} pump={'ON' if pump else 'off'}")
                in_incident = False
            time.sleep(config.SCAN_INTERVAL_S)
    except KeyboardInterrupt:
        pass
    finally:
        client.close()


if __name__ == "__main__":
    main()
