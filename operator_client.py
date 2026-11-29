"""Operator client. Prints level, pump state and mode once a second.

    python -m aquaguard.operator_client
"""

from __future__ import annotations

import argparse
import time

from pymodbus.client import ModbusTcpClient

from aquaguard import config


def main() -> None:
    parser = argparse.ArgumentParser(description="Monitor the plant as an operator.")
    parser.add_argument("--host", default=config.PLC_HOST)
    parser.add_argument("--port", type=int, default=config.PLC_PORT)
    parser.add_argument("--seconds", type=int, default=15, help="how long to monitor")
    args = parser.parse_args()

    client = ModbusTcpClient(args.host, port=args.port)
    if not client.connect():
        raise SystemExit(f"Could not reach the PLC at {args.host}:{args.port}. "
                         "Is plc_server running?")
    print("Operator connected to PLC.\n")

    try:
        for _ in range(args.seconds):
            level = client.read_holding_registers(address=config.REG_LEVEL, count=1).registers[0]
            pump = client.read_coils(address=config.COIL_PUMP, count=1).bits[0]
            auto = client.read_coils(address=config.COIL_AUTO, count=1).bits[0]
            print(f"level = {level:4d} L   pump = {'ON ' if pump else 'off'}   "
                  f"mode = {'auto' if auto else 'MANUAL'}")
            time.sleep(config.SCAN_INTERVAL_S)
    finally:
        client.close()
        print("\nOperator disconnected.")


if __name__ == "__main__":
    main()
