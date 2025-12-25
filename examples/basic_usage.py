#!/usr/bin/env python3
"""
SofarCloud API Client - Basic Usage Example

This script demonstrates how to use the SofarCloud API client to:
1. Authenticate with the API
2. Query device information
3. Get real-time battery and solar data
4. Retrieve statistics (energy generation, consumption, etc.)
5. Check device alarms

Before running:
1. Install dependencies: pip install requests
2. Set your credentials in the script or environment variables
3. Update the device serial number with your actual device
"""

import os
import sys
from datetime import datetime, timedelta
from dotenv import load_dotenv

# Load environment variables from .env file
load_dotenv()

# Add parent directory to path to import sofar_cloud
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from sofar_cloud import (
    SofarCloudClient,
    DeviceType,
    TimeType,
    AccountType,
    SofarCloudError,
    AuthenticationError,
)


def print_section(title: str):
    """Print a formatted section header"""
    print(f"\n{'=' * 80}")
    print(f"  {title}")
    print(f"{'=' * 80}\n")


def main():
    """Main demonstration function"""
    
    # ============================================================================
    # CONFIGURATION - Credentials loaded from .env file
    # ============================================================================
    
    # Read credentials from environment variables (loaded from .env file)
    # Make sure to create a .env file with your actual credentials
    APP_ID = os.getenv("SOFAR_APP_ID")
    APP_SECRET = os.getenv("SOFAR_APP_SECRET")
    ACCOUNT_NAME = os.getenv("SOFAR_USERNAME")
    PASSWORD = os.getenv("SOFAR_PASSWORD")
    
    # Validate that credentials are set
    if not all([APP_ID, APP_SECRET, ACCOUNT_NAME, PASSWORD]):
        print("ERROR: Missing credentials. Please create a .env file with:")
        print("  SOFAR_APP_ID=your_app_id")
        print("  SOFAR_APP_SECRET=your_app_secret")
        print("  SOFAR_USERNAME=your_email_or_phone")
        print("  SOFAR_PASSWORD=your_password")
        return
    
    # ============================================================================
    # Initialize Client
    # ============================================================================
    
    print_section("Initializing SofarCloud API Client")
    
    # Create client instance (use EU server by default)
    # For other regions, pass base_url parameter
    client = SofarCloudClient(
        app_id=APP_ID,
        app_secret=APP_SECRET,
        # base_url="https://eu.sofarcloud.com/api/openapi",  # EU server (default)
    )
    
    print(f"✓ Client initialized with base URL: {client.base_url}")
    
    # ============================================================================
    # Authenticate
    # ============================================================================
    
    print_section("Authentication")
    
    try:
        # Authenticate using email (you can also use USERNAME or MOBILE)
        tokens = client.authenticate(
            account_name=ACCOUNT_NAME,
            password=PASSWORD,
            account_type=AccountType.EMAIL,
        )
        
        print("✓ Authentication successful!")
        print(f"  Access Token: {tokens['token'][:50]}...")
        print(f"  Refresh Token: {tokens['refreshToken'][:50]}...")
        print(f"\nNote: Access token expires in 30 days, refresh token in 60 days")
        
    except AuthenticationError as e:
        print(f"✗ Authentication failed: {e}")
        print("\nPlease check your credentials:")
        print(f"  - APP_ID: {APP_ID}")
        print(f"  - APP_SECRET: {APP_SECRET[:10]}...")
        print(f"  - ACCOUNT: {ACCOUNT_NAME}")
        return
    
    # ============================================================================
    # Get Available Interfaces
    # ============================================================================
    
    print_section("Available API Interfaces")
    
    try:
        interfaces = client.get_interfaces()
        print(f"Your app has access to {len(interfaces)} interfaces:")
        for interface in interfaces:
            print(f"  • {interface}")
    except SofarCloudError as e:
        print(f"✗ Error getting interfaces: {e}")
    
    # ============================================================================
    # List Devices
    # ============================================================================
    
    print_section("Device List")
    
    try:
        # Get all devices
        result = client.get_devices(page=1, page_size=50)
        
        print(f"Total devices: {result['total']}")
        print(f"\nDevices on this page: {len(result['devices'])}\n")
        
        for device in result['devices']:
            device_type_name = {
                DeviceType.INVERTER: "Inverter",
                DeviceType.LOGGER: "Logger",
                DeviceType.BATTERY: "Battery",
                DeviceType.CH1000: "CH1000",
            }.get(device.device_type, "Unknown")
            
            state_name = {1: "Online", 2: "Alarm", 3: "Offline"}[device.device_state]
            
            print(f"Device: {device.device_sn}")
            print(f"  Type: {device_type_name}")
            print(f"  State: {state_name}")
            print(f"  Rated Power: {device.power} kW" if device.power else "  Rated Power: N/A")
            print(f"  Timezone: {device.timezone}" if device.timezone else "")
            print(f"  Station ID: {device.station_id}" if device.station_id else "")
            print()
        
        # Save first device serial number for later queries
        if result['devices']:
            device_sn = result['devices'][0].device_sn
            print(f"→ Using device {device_sn} for subsequent queries\n")
        else:
            print("No devices found. Cannot proceed with device-specific queries.")
            return
            
    except SofarCloudError as e:
        print(f"✗ Error listing devices: {e}")
        return
    
    # ============================================================================
    # Get Real-Time Device Data
    # ============================================================================
    
    print_section(f"Real-Time Data for Device {device_sn}")
    
    try:
        realtime_data = client.get_device_realtime_data(device_sn)
        
        print(f"Last Update: {datetime.fromtimestamp(realtime_data.update_time)}")
        print(f"Rated Power: {realtime_data.power} kW\n")
        
        print("Current Readings:")
        print(f"{'Parameter':<40} {'Value':<15} {'Unit':<10}")
        print("-" * 70)
        
        for field in realtime_data.field_list:
            print(f"{field.name:<40} {field.value:<15} {field.unit:<10}")
        
        # Example: Get specific field values
        print("\n--- Key Metrics ---")
        
        # These are common field keys, but actual keys depend on device type
        metrics_to_check = [
            ("pv_power", "PV Power"),
            ("battery_soc", "Battery SOC"),
            ("battery_power", "Battery Power"),
            ("grid_power", "Grid Power"),
            ("load_power", "Load Power"),
        ]
        
        for key, label in metrics_to_check:
            value = realtime_data.get_field_value(key)
            if value:
                print(f"{label}: {value}")
        
    except SofarCloudError as e:
        print(f"✗ Error getting real-time data: {e}")
    
    # ============================================================================
    # Get Device Statistics
    # ============================================================================
    
    print_section(f"Energy Statistics for Device {device_sn}")
    
    try:
        # Get daily statistics for the current month
        now = datetime.now()
        start_time = now.strftime("%Y-%m")
        end_time = now.strftime("%Y-%m")
        
        # Available parameters:
        # - generationEnergy: Solar generation (kWh)
        # - consumptionEnergy: Home consumption (kWh)
        # - sellingEnergy: Grid export (kWh)
        # - purchaseEnergy: Grid import (kWh)
        # - chargeEnergy: Battery charging (kWh)
        # - dischargeEnergy: Battery discharging (kWh)
        
        statistics = client.get_device_statistics(
            device_sn=device_sn,
            time_type=TimeType.DAILY,
            start_time=start_time,
            end_time=end_time,
            params=[
                "generationEnergy",
                "consumptionEnergy",
                "sellingEnergy",
                "purchaseEnergy",
                "chargeEnergy",
                "dischargeEnergy",
            ],
        )
        
        print(f"Statistics for: {start_time}\n")
        
        for stat in statistics:
            param_labels = {
                "generationEnergy": "Solar Generation",
                "consumptionEnergy": "Home Consumption",
                "sellingEnergy": "Grid Export",
                "purchaseEnergy": "Grid Import",
                "chargeEnergy": "Battery Charge",
                "dischargeEnergy": "Battery Discharge",
            }
            
            label = param_labels.get(stat.param_name, stat.param_name)
            print(f"\n{label}:")
            print(f"{'Date':<15} {'Energy (kWh)':<15}")
            print("-" * 30)
            
            # Show last 7 days only
            for value in stat.value_list[-7:]:
                print(f"{value.date_time:<15} {value.value:<15}")
        
        # Calculate totals
        print("\n--- Monthly Totals ---")
        for stat in statistics:
            param_labels = {
                "generationEnergy": "Total Solar Generation",
                "consumptionEnergy": "Total Consumption",
                "sellingEnergy": "Total Grid Export",
                "purchaseEnergy": "Total Grid Import",
                "chargeEnergy": "Total Battery Charge",
                "dischargeEnergy": "Total Battery Discharge",
            }
            
            label = param_labels.get(stat.param_name, stat.param_name)
            total = sum(float(v.value) for v in stat.value_list if v.value)
            print(f"{label}: {total:.2f} kWh")
        
    except SofarCloudError as e:
        print(f"✗ Error getting statistics: {e}")
    
    # ============================================================================
    # Get Device Alarms
    # ============================================================================
    
    print_section(f"Recent Alarms for Device {device_sn}")
    
    try:
        # Get alarms from last 7 days
        end_time = int(datetime.now().timestamp())
        start_time = int((datetime.now() - timedelta(days=7)).timestamp())
        
        alarm_result = client.get_device_alarms(
            device_sn=device_sn,
            start_timestamp=start_time,
            end_timestamp=end_time,
            page=1,
            page_size=20,
        )
        
        print(f"Total alarms in last 7 days: {alarm_result['total']}\n")
        
        if alarm_result['alarms']:
            print(f"{'Trigger Time':<20} {'Status':<12} {'Level':<10} {'Code':<20}")
            print("-" * 70)
            
            for alarm in alarm_result['alarms']:
                trigger_time = datetime.fromtimestamp(alarm.trigger_time).strftime(
                    "%Y-%m-%d %H:%M"
                )
                status = "ACTIVE" if alarm.is_active else "RESOLVED"
                level = {0: "INFO", 1: "WARNING", 2: "FAULT"}[alarm.alarm_level]
                
                print(f"{trigger_time:<20} {status:<12} {level:<10} {alarm.alarm_code:<20}")
                
                if not alarm.is_active and alarm.resolve_time:
                    resolve_time = datetime.fromtimestamp(alarm.resolve_time).strftime(
                        "%Y-%m-%d %H:%M"
                    )
                    print(f"  └─ Resolved: {resolve_time}")
        else:
            print("✓ No alarms found - System is healthy!")
        
    except SofarCloudError as e:
        print(f"✗ Error getting alarms: {e}")
    
    # ============================================================================
    # Example: Filter Devices
    # ============================================================================
    
    print_section("Filtering Devices by Type")
    
    try:
        # Get only inverters
        inverters = client.get_devices(device_type=DeviceType.INVERTER)
        print(f"Inverters: {inverters['total']}")
        
        # Get only batteries
        batteries = client.get_devices(device_type=DeviceType.BATTERY)
        print(f"Batteries: {batteries['total']}")
        
    except SofarCloudError as e:
        print(f"✗ Error filtering devices: {e}")
    
    # ============================================================================
    # Example: Monthly Statistics
    # ============================================================================
    
    print_section("Monthly Energy Statistics (Last 12 Months)")
    
    try:
        # Get monthly statistics for the current year
        current_year = datetime.now().strftime("%Y")
        
        monthly_stats = client.get_device_statistics(
            device_sn=device_sn,
            time_type=TimeType.MONTHLY,
            start_time=current_year,
            end_time=current_year,
            params=["generationEnergy", "consumptionEnergy"],
        )
        
        for stat in monthly_stats:
            print(f"\n{stat.param_name}:")
            for value in stat.value_list:
                print(f"  {value.date_time}: {value.value} kWh")
        
    except SofarCloudError as e:
        print(f"✗ Error getting monthly statistics: {e}")
    
    # ============================================================================
    # Cleanup
    # ============================================================================
    
    print_section("Cleanup")
    client.close()
    print("✓ Client session closed")
    
    print("\n" + "=" * 80)
    print("  Demo completed successfully!")
    print("=" * 80 + "\n")


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("\n\nInterrupted by user")
        sys.exit(0)
    except Exception as e:
        print(f"\n\n✗ Unexpected error: {e}")
        import traceback
        traceback.print_exc()
        sys.exit(1)
