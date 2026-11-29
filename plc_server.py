"""Simulated PLC that serves the tank over Modbus/TCP.

Register map is in config.py (level in holding register 0, pump/valve/auto
mode in coils 0-2). Modbus has no authentication, so any client that can
reach this port can write the coils.

    python -m aquaguard.plc_server
"""

from __future__ import annotations

import argparse
import logging
import threading
import time

from pymodbus.datastore import (
    ModbusSequentialDataBlock,
    ModbusServerContext,
    ModbusSlaveContext,
)
from pymodbus.server import StartTcpServer

from aquaguard import config
from aquaguard.tank_sim import WaterTank

log = logging.getLogger("aquaguard.plc")

# pymodbus datastore function codes
_COILS = 1
_HOLDING_REGISTERS = 3


def scan_cycle(context: ModbusServerContext, tank: WaterTank) -> None:
    """PLC scan loop: read the coils, run the controller + physics, write the level back."""
    device = context[0]

    # set the coils to the starting state so the first read is right
    device.setValues(_COILS, config.COIL_PUMP, [int(tank.pump_on)])
    device.setValues(_COILS, config.COIL_VALVE, [int(tank.valve_open)])
    device.setValues(_COILS, config.COIL_AUTO, [int(tank.auto_mode)])

    while True:
        tank.pump_on = bool(device.getValues(_COILS, config.COIL_PUMP, count=1)[0])
        tank.valve_open = bool(device.getValues(_COILS, config.COIL_VALVE, count=1)[0])
        tank.auto_mode = bool(device.getValues(_COILS, config.COIL_AUTO, count=1)[0])

        tank.control()
        tank.step(config.SCAN_INTERVAL_S)

        device.setValues(_HOLDING_REGISTERS, config.REG_LEVEL, [round(tank.read_level())])
        # controller may have flipped the pump, write back the real state
        device.setValues(_COILS, config.COIL_PUMP, [int(tank.pump_on)])

        log.info("level=%7.1f L  pump=%-3s  auto=%-3s%s",
                 tank.level,
                 "ON" if tank.pump_on else "off",
                 "on" if tank.auto_mode else "OFF",
                 "  OVERFLOW" if tank.overflowing else "")
        time.sleep(config.SCAN_INTERVAL_S)


def build_context() -> ModbusServerContext:
    """Create a single-device datastore with 100 coils and 100 registers."""
    def block() -> ModbusSequentialDataBlock:
        return ModbusSequentialDataBlock(0, [0] * 100)

    device = ModbusSlaveContext(co=block(), hr=block())
    return ModbusServerContext(slaves=device, single=True)


def main() -> None:
    parser = argparse.ArgumentParser(description="Run the simulated water-plant PLC.")
    parser.add_argument("--host", default=config.PLC_HOST)
    parser.add_argument("--port", type=int, default=config.PLC_PORT)
    args = parser.parse_args()

    logging.basicConfig(level=logging.INFO, format="%(asctime)s  %(message)s",
                        datefmt="%H:%M:%S")
    # pymodbus is noisy at INFO
    logging.getLogger("pymodbus").setLevel(logging.WARNING)

    context = build_context()
    threading.Thread(target=scan_cycle, args=(context, WaterTank(sensor_noise=config.SENSOR_NOISE_L)), daemon=True).start()

    log.info("PLC online at %s:%d (Ctrl+C to stop)", args.host, args.port)
    StartTcpServer(context=context, address=(args.host, args.port))


if __name__ == "__main__":
    main()
