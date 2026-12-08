from fastapi.testclient import TestClient
from app.main import app, service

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


def test_command_is_queued_polled_and_acknowledged():
    service._commands.clear()
    service._command_results.clear()
    submitted = client.post("/integration/commands", json={
        "device_id": "sim-meter-01",
        "command": "set_reporting_interval",
        "parameters": {"seconds": 30},
        "request_id": "test-command-e2e",
    })
    assert submitted.status_code == 200
    assert submitted.json()["accepted"] is True
    assert submitted.json()["transport_response"]["queued"] is True

    polled = client.get("/integration/simulator/commands", params={"device_id": "sim-meter-01"})
    assert polled.status_code == 200
    assert polled.json()["commands"][0]["request_id"] == "test-command-e2e"

    acknowledged = client.post("/integration/simulator/commands/ack", json={
        "request_id": "test-command-e2e",
        "device_id": "sim-meter-01",
        "status": "succeeded",
        "result": {"reporting_interval_seconds": 30},
    })
    assert acknowledged.status_code == 200
    assert acknowledged.json()["acknowledged"] is True

    status = client.get("/integration/commands/test-command-e2e")
    assert status.status_code == 200
    assert status.json()["status"] == "succeeded"

    pending = client.get("/integration/simulator/commands", params={"device_id": "sim-meter-01"})
    assert pending.json()["commands"] == []


def test_unknown_command_acknowledgement_returns_404():
    response = client.post("/integration/simulator/commands/ack", json={
        "request_id": "missing-command",
        "device_id": "sim-meter-01",
        "status": "succeeded",
        "result": {},
    })
    assert response.status_code == 404


def test_no_reading_returns_404():
    service._readings.clear()
    response = client.get("/integration/readings/latest")
    assert response.status_code == 404
