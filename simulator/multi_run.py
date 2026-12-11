"""Run multiple authenticated FlowSense device simulators concurrently.

Configure:
  SIMULATOR_DEVICE_IDS=sim-meter-01,sim-meter-02,sim-meter-03
  SIMULATOR_DEVICE_KEY=...                         # legacy key for sim-meter-01
  SIMULATOR_DEVICE_KEY_SIM_METER_02=...            # key for sim-meter-02
  SIMULATOR_DEVICE_KEY_SIM_METER_03=...            # key for sim-meter-03
  INTEGRATION_URL=http://127.0.0.1:8000

Each device gets its own persistent SQLite state file. Secrets are never printed.
"""
from __future__ import annotations

import asyncio
import json
import os
import random
import re
import signal
import sqlite3
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import httpx


BASE_URL = os.getenv("INTEGRATION_URL", "http://127.0.0.1:8000").rstrip("/")
DEVICE_IDS = [
    item.strip()
    for item in os.getenv("SIMULATOR_DEVICE_IDS", "sim-meter-01").split(",")
    if item.strip()
]
STATE_DIR = Path(os.getenv("SIMULATOR_STATE_DIR", "state/simulators"))
DEFAULT_INTERVAL = max(1, int(os.getenv("SIMULATOR_REPORTING_INTERVAL", "3")))
POLL_INTERVAL = max(1, float(os.getenv("SIMULATOR_COMMAND_POLL_INTERVAL", "1")))


def env_suffix(device_id: str) -> str:
    """Convert a device ID to a safe environment-variable suffix."""
    return re.sub(r"[^A-Za-z0-9]", "_", device_id).upper()


def get_device_key(device_id: str) -> str:
    key = os.getenv(f"SIMULATOR_DEVICE_KEY_{env_suffix(device_id)}", "")
    if not key and device_id == "sim-meter-01":
        key = os.getenv("SIMULATOR_DEVICE_KEY", "")
    if not key:
        raise RuntimeError(
            f"Missing key for {device_id}. Set "
            f"SIMULATOR_DEVICE_KEY_{env_suffix(device_id)} in your environment."
        )
    return key


@dataclass
class Device:
    device_id: str
    key: str
    reporting_interval_seconds: int = DEFAULT_INTERVAL
    sequence: int = 0
    db_path: Path = field(init=False)

    def __post_init__(self) -> None:
        safe_name = re.sub(r"[^A-Za-z0-9_.-]", "_", self.device_id)
        self.db_path = STATE_DIR / f"{safe_name}.sqlite3"

    def headers(self) -> dict[str, str]:
        return {"X-Device-ID": self.device_id, "X-Device-Key": self.key}

    def connect(self) -> sqlite3.Connection:
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(self.db_path, timeout=15)
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute(
            """CREATE TABLE IF NOT EXISTS executed (
                request_id TEXT PRIMARY KEY,
                outcome TEXT NOT NULL,
                created_at TEXT NOT NULL
            )"""
        )
        conn.execute(
            """CREATE TABLE IF NOT EXISTS simulator_settings (
                name TEXT PRIMARY KEY,
                value TEXT NOT NULL
            )"""
        )
        return conn

    def load_settings(self) -> None:
        with self.connect() as conn:
            row = conn.execute(
                "SELECT value FROM simulator_settings "
                "WHERE name='reporting_interval_seconds'"
            ).fetchone()
        if row:
            self.reporting_interval_seconds = max(1, int(row[0]))

    def save_interval(self, seconds: int) -> None:
        with self.connect() as conn:
            conn.execute(
                """INSERT INTO simulator_settings(name,value)
                   VALUES('reporting_interval_seconds',?)
                   ON CONFLICT(name) DO UPDATE SET value=excluded.value""",
                (str(seconds),),
            )
        self.reporting_interval_seconds = seconds


async def publish_sensor(
    client: httpx.AsyncClient,
    device: Device,
    sensor_id: str,
    metric: str,
    value: float,
    unit: str,
) -> None:
    device.sequence += 1
    payload = {
        "device_id": device.device_id,
        "sensor_id": sensor_id,
        "metric": metric,
        "value": round(value, 3),
        "unit": unit,
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "source": "flowsense-multi-simulator",
        "external_id": f"{device.device_id}-{device.sequence}",
        "metadata": {"sequence": device.sequence},
    }
    try:
        response = await client.post(
            f"{BASE_URL}/integration/simulator/publish",
            json=payload,
            headers=device.headers(),
        )
        response.raise_for_status()
        result = response.json()
        print(
            f"[{device.device_id}] {metric}={payload['value']} {unit} "
            f"accepted={result.get('accepted')} transport={result.get('transport', 'local')}"
        )
    except (httpx.HTTPError, ValueError) as exc:
        print(f"[{device.device_id}] TELEMETRY ERROR ({metric}): {exc}")


