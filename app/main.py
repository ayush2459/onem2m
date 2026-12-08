from fastapi import FastAPI, HTTPException, Query

from app.config import get_settings
from app.models import (
    CommandAcknowledgement,
    DeviceCommand,
    TelemetryReading,
)
from app.om2m_client import Om2mClient, Om2mError
from app.service import IntegrationService


settings = get_settings()
client = Om2mClient(settings)
service = IntegrationService(settings, client)

app = FastAPI(
    title=settings.app_name,
    version="0.3.0",
    description=(
        "Standalone bidirectional integration layer "
        "between Eclipse OM2M and FlowSense."
    ),
)


@app.get("/health")
async def health():
    return {
        "status": "ok",
        "service": settings.app_name,
    }


@app.get("/integration/status")
async def integration_status():
    return service.status()


@app.post("/integration/simulator/publish")
async def publish_reading(reading: TelemetryReading):
    try:
        return await service.publish_simulated_reading(reading)
    except Om2mError as exc:
        raise HTTPException(
            status_code=502,
            detail=str(exc),
        ) from exc


@app.get("/integration/readings/latest")
async def latest_reading():
    try:
        reading = await service.latest_reading()

        if reading is None:
            raise HTTPException(
                status_code=404,
                detail="No telemetry reading available yet",
            )

        return reading

    except Om2mError as exc:
        raise HTTPException(
            status_code=502,
            detail=str(exc),
        ) from exc


@app.post("/integration/commands")
async def send_command(command: DeviceCommand):
    try:
        return await service.send_command(command)
    except Om2mError as exc:
        raise HTTPException(
            status_code=502,
            detail=str(exc),
        ) from exc


@app.get("/integration/simulator/commands")
async def poll_simulator_commands(
    device_id: str | None = Query(default=None),
):
    try:
        commands = await service.pending_simulator_commands(device_id)
        return {"commands": commands}
    except Om2mError as exc:
        raise HTTPException(
            status_code=502,
            detail=str(exc),
        ) from exc


@app.post("/integration/simulator/commands/ack")
async def acknowledge_simulator_command(
    acknowledgement: CommandAcknowledgement,
):
    try:
        return await service.acknowledge_simulator_command(
            acknowledgement
        )
    except KeyError as exc:
        raise HTTPException(
            status_code=404,
            detail="Unknown command request_id",
        ) from exc
    except ValueError as exc:
        raise HTTPException(
            status_code=409,
            detail=str(exc),
        ) from exc
    except Om2mError as exc:
        raise HTTPException(
            status_code=502,
            detail=str(exc),
        ) from exc


@app.get("/integration/commands/{request_id}")
async def get_command_status(request_id: str):
    try:
        result = await service.command_status(request_id)

        if result is None:
            raise HTTPException(
                status_code=404,
                detail="Unknown command request_id",
            )

        return result

    except Om2mError as exc:
        raise HTTPException(
            status_code=502,
            detail=str(exc),
        ) from exc