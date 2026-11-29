from aquaguard.tank_sim import WaterTank


def run(tank: WaterTank, seconds: int) -> list[float]:
    levels = []
    for _ in range(seconds):
        tank.control()
        tank.step(1.0)
        levels.append(tank.level)
    return levels


def test_controller_keeps_level_in_safe_band():
    levels = run(WaterTank(), 2000)
    # One scan of overshoot past each setpoint is expected before the controller reacts.
    assert min(levels) >= WaterTank.LOW_SETPOINT - WaterTank.PUMP_RATE
    assert max(levels) <= WaterTank.HIGH_SETPOINT + WaterTank.PUMP_RATE
    assert not any(level >= WaterTank.CAPACITY for level in levels)


def test_manual_mode_ignores_controller_and_overflows():
    tank = WaterTank()
    tank.auto_mode = False
    tank.pump_on, tank.valve_open = True, False
    run(tank, 15)
    assert tank.level == WaterTank.CAPACITY
    assert tank.overflowing


def test_level_never_goes_negative():
    tank = WaterTank(level=50)
    tank.auto_mode = False
    tank.pump_on, tank.valve_open = False, True
    run(tank, 10)
    assert tank.level == 0.0


def test_sensor_noise_is_bounded_and_reproducible():
    a = WaterTank(level=500, sensor_noise=1.5, seed=7)
    b = WaterTank(level=500, sensor_noise=1.5, seed=7)
    readings = [a.read_level() for _ in range(100)]
    assert readings == [b.read_level() for _ in range(100)]
    assert all(480 < r < 520 for r in readings)
    assert WaterTank(level=500).read_level() == 500  # no noise by default