async def telemetry_loop(client: httpx.AsyncClient, device: Device) -> None:
    # A small initial offset prevents all devices hitting the API on the same millisecond.
    await asyncio.sleep(random.uniform(0, 0.8))
    while True:
        # Simulated main energy and water meters for each device.
        await publish_sensor(
            client, device, "energy-main", "energy",
            random.uniform(0.4, 2.5), "kWh",
        )
        await publish_sensor(
            client, device, "water-main", "water",
            random.uniform(0.01, 0.12), "kL",
        )
        await asyncio.sleep(device.reporting_interval_seconds)


async def execute_command(device: Device, command: dict[str, Any]) -> dict[str, Any]:
    name = command.get("command")
    params = command.get("parameters") or {}

    if name == "ping":
        return {"status": "succeeded", "result": {"device_status": "online"}}

    if name == "set_reporting_interval":
        seconds = params.get("seconds")
        if (
            not isinstance(seconds, int)
            or isinstance(seconds, bool)
            or not 1 <= seconds <= 3600
        ):
            return {
                "status": "failed",
                "result": {"error": "seconds must be an integer from 1 to 3600"},
            }
        device.save_interval(seconds)
        return {
            "status": "succeeded",
            "result": {"reporting_interval_seconds": seconds, "applied": True},
        }

    return {
        "status": "failed",
        "result": {"error": f"Unsupported command: {name}"},
    }


async def command_loop(client: httpx.AsyncClient, device: Device) -> None:
    while True:
        try:
            response = await client.get(
                f"{BASE_URL}/integration/simulator/commands",
                params={"device_id": device.device_id},
                headers=device.headers(),
            )
            response.raise_for_status()

            for command in response.json().get("commands", []):
                request_id = command["request_id"]
                with device.connect() as conn:
                    row = conn.execute(
                        "SELECT outcome FROM executed WHERE request_id=?",
                        (request_id,),
                    ).fetchone()

                # Persist execution outcome before sending the acknowledgement.
                # If the acknowledgement is retried, the command is not re-executed.
                if row:
                    outcome = json.loads(row[0])
                else:
                    outcome = await execute_command(device, command)
                    with device.connect() as conn:
                        conn.execute(
                            "INSERT OR IGNORE INTO executed VALUES(?,?,?)",
                            (
                                request_id,
                                json.dumps(outcome),
                                datetime.now(timezone.utc).isoformat(),
                            ),
                        )

                ack = await client.post(
                    f"{BASE_URL}/integration/simulator/commands/ack",
                    json={
                        "request_id": request_id,
                        "device_id": device.device_id,
                        **outcome,
                    },
                    headers=device.headers(),
                )
                if ack.status_code == 409:
                    # Another poll may have reserved/acknowledged this command.
                    continue
                ack.raise_for_status()
                print(
                    f"[{device.device_id}] COMMAND {request_id}: "
                    f"{outcome['status']} (ack {ack.status_code})"
                )
        except (httpx.HTTPError, ValueError, KeyError) as exc:
            print(f"[{device.device_id}] COMMAND POLL ERROR: {exc}")

        await asyncio.sleep(POLL_INTERVAL)


async def run_device(client: httpx.AsyncClient, device: Device) -> None:
    device.load_settings()
    print(
        f"Started {device.device_id}; reporting interval="
        f"{device.reporting_interval_seconds}s"
    )
    await asyncio.gather(
        telemetry_loop(client, device),
        command_loop(client, device),
    )


async def main() -> None:
    if not DEVICE_IDS:
        raise RuntimeError("SIMULATOR_DEVICE_IDS contains no device IDs")
    if len(set(DEVICE_IDS)) != len(DEVICE_IDS):
        raise RuntimeError("SIMULATOR_DEVICE_IDS contains duplicate device IDs")

    devices = [Device(device_id=d, key=get_device_key(d)) for d in DEVICE_IDS]
    timeout = httpx.Timeout(10.0, connect=5.0)
    limits = httpx.Limits(
        max_connections=max(20, len(devices) * 4),
        max_keepalive_connections=max(10, len(devices) * 2),
    )

    async with httpx.AsyncClient(timeout=timeout, limits=limits) as client:
        tasks = [
            asyncio.create_task(run_device(client, device), name=device.device_id)
            for device in devices
        ]
        try:
            await asyncio.gather(*tasks)
        finally:
            for task in tasks:
                task.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        print("\nSimulator stopped.")
