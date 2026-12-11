# FlowSense oneM2M Integration Service

Standalone integration layer between Eclipse OM2M and FlowSense.

## Status

The service contains an OM2M HTTP client boundary, a normalized telemetry model, a local simulator, and a command round-trip workflow. A complete live OM2M end-to-end run still requires a reachable OM2M instance and its agreed CSE/resource configuration.

## Architecture

Telemetry direction:

`FlowSense simulator -> Eclipse OM2M -> this integration service -> FlowSense backend`

Command direction:

`FlowSense backend -> this integration service -> simulator (local polling receiver)`

The local simulator mode tests the command queue, device polling, execution result, and acknowledgement without physical devices.

## Quick start

Python 3.11+

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m uvicorn app.main:app --reload
```

Open http://127.0.0.1:8000/docs.

## Local simulator test

In a second PowerShell terminal:

```powershell
cd onem2m
.\.venv\Scripts\python.exe -m simulator.run
```

The simulator publishes fresh telemetry every 3 seconds and polls for device commands every second. It currently supports:
- `set_reporting_interval` with an integer `seconds` parameter from 1 to 3600.
- `ping`, which returns an online status.
- Unknown or invalid commands are acknowledged as failed.

### Test a command round trip

Send this request to `POST /integration/commands`:

```json
{
  "device_id": "sim-meter-01",
  "command": "set_reporting_interval",
  "parameters": {"seconds": 10},
  "request_id": "manual-command-001"
}
```

The simulator should print a command execution and acknowledgement line. Then query:

`GET /integration/commands/manual-command-001`

The status should become `succeeded`, with the applied reporting interval in the result. If the simulator process is not running, the command remains `pending`.

This validates the local two-way application flow; it does **not** prove interoperability with Eclipse OM2M. The in-memory queue is intended for development and is not durable across service restarts.

## Eclipse OM2M configuration

Set `ONEM2M_MODE=om2m` and configure:
- `ONEM2M_BASE_URL`: OM2M HTTP endpoint.
- `ONEM2M_ORIGINATOR`: registered AE/originator identity.
- `ONEM2M_CSE_BASE`: CSE base resource path.
- `ONEM2M_TELEMETRY_CONTAINER`: container that receives simulator telemetry.
- `ONEM2M_COMMAND_CONTAINER`: container used for outbound commands.
- `ONEM2M_CONTENT_TYPE`: content format configured by the OM2M deployment.

Resource paths, authentication headers, and payload format vary by OM2M version and deployment. Confirm them with the middleware owner before enabling live mode. Never put credentials in source control.

## API overview

- `GET /health`
- `GET /integration/status`
- `POST /integration/simulator/publish`
- `GET /integration/readings/latest`
- `POST /integration/commands`
- `GET /integration/simulator/commands?device_id=sim-meter-01`
- `POST /integration/simulator/commands/ack`
- `GET /integration/commands/{request_id}`

## Tests

```powershell
.\.venv\Scripts\python.exe -m pytest -q
```

The tests use a mock OM2M transport and local simulator; no external middleware is required.


## Security hardening

See [docs/security-deployment.md](docs/security-deployment.md). Provision a device key before starting the simulator. Do not commit `.env`, state databases, Caddy `/data`, or private keys.
