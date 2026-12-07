from collections import deque
from typing import Any
from uuid import uuid4
from app.config import Settings
from app.models import CommandAcknowledgement, DeviceCommand, TelemetryReading
from app.om2m_client import Om2mClient

class IntegrationService:
    def __init__(self, settings: Settings, client: Om2mClient):
        self.settings = settings
        self.client = client
        self._readings: deque[TelemetryReading] = deque(maxlen=500)
        self._commands: deque[dict[str, Any]] = deque(maxlen=500)
        self._command_results: dict[str, dict[str, Any]] = {}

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
        payload = command.model_dump(mode="json")
        if self.settings.onem2m_mode == "om2m":
            result = await self.client.send_command(command)
            transport = "eclipse-om2m"
            detail = "Command submitted to the OM2M command container"
        else:
            self._commands.append({**payload, "status": "pending"})
            result = {"queued": True, "request_id": request_id}
            transport = "simulator-local"
            detail = "Command queued for the simulator to poll"
        return {"accepted": True, "request_id": request_id, "device_id": command.device_id,
                "detail": detail, "transport": transport, "transport_response": result}

    def pending_simulator_commands(self, device_id: str | None = None) -> list[dict[str, Any]]:
        if self.settings.onem2m_mode != "simulator":
            return []
        return [
            {key: value for key, value in item.items() if key != "status"}
            for item in self._commands
            if item["status"] == "pending" and (device_id is None or item["device_id"] == device_id)
        ]

    def acknowledge_simulator_command(self, acknowledgement: CommandAcknowledgement) -> dict[str, Any]:
        if self.settings.onem2m_mode != "simulator":
            raise ValueError("Simulator acknowledgements are available only in simulator mode")
        command = next((item for item in self._commands
                        if item["request_id"] == acknowledgement.request_id), None)
        if command is None:
            raise KeyError(acknowledgement.request_id)
        if command["device_id"] != acknowledgement.device_id:
            raise ValueError("Acknowledgement device_id does not match the queued command")
        result = acknowledgement.model_dump(mode="json")
        self._command_results[acknowledgement.request_id] = result
        command["status"] = acknowledgement.status
        return {"acknowledged": True, **result}

    def command_status(self, request_id: str) -> dict[str, Any] | None:
        result = self._command_results.get(request_id)
        if result:
            return result
        command = next((item for item in self._commands if item["request_id"] == request_id), None)
        if command is None:
            return None
        return {"request_id": request_id, "device_id": command["device_id"], "status": command["status"]}

    def status(self) -> dict[str, Any]:
        return {"mode": self.settings.onem2m_mode, "middleware": "Eclipse OM2M" if self.settings.onem2m_mode == "om2m" else "local simulator",
                "telemetry_container": self.settings.onem2m_telemetry_container,
                "command_container": self.settings.onem2m_command_container,
                "local_readings": len(self._readings), "local_commands": len(self._commands),
                "pending_commands": sum(1 for item in self._commands if item["status"] == "pending")}
