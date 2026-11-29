"""Turns a detector alert into a short incident report for the operator.

Uses Claude through the Anthropic API if ANTHROPIC_API_KEY is set (the model
can be changed with AQUAGUARD_LLM_MODEL). With no key, or if the call fails,
it falls back to a fixed template so everything still works offline.

    python -m aquaguard.incident_reporter   # runs on a sample alert
"""

from __future__ import annotations

import json
import logging
import os

log = logging.getLogger("aquaguard.reporter")

DEFAULT_MODEL = "claude-haiku-5-5"
MAX_TOKENS = 300

# used by the offline template
RULE_DESCRIPTIONS = {
    "auto_control_disabled": "Automatic control was switched off, so the PLC "
                             "is following manual commands instead of its own logic.",
    "above_max_and_rising": "The tank is above its safe maximum and still filling.",
    "below_min_and_falling": "The tank is below its safe minimum and still draining.",
    "ml_anomaly": "The plant's behavior does not match anything seen during normal operation.",
}


def build_prompt(alert: dict) -> str:
    """Build the instruction sent to the LLM for one alert."""
    return (
        "You are a security assistant for a water-treatment plant's control "
        "system. An automated detector raised the alert below. Write a brief "
        "incident report for the operator on shift.\n\n"
        f"Alert data:\n{json.dumps(alert, indent=2)}\n\n"
        "Respond in exactly three short sections:\n"
        "1. What happened (one or two plain sentences, no jargon)\n"
        "2. Likely cause\n"
        "3. Recommended immediate action\n"
        "Keep it under 120 words. The operator may not be a security expert."
    )


def offline_report(alert: dict) -> str:
    """Deterministic report used when the LLM is unavailable."""
    what = RULE_DESCRIPTIONS.get(alert.get("rule"), "An abnormal plant state was detected.")
    pump = "running" if alert.get("pump_on") else "stopped"
    mode = "automatic" if alert.get("auto_mode") else "manual"
    return (
        "[Offline template: no LLM configured]\n"
        f"1. What happened: {what} Level is {alert.get('level')} L, the pump is "
        f"{pump}, and the plant is in {mode} mode.\n"
        "2. Likely cause: A command the normal controller would not issue, possibly "
        "from an unauthorized device on the control network.\n"
        "3. Recommended immediate action: Confirm who sent the last commands, return "
        "the controller to automatic mode, and isolate any unknown device from the network."
    )


def build_incident_report(alert: dict) -> str:
    """Return a plain-English incident report for alert.

    Uses the Anthropic API when ANTHROPIC_API_KEY is set and the SDK is
    installed; otherwise, or if the call fails, returns offline_report.
    """
    if not os.environ.get("ANTHROPIC_API_KEY"):
        return offline_report(alert)

    try:
        import anthropic

        client = anthropic.Anthropic()  # reads ANTHROPIC_API_KEY from the environment
        message = client.messages.create(
            model=os.environ.get("AQUAGUARD_LLM_MODEL", DEFAULT_MODEL),
            max_tokens=MAX_TOKENS,
            messages=[{"role": "user", "content": build_prompt(alert)}],
        )
        return message.content[0].text
    except Exception as exc:  # network errors, bad key, missing SDK, etc.
        log.warning("LLM report failed (%s); using offline template.", exc)
        return offline_report(alert)


def main() -> None:
    # what the detector produces during an overflow attack
    sample_alert = {
        "rule": "auto_control_disabled",
        "detected_by": "rule+ml",
        "severity": "high",
        "level": 940.0,
        "delta": 50.0,
        "pump_on": True,
        "auto_mode": False,
    }
    print("=== Raw alert (what the detector sees) ===")
    print(json.dumps(sample_alert, indent=2))
    print("\n=== Incident report (what the operator reads) ===")
    print(build_incident_report(sample_alert))


if __name__ == "__main__":
    main()
