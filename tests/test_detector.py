from aquaguard import config
from aquaguard.detector import Detector, rule_check
from aquaguard.tank_sim import WaterTank


def test_rules_flag_manual_mode():
    assert rule_check(500, 0, False, auto_mode=False) == "auto_control_disabled"


def test_rules_flag_out_of_band_movement():
    assert rule_check(950, 30, True, True) == "above_max_and_rising"
    assert rule_check(150, -20, False, True) == "below_min_and_falling"


def test_rules_allow_normal_overshoot():
    # The controller lets the level pass a setpoint by one scan before reacting.
    assert rule_check(830, 30, True, True) is None
    assert rule_check(280, -20, False, True) is None


def stream(detector: Detector, tank: WaterTank, seconds: int) -> list[bool]:
    flags = []
    prev = tank.read_level()
    for _ in range(seconds):
        tank.control()
        tank.step(config.SCAN_INTERVAL_S)
        level = tank.read_level()
        is_attack, _ = detector.analyze(level, level - prev, tank.pump_on, tank.auto_mode)
        flags.append(is_attack)
        prev = level
    return flags


def test_no_false_alarms_during_normal_operation(model):
    tank = WaterTank(level=420, sensor_noise=config.SENSOR_NOISE_L, seed=123)
    assert not any(stream(Detector(model), tank, 600))


def test_ml_layer_alone_detects_overflow(model):
    detector = Detector(model)
    # Attacker hides the mode change: auto_mode reads True, but the tank fills
    # at the full pump rate with the drain shut, which normal control never does.
    flags = []
    level = 500.0
    for _ in range(6):
        level += WaterTank.PUMP_RATE
        is_attack, alert = detector.analyze(level, WaterTank.PUMP_RATE, True, True)
        flags.append((is_attack, alert and alert["detected_by"]))
    assert (True, "ml") in flags


def test_alert_contents(model):
    is_attack, alert = Detector(model).analyze(900, 50, True, False)
    assert is_attack
    assert alert["rule"] == "auto_control_disabled"
    assert alert["detected_by"] in {"rule", "rule+ml"}
    assert alert["pump_on"] is True and alert["auto_mode"] is False


def test_single_noisy_ml_reading_does_not_alert(model):
    detector = Detector(model, confirm=2)
    # One extreme reading followed by a normal one: the ML layer must not alert.
    detector.analyze(500, 50, True, True)
    is_attack, _ = detector.analyze(500, 30, True, True)
    assert not is_attack
