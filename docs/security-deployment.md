# Security deployment runbook

## Device credentials

Provision a device-specific random key from the repository root:

```powershell
.\.venv\Scripts\python.exe -m app.device_admin create sim-meter-01
```

Copy the one-time displayed value into `.env` as `SIMULATOR_DEVICE_KEY`, then start/restart the simulator. For rotation, run `rotate`, update the simulator secret and restart it, verify telemetry and polling, then run `revoke` to invalidate all older keys for that device. Only SHA-256 hashes of high-entropy random keys are stored in SQLite.

## Delivery and idempotency

The integration service stores command payloads and status in `state/flowsense.sqlite3` using SQLite WAL. In OM2M mode, unacknowledged CIN commands are redelivered after service restart. The simulator stores completed request IDs and their outcomes in `state/simulator.sqlite3`, so a redelivered command reuses its previous result rather than executing twice. This is at-least-once delivery with idempotent simulator behavior, not exactly-once delivery across arbitrary hardware/network failures.

## Run tests and services

```powershell
.\.venv\Scripts\python.exe -m pytest -q
.\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

In another terminal run `python -m simulator.run`. Test `ping` and `set_reporting_interval` using `POST /integration/commands`, then check `GET /integration/commands/{request_id}`. Restart the API with an unacknowledged command to validate redelivery.

## Audit

HTTP audit records include request ID, method, path, status and duration. Application events are stored in the SQLite `audit_events` table. Credentials, authorization headers and telemetry payload values are not written to HTTP logs.

## Caddy certificate and credential handling

Keep Caddy `/data` private and excluded from Git: it contains the local CA private key. The exported `security/certs/caddy-root.crt` is public trust material only. Rotate the Basic Auth password; create a fresh bcrypt hash with `docker run --rm -it caddy:2 caddy hash-password`, update the Caddyfile hash and restart Caddy. `tls internal` is for local development/test; use managed certificates and secrets in production. Restrict Windows ACLs on `.env`, `security/caddy/data`, and state databases.

## Docker network isolation (staged; preserve volumes)

Current Caddy upstream is `host.docker.internal:8080`, and OM2M publishes host port 8080. First connect the existing containers to a user-defined network without changing their storage:

```powershell
docker network create flowsense-om2m-private
docker network connect flowsense-om2m-private om2m-incse
docker network connect flowsense-om2m-private flowsense-om2m-https
```

After verifying container DNS/connectivity, change Caddy upstream to `om2m-incse:8080`, restart Caddy, then validate HTTPS plus telemetry and command/ack round trips. Only then recreate OM2M without publishing port 8080, reusing the exact two existing named volumes and original image entrypoint/command. Keep the old container stopped and renamed for rollback. Recreate Caddy with host binding `127.0.0.1:8443:8443`. Do not remove the OM2M volumes. The script intentionally does not recreate containers or alter Docker networking automatically.
