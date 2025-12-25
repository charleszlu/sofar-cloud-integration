# SofarCloud API Integration

A Python client library for interfacing with the SofarCloud API to query battery and solar information and control inverter configurations.

## Features

- ✅ **Authentication**: Secure token-based authentication with automatic token management
- ✅ **Device Management**: List and filter devices (inverters, batteries, loggers)
- ✅ **Real-Time Data**: Query real-time solar, battery, and inverter data
- ✅ **Statistics**: Retrieve energy statistics (generation, consumption, grid import/export)
- ✅ **Alarms**: Monitor device alarms and system health
- ✅ **Rate Limiting**: Automatic rate limiting (3 requests/second)
- ✅ **Error Handling**: Comprehensive exception handling
- ✅ **Type Safety**: Full type hints for better IDE support

## Installation

```bash
# Clone the repository
git clone https://github.com/yourusername/sofar-cloud-integration.git
cd sofar-cloud-integration

# Install dependencies
pip install requests

# Or install in development mode
pip install -e .
```

## Quick Start

```python
from sofar_cloud import SofarCloudClient, AccountType

# Initialize client
client = SofarCloudClient(
    app_id="your_app_id",
    app_secret="your_app_secret"
)

# Authenticate
client.authenticate(
    account_name="your_email@example.com",
    password="your_password",
    account_type=AccountType.EMAIL
)

# Get devices
devices = client.get_devices()
print(f"Found {devices['total']} devices")

# Get real-time data
device_sn = devices['devices'][0].device_sn
realtime_data = client.get_device_realtime_data(device_sn)

# Print current readings
for field in realtime_data.field_list:
    print(f"{field.name}: {field.value} {field.unit}")

# Close session
client.close()
```

## Usage Examples

### Context Manager (Recommended)

```python
from sofar_cloud import SofarCloudClient, AccountType

with SofarCloudClient(app_id="...", app_secret="...") as client:
    client.authenticate("email@example.com", "password", AccountType.EMAIL)
    
    # Your code here
    devices = client.get_devices()
```

### Get Energy Statistics

```python
from sofar_cloud import TimeType

# Get daily statistics for current month
statistics = client.get_device_statistics(
    device_sn="YOUR_DEVICE_SN",
    time_type=TimeType.DAILY,
    start_time="2025-01",
    end_time="2025-01",
    params=[
        "generationEnergy",    # Solar generation (kWh)
        "consumptionEnergy",   # Home consumption (kWh)
        "sellingEnergy",       # Grid export (kWh)
        "purchaseEnergy",      # Grid import (kWh)
        "chargeEnergy",        # Battery charge (kWh)
        "dischargeEnergy",     # Battery discharge (kWh)
    ]
)

for stat in statistics:
    print(f"\n{stat.param_name}:")
    for value in stat.value_list:
        print(f"  {value.date_time}: {value.value} kWh")
```

### Monitor Device Alarms

```python
from datetime import datetime, timedelta

# Get alarms from last 7 days
end_time = int(datetime.now().timestamp())
start_time = int((datetime.now() - timedelta(days=7)).timestamp())

alarms = client.get_device_alarms(
    device_sn="YOUR_DEVICE_SN",
    start_timestamp=start_time,
    end_timestamp=end_time
)

for alarm in alarms['alarms']:
    if alarm.is_active:
        print(f"ACTIVE ALARM: {alarm.alarm_code} - Level: {alarm.alarm_level}")
```

### Filter Devices by Type

```python
from sofar_cloud import DeviceType

# Get only inverters
inverters = client.get_devices(device_type=DeviceType.INVERTER)

# Get only batteries
batteries = client.get_devices(device_type=DeviceType.BATTERY)
```

## API Reference

### SofarCloudClient

Main client class for API interactions.

#### Constructor

```python
SofarCloudClient(
    app_id: str,
    app_secret: str,
    base_url: str = "https://eu.sofarcloud.com/api/openapi",
    auto_retry: bool = True
)
```

#### Methods

- `authenticate(account_name, password, account_type)` - Authenticate with API
- `get_interfaces()` - Get list of accessible API endpoints
- `get_devices(device_sn, device_type, page, page_size)` - List devices
- `get_device_realtime_data(device_sn)` - Get real-time device data
- `get_device_statistics(device_sn, time_type, start_time, end_time, params)` - Get statistics
- `get_device_alarms(device_sn, start_timestamp, end_timestamp, page, page_size)` - Get alarms

### Enums

#### DeviceType
- `INVERTER = 1`
- `LOGGER = 2`
- `BATTERY = 4`
- `CH1000 = 27`

#### DeviceState
- `ONLINE = 1`
- `ALARM = 2`
- `OFFLINE = 3`

#### TimeType
- `DAILY = 1` - Daily statistics within 30 days
- `MONTHLY = 2` - Monthly statistics within 12 months
- `YEARLY = 3` - Yearly statistics

