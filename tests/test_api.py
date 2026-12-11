import json
import uuid

from app.main import app, service, store
from fastapi.testclient import TestClient

client = TestClient(app)
DEVICE = "sim-meter-01"
KEY = "test-only-device-secret"


def auth():
    if not store.authenticate(DEVICE, KEY):
        with store.db() as c:
            c.execute(
                "INSERT INTO device_credentials VALUES(?,?,?,?,NULL)",
                (
                    uuid.uuid4().hex,
                    DEVICE,
                    store.digest(KEY),
                    "2026-01-01T00:00:00Z",
                ),
            )
    return {"X-Device-ID": DEVICE, "X-Device-Key": KEY}


def test_health():
    assert client.get("/health").json()["status"] == "ok"


def test_auth_rejects_missing_key():
    p = {
        "device_id": DEVICE,
        "sensor_id": "s",
        "metric": "energy",
        "value": 1,
        "unit": "kWh",
    }
    assert client.post(
        "/integration/simulator/publish", json=p
    ).status_code == 401


def test_publish_read(monkeypatch):
    published = []

    async def fake_create_content_instance(container, content):
        published.append({
            "m2m:cin": {
                "con": json.dumps(content),
                "ct": "20261209T102500",
                "ri": "test-reading-001",
            }
        })
        return {"status": "created"}

    async def fake_list_content_instances(container, limit=10):
        return published

    monkeypatch.setattr(
        service.simulator_client,
        "create_content_instance",
        fake_create_content_instance,
    )
    monkeypatch.setattr(
        service.client,
        "list_content_instances",
        fake_list_content_instances,
    )

    p = {
        "device_id": DEVICE,
        "sensor_id": "energy-main",
        "metric": "energy",
        "value": 1.25,
        "unit": "kWh",
        "timestamp": "2026-12-09T10:25:00Z",
    }

    response = client.post(
        "/integration/simulator/publish",
        json=p,
        headers=auth(),
    )

    assert response.status_code == 200
    assert response.json()["accepted"] is True
    assert response.json()["transport"] == "eclipse-om2m"

    latest = client.get("/integration/readings/latest")

    assert latest.status_code == 200
    assert latest.json()["value"] == 1.25
    assert latest.json()["device_id"] == DEVICE


def test_command_roundtrip_and_idempotent_ack():
    rid = "test-command-durable-" + uuid.uuid4().hex

    r = client.post(
        "/integration/commands",
        json={
            "device_id": DEVICE,
            "command": "set_reporting_interval",
            "parameters": {"seconds": 30},
            "request_id": rid,
        },
    )

    assert r.status_code == 200

    polled = client.get(
        "/integration/simulator/commands",
        params={"device_id": DEVICE},
        headers=auth(),
    )

    assert any(
        x["request_id"] == rid
        for x in polled.json()["commands"]
    )

    ack = {
        "request_id": rid,
        "device_id": DEVICE,
        "status": "succeeded",
        "result": {"reporting_interval_seconds": 30},
    }

    assert client.post(
        "/integration/simulator/commands/ack",
        json=ack,
        headers=auth(),
    ).status_code == 200

    assert client.get(
        "/integration/commands/" + rid
    ).json()["status"] == "succeeded"

    assert client.post(
        "/integration/simulator/commands/ack",
        json=ack,
        headers=auth(),
    ).status_code == 409


def test_cannot_impersonate_device():
    p = {
        "device_id": "other-device",
        "sensor_id": "s",
        "metric": "energy",
        "value": 1,
        "unit": "kWh",
    }

    assert client.post(
        "/integration/simulator/publish",
        json=p,
        headers=auth(),
    ).status_code == 403


def test_unknown_ack():
    a = {
        "request_id": "missing-rid",
        "device_id": DEVICE,
        "status": "succeeded",
        "result": {},
    }

    assert client.post(
        "/integration/simulator/commands/ack",
        json=a,
        headers=auth(),
    ).status_code == 404



def test_application_and_simulator_use_separate_om2m_identities():
    assert service.app_client.originator == service.settings.onem2m_app_originator
    assert service.simulator_client.originator == service.settings.onem2m_simulator_originator
    assert service.app_client.originator != service.simulator_client.originator


def register_test_device(device_id, key):
    """Register an isolated test credential without printing the secret."""
    with store.db() as c:
        c.execute(
            "INSERT INTO device_credentials VALUES(?,?,?,?,NULL)",
            (
                uuid.uuid4().hex,
                device_id,
                store.digest(key),
                "2026-01-01T00:00:00Z",
            ),
        )
    return {"X-Device-ID": device_id, "X-Device-Key": key}


def test_device_cannot_publish_as_another_device():
    device_02_headers = register_test_device("isolation-device-02", "test-key-02")
    payload = {
        "device_id": "isolation-device-03",
        "sensor_id": "energy-main",
        "metric": "energy",
        "value": 1.0,
        "unit": "kWh",
    }

    response = client.post(
        "/integration/simulator/publish",
        json=payload,
        headers=device_02_headers,
    )

    assert response.status_code == 403


def test_device_cannot_poll_another_devices_commands():
    device_02_headers = register_test_device("isolation-device-02", "test-key-02")
    request_id = "isolation-poll-" + uuid.uuid4().hex
    payload = {
        "device_id": "isolation-device-03",
        "command": "ping",
        "parameters": {},
        "request_id": request_id,
    }
    store.save_command(request_id, "isolation-device-03", payload)

    response = client.get(
        "/integration/simulator/commands",
        params={"device_id": "isolation-device-03"},
        headers=device_02_headers,
    )

    assert response.status_code == 403


def test_device_can_poll_its_own_commands(monkeypatch):
    device_03_headers = register_test_device("isolation-device-03", "test-key-03")
    request_id = "isolation-own-poll-" + uuid.uuid4().hex
    payload = {
        "device_id": "isolation-device-03",
        "command": "ping",
        "parameters": {},
        "request_id": request_id,
    }
    store.save_command(request_id, "isolation-device-03", payload)

    async def fake_pending_commands(device_id):
        assert device_id == "isolation-device-03"
        return [payload]

    monkeypatch.setattr(service, "pending_simulator_commands", fake_pending_commands)

    response = client.get(
        "/integration/simulator/commands",
        params={"device_id": "isolation-device-03"},
        headers=device_03_headers,
    )

    assert response.status_code == 200
    assert response.json()["commands"][0]["request_id"] == request_id


def test_device_cannot_acknowledge_another_devices_command():
    device_02_headers = register_test_device("isolation-device-02", "test-key-02")
    request_id = "isolation-ack-" + uuid.uuid4().hex
    payload = {
        "device_id": "isolation-device-03",
        "command": "ping",
        "parameters": {},
        "request_id": request_id,
    }
    store.save_command(request_id, "isolation-device-03", payload)

    response = client.post(
        "/integration/simulator/commands/ack",
        json={
            "request_id": request_id,
            "device_id": "isolation-device-03",
            "status": "succeeded",
            "result": {"device_status": "online"},
        },
        headers=device_02_headers,
    )

    assert response.status_code == 403


def test_revoked_device_key_is_rejected():
    headers = register_test_device("isolation-revoked-device", "temporary-test-key")
    store.revoke_keys("isolation-revoked-device")

    payload = {
        "device_id": "isolation-revoked-device",
        "sensor_id": "energy-main",
        "metric": "energy",
        "value": 1.0,
        "unit": "kWh",
    }

    response = client.post(
        "/integration/simulator/publish",
        json=payload,
        headers=headers,
    )

    assert response.status_code == 401
