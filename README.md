# SofarCloud Python Client

Typed synchronous Python client for the SofarCloud Open API using httpx and Pydantic.

## OpenAPI Contract Notes

- Source of truth: [custom_components/sofarcloud/openapi/sofarcloud.openapi.yaml](custom_components/sofarcloud/openapi/sofarcloud.openapi.yaml)
- Token acquisition endpoint: POST /account/v2/token (operationId: getToken)
- The API returns token and refreshToken in the token response.
- The current OpenAPI spec does not document any refresh-token renewal endpoint.
- This client stores refreshToken for metadata and future compatibility, but renewal is credential-based re-authentication via POST /account/v2/token.

## Installation

Install in editable mode:

```bash
python -m venv .venv
source .venv/bin/activate
pip install -e .[dev]
```

## Basic Usage

### Environment Variables Example

```bash
export SOFARCLOUD_APP_ID="your_app_id"
export SOFARCLOUD_APP_SECRET="your_app_secret"
export SOFARCLOUD_ACCOUNT_NAME="your_email_or_mobile_or_username"
export SOFARCLOUD_ACCOUNT_TYPE="3"
export SOFARCLOUD_PASSWORD="your_password"
```

### Authenticate

```python
import os
from custom_components.sofarcloud import SofarCloudClient

client = SofarCloudClient(
	app_id=os.environ["SOFARCLOUD_APP_ID"],
	app_secret=os.environ["SOFARCLOUD_APP_SECRET"],
	account_name=os.environ["SOFARCLOUD_ACCOUNT_NAME"],
	account_type=int(os.environ["SOFARCLOUD_ACCOUNT_TYPE"]),
	password=os.environ["SOFARCLOUD_PASSWORD"],
)

token_data = client.authenticate()
print("token_present=", bool(token_data.token))
print("refresh_token_present=", bool(token_data.refreshToken))
```

### List Devices

```python
devices = client.list_devices(page=1, page_size=20)
for row in devices.rows:
	print(row.deviceSn, row.deviceName)

for row in client.iter_devices(page_size=20):
	print(row.get("deviceSn"))
```

### List Stations

```python
stations = client.list_stations(page=1, page_size=20)
for row in stations.rows:
	print(row.id, row.stationName)

for row in client.iter_stations(page_size=20):
	print(row.get("id"), row.get("stationName"))
```

## Authentication Lifecycle

- Access token validity is treated as 30 days.
- refreshToken validity is treated as 60 days for metadata tracking.
- Before protected requests, the client checks token age and performs proactive re-authentication before expiry.
- Default proactive renewal margin is 24 hours (configurable via proactive_renewal_margin_seconds).
- On auth failure from a protected endpoint, the client re-authenticates once and retries once.
- refresh_by_refresh_token() intentionally raises NotImplementedError until the vendor documents a refresh endpoint in OpenAPI.

## Rate Limit

SofarCloud documentation states 3 requests per second. This client enforces a client-side limiter of 3 RPS by default.

## Running Tests

Run unit tests:

```bash
pytest -m "not integration"
```

Run integration tests safely (requires credentials):

```bash
pytest -m integration -s
```

Integration tests are skipped automatically unless all required variables are set:

- SOFARCLOUD_APP_ID
- SOFARCLOUD_APP_SECRET
- SOFARCLOUD_ACCOUNT_NAME
- SOFARCLOUD_ACCOUNT_TYPE
- SOFARCLOUD_PASSWORD

## OpenAPI Reference

The package keeps the source OpenAPI document in [custom_components/sofarcloud/openapi/sofarcloud.openapi.yaml](custom_components/sofarcloud/openapi/sofarcloud.openapi.yaml). Use that file as the contract reference for the client and Home Assistant integration.

## Local Swagger UI

Run a local Swagger UI server against the package-local OpenAPI document:

```bash
python -m scripts.run_swagger_ui
```

Then open:

```text
http://127.0.0.1:8765
```

Optional flags:

- `--host 0.0.0.0` to expose on your LAN/dev container
- `--port 8080` to change port
- `--spec custom_components/sofarcloud/openapi/sofarcloud.openapi.yaml` to point to a different spec file

## Lifetime Energy Sensors

SofarCloud exposes several `Today` energy counters (for example `inv$generationToday`,
`inv$purchaseToday`, `inv$sellingToday`, `inv$chargeToday`, `inv$dischargeToday`,
`inv$loadTody`) that reset daily. These source values are not safe to use directly as
`total_increasing` sensors in Home Assistant Energy Dashboard.

