"""Tiny local sensor simulator used for adapter contract tests and demos."""
import asyncio
import random
from datetime import datetime, timezone
import httpx

INTEGRATION_URL = "http://127.0.0.1:8000"

async def main():
    async with httpx.AsyncClient(timeout=10) as client:
        index = 0
        while True:
            index += 1
            reading = {
                "device_id": "sim-meter-01",
                "sensor_id": "energy-main",
                "metric": "energy",
                "value": round(random.uniform(0.4, 2.5), 3),
                "unit": "kWh",
                "timestamp": datetime.now(timezone.utc).isoformat(),
                "metadata": {"sequence": index, "scenario": "fresh-simulator-reading"}
            }
            response = await client.post(f"{INTEGRATION_URL}/integration/simulator/publish", json=reading)
            print(response.status_code, response.text)
            await asyncio.sleep(3)

if __name__ == "__main__":
    asyncio.run(main())
