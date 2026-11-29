"""Flask dashboard (HMI) for the tank.

Runs the simulation and detector in-process so the demo is one command. The
attack buttons make the same changes as attacker.py, just without going over
the network.

    python -m aquaguard.app    # then open http://127.0.0.1:8000
"""

from __future__ import annotations

import argparse
import threading
import time

from flask import Flask, abort, jsonify, render_template

from aquaguard import config
from aquaguard.detector import Detector, train_model
from aquaguard.incident_reporter import build_incident_report
from aquaguard.tank_sim import WaterTank

ATTACKS = ("overflow", "drain")


class PlantMonitor:
    """Owns the simulated plant, the detector and the state shown on the dashboard."""

    def __init__(self, model) -> None:
        self.detector = Detector(model)
        self.tank = WaterTank(sensor_noise=config.SENSOR_NOISE_L)
        self.lock = threading.Lock()
        self.history: list[float] = []
        self.prev_level = self.tank.read_level()
        self.in_incident = False
        self.incident_id = 0
        self.state = self._snapshot(False, None, None, self.prev_level)

    def _snapshot(self, is_attack: bool, alert: dict | None, report: str | None,
                  level: float) -> dict:
        t = self.tank
        return {
            "level": round(level, 1),
            "capacity": WaterTank.CAPACITY,
            "pump_on": t.pump_on,
            "valve_open": t.valve_open,
            "auto_mode": t.auto_mode,
            "overflowing": t.overflowing,
            "status": "attack" if is_attack else "secure",
            "alert": alert,
            "report": report,
            "history": list(self.history),
        }

    def tick(self) -> None:
        """Advance the plant one interval and run the detector on the new reading."""
        with self.lock:
            self.tank.control()
            self.tank.step(config.SCAN_INTERVAL_S)
            level = self.tank.read_level()  # noisy sensor value, not the true level
            delta = level - self.prev_level
            self.prev_level = level

            is_attack, alert = self.detector.analyze(level, delta,
                                                     self.tank.pump_on, self.tank.auto_mode)
            self.history.append(round(level, 1))
            del self.history[:-config.HISTORY_POINTS]

            report = self.state["report"] if is_attack else None
            if is_attack and not self.in_incident:
                # new incident -> write the report in a thread so a slow LLM
                # call doesn't freeze the simulation
                self.incident_id += 1
                report = "Generating incident report..."
                threading.Thread(target=self._write_report,
                                 args=(alert, self.incident_id), daemon=True).start()
            self.in_incident = is_attack
            self.state = self._snapshot(is_attack, alert, report, level)

    def _write_report(self, alert: dict, incident_id: int) -> None:
        report = build_incident_report(alert)
        with self.lock:
            # incident might already be over by the time the report comes back
            if self.in_incident and self.incident_id == incident_id:
                self.state["report"] = report

    def launch_attack(self, kind: str) -> None:
        """Issue the same commands the network attacker sends."""
        with self.lock:
            self.tank.auto_mode = False
            if kind == "drain":
                self.tank.pump_on, self.tank.valve_open = False, True
            else:
                self.tank.pump_on, self.tank.valve_open = True, False

    def reset(self) -> None:
        """Hand control back to the PLC logic."""
        with self.lock:
            self.tank.auto_mode = True
            self.tank.valve_open = True

    def run_forever(self) -> None:
        while True:
            self.tick()
            time.sleep(config.SCAN_INTERVAL_S)


def create_app(monitor: PlantMonitor) -> Flask:
    app = Flask(__name__)

    @app.get("/")
    def index():
        return render_template("dashboard.html")

    @app.get("/api/state")
    def api_state():
        with monitor.lock:
            return jsonify(monitor.state)

    @app.post("/api/attack/<kind>")
    def api_attack(kind: str):
        if kind not in ATTACKS:
            abort(400, description=f"Unknown attack '{kind}'. Use one of {ATTACKS}.")
        monitor.launch_attack(kind)
        return jsonify({"ok": True, "attack": kind})

    @app.post("/api/reset")
    def api_reset():
        monitor.reset()
        return jsonify({"ok": True})

    return app


def main() -> None:
    parser = argparse.ArgumentParser(description="Run the AquaGuard dashboard.")
    parser.add_argument("--host", default=config.DASHBOARD_HOST)
    parser.add_argument("--port", type=int, default=config.DASHBOARD_PORT)
    args = parser.parse_args()

    print("Training anomaly model on normal plant behavior...")
    monitor = PlantMonitor(train_model())
    threading.Thread(target=monitor.run_forever, daemon=True).start()

    print(f"\n  AquaGuard dashboard running at http://{args.host}:{args.port}\n")
    create_app(monitor).run(host=args.host, port=args.port, threaded=True)


if __name__ == "__main__":
    main()
