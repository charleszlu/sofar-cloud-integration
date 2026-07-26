# Quick Start Guide

Get started with the SofarCloud API client in 5 minutes.

## 1. Installation

```bash
# Install the package
pip install requests

# Or install from source
git clone https://github.com/yourusername/sofar-cloud-integration.git
cd sofar-cloud-integration
pip install -e .
```

## 2. Get API Credentials

Contact SofarCloud support to obtain:
- **APP ID**
- **APP Secret**

You'll also need your SofarCloud account credentials:
- **Email/Username**
- **Password**

## 3. Set Up Environment Variables (Recommended)

```bash
export SOFAR_APP_ID="your_app_id"
export SOFAR_APP_SECRET="your_app_secret"
export SOFAR_ACCOUNT="your_email@example.com"
export SOFAR_PASSWORD="your_password"
```

## 4. Basic Usage

### Connect and Authenticate

```python
import os
from custom_components.sofarcloud.client import SofarCloudClient
from custom_components.sofarcloud.enums import AccountType

# Initialize client
client = SofarCloudClient(
    app_id=os.getenv("SOFAR_APP_ID"),
    app_secret=os.getenv("SOFAR_APP_SECRET")
)

# Authenticate
client.authenticate(
    account_name=os.getenv("SOFAR_ACCOUNT"),
    password=os.getenv("SOFAR_PASSWORD"),
    account_type=AccountType.EMAIL
)
```

### Get Your Devices

```python
# List all devices
result = client.get_devices()

print(f"Found {result['total']} devices")
for device in result['devices']:
    print(f"  - {device.device_sn} ({device.device_type.name})")

# Get first device serial number
device_sn = result['devices'][0].device_sn
```

### Query Real-Time Data

```python
# Get current readings
data = client.get_device_realtime_data(device_sn)

print(f"\nCurrent readings for {device_sn}:")
for field in data.field_list:
    print(f"  {field.name}: {field.value} {field.unit}")

# Get specific values
pv_power = data.get_field_value("pv_power")
battery_soc = data.get_field_value("battery_soc")
print(f"\nPV Power: {pv_power}W")
print(f"Battery SOC: {battery_soc}%")
```

### Get Energy Statistics

```python
from custom_components.sofarcloud.core.enums import TimeType
from datetime import datetime

# Get this month's daily statistics
now = datetime.now()
stats = client.get_device_statistics(
    device_sn=device_sn,
    time_type=TimeType.DAILY,
    start_time=now.strftime("%Y-%m"),
    end_time=now.strftime("%Y-%m"),
    params=[
        "generationEnergy",    # Solar generation
        "consumptionEnergy",   # Home consumption
        "sellingEnergy",       # Grid export
        "chargeEnergy",        # Battery charge
    ]
)

# Print statistics
for stat in stats:
    print(f"\n{stat.param_name}:")
    for value in stat.value_list[-7:]:  # Last 7 days
        print(f"  {value.date_time}: {value.value} kWh")
```

### Check for Alarms

```python
from datetime import timedelta

# Get alarms from last 7 days
end_time = int(datetime.now().timestamp())
start_time = int((datetime.now() - timedelta(days=7)).timestamp())

alarms = client.get_device_alarms(
    device_sn=device_sn,
    start_timestamp=start_time,
    end_timestamp=end_time
)

# Check for active alarms
active_alarms = [a for a in alarms.rows if a.status == 0]
if active_alarms:
    print(f"\n⚠️  {len(active_alarms)} active alarms:")
    for alarm in active_alarms:
        print(f"  - {alarm.alarmCode} ({alarm.alarm_code_label})")
        if alarm.alarmFaultNum:
            print(f"    Fault number: {alarm.alarmFaultNum}")
        if alarm.alarm_solution:
            print(f"    Solution: {alarm.alarm_solution}")
else:
    print("\n✅ No active alarms")
```

Known alarm codes are enriched from the OpenAPI metadata, but SofarCloud may still return future or undocumented alarm codes as plain strings. The client preserves those values and falls back safely when a code is unknown.

### Clean Up

```python
# Always close the client when done
client.close()

# Or use context manager (recommended)
with SofarCloudClient(app_id, app_secret) as client:
    client.authenticate(account, password, AccountType.EMAIL)
    # Your code here...
```

## 5. Run Examples

### Basic Usage Example

```bash
python examples/basic_usage.py
```

This comprehensive example demonstrates:
- Authentication
- Listing devices
- Getting real-time data
- Querying statistics
- Checking alarms
- Filtering devices

### Advanced Monitoring Example

```bash
python examples/advanced_monitoring.py
```

This advanced example shows:
- System performance analysis
- Battery health calculation
- Self-consumption analysis
- Continuous monitoring
- Anomaly detection
- Report generation

## 6. Common Patterns

### Filter Devices by Type

```python
from custom_components.sofarcloud.core.enums import DeviceType

# Get only inverters
inverters = client.get_devices(device_type=DeviceType.INVERTER)

# Get only batteries
batteries = client.get_devices(device_type=DeviceType.BATTERY)
```

### Calculate Monthly Totals

```python
# Get monthly statistics
year = "2025"
stats = client.get_device_statistics(
    device_sn=device_sn,
    time_type=TimeType.MONTHLY,
    start_time=year,
    end_time=year,
    params=["generationEnergy"]
)

# Calculate yearly total
for stat in stats:
    total = sum(float(v.value) for v in stat.value_list if v.value)
    print(f"Total {stat.param_name} in {year}: {total:.2f} kWh")
```

### Error Handling

```python
from custom_components.sofarcloud.core.exceptions import (
    SofarCloudAPIError,
    SofarCloudAuthError,
    SofarCloudError,
    SofarCloudRateLimitError,
)

try:
    data = client.get_device_realtime_data(device_sn)
except SofarCloudAuthError:
    print("Authentication failed - check credentials")
except SofarCloudRateLimitError:
    print("Rate limit hit - reduce request frequency")
except SofarCloudAPIError as e:
    print(f"API error: {e}")
except SofarCloudError as e:
    print(f"Client error: {e}")
```

## 7. Tips & Best Practices

### Rate Limiting
- The API allows **3 requests per second**
- The client automatically handles rate limiting
- For continuous monitoring, use intervals ≥ 5 minutes

### Token Management
- Access tokens expire after **30 days**
- Refresh tokens expire after **60 days**
- Re-authenticate when tokens expire
- Store tokens securely (don't commit to git)

### Performance
- For accounts with >200 devices, use SofarCloud's push mechanism
- Cache device lists locally if possible
- Batch requests when querying multiple devices

### Security
- Never hardcode credentials in source code
- Use environment variables or secure credential storage
- Don't commit `.env` files or credential files to version control
- Rotate credentials regularly

## 8. Troubleshooting

### Authentication Fails
- Verify APP_ID and APP_SECRET are correct
- Check account credentials (email/password)
- Ensure account has API access enabled

### Device Not Found
- Verify device serial number is correct
- Check device is linked to your account
- Ensure device has been activated

### Rate Limit Errors
- Reduce request frequency
- Implement exponential backoff
- Consider caching responses

### Empty Data
- Check device is online
- Verify device type supports requested data
- Check time range for statistics

## 9. Next Steps

- Read the [Full Documentation](README.md)
- Explore [API Reference](README.md#api-reference)
- Check [Examples](examples/)
- Review [core models](custom_components/sofarcloud/core/models.py)

## 10. Getting Help

- GitHub Issues: Report bugs or request features
- SofarCloud Support: API access and device issues
- Documentation: Check README.md for detailed info

---

Happy coding! 🌞🔋
