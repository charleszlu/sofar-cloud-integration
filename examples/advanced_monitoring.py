#!/usr/bin/env python3
"""
Advanced Example: Monitoring and Control

This example demonstrates:
1. Continuous monitoring of battery and solar data
2. Calculating system efficiency
3. Detecting anomalies
4. Generating reports
"""

import os
import sys
import time
from datetime import datetime, timedelta
from typing import Dict, Any
from dotenv import load_dotenv

# Load environment variables from .env file
load_dotenv()

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from sofar_cloud import SofarCloudClient, AccountType, TimeType, DeviceType


class SolarSystemMonitor:
    """Monitor and analyze solar system performance"""
    
    def __init__(self, client: SofarCloudClient, device_sn: str):
        self.client = client
        self.device_sn = device_sn
        self.readings_history = []
    
    def get_current_status(self) -> Dict[str, Any]:
        """Get current system status"""
        try:
            data = self.client.get_device_realtime_data(self.device_sn)
            
            status = {
                "timestamp": datetime.now(),
                "update_time": datetime.fromtimestamp(data.update_time),
                "fields": {}
            }
            
            for field in data.field_list:
                status["fields"][field.key] = {
                    "name": field.name,
                    "value": field.value,
                    "unit": field.unit
                }
            
            return status
            
        except Exception as e:
            print(f"Error getting status: {e}")
            return {}
    
    def calculate_battery_health(self) -> Dict[str, Any]:
        """Calculate battery health metrics"""
        try:
            # Get last 30 days of charge/discharge data
            now = datetime.now()
            stats = self.client.get_device_statistics(
                device_sn=self.device_sn,
                time_type=TimeType.DAILY,
                start_time=now.strftime("%Y-%m"),
                end_time=now.strftime("%Y-%m"),
                params=["chargeEnergy", "dischargeEnergy"]
            )
            
            total_charge = 0
            total_discharge = 0
            
            for stat in stats:
                if stat.param_name == "chargeEnergy":
                    total_charge = sum(float(v.value) for v in stat.value_list if v.value)
                elif stat.param_name == "dischargeEnergy":
                    total_discharge = sum(float(v.value) for v in stat.value_list if v.value)
            
            # Calculate round-trip efficiency
            if total_charge > 0:
                efficiency = (total_discharge / total_charge) * 100
            else:
                efficiency = 0
            
            return {
                "total_charge_kwh": total_charge,
                "total_discharge_kwh": total_discharge,
                "round_trip_efficiency": efficiency,
                "average_daily_cycles": (total_charge + total_discharge) / 30 / 2
            }
            
        except Exception as e:
            print(f"Error calculating battery health: {e}")
            return {}
    
    def analyze_self_consumption(self) -> Dict[str, Any]:
        """Analyze solar self-consumption rate"""
        try:
            now = datetime.now()
            stats = self.client.get_device_statistics(
                device_sn=self.device_sn,
                time_type=TimeType.DAILY,
                start_time=now.strftime("%Y-%m"),
                end_time=now.strftime("%Y-%m"),
                params=["generationEnergy", "sellingEnergy", "consumptionEnergy"]
            )
            
            total_generation = 0
            total_export = 0
            total_consumption = 0
            
            for stat in stats:
                if stat.param_name == "generationEnergy":
                    total_generation = sum(float(v.value) for v in stat.value_list if v.value)
                elif stat.param_name == "sellingEnergy":
                    total_export = sum(float(v.value) for v in stat.value_list if v.value)
                elif stat.param_name == "consumptionEnergy":
                    total_consumption = sum(float(v.value) for v in stat.value_list if v.value)
            
            # Calculate self-consumption rate
            self_consumed = total_generation - total_export
            if total_generation > 0:
                self_consumption_rate = (self_consumed / total_generation) * 100
            else:
                self_consumption_rate = 0
            
            # Calculate solar coverage
            if total_consumption > 0:
                solar_coverage = (self_consumed / total_consumption) * 100
            else:
                solar_coverage = 0
            
            return {
                "total_generation_kwh": total_generation,
                "total_export_kwh": total_export,
                "self_consumed_kwh": self_consumed,
                "self_consumption_rate": self_consumption_rate,
                "solar_coverage": solar_coverage,
                "total_consumption_kwh": total_consumption
            }
            
        except Exception as e:
            print(f"Error analyzing self-consumption: {e}")
            return {}
    
    def generate_report(self):
        """Generate comprehensive system report"""
        print("\n" + "=" * 80)
        print("  SOLAR SYSTEM PERFORMANCE REPORT")
        print("  Generated:", datetime.now().strftime("%Y-%m-%d %H:%M:%S"))
        print("=" * 80)
        
        # Current Status
        print("\n--- CURRENT STATUS ---")
        status = self.get_current_status()
        if status:
            print(f"Last Update: {status['update_time']}")
            print("\nCurrent Readings:")
            for key, field in status['fields'].items():
                if field['value']:
                    print(f"  {field['name']}: {field['value']} {field['unit']}")
        
        # Battery Health
        print("\n--- BATTERY HEALTH (Last 30 Days) ---")
        battery_health = self.calculate_battery_health()
        if battery_health:
            print(f"Total Charged: {battery_health['total_charge_kwh']:.2f} kWh")
            print(f"Total Discharged: {battery_health['total_discharge_kwh']:.2f} kWh")
            print(f"Round-Trip Efficiency: {battery_health['round_trip_efficiency']:.1f}%")
            print(f"Average Daily Cycles: {battery_health['average_daily_cycles']:.2f}")
        
        # Self-Consumption Analysis
        print("\n--- SELF-CONSUMPTION ANALYSIS (This Month) ---")
        self_consumption = self.analyze_self_consumption()
        if self_consumption:
            print(f"Total Solar Generation: {self_consumption['total_generation_kwh']:.2f} kWh")
            print(f"Self-Consumed: {self_consumption['self_consumed_kwh']:.2f} kWh")
            print(f"Exported to Grid: {self_consumption['total_export_kwh']:.2f} kWh")
            print(f"Self-Consumption Rate: {self_consumption['self_consumption_rate']:.1f}%")
            print(f"Solar Coverage: {self_consumption['solar_coverage']:.1f}%")
            print(f"Total Consumption: {self_consumption['total_consumption_kwh']:.2f} kWh")
        
        # System Health Check
        print("\n--- SYSTEM HEALTH CHECK ---")
        try:
            end_time = int(datetime.now().timestamp())
            start_time = int((datetime.now() - timedelta(days=7)).timestamp())
            alarms = self.client.get_device_alarms(
                device_sn=self.device_sn,
                start_timestamp=start_time,
                end_timestamp=end_time
            )
            
            active_alarms = [a for a in alarms['alarms'] if a.is_active]
            if active_alarms:
                print(f"⚠️  {len(active_alarms)} ACTIVE ALARMS:")
                for alarm in active_alarms:
                    print(f"  - {alarm.alarm_code} (Level: {alarm.alarm_level})")
            else:
                print("✅ No active alarms - System is healthy")
            
            print(f"Total alarms in last 7 days: {alarms['total']}")
            
        except Exception as e:
            print(f"Error checking system health: {e}")
        
        print("\n" + "=" * 80)
    
    def monitor_continuously(self, interval_seconds: int = 300, duration_minutes: int = 60):
        """Monitor system continuously and detect anomalies"""
        print(f"\nStarting continuous monitoring for {duration_minutes} minutes...")
        print(f"Reading interval: {interval_seconds} seconds")
        print("Press Ctrl+C to stop\n")
        
        start_time = time.time()
        end_time = start_time + (duration_minutes * 60)
        
        try:
            while time.time() < end_time:
                status = self.get_current_status()
                
                if status:
                    self.readings_history.append(status)
                    
                    timestamp = status['timestamp'].strftime("%H:%M:%S")
                    print(f"\n[{timestamp}] Status Update:")
                    
                    # Print key metrics
                    fields = status['fields']
                    metrics = [
                        'pv_power', 'battery_power', 'battery_soc',
                        'grid_power', 'load_power'
                    ]
                    
                    for metric in metrics:
                        if metric in fields and fields[metric]['value']:
                            field = fields[metric]
                            print(f"  {field['name']}: {field['value']} {field['unit']}")
                    
                    # Detect anomalies
                    self._detect_anomalies(status)
                
                # Wait for next reading
                time.sleep(interval_seconds)
                
        except KeyboardInterrupt:
            print("\n\nMonitoring stopped by user")
        
        print(f"\nCollected {len(self.readings_history)} readings")
        self._summarize_monitoring()
    
    def _detect_anomalies(self, status: Dict[str, Any]):
        """Detect potential issues in current status"""
        fields = status['fields']
        
        # Example: Check if battery SOC is critically low
        if 'battery_soc' in fields:
            soc = float(fields['battery_soc']['value'] or 0)
            if soc < 10:
                print("  ⚠️  WARNING: Battery SOC critically low (<10%)")
            elif soc < 20:
                print("  ⚠️  CAUTION: Battery SOC low (<20%)")
        
        # Example: Check for grid export while battery is not full
        if 'grid_power' in fields and 'battery_soc' in fields:
            grid_power = float(fields['grid_power']['value'] or 0)
            soc = float(fields['battery_soc']['value'] or 0)
            
            if grid_power < -100 and soc < 95:  # Exporting while battery not full
                print(f"  💡 NOTE: Exporting {abs(grid_power):.1f}W while battery at {soc}%")
    
    def _summarize_monitoring(self):
        """Summarize monitoring session"""
        if not self.readings_history:
            return
        
        print("\n" + "=" * 80)
        print("  MONITORING SESSION SUMMARY")
        print("=" * 80)
        
        print(f"\nDuration: {len(self.readings_history)} readings")
        print(f"Start: {self.readings_history[0]['timestamp']}")
        print(f"End: {self.readings_history[-1]['timestamp']}")
        
        # Calculate averages
        print("\nAverage Values:")
        metrics = ['pv_power', 'battery_power', 'load_power']
        
        for metric in metrics:
            values = []
            for reading in self.readings_history:
                if metric in reading['fields'] and reading['fields'][metric]['value']:
                    try:
                        values.append(float(reading['fields'][metric]['value']))
                    except ValueError:
                        pass
            
            if values:
                avg = sum(values) / len(values)
                field_name = self.readings_history[-1]['fields'][metric]['name']
                field_unit = self.readings_history[-1]['fields'][metric]['unit']
                print(f"  {field_name}: {avg:.1f} {field_unit}")


