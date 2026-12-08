from collections import deque
from typing import Any
from uuid import uuid4

from app.config import Settings
from app.models import (
    CommandAcknowledgement,
    DeviceCommand,
    TelemetryReading,
)
from app.om2m_client import Om2mClient


class IntegrationService:
    def __init__(self, settings: Settings, client: Om2mClient):
        self.settings = settings
        self.client = client

        self._readings: deque[TelemetryReading] = deque(maxlen=500)
        self._commands: deque[dict[str, Any]] = deque(maxlen=500)
        self._command_results: dict[str, dict[str, Any]] = {}

        # Tracks commands already delivered during this process lifetime.
        self._delivered_om2m_commands: set[str] = set()

    async def publish_simulated_reading(
        self,
        reading: TelemetryReading,
    ) -> dict[str, Any]:
        if self.settings.onem2m_mode == "om2m":
            result = await self.client.create_content_instance(
                self.settings.onem2m_telemetry_container,
                reading.model_dump(mode="json"),
            )
            return {
                "accepted": True,
                "transport": "eclipse-om2m",
                "middleware_response": result,
            }

        self._readings.append(reading)

        return {
            "accepted": True,
            "transport": "simulator-local",
            "reading": reading.model_dump(mode="json"),
        }

    async def latest_reading(self) -> TelemetryReading | None:
        if self.settings.onem2m_mode == "om2m":
            items = await self.client.list_content_instances(
                self.settings.onem2m_telemetry_container
            )

            if not items:
                return None

            return self.client.decode_content_instance(items[0])

        return self._readings[-1] if self._readings else None

    async def send_command(
        self,
        command: DeviceCommand,
    ) -> dict[str, Any]:
        request_id = command.request_id or str(uuid4())
        command = command.model_copy(
            update={"request_id": request_id}
        )
        payload = command.model_dump(mode="json")

        if self.settings.onem2m_mode == "om2m":
            result = await self.client.send_command(command)
            transport = "eclipse-om2m"
            detail = "Command submitted to the OM2M command container"
        else:
            self._commands.append({
                **payload,
                "status": "pending",
            })
            result = {
                "queued": True,
                "request_id": request_id,
            }
            transport = "simulator-local"
            detail = "Command queued for the simulator to poll"

        return {
            "accepted": True,
            "request_id": request_id,
            "device_id": command.device_id,
            "detail": detail,
            "transport": transport,
            "transport_response": result,
        }

    async def pending_simulator_commands(
        self,
        device_id: str | None = None,
    ) -> list[dict[str, Any]]:
        if self.settings.onem2m_mode == "om2m":
            commands = await self.client.list_content_instances(
                self.settings.onem2m_command_container,
                limit=100,
            )

            acknowledgements = await self.client.list_content_instances(
                self.settings.onem2m_acknowledgement_container,
                limit=100,
            )

            acknowledged_ids = set()

            for item in acknowledgements:
                content = self.client.decode_content(item)
                if content.get("request_id"):
                    acknowledged_ids.add(content["request_id"])

            pending = []

            for item in commands:
                content = self.client.decode_content(item)
                request_id = content.get("request_id")
                command_device = content.get("device_id")
                resource_id = item.get("ri") or item.get("rn")

                if not request_id or not command_device:
                    continue

                if device_id and command_device != device_id:
                    continue

                if request_id in acknowledged_ids:
                    continue

                if resource_id in self._delivered_om2m_commands:
                    continue

                # Validate the stored command before exposing it to the simulator.
                parsed = DeviceCommand.model_validate(content)
                pending.append(parsed.model_dump(mode="json"))

                if resource_id:
                    self._delivered_om2m_commands.add(resource_id)

            return pending

        return [
            {
                key: value
                for key, value in item.items()
                if key != "status"
            }
            for item in self._commands
            if item["status"] == "pending"
            and (
                device_id is None
                or item["device_id"] == device_id
            )
        ]

    async def acknowledge_simulator_command(
        self,
        acknowledgement: CommandAcknowledgement,
    ) -> dict[str, Any]:
        if self.settings.onem2m_mode == "om2m":
            commands = await self.client.list_content_instances(
                self.settings.onem2m_command_container,
                limit=100,
            )

            matching_command = None

            for item in commands:
                content = self.client.decode_content(item)

                if content.get("request_id") == acknowledgement.request_id:
                    matching_command = content
                    break

            if matching_command is None:
                raise KeyError(acknowledgement.request_id)

            if matching_command.get("device_id") != acknowledgement.device_id:
                raise ValueError(
                    "Acknowledgement device_id does not match the queued command"
                )

            acknowledgements = await self.client.list_content_instances(
                self.settings.onem2m_acknowledgement_container,
                limit=100,
            )

            for item in acknowledgements:
                content = self.client.decode_content(item)

                if content.get("request_id") == acknowledgement.request_id:
                    raise ValueError(
                        "This command has already been acknowledged"
                    )

            result = await self.client.send_acknowledgement(
                acknowledgement
            )

            return {
                "acknowledged": True,
                "transport": "eclipse-om2m",
                "middleware_response": result,
                **acknowledgement.model_dump(mode="json"),
            }

        command = next(
            (
                item
                for item in self._commands
                if item["request_id"] == acknowledgement.request_id
            ),
            None,
        )

        if command is None:
            raise KeyError(acknowledgement.request_id)

        if command["device_id"] != acknowledgement.device_id:
            raise ValueError(
                "Acknowledgement device_id does not match the queued command"
            )

        result = acknowledgement.model_dump(mode="json")
        self._command_results[acknowledgement.request_id] = result
        command["status"] = acknowledgement.status

        return {
            "acknowledged": True,
            **result,
        }

    async def command_status(
        self,
        request_id: str,
    ) -> dict[str, Any] | None:
        if self.settings.onem2m_mode == "om2m":
            commands = await self.client.list_content_instances(
                self.settings.onem2m_command_container,
                limit=100,
            )

            command = None

            for item in commands:
                content = self.client.decode_content(item)

                if content.get("request_id") == request_id:
                    command = content
                    break

            if command is None:
                return None

            acknowledgements = await self.client.list_content_instances(
                self.settings.onem2m_acknowledgement_container,
                limit=100,
            )

            for item in acknowledgements:
                content = self.client.decode_content(item)

                if content.get("request_id") == request_id:
                    return content

            return {
                "request_id": request_id,
                "device_id": command["device_id"],
                "command": command["command"],
                "status": "pending",
            }

        result = self._command_results.get(request_id)

        if result:
            return result

        command = next(
            (
                item
                for item in self._commands
                if item["request_id"] == request_id
            ),
            None,
        )

        if command is None:
            return None

        return {
            "request_id": request_id,
            "device_id": command["device_id"],
            "status": command["status"],
        }

    def status(self) -> dict[str, Any]:
        return {
            "mode": self.settings.onem2m_mode,
            "middleware": (
                "Eclipse OM2M"
                if self.settings.onem2m_mode == "om2m"
                else "local simulator"
            ),
            "telemetry_container": self.settings.onem2m_telemetry_container,
            "command_container": self.settings.onem2m_command_container,
            "acknowledgement_container": (
                self.settings.onem2m_acknowledgement_container
            ),
            "local_readings": len(self._readings),
            "local_commands": len(self._commands),
            "pending_commands": sum(
                1
                for item in self._commands
                if item["status"] == "pending"
            ),
        }