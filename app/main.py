from fastapi import FastAPI, HTTPException
from app.config import get_settings
from app.models import DeviceCommand, TelemetryReading
from app.om2m_client import Om2mClient, Om2mError
from app.service import IntegrationService

settings = get_settings()
client = Om2mClient(settings)
service = IntegrationService(settings, client)

app = FastAPI(title=settings.app_name, version="0.1.0",
              description="Standalone bidirectional integration layer between Eclipse OM2M and FlowSense.")

@app.get("/health")
async def health():
    return {"status": "ok", "service": settings.app_name}

@app.get("/integration/status")
async def integration_status():
    return service.status()

@app.post("/integration/simulator/publish")
async def publish_reading(reading: TelemetryReading):
    try:
        return await service.publish_simulated_reading(reading)
    except Om2mError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc

@app.get("/integration/readings/latest")
async def latest_reading():
    try:
        reading = await service.latest_reading()
        if reading is None:
            raise HTTPException(status_code=404, detail="No telemetry reading available yet")
        return reading
    except Om2mError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc

@app.post("/integration/commands")
async def send_command(command: DeviceCommand):
    try:
        return await service.send_command(command)
    except Om2mError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc
