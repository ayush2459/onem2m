
import base64
import json
import ssl
from pathlib import Path
from typing import Any

import httpx

from app.config import Settings
from app.models import (
    CommandAcknowledgement,
    DeviceCommand,
    TelemetryReading,
)


class Om2mError(RuntimeError):
    """Raised when communication with the oneM2M CSE fails."""

    pass


class Om2mClient:
    """HTTPS client for communicating with an Eclipse oneM2M CSE."""

    def __init__(
        self,
        settings: Settings,
        transport: httpx.AsyncBaseTransport | None = None,
        originator: str | None = None,
    ):
        self.settings = settings
        self.transport = transport
        self.originator = originator or settings.onem2m_originator

    def _headers(self) -> dict[str, str]:
        """Build common HTTP headers for oneM2M requests."""

        headers = {
            "X-M2M-Origin": self.originator,
            "Accept": "application/json",
            "Content-Type": self.settings.onem2m_content_type,
        }

        # Optional HTTP Basic Authentication.
        if self.settings.onem2m_username:
            credentials = (
                f"{self.settings.onem2m_username}:"
                f"{self.settings.onem2m_password}"
            ).encode("utf-8")

            token = base64.b64encode(credentials).decode("ascii")
            headers["Authorization"] = f"Basic {token}"

        return headers

    def _url(self, container: str) -> str:
        """Build the URL for an OM2M container."""

        base = self.settings.onem2m_base_url.rstrip("/")
        cse = self.settings.onem2m_cse_base.strip("/")

        return f"{base}/{cse}/{container}"

    def _verify_setting(self) -> bool | ssl.SSLContext:
        """Return a TLS context that verifies the configured OM2M CA."""

        ca_cert = self.settings.onem2m_tls_ca_cert

        if not ca_cert:
            return True

        certificate_path = Path(ca_cert)

        if not certificate_path.is_absolute():
            certificate_path = Path.cwd() / certificate_path

        if not certificate_path.is_file():
            raise Om2mError(
                f"OM2M TLS CA certificate not found: {certificate_path}"
            )

        return ssl.create_default_context(cafile=str(certificate_path))

    def _client(self) -> httpx.AsyncClient:
        """Create an HTTP client with TLS verification enabled."""

        return httpx.AsyncClient(
            transport=self.transport,
            timeout=10.0,
            verify=self._verify_setting(),
        )

    async def create_content_instance(
        self,
        container: str,
        content: dict[str, Any],
    ) -> dict[str, Any]:
        """Create a oneM2M Content Instance (CIN)."""

        body = {
            "m2m:cin": {
                "cnf": "application/json",
                "con": json.dumps(
                    content,
                    separators=(",", ":"),
                ),
            }
        }

        async with self._client() as client:
            response = await client.post(
                f"{self._url(container)}/",
                headers={
                    **self._headers(),
                    "Content-Type": "application/json;ty=4",
                },
                json=body,
            )

        if response.is_error:
            raise Om2mError(
                "OM2M content-instance creation failed "
                f"({response.status_code}): {response.text[:300]}"
            )

        return (
            response.json()
            if response.content
            else {"status_code": response.status_code}
        )

    async def list_content_instances(
        self,
        container: str,
        limit: int = 10,
    ) -> list[dict[str, Any]]:
        """Retrieve Content Instances from an OM2M container."""

        params = {
            "rcn": "4",
            "ty": "4",
            "lim": str(limit),
        }

        async with self._client() as client:
            response = await client.get(
                self._url(container),
                params=params,
                headers=self._headers(),
            )

        if response.is_error:
            raise Om2mError(
                "OM2M content-instance retrieval failed "
                f"({response.status_code}): {response.text[:300]}"
            )

        payload = response.json()

        root = payload.get("m2m:cnt", payload)
        items = root.get("m2m:cin", [])

        if isinstance(items, dict):
            items = [items]

        if not isinstance(items, list):
            return []

        # Eclipse OM2M may return instances oldest-first.
        items.sort(
            key=lambda item: item.get("ct", ""),
            reverse=True,
        )

        return items

    @staticmethod
    def decode_content(
        item: dict[str, Any],
    ) -> dict[str, Any]:
        """Decode JSON stored in a oneM2M Content Instance."""

        root = item.get("m2m:cin", item)
        content = root.get("con", root)

        if isinstance(content, str):
            try:
                content = json.loads(content)
            except json.JSONDecodeError as exc:
                raise Om2mError(
                    "OM2M content instance 'con' is not valid JSON"
                ) from exc

        if not isinstance(content, dict):
            raise Om2mError(
                "OM2M content instance does not contain a JSON object"
            )

        return content

    async def send_command(
        self,
        command: DeviceCommand,
    ) -> dict[str, Any]:
        """Publish a device command to the command container."""

        return await self.create_content_instance(
            self.settings.onem2m_command_container,
            command.model_dump(mode="json"),
        )

    async def send_acknowledgement(
        self,
        acknowledgement: CommandAcknowledgement,
    ) -> dict[str, Any]:
        """Publish a command acknowledgement to the acknowledgement container."""

        return await self.create_content_instance(
            self.settings.onem2m_acknowledgement_container,
            acknowledgement.model_dump(mode="json"),
        )

    @staticmethod
    def decode_content_instance(
        item: dict[str, Any],
    ) -> TelemetryReading:
        """Convert an OM2M Content Instance into a telemetry reading."""

        root = item.get("m2m:cin", item)
        content = Om2mClient.decode_content(root)

        external_id = root.get("ri")

        return TelemetryReading.model_validate(
            {
                **content,
                "external_id": external_id or content.get("external_id"),
                "source": "eclipse-om2m",
            }
        )



