import pytest

from aquaguard.app import PlantMonitor, create_app


@pytest.fixture
def monitor(model, monkeypatch):
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    return PlantMonitor(model)


@pytest.fixture
def client(monitor):
    return create_app(monitor).test_client()


def test_dashboard_page_loads(client):
    response = client.get("/")
    assert response.status_code == 200
    assert b"AquaGuard" in response.data


def test_state_starts_secure(client, monitor):
    monitor.tick()
    state = client.get("/api/state").get_json()
    assert state["status"] == "secure"
    assert state["auto_mode"] is True
    assert len(state["history"]) == 1


def test_unknown_attack_is_rejected(client):
    assert client.post("/api/attack/meltdown").status_code == 400


def test_attack_is_detected_and_reset_recovers(client, monitor):
    assert client.post("/api/attack/overflow").status_code == 200
    monitor.tick()
    state = client.get("/api/state").get_json()
    assert state["status"] == "attack"
    assert state["auto_mode"] is False
    assert state["report"]  # placeholder or finished report

    client.post("/api/reset")
    for _ in range(40):
        monitor.tick()
    assert client.get("/api/state").get_json()["status"] == "secure"
