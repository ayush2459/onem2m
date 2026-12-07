import base64
import json
from typing import Any
import httpx
from app.config import Settings
from app.models import DeviceCommand, TelemetryReading

class Om2mError(RuntimeError):
    pass

class Om2mClient:
    """Small HTTP boundary for oneM2M; resource/API details are deployment-configurable."""

    def __init__(self, settings: Settings, transport: httpx.AsyncBaseTransport | None = None):
        self.settings = settings
        self.transport = transport

    def _headers(self) -> dict[str, str]:
        headers = {
            "X-M2M-Origin": self.settings.onem2m_originator,
            "Accept": "application/json",
            "Content-Type": self.settings.onem2m_content_type,
        }
        if self.settings.onem2m_username:
            token = base64.b64encode(
                f"{self.settings.onem2m_username}:{self.settings.onem2m_password}".encode()
            ).decode()
            headers["Authorization"] = f"Basic {token}"
        return headers

    def _url(self, container: str) -> str:
        base = self.settings.onem2m_base_url.rstrip("/")
        cse = self.settings.onem2m_cse_base.strip("/")
        return f"{base}/{cse}/{container}"

    async def create_content_instance(self, container: str, content: dict[str, Any]) -> dict[str, Any]:
        body = {"m2m:cin": {"con": json.dumps(content, separators=(",", ":"))}}
        async with httpx.AsyncClient(transport=self.transport, timeout=10.0) as client:
            response = await client.post(
                f"{self._url(container)}/",
                headers={**self._headers(), "Content-Type": "application/json;ty=4"},
                json=body,
            )
        if response.is_error:
            raise Om2mError(f"OM2M content-instance creation failed ({response.status_code}): {response.text[:300]}")
        return response.json() if response.content else {"status_code": response.status_code}

    async def list_content_instances(self, container: str, limit: int = 10) -> list[dict[str, Any]]:
        params = {"rcn": "4", "ty": "4", "lim": str(limit)}
        async with httpx.AsyncClient(transport=self.transport, timeout=10.0) as client:
            response = await client.get(f"{self._url(container)}?{httpx.QueryParams(params)}", headers=self._headers())
        if response.is_error:
            raise Om2mError(f"OM2M content-instance retrieval failed ({response.status_code}): {response.text[:300]}")
        payload = response.json()
        root = payload.get("m2m:cnt", payload)
        items = root.get("m2m:cin", [])
        if isinstance(items, dict):
            items = [items]
        return items if isinstance(items, list) else []

    async def send_command(self, command: DeviceCommand) -> dict[str, Any]:
        body = command.model_dump(mode="json")
        return await self.create_content_instance(self.settings.onem2m_command_container, body)

    @staticmethod
    def decode_content_instance(item: dict[str, Any]) -> TelemetryReading:
        root = item.get("m2m:cin", item)
        content = root.get("con", root)
        if isinstance(content, str):
            try:
                content = json.loads(content)
            except json.JSONDecodeError as exc:
                raise Om2mError("OM2M content instance 'con' is not valid JSON") from exc
        if not isinstance(content, dict):
            raise Om2mError("OM2M content instance does not contain a JSON object")
        external_id = root.get("ri")
        return TelemetryReading.model_validate({**content, "external_id": external_id or content.get("external_id"), "source": "eclipse-om2m"})
