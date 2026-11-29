"""Settings shared by the PLC, clients, detector and dashboard."""

# PLC only listens on localhost. Real Modbus is port 502 but that needs root.
PLC_HOST = "127.0.0.1"
PLC_PORT = 5020

# Modbus addresses (coils are on/off bits, holding registers are 16-bit ints)
COIL_PUMP = 0     # 1 = pump running
COIL_VALVE = 1    # 1 = drain valve open
COIL_AUTO = 2     # 1 = controller in charge, 0 = manual
REG_LEVEL = 0     # tank level in liters

SCAN_INTERVAL_S = 1.0   # one PLC scan = one simulated second
SENSOR_NOISE_L = 1.5    # std dev of level sensor noise (liters)

DASHBOARD_HOST = "127.0.0.1"
DASHBOARD_PORT = 8000
HISTORY_POINTS = 60     # points on the dashboard trend
