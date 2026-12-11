from datetime import datetime, timezone
from typing import Any, Literal
from pydantic import BaseModel, Field

class TelemetryReading(BaseModel):
    device_id: str = Field(min_length=1, max_length=100)
    sensor_id: str = Field(min_length=1, max_length=100)
    metric: Literal["energy", "water", "temperature", "humidity", "status"]
    value: float
    unit: str = Field(min_length=1, max_length=20)
    timestamp: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    source: str = "flowsense-simulator"
    external_id: str | None = None
    metadata: dict[str, Any] = Field(default_factory=dict)

class DeviceCommand(BaseModel):
    device_id: str = Field(min_length=1, max_length=100)
    command: str = Field(min_length=1, max_length=100)
    parameters: dict[str, Any] = Field(default_factory=dict)
    request_id: str | None = None

class CommandAcknowledgement(BaseModel):
    request_id: str = Field(min_length=1, max_length=100)
    device_id: str = Field(min_length=1, max_length=100)
    status: Literal["succeeded", "failed"]
    result: dict[str, Any] = Field(default_factory=dict)
    acknowledged_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))

class CommandResult(BaseModel):
    accepted: bool
    request_id: str
    device_id: str
    detail: str
    transport: str
