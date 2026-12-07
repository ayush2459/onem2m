from fastapi.testclient import TestClient
from app.main import app

client = TestClient(app)

def test_health():
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json()["status"] == "ok"

def test_publish_and_read_fresh_simulator_reading():
    payload = {
        "device_id": "test-meter-01", "sensor_id": "energy-main",
        "metric": "energy", "value": 1.25, "unit": "kWh",
        "timestamp": "2026-12-07T10:00:00Z",
    }
    posted = client.post("/integration/simulator/publish", json=payload)
    assert posted.status_code == 200
    assert posted.json()["accepted"] is True
    latest = client.get("/integration/readings/latest")
    assert latest.status_code == 200
    assert latest.json()["device_id"] == "test-meter-01"
    assert latest.json()["value"] == 1.25

def test_command_is_accepted_in_simulator_mode():
    response = client.post("/integration/commands", json={
        "device_id": "test-meter-01", "command": "set_reporting_interval",
        "parameters": {"seconds": 30}
    })
    assert response.status_code == 200
    assert response.json()["accepted"] is True
    assert response.json()["transport"] == "simulator-local"

def test_no_reading_returns_404():
    # New service state is initialized when importing app; test this route by clearing local buffer.
    from app.main import service
    service._readings.clear()
    response = client.get("/integration/readings/latest")
    assert response.status_code == 404
