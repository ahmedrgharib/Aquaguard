from aquaguard.incident_reporter import build_incident_report, build_prompt

ALERT = {
    "rule": "auto_control_disabled",
    "detected_by": "rule+ml",
    "severity": "high",
    "level": 940.0,
    "delta": 50.0,
    "pump_on": True,
    "auto_mode": False,
}


def test_offline_report_without_api_key(monkeypatch):
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    report = build_incident_report(ALERT)
    assert report.startswith("[Offline template")
    assert "manual mode" in report
    assert "940.0 L" in report


def test_falls_back_when_api_call_fails(monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "invalid-key-for-test")
    monkeypatch.setenv("ANTHROPIC_BASE_URL", "http://127.0.0.1:9")  # nothing listens here
    report = build_incident_report(ALERT)
    assert report.startswith("[Offline template")


def test_prompt_contains_alert_and_structure():
    prompt = build_prompt(ALERT)
    assert '"auto_control_disabled"' in prompt
    assert "Recommended immediate action" in prompt