The integration now creates synthetic lifetime total sensors from those daily-reset fields.

- Synthetic lifetime sensors:
	- `device_class: energy`
	- `state_class: total_increasing`
	- unit: `kWh`
	- compact attributes (source field/value/availability + warning only) to keep recorder data small
- Raw daily sensors remain available, but are not marked as monotonic lifetime meters.

How the accumulator behaves:

- Persists totals across Home Assistant restarts via `Store`
- Ignores missing/unknown/unavailable/non-numeric/negative source values
- Detects daily reset and adds the new post-reset value without decreasing totals
- Ignores small same-day negative corrections/noise
- Skips suspicious large same-day drops to avoid corrupting totals
- By default does not backfill the first partial daily sample (`enable_initial_daily_energy_backfill=false`)

Options:

- `enable_lifetime_energy_sensors` (default: `true`)
- `enable_initial_daily_energy_backfill` (default: `false`)
- `energy_correction_tolerance_kwh` (default: `0.02`)
- `energy_reset_near_zero_threshold_kwh` (default: `0.05`)
- `lifetime_energy_sensor_fields` (multi-select list of daily reset source fields)

Limitation:

- If the integration is offline across a day boundary and no API endpoint later reports the
	missed energy, that interval cannot be reconstructed exactly.

	## Home Assistant Custom Integration (HACS)

	This repository includes a HACS-compatible custom integration at [custom_components/sofarcloud](custom_components/sofarcloud).

	### Install With HACS

	1. Add this repository as a custom repository in HACS (category: Integration).
	2. Install SofarCloud from HACS.
	3. Restart Home Assistant.
	4. Go to Settings -> Devices & Services -> Add Integration.
	5. Search for SofarCloud and complete the UI config flow.

	### Manual Installation

	1. Copy [custom_components/sofarcloud](custom_components/sofarcloud) into your Home Assistant config directory under custom_components.
	2. Restart Home Assistant.
	3. Add the SofarCloud integration from the UI.

	### Required Credentials

	Enter these in the Home Assistant config flow:

	- appId
	- appSecret
	- accountName
	- accountType (1 username, 2 mobile, 3 email)
	- password
	- base URL (default: https://eu.sofarcloud.com/api/openapi)

	No configuration.yaml setup is required.

	### Token Lifecycle In Home Assistant

	- Uses the existing SofarCloud Python client.
	- The API returns token and refreshToken.
	- The OpenAPI spec does not document a refresh-token renewal endpoint.
	- The integration does not invent or call a refresh endpoint.
	- The client stores refreshToken as metadata and performs credential-based re-authentication before access token expiry and on one auth failure retry path.

	### Discovery And Entities

	- Discovers devices via documented device list API.
	- Filters to inverter devices (deviceType=1) in the first version.
	- Creates read-only telemetry sensors, availability binary sensors, alarm status sensors, and alarm event entities.
	- Unknown field keys can be optionally enabled via integration options.

	### Alarm Handling

	- Historic alarms are backfilled on startup within a configurable lookback window.
	- Live alarm polling reuses a shorter sliding window so recovered alarms and updates are not missed.
	- Active alarms are exposed through a binary sensor, an alarm count sensor, and an event entity per inverter.
	- Alarm codes remain tolerant strings; unknown codes are preserved and do not break entity setup.
	- Optional persistent notifications can be enabled from the options flow for selected alarm levels.

	### Polling And Rate Limit

	- Uses DataUpdateCoordinator.
	- Default scan interval is 5 minutes (configurable in options flow).
	- Uses shared coordinated polling, not one API call per entity.
	- Underlying client enforces the documented 3 requests/second limit.

	### Controls And Safety

	- Control entities are disabled by default.
	- enable_control_entities option defaults to false.
	- Unsafe inverter command endpoints are intentionally not exposed in the first version.
	- Treat inverter control actions as high risk; validate thoroughly before enabling any control entity implementation.

	### Control entities

	- Controls are disabled by default.
	- The first supported control is remote inverter power on/off.
	- Enabling it allows Home Assistant to send real commands to the inverter.
	- Command success may be asynchronous; the API may return a requestId before the physical inverter state changes.
	- Use at your own risk.

	### Troubleshooting

	- invalid_auth: check appSecret/password/accountType.
	- cannot_connect: verify base URL and network reachability.
	- rate_limited: reduce poll frequency or wait and retry.
	- unknown: inspect Home Assistant logs for sanitized error context and trace IDs.