#### AccountType
- `USERNAME = 1`
- `MOBILE = 2`
- `EMAIL = 3`

### Models

#### Device
- `device_sn: str` - Device serial number
- `device_type: DeviceType` - Device type
- `device_state: DeviceState` - Current state
- `timezone: str` - Device timezone
- `station_id: int` - Associated station ID
- `power: str` - Rated power in kW

#### DeviceRealTimeData
- `device_sn: str` - Device serial number
- `update_time: int` - Last update timestamp
- `power: str` - Rated power
- `field_list: List[DeviceField]` - List of current readings
- `get_field_value(key)` - Get specific field value by key

#### DeviceAlarm
- `trigger_time: int` - When alarm was triggered
- `resolve_time: int` - When alarm was resolved (0 if active)
- `status: AlarmStatus` - Current status
- `alarm_code: str` - Alarm code
- `alarm_level: AlarmLevel` - Severity level
- `is_active: bool` - Whether alarm is currently active

### Exceptions

All exceptions inherit from `SofarCloudError`:

- `AuthenticationError` - Authentication failures
- `DeviceNotFoundError` - Device doesn't exist
- `DeviceOfflineError` - Device is offline
- `RateLimitError` - Rate limit exceeded
- `ValidationError` - Request validation failed

## Configuration

### Environment Variables

For security, use environment variables for credentials:

```bash
export SOFAR_APP_ID="your_app_id"
export SOFAR_APP_SECRET="your_app_secret"
export SOFAR_ACCOUNT="your_email@example.com"
export SOFAR_PASSWORD="your_password"
```

Then in your code:

```python
import os

client = SofarCloudClient(
    app_id=os.getenv("SOFAR_APP_ID"),
    app_secret=os.getenv("SOFAR_APP_SECRET")
)
```

### Rate Limiting

The API has a rate limit of **3 requests per second**. The client automatically handles this with built-in rate limiting.

For accounts with more than 200 devices, consider using SofarCloud's data push mechanism instead of polling. Contact SofarCloud for details.

### Token Management

- **Access Token**: Valid for 30 days
- **Refresh Token**: Valid for 60 days

Tokens are automatically managed by the client. Call `authenticate()` when tokens expire.

## API Documentation

This client implements the **SofarCloud OPEN API 2.0 V2.0.3** specification.

### Available Endpoints

- `POST /account/v2/token` - Get access token
- `POST /account/v2/interface` - List accessible interfaces
- `POST /device/v2/page` - List devices
- `POST /device/v2/realTime` - Get real-time data
- `POST /device/v2/statistics` - Get statistics
- `POST /device/v2/alarm` - Get alarms

### Server Regions

- **EU**: `https://eu.sofarcloud.com/api/openapi` (default)

For other regions, contact SofarCloud support.

## Examples

See the [`examples/`](examples/) directory for complete examples:

- [`basic_usage.py`](examples/basic_usage.py) - Comprehensive demonstration of all features

Run the example:

```bash
python examples/basic_usage.py
```

## Development

### Project Structure

```
sofar-cloud-integration/
├── sofar_cloud/
│   ├── __init__.py         # Package exports
│   ├── client.py           # Main API client
│   ├── exceptions.py       # Custom exceptions
│   └── models/
│       └── __init__.py     # Data models and enums
├── examples/
│   └── basic_usage.py      # Usage examples
├── tests/                  # Unit tests (TODO)
├── api_doc/                # API documentation
├── pyproject.toml          # Project configuration
└── README.md               # This file
```

### Running Tests

```bash
pytest tests/
```

### Code Quality

```bash
# Linting
ruff check .

# Type checking
mypy sofar_cloud/

# Formatting
ruff format .
```

## Requirements

- Python 3.9+
- requests >= 2.31.0

## Obtaining API Credentials

To use this library, you need:

1. **APP ID** - Contact SofarCloud support
2. **APP Secret** - Contact SofarCloud support
3. **Account credentials** - Your SofarCloud account email/username and password

Visit [SofarCloud](https://www.sofarcloud.com/) for more information.

## Limitations

- Rate limit: 3 requests per second
- Alarm history: Maximum 7 days range per query
- Device list page size: Maximum 100 devices per page
- Statistics: Limited to specific time ranges based on `TimeType`

## Contributing

Contributions are welcome! Please:

1. Fork the repository
2. Create a feature branch
3. Make your changes with tests
4. Submit a pull request

## License

MIT License - see [LICENSE](LICENSE) file for details.

## Disclaimer

This is an unofficial client library for the SofarCloud API. It is not affiliated with or endorsed by Sofar Solar.

## Support

For API-related questions, contact SofarCloud support.

For library issues, please open an issue on GitHub.

## Changelog

### Version 0.1.0 (2025-12-25)

- Initial release
- Authentication support
- Device listing and filtering
- Real-time data queries
- Energy statistics
- Alarm monitoring
- Automatic rate limiting
- Comprehensive error handling
