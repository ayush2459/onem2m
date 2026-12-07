# FlowSense oneM2M Integration Service

Standalone integration layer between Eclipse OM2M and FlowSense.

## Status

Initial scaffold. The service contains an OM2M HTTP client boundary, a normalized telemetry model, a simulator, and tests. A complete live OM2M end-to-end run requires a reachable OM2M instance and its agreed CSE/resource configuration.

## Architecture

`FlowSense simulator -> Eclipse OM2M -> this integration service -> FlowSense backend`

The service also exposes an outbound command endpoint for the reverse direction. The simulator offers a local command receiver so bidirectional behaviour can be tested without physical devices.

## Quick start

Python 3.11+

```bash
python -m venv .venv
# Windows: .venv\\Scripts\\activate
# macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt
copy .env.example .env   # Windows
# cp .env.example .env   # macOS/Linux
uvicorn app.main:app --reload
```

Open http://127.0.0.1:8000/docs.

## Local simulator test

Start the simulator in a second terminal:

```bash
python -m simulator.run
```

Use `POST /integration/simulator/publish` to create a fresh reading. In simulator mode, the service stores it in its in-memory test queue. Use `GET /integration/readings/latest` to inspect the normalized reading and `POST /integration/commands` to send a command to the simulator's local receiver.

This validates the adapter contracts and two-way application flow locally; it does **not** prove interoperability with Eclipse OM2M.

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

See `docs/architecture.md` and `docs/om2m-setup.md`.

## Tests

```bash
pytest -q
```

The tests use a mock OM2M transport and local simulator; no external middleware is required.
