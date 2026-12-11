import json
import httpx
import pytest
from app.config import Settings
from app.models import TelemetryReading
from app.om2m_client import Om2mClient, Om2mError

@pytest.mark.anyio
async def test_create_content_instance_uses_oneM2M_resource_envelope():
    captured = {}
    def handler(request: httpx.Request):
        captured["url"] = str(request.url)
        captured["headers"] = request.headers
        captured["body"] = json.loads(request.content)
        return httpx.Response(201, json={"m2m:cin": {"ri": "cin-1"}})
    client = Om2mClient(Settings(_env_file=None), transport=httpx.MockTransport(handler))
    result = await client.create_content_instance("Telemetry", {"device_id": "dev-1", "value": 2.0})
    assert result["m2m:cin"]["ri"] == "cin-1"
    assert captured["body"]["m2m:cin"]["con"] == '{"device_id":"dev-1","value":2.0}'
    assert captured["headers"]["x-m2m-origin"] == "CFlowsense"

@pytest.mark.anyio
async def test_decode_content_instance():
    reading = Om2mClient.decode_content_instance({
        "m2m:cin": {"ri": "cin-2", "con": '{"device_id":"d1","sensor_id":"s1","metric":"water","value":0.7,"unit":"kL","timestamp":"2026-12-07T10:00:00Z"}'}
    })
    assert isinstance(reading, TelemetryReading)
    assert reading.external_id == "cin-2"
    assert reading.metric == "water"

@pytest.mark.anyio
async def test_om2m_errors_are_reported():
    def handler(request: httpx.Request):
        return httpx.Response(403, text="forbidden")
    client = Om2mClient(Settings(_env_file=None), transport=httpx.MockTransport(handler))
    with pytest.raises(Om2mError):
        await client.create_content_instance("Telemetry", {"value": 1})

def test_custom_originator_is_used_in_oneM2M_headers():
    settings = Settings(_env_file=None)

    app_client = Om2mClient(
        settings,
        originator=settings.onem2m_app_originator,
    )
    simulator_client = Om2mClient(
        settings,
        originator=settings.onem2m_simulator_originator,
    )

    assert app_client._headers()["X-M2M-Origin"] == "CAE199350013"
    assert simulator_client._headers()["X-M2M-Origin"] == "CAE936383615"
    assert app_client._headers()["X-M2M-Origin"] != simulator_client._headers()["X-M2M-Origin"]


def test_default_originator_remains_backward_compatible():
    settings = Settings(_env_file=None)
    client = Om2mClient(settings)

    assert client._headers()["X-M2M-Origin"] == settings.onem2m_originator
