# Eclipse OM2M setup checklist

Before switching `ONEM2M_MODE=om2m`, obtain these deployment-specific details:

- OM2M base URL and reachable port.
- CSE base path and CSE identifier.
- Registered AE/originator identity for FlowSense.
- Telemetry and command container resource names.
- Authentication and access-control rules.
- HTTP binding and exact request/response examples.
- oneM2M release and OM2M build/version.
- Whether commands are accepted in a dedicated container and how acknowledgements are represented.
- Whether subscriptions/notifications are required for the final design.

## Current client assumptions

The initial HTTP client uses an `m2m:cin` content-instance envelope and `X-M2M-Origin` originator header. OM2M deployments can differ in paths, headers, content negotiation and payload conventions. Treat these as integration defaults to verify against the target environment, not universal guarantees.

## Manual connectivity check

After configuration, check `GET /integration/status`, then publish a test content instance through the simulator endpoint and inspect the OM2M resource using the deployment's approved client/API. Then verify the service can retrieve the content instance and submit a command resource.
