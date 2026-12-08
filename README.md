# SofarCloud Python Client

Typed synchronous Python client for the SofarCloud Open API using httpx and Pydantic.

## OpenAPI Contract Notes

- Source of truth: [custom_components/sofarcloud/openapi/sofarcloud.openapi.yaml](custom_components/sofarcloud/openapi/sofarcloud.openapi.yaml)
- The current OpenAPI spec does not document any refresh-token renewal endpoint.
- This client stores refreshToken for metadata and future compatibility, but renewal is credential-based re-authentication via POST /account/v2/token.

## Required SofarCloud API Permissions

Contact Sofar to obtain your App ID and App Secret and to have the following
interfaces granted to your application account for use with the Home Assistant
integration:

| API interface | Method | When it is used |
|---------------|--------|-----------------|
| `/account/v2/token` | POST | Always; authenticates and obtains an access token |
| `/device/v2/page` | POST | Always; discovers devices during setup and refreshes |
| `/device/v2/realTime` | POST | Always; polls inverter telemetry |
| `/device/v2/alarm` | POST | Always; polls inverter alarms |
| `/deviceCmd/v2/powerOnOrOff/set` | POST | When remote power control is enabled |
| `/deviceCmd/v2/energyStorage/set` | POST | When work mode is set (work-mode controls or the `sofarcloud.set_work_mode` service) |
| `/deviceCmd/v2/energyStorage/read` | POST | When work-mode controls are enabled; reads the current mode |
| `/deviceCmd/v2/energyStorage/read/result` | GET | When work-mode controls are enabled; retrieves the asynchronous read result |

The integration does not call `/account/v2/interface` to inspect permissions.

The other supplied interfaces are not currently called by the Home Assistant
integration and do not need to be granted for it: `/deviceCmd/v2/powerControl/set`,
`/station/v2/create`, `/station/v2/page`, `/station/v2/edit`,
`/station/v2/realTime`, `/station/v2/history`, `/station/v2/device/page`,
`/device/v2/tree`, and `/device/v2/statistics`.

## Installation

Development targets Python 3.14.2, matching Home Assistant 2026.12 (Python 3.14.2+).
The HACS minimum is Home Assistant 2025.1, whose Pydantic constraint permits version 2.
Upgrading the development environment does not upgrade the Python
interpreter inside Home Assistant.

