# Architecture

The standalone service sits between Eclipse OM2M and the existing FlowSense backend.

## Inbound telemetry
1. The FlowSense simulator publishes a fresh measurement into the OM2M telemetry container.
2. The service reads the container through the OM2M HTTP interface.
3. The adapter decodes the oneM2M content instance and validates the normalized telemetry model.
4. FlowSense's existing backend can consume the normalized data via a service/API boundary.

## Outbound commands
1. FlowSense submits a command to this service.
2. The service creates a content instance in the configured OM2M command container.
3. A simulator/device-side consumer can observe that resource and execute the supported operation.
4. The receiver should publish command status/result into a response/status resource when that contract is agreed.

## Important boundary
This first scaffold includes a local simulator transport and an OM2M HTTP client. It does not assume an unconfirmed resource tree, notification callback, or command vocabulary. Confirm those with the middleware owner before production integration.
