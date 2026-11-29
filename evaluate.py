"""Offline evaluation of the detector.

Runs normal operation from start levels and noise seeds that weren't used in
training, then launches each attack at 40 different points in the control
cycle. Prints false-positive rate, detection rate and time to detect for the
rules, the LOF model, both combined, and an Isolation Forest for comparison.

Takes a few minutes:  python -m aquaguard.evaluate
"""

from __future__ import annotations

import numpy as np
from sklearn.ensemble import IsolationForest
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

from aquaguard import config
from aquaguard.detector import (
    ML_CONFIRM_READINGS,
    Detector,
    generate_normal_data,
    rule_check,
    train_model,
)
from aquaguard.tank_sim import WaterTank

# Held-out normal runs: start levels between the training ones, new noise seeds.
NORMAL_START_LEVELS = [float(x) for x in range(312, 800, 25)]   # 20 runs
NORMAL_STEPS = 1000                                             # seconds per run
NOISE_SEED_OFFSET = 10_000

ATTACKS = ("overflow", "drain")
ATTACK_START_TIMES = range(5, 205, 5)   # 40 launch points per attack type
ATTACK_WINDOW = 30                      # seconds observed after each launch
WARMUP_LEVEL = 500.0

LAYERS = ("rules", "ml", "combined", "isolation_forest")


def train_isolation_forest_baseline(seed: int = 0):
    """The model AquaGuard started with, trained on the same data, for comparison."""
    model = make_pipeline(StandardScaler(),
                          IsolationForest(n_estimators=200, contamination=0.001,
                                          random_state=seed))
    model.fit(generate_normal_data(seed=seed))
    return model


class LayerTracker:
    """Runs every layer on a stream of readings and reports each layer's verdict."""

    def __init__(self, lof_model, if_model) -> None:
        self.lof = Detector(lof_model)
        self.iforest = Detector(if_model)

    def verdicts(self, level: float, delta: float, pump_on: bool, auto_mode: bool) -> dict:
        lof_attack, lof_alert = self.lof.analyze(level, delta, pump_on, auto_mode)
        self.iforest.analyze(level, delta, pump_on, auto_mode)
        rules = rule_check(level, delta, pump_on, auto_mode) is not None
        return {
            "rules": rules,
            "ml": self.lof._ml_streak >= ML_CONFIRM_READINGS,
            "combined": lof_attack,
            "isolation_forest": self.iforest._ml_streak >= ML_CONFIRM_READINGS,
        }


def launch(tank: WaterTank, kind: str) -> None:
    """Apply the attacker's commands (identical to attacker.py)."""
    tank.auto_mode = False
    if kind == "drain":
        tank.pump_on, tank.valve_open = False, True
    else:
        tank.pump_on, tank.valve_open = True, False


def evaluate_normal(lof_model, if_model) -> tuple[int, dict]:
    readings = 0
    alerts = dict.fromkeys(LAYERS, 0)
    for i, start in enumerate(NORMAL_START_LEVELS):
        tank = WaterTank(level=start, sensor_noise=config.SENSOR_NOISE_L,
                         seed=NOISE_SEED_OFFSET + i)
        tracker = LayerTracker(lof_model, if_model)
        prev = tank.read_level()
        for _ in range(NORMAL_STEPS):
            tank.control()
            tank.step(config.SCAN_INTERVAL_S)
            level = tank.read_level()
            v = tracker.verdicts(level, level - prev, tank.pump_on, tank.auto_mode)
            prev = level
            readings += 1
            for layer in LAYERS:
                alerts[layer] += v[layer]
    return readings, alerts


def evaluate_attack(lof_model, if_model, kind: str) -> tuple[int, dict, dict]:
    detected = dict.fromkeys(LAYERS, 0)
    times = {layer: [] for layer in LAYERS}
    for j, t0 in enumerate(ATTACK_START_TIMES):
        tank = WaterTank(level=WARMUP_LEVEL, sensor_noise=config.SENSOR_NOISE_L,
                         seed=2 * NOISE_SEED_OFFSET + j)
        tracker = LayerTracker(lof_model, if_model)
        prev = tank.read_level()
        for _ in range(t0):                              # normal running first
            tank.control()
            tank.step(config.SCAN_INTERVAL_S)
            level = tank.read_level()
            tracker.verdicts(level, level - prev, tank.pump_on, tank.auto_mode)
            prev = level

        launch(tank, kind)
        first = dict.fromkeys(LAYERS)
        for second in range(1, ATTACK_WINDOW + 1):
            tank.control()
            tank.step(config.SCAN_INTERVAL_S)
            level = tank.read_level()
            v = tracker.verdicts(level, level - prev, tank.pump_on, tank.auto_mode)
            prev = level
            for layer in LAYERS:
                if first[layer] is None and v[layer]:
                    first[layer] = second

        for layer, t in first.items():
            if t is not None:
                detected[layer] += 1
                times[layer].append(t)
    return len(ATTACK_START_TIMES), detected, times


def pct(n: int, d: int) -> str:
    return f"{100 * n / d:.1f}%" if d else "n/a"


def main() -> dict:
    print("Training models on normal operation...")
    lof_model = train_model()
    if_model = train_isolation_forest_baseline()

    readings, false_alerts = evaluate_normal(lof_model, if_model)
    print(f"\nNormal operation (held out): {readings:,} readings across "
          f"{len(NORMAL_START_LEVELS)} runs with sensor noise")
    print(f"  {'Layer':<18}{'False-positive rate':>20}")
    for layer in LAYERS:
        print(f"  {layer:<18}{pct(false_alerts[layer], readings):>20}")

    summary = {"normal_readings": readings, "false_alerts": false_alerts, "attacks": {}}
    print(f"\nAttacks: {len(ATTACK_START_TIMES)} launch points per type, "
          f"{ATTACK_WINDOW} s observed after each")
    print(f"  {'Attack':<10}{'Layer':<18}{'Detected':>10}{'Mean time to detect':>22}")
    for kind in ATTACKS:
        runs, detected, times = evaluate_attack(lof_model, if_model, kind)
        summary["attacks"][kind] = {"runs": runs, "detected": detected, "times": times}
        for layer in LAYERS:
            mean_t = f"{np.mean(times[layer]):.1f} s" if times[layer] else "n/a"
            print(f"  {kind:<10}{layer:<18}{pct(detected[layer], runs):>10}{mean_t:>22}")
    return summary


if __name__ == "__main__":
    main()
