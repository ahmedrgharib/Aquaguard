"""Water tank model used as the "plant" for the rest of the project.

One tank, an inlet pump and a drain valve. In auto mode the controller turns
the pump on below 300 L and off above 800 L. In manual mode it does nothing,
so whoever is writing commands controls the pump. That's what the attacks abuse.

Run it directly to watch a few control cycles:  python -m aquaguard.tank_sim
"""

from __future__ import annotations

import random
import time


class WaterTank:
    """A single tank whose level is driven by a pump, a valve and a controller."""

    # Physical limits
    CAPACITY = 1000.0     # liters the tank can hold before it spills
    PUMP_RATE = 50.0      # liters per second added while the pump runs
    DRAIN_RATE = 20.0     # liters per second removed while the valve is open

    # Control setpoints: the safe operating band
    LOW_SETPOINT = 300.0   # below this, the controller starts the pump
    HIGH_SETPOINT = 800.0  # above this, the controller stops the pump

    def __init__(self, level: float = 500.0, sensor_noise: float = 0.0,
                 seed: int | None = None) -> None:
        self.level = level         # true level in liters
        self.sensor_noise = sensor_noise  # std. dev. of level-sensor noise, liters
        self._rng = random.Random(seed)
        self.pump_on = False
        self.valve_open = True
        self.auto_mode = True      # True = controller in charge
        self.overflowing = False   # updated on every step()

    def control(self) -> None:
        """Run one pass of the controller logic (does nothing in manual mode)."""
        if not self.auto_mode:
            return
        if self.level < self.LOW_SETPOINT:
            self.pump_on = True
        elif self.level > self.HIGH_SETPOINT:
            self.pump_on = False
        # Inside the band the pump keeps its current state (hysteresis).

    def step(self, dt: float) -> None:
        """Advance the physics by dt seconds."""
        if self.pump_on:
            self.level += self.PUMP_RATE * dt
        if self.valve_open:
            self.level -= self.DRAIN_RATE * dt

        # The level cannot go below empty; anything above capacity spills over.
        self.level = max(0.0, self.level)
        self.overflowing = self.level > self.CAPACITY
        self.level = min(self.level, self.CAPACITY)

    def read_level(self) -> float:
        """Return what the level sensor reports: the true level plus noise."""
        if not self.sensor_noise:
            return self.level
        noisy = self.level + self._rng.gauss(0.0, self.sensor_noise)
        return min(max(noisy, 0.0), self.CAPACITY)

    def status(self) -> dict:
        """Return a snapshot of the tank state."""
        return {
            "level": round(self.level, 1),
            "pump_on": self.pump_on,
            "valve_open": self.valve_open,
            "auto_mode": self.auto_mode,
            "overflowing": self.overflowing,
        }


def main() -> None:
    tank = WaterTank()
    print("Time | Level (L) | Pump | Valve | Alarm")
    print("-" * 42)
    for t in range(40):
        tank.control()
        tank.step(1.0)
        s = tank.status()
        alarm = "OVERFLOW" if s["overflowing"] else ""
        print(f"{t:4d} | {s['level']:9.1f} | "
              f"{'ON ' if s['pump_on'] else 'off'}  | "
              f"{'open' if s['valve_open'] else 'shut'}  | {alarm}")
        time.sleep(0.1)


if __name__ == "__main__":
    main()
