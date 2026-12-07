from collections import deque
from typing import Any
from uuid import uuid4
from app.config import Settings
from app.models import DeviceCommand, TelemetryReading
from app.om2m_client import Om2mClient

class IntegrationService:
    def __init__(self, settings: Settings, client: Om2mClient):
        self.settings = settings
        self.client = client
        self._readings: deque[TelemetryReading] = deque(maxlen=500)
        self._commands: deque[dict[str, Any]] = deque(maxlen=500)

    async def publish_simulated_reading(self, reading: TelemetryReading) -> dict[str, Any]:
        if self.settings.onem2m_mode == "om2m":
            result = await self.client.create_content_instance(
                self.settings.onem2m_telemetry_container,
                reading.model_dump(mode="json"),
            )
            return {"accepted": True, "transport": "eclipse-om2m", "middleware_response": result}
        self._readings.append(reading)
        return {"accepted": True, "transport": "simulator-local", "reading": reading.model_dump(mode="json")}

    async def latest_reading(self) -> TelemetryReading | None:
        if self.settings.onem2m_mode == "om2m":
            items = await self.client.list_content_instances(self.settings.onem2m_telemetry_container)
            if not items:
                return None
            return self.client.decode_content_instance(items[0])
        return self._readings[-1] if self._readings else None

    async def send_command(self, command: DeviceCommand) -> dict[str, Any]:
        request_id = command.request_id or str(uuid4())
        command = command.model_copy(update={"request_id": request_id})
        if self.settings.onem2m_mode == "om2m":
            result = await self.client.send_command(command)
            transport = "eclipse-om2m"
        else:
            self._commands.append(command.model_dump(mode="json"))
            result = {"simulator_received": True, "command": command.model_dump(mode="json")}
            transport = "simulator-local"
        return {"accepted": True, "request_id": request_id, "device_id": command.device_id,
                "detail": "Command submitted to configured transport", "transport": transport,
                "transport_response": result}

    def status(self) -> dict[str, Any]:
        return {"mode": self.settings.onem2m_mode, "middleware": "Eclipse OM2M" if self.settings.onem2m_mode == "om2m" else "local simulator",
                "telemetry_container": self.settings.onem2m_telemetry_container,
                "command_container": self.settings.onem2m_command_container,
                "local_readings": len(self._readings), "local_commands": len(self._commands)}