def main():
    """Main demonstration"""
    
    # Configuration - Read from environment (loaded from .env file)
    APP_ID = os.getenv("SOFAR_APP_ID")
    APP_SECRET = os.getenv("SOFAR_APP_SECRET")
    ACCOUNT = os.getenv("SOFAR_USERNAME")
    PASSWORD = os.getenv("SOFAR_PASSWORD")
    
    # Validate that credentials are set
    if not all([APP_ID, APP_SECRET, ACCOUNT, PASSWORD]):
        print("ERROR: Missing credentials. Please create a .env file with:")
        print("  SOFAR_APP_ID=your_app_id")
        print("  SOFAR_APP_SECRET=your_app_secret")
        print("  SOFAR_USERNAME=your_email_or_phone")
        print("  SOFAR_PASSWORD=your_password")
        return
    
    print("=" * 80)
    print("  ADVANCED MONITORING & ANALYSIS")
    print("=" * 80)
    
    # Initialize and authenticate
    with SofarCloudClient(APP_ID, APP_SECRET) as client:
        print("\n✓ Authenticating...")
        client.authenticate(ACCOUNT, PASSWORD, AccountType.EMAIL)
        print("✓ Authentication successful")
        
        # Get first device
        print("\n✓ Fetching devices...")
        devices = client.get_devices()
        
        if not devices['devices']:
            print("✗ No devices found")
            return
        
        device_sn = devices['devices'][0].device_sn
        print(f"✓ Using device: {device_sn}")
        
        # Create monitor
        monitor = SolarSystemMonitor(client, device_sn)
        
        # Generate report
        monitor.generate_report()
        
        # Ask user if they want continuous monitoring
        print("\n" + "=" * 80)
        response = input("\nStart continuous monitoring? (y/n): ").lower()
        
        if response == 'y':
            interval = int(input("Reading interval (seconds, default 300): ") or "300")
            duration = int(input("Duration (minutes, default 60): ") or "60")
            
            monitor.monitor_continuously(
                interval_seconds=interval,
                duration_minutes=duration
            )


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("\n\nInterrupted by user")
    except Exception as e:
        print(f"\n✗ Error: {e}")
        import traceback
        traceback.print_exc()
