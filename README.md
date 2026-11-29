# AquaGuard

A small ICS security project: a simulated water tank controlled by a PLC over Modbus/TCP, a couple of attacks against it, and a detector that catches them.

![HMI during an overflow attack](docs/dashboard-attack.png)

## Background

A lot of water and power infrastructure still runs on Modbus, which has no authentication. If you can reach the PLC on the network you can write to it, and it has no way to tell you apart from the real operator. I wanted to see what that actually looks like when the thing being controlled is a pump, so I built a simulated plant, attacked it, and then tried to detect the attacks.

## What's in here

- `tank_sim.py`: the tank. Pump fills at 50 L/s, drain empties at 20 L/s, and the controller keeps the level between 300 and 800 L. The level sensor has a bit of noise.
- `plc_server.py`: Modbus/TCP server (pymodbus) that exposes the tank. Level is holding register 0; pump, drain valve and auto mode are coils 0 to 2.
- `operator_client.py`: a normal client that just reads the plant.
- `attacker.py`: two attacks using plain Modbus writes. **overflow** switches to manual, shuts the drain and forces the pump on. **drain** switches to manual, opens the drain and forces the pump off.
- `detector.py`: rules plus an anomaly model (details below).
- `incident_reporter.py`: sends an alert to Claude (Anthropic API) and gets back a short report for the operator. Falls back to a template if there's no API key.
- `app.py`: Flask HMI (screenshot above) with buttons to launch the attacks.
- `evaluate.py`: measures detection and false-alarm rates.

## Detection

Two layers:

1. **Rules.** Alert if auto mode gets turned off, or if the level is outside the band and still heading the wrong way. These catch both attacks on the first reading.
2. **Local Outlier Factor** (scikit-learn), trained only on normal operation. Features are level, change in level, and pump state. It doesn't look at the mode flag, it only looks at how the water behaves, so it would still catch an attacker who hides the mode change. It has to flag two readings in a row before alerting so sensor noise doesn't cause false alarms.

I originally used an Isolation Forest for the second layer. When I wrote `evaluate.py` it turned out the Isolation Forest was barely contributing. It scores a point just outside the normal range about the same as a point at the edge of it, and the drain attack in particular stays close to the normal range for a while. LOF is distance based, so it handled that much better.

## Results

From `python -m aquaguard.evaluate`. Normal data is 20 runs (20,000 readings) with start levels and noise seeds that weren't used for training. Each attack is launched at 40 different points in the control cycle.

| | False positives | Overflow detected | Drain detected | Avg. time to detect (overflow / drain) |
|---|---|---|---|---|
| Rules | 0% | 100% | 100% | 1 s / 1 s |
| LOF | 0% | 100% | 100% | 2 s / 14.8 s |
| Combined | 0% | 100% | 100% | 1 s / 1 s |
| Isolation Forest (old) | 0% | 100% | 60% | 6.8 s / 23.2 s |

LOF is slow on the drain attack because draining at 20 L/s is also what normal operation looks like. It only becomes abnormal once the level drops out of the band. The rules cover that.

Obviously this is one simulated tank and two attacks, so these numbers say more about the design than about how it would do on a real plant.

## Running it

Python 3.10+.

```bash
git clone https://github.com/ahmedrgharib/aquaguard.git
cd aquaguard
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

Dashboard (everything in one process):

```bash
python -m aquaguard.app
```

then go to http://127.0.0.1:8000.

Full version over the network, each in its own terminal:

```bash
python -m aquaguard.plc_server
python -m aquaguard.detector
python -m aquaguard.attacker overflow    # or drain
```

For LLM reports set `ANTHROPIC_API_KEY` (and optionally `AQUAGUARD_LLM_MODEL`). Without it you get the template report.

Tests and evaluation:

```bash
pip install -r requirements-dev.txt
pytest
python -m aquaguard.evaluate    # takes a few minutes
```

## Deploying it on AWS (design only)

I also sketched how this would work across many plants, mostly as practice for the AWS Solutions Architect exam. It's not deployed.

- PLC/plant on EC2 in a private subnet, no internet access
- AWS IoT Core for ingesting sensor data (devices authenticate with certificates, which is the thing Modbus is missing)
- Lambda runs the detector on each reading
- Bedrock generates the incident report, so the LLM stays inside AWS
- CloudWatch + SNS for alerts, S3 for logs
- Dashboard on EC2 behind a load balancer
- IAM roles with least privilege for all of it

## TODO

- More attacks: sensor spoofing, slow manipulation, replay
- More than one tank
- Automatic response (put the PLC back in auto and block the client)
- Actually deploy the AWS version with Terraform or CDK

The attack scripts only target the local simulation and bind to 127.0.0.1 by default. Don't point them at anything you don't own.

MIT license.
