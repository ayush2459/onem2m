from collections import deque
from uuid import uuid4

from app.models import DeviceCommand
from app.store import StateStore


class IntegrationService:
    def __init__(self, settings, client, store=None, simulator_client=None):
        self.settings = settings
        self.client = client
        self.app_client = client
        self.simulator_client = simulator_client or client
        self.store = store or StateStore(settings.state_db_path)
        self._readings = deque(maxlen=500)
        self._commands = deque(maxlen=500)
        self._command_results = {}

    async def publish_simulated_reading(self, reading):
        self.store.audit(
            "telemetry_received",
            reading.device_id,
            None,
            {"metric": reading.metric},
        )

        if self.settings.onem2m_mode == "om2m":
            response = await self.simulator_client.create_content_instance(
                self.settings.onem2m_telemetry_container,
                reading.model_dump(mode="json"),
            )
            return {
                "accepted": True,
                "transport": "eclipse-om2m",
                "middleware_response": response,
            }

        self._readings.append(reading)
        return {
            "accepted": True,
            "transport": "simulator-local",
            "reading": reading.model_dump(mode="json"),
        }

    async def latest_reading(self):
        if self.settings.onem2m_mode == "om2m":
            items = await self.app_client.list_content_instances(
                self.settings.onem2m_telemetry_container
            )
            return self.app_client.decode_content_instance(items[0]) if items else None

        return self._readings[-1] if self._readings else None

    async def send_command(self, command):
        request_id = command.request_id or str(uuid4())
        command = command.model_copy(update={"request_id": request_id})
        payload = command.model_dump(mode="json")

        self.store.save_command(request_id, command.device_id, payload)

        if self.settings.onem2m_mode == "om2m":
            response = await self.app_client.send_command(command)
            transport = "eclipse-om2m"
        else:
            if not any(x["request_id"] == request_id for x in self._commands):
                self._commands.append({**payload, "status": "pending"})
            response = {"queued": True, "request_id": request_id}
            transport = "simulator-local"

        self.store.audit(
            "command_submitted",
            command.device_id,
            request_id,
            {"command": command.command},
        )

        return {
            "accepted": True,
            "request_id": request_id,
            "device_id": command.device_id,
            "detail": "Command persisted and submitted",
            "transport": transport,
            "transport_response": response,
        }

    async def pending_simulator_commands(self, device_id=None):
        if self.settings.onem2m_mode == "om2m":
            # Simulator identity only needs RETRIEVE permission on commands.
            # It must not retrieve the acknowledgement container.
            items = await self.simulator_client.list_content_instances(
                self.settings.onem2m_command_container,
                100,
            )
            output = []

            for item in items:
                payload = self.simulator_client.decode_content(item)
                request_id = payload.get("request_id")
                command_device = payload.get("device_id")

                if not request_id or not command_device:
                    continue
                if device_id and command_device != device_id:
                    continue

                try:
                    self.store.save_command(request_id, command_device, payload)
                except ValueError:
                    # Do not replace an existing command with conflicting content.
                    continue

                row = self.store.command(request_id)
                if row and row["status"] == "pending":
                    output.append(
                        DeviceCommand.model_validate(payload).model_dump(mode="json")
                    )

            return output

        return self.store.pending(device_id)

    async def acknowledge_simulator_command(self, acknowledgement):
        request_id = acknowledgement.request_id
        row = self.store.command(request_id)

        # Recover the command from OM2M if this backend has not seen it before.
        if row is None and self.settings.onem2m_mode == "om2m":
            items = await self.simulator_client.list_content_instances(
                self.settings.onem2m_command_container,
                100,
            )

            for item in items:
                payload = self.simulator_client.decode_content(item)
                if payload.get("request_id") == request_id:
                    self.store.save_command(
                        request_id,
                        acknowledgement.device_id,
                        payload,
                    )
                    row = self.store.command(request_id)
                    break

        if row is None:
            raise KeyError(request_id)

        if row["device_id"] != acknowledgement.device_id:
            raise ValueError("Acknowledgement device_id does not match queued command")

        if row["status"] != "pending":
            raise ValueError("This command has already been acknowledged")

        result = acknowledgement.model_dump(mode="json")

        # Atomically reserve this command before contacting oneM2M.
        self.store.reserve_acknowledgement(
            request_id,
            acknowledgement.device_id,
        )

        if self.settings.onem2m_mode == "om2m":
            try:
                # Simulator identity has CREATE permission on acknowledgements.
                await self.simulator_client.send_acknowledgement(acknowledgement)
            except Exception:
                self.store.release_acknowledgement(
                    request_id,
                    acknowledgement.device_id,
                )
                raise

        self.store.acknowledge(request_id, acknowledgement.device_id, result)
        self._command_results[request_id] = result

        for command in self._commands:
            if command["request_id"] == request_id:
                command["status"] = acknowledgement.status

        return {
            "acknowledged": True,
            "transport": (
                "eclipse-om2m"
                if self.settings.onem2m_mode == "om2m"
                else "simulator-local"
            ),
            **result,
        }

    async def command_status(self, request_id):
        row = self.store.command(request_id)

        if self.settings.onem2m_mode == "om2m":
            # Application identity reads acknowledgements.
            items = await self.app_client.list_content_instances(
                self.settings.onem2m_acknowledgement_container,
                100,
            )

            for item in items:
                acknowledgement = self.app_client.decode_content(item)
                if acknowledgement.get("request_id") == request_id:
                    return acknowledgement

        if row:
            return {
                "request_id": request_id,
                "device_id": row["device_id"],
                "status": row["status"],
                "result": row["result"],
            }

        if self.settings.onem2m_mode == "om2m":
            items = await self.app_client.list_content_instances(
                self.settings.onem2m_command_container,
                100,
            )

            for item in items:
                payload = self.app_client.decode_content(item)
                if payload.get("request_id") == request_id:
                    return {
                        "request_id": request_id,
                        "device_id": payload["device_id"],
                        "status": "pending",
                    }

        return None

    def status(self):
        return {
            "mode": self.settings.onem2m_mode,
            "middleware": (
                "Eclipse OM2M"
                if self.settings.onem2m_mode == "om2m"
                else "local simulator"
            ),
            "telemetry_container": self.settings.onem2m_telemetry_container,
            "command_container": self.settings.onem2m_command_container,
            "acknowledgement_container": self.settings.onem2m_acknowledgement_container,
            "local_readings": len(self._readings),
            "local_commands": len(self._commands),
            "durable_state": True,
        }

