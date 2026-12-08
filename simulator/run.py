"""Local sensor and command simulator for integration end-to-end tests."""
import asyncio
import random
from datetime import datetime, timezone

import httpx

INTEGRATION_URL = "http://127.0.0.1:8000"
DEVICE_ID = "sim-meter-01"


async def publish_telemetry(client: httpx.AsyncClient, state: dict) -> None:
    index = 0
    while True:
        index += 1
        reading = {
            "device_id": DEVICE_ID,
            "sensor_id": "energy-main",
            "metric": "energy",
            "value": round(random.uniform(0.4, 2.5), 3),
            "unit": "kWh",
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "metadata": {"sequence": index, "scenario": "fresh-simulator-reading"},
        }
        try:
            response = await client.post(f"{INTEGRATION_URL}/integration/simulator/publish", json=reading)
            print("TELEMETRY", response.status_code, response.text)
        except httpx.HTTPError as exc:
            print("TELEMETRY ERROR", exc)
        await asyncio.sleep(state["reporting_interval_seconds"])


async def execute_command(command: dict, state: dict) -> dict:
    name = command["command"]
    parameters = command.get("parameters", {})
    if name == "set_reporting_interval":
        seconds = parameters.get("seconds")
        if not isinstance(seconds, int) or isinstance(seconds, bool) or not 1 <= seconds <= 3600:
            return {"status": "failed", "result": {"error": "seconds must be an integer from 1 to 3600"}}
        state["reporting_interval_seconds"] = seconds
        return {"status": "succeeded", "result": {"reporting_interval_seconds": seconds, "applied": True}}
    if name == "ping":
        return {"status": "succeeded", "result": {"device_status": "online"}}
    return {"status": "failed", "result": {"error": f"Unsupported command: {name}"}}


async def poll_commands(client: httpx.AsyncClient, state: dict) -> None:
    while True:
        try:
            response = await client.get(
                f"{INTEGRATION_URL}/integration/simulator/commands",
                params={"device_id": DEVICE_ID},
            )
            response.raise_for_status()
            for command in response.json().get("commands", []):
                outcome = await execute_command(command, state)
                acknowledgement = {
                    "request_id": command["request_id"],
                    "device_id": DEVICE_ID,
                    **outcome,
                }
                ack_response = await client.post(
                    f"{INTEGRATION_URL}/integration/simulator/commands/ack",
                    json=acknowledgement,
                )
                ack_response.raise_for_status()
                print("COMMAND", command["request_id"], outcome, "ACK", ack_response.status_code)
        except httpx.HTTPError as exc:
            print("COMMAND POLL ERROR", exc)
        await asyncio.sleep(1)


async def main():
    state = {"reporting_interval_seconds": 3}
    async with httpx.AsyncClient(timeout=10) as client:
        await asyncio.gather(publish_telemetry(client, state), poll_commands(client, state))


if __name__ == "__main__":
    asyncio.run(main())