Install in editable mode with [uv](https://docs.astral.sh/uv/):

```bash
uv sync --locked --extra dev
source .venv/bin/activate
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

To test work-mode reading, authorize with a bearer token in Swagger UI:

1. Use **Device Command → Dispatch hybrid inverter energy work mode read** with the
   device serial number and copy `data.requestId` from the response.
2. Use **Get hybrid inverter energy work mode read result**, entering that request ID
   in the query parameter.

These read endpoints are not in the bundled vendor documentation. The Swagger result
example is based on an observed timing-mode response; other modes are not yet confirmed.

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

## Inverter Work Mode Control

SofarCloud supports setting the hybrid inverter energy-storage work mode via the documented
`POST /deviceCmd/v2/energyStorage/set` API endpoint.

### Enabling controls

Controls are **disabled by default**. To enable them:

1. Go to **Settings → Devices & Services → SofarCloud → Configure**.
2. Enable **Enable control entities**.
3. Tick **I understand and accept the risk of remote inverter control**.
4. Restart or reload the integration.

### Supported work modes

| Value | Label | Params required |
|-------|-------|-----------------|
| 0 | Self-consumption | No |
| 1 | Time of use | Yes (`timeOfUse` rule array) |
| 2 | Timing | Yes (`timing` rule array) |
| 3 | Passive | Yes (`passive` object) |
| 4 | Peak shaving | Yes (`peakShaving` object) |
| 5 | Off-grid | Yes (`offGrid` object) |
| 6 | Generator | Yes (`generator` object) |

Feed-in priority is **not** offered — it is not documented in the SofarCloud API.

### Select entity

When controls are enabled a **Work Mode** select entity is created per inverter
(`select.sofarcloud_<device>_work_mode`). Selecting a mode sends a command immediately,
using the parameter fields for modes that need them. You can also use the
`sofarcloud.set_work_mode` service.

### Service: `sofarcloud.set_work_mode`

```yaml
service: sofarcloud.set_work_mode
data:
  device_id: "<HA device ID>"   # or device_sn: "SN123456"
  mode: "Self-consumption"       # mode name or integer 0-6
  acknowledge_risk: true         # required if controls are not yet enabled globally
```

#### Self-consumption (mode 0)

```yaml
service: sofarcloud.set_work_mode
data:
  device_sn: SN123456
  mode: 0
  acknowledge_risk: true
```

#### Time of use (mode 1)

```yaml
service: sofarcloud.set_work_mode
data:
  device_sn: SN123456
  mode: 1
  params:
    timeOfUse:
      - ruleNo: 0
        enable: 1
        startTime: "00:00"
        endTime: "10:00"
        stopSoc: 30
        chargePower: 1000
        ruleStartDate: "01-01"
        ruleEndDate: "12-31"
        weekDay: [1, 2, 3, 4, 5, 6, 7]
```

#### Timing (mode 2)

```yaml
service: sofarcloud.set_work_mode
data:
  device_sn: SN123456
  mode: 2
  params:
    timing:
      - ruleNo: 0
        chargeEnable: 1
        disChargeEnable: 0
        chargeStartTime: "06:00"
        chargeEndTime: "10:00"
        dischargeStartTime: "18:00"
        dischargeEndTime: "22:00"
        chargePower: 2000
        dischargePower: 1500
```

#### Passive (mode 3)

```yaml
service: sofarcloud.set_work_mode
data:
  device_sn: SN123456
  mode: 3
  params:
    passive:
      type: 1        # 1=charge, 2=discharge, 3=idle
      chargePower: 500
```

#### Peak shaving (mode 4)

```yaml
service: sofarcloud.set_work_mode
data:
  device_sn: SN123456
  mode: 4
  params:
    peakShaving:
      purchasePowerLimit: 5000
```

#### Off-grid (mode 5)

```yaml
service: sofarcloud.set_work_mode
data:
  device_sn: SN123456
  mode: 5
  params:
    offGrid:
      chargeSource: 0    # 0=grid, 1=generator
      generatorMaxPower: 10
      gridMaxPower: 20
```

#### Generator (mode 6)

```yaml
service: sofarcloud.set_work_mode
data:
  device_sn: SN123456
  mode: 6
  params:
    generator:
      maxPower: 10
```

### requestId and asynchronous execution

The SofarCloud API returns a `requestId` immediately. The physical inverter change may
happen asynchronously. The integration fires a `sofarcloud_work_mode_command_sent` event
when the command is accepted, containing `device_sn`, `mode`, `mode_label`, `request_id`,
and `trace_id`. No secrets are included in the event.

If you supply `callback_url`, SofarCloud will POST the command result to that URL when the
inverter responds.

### Reading the current work mode

With work-mode controls enabled, the integration dispatches a read and retrieves its
result at startup and on the configured refresh interval. Both read endpoints require
SofarCloud permissions. A failed or incomplete result is retried on the next refresh
up to three times before a new read is dispatched; other telemetry continues to update.

After a select command is accepted, the Work Mode select shows the requested mode with
`mode_state_source: pending`; this does not confirm the inverter applied it. The next
successful read dispatched after the command replaces it with the device's reported mode,
even if that differs. Earlier in-flight reads and failed reads leave the selection pending
until a fresh read succeeds. No extra refresh is requested. Pending state is not persisted
across integration restarts.

Otherwise, `mode_state_source` is `device`, `stale` after a read failure, or `unknown`
before the first successful read. `last_read_mode`, `mode_last_read_time`, `mode_read_error`,
and `read_params` describe the last observation; `last_commanded_mode` records the last
select command separately.

Parameter fields show the read configuration for the current mode when no local draft
exists. Existing or edited drafts take precedence and are retained across restarts;
`params_source` indicates `device` or `draft` for the current mode. Reading settings
does not send a command or overwrite a draft. The read response has only been observed
for timing mode, so other modes may need additional support.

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
