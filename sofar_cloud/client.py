"""SofarCloud API Client Implementation"""

import time
import uuid
from typing import Optional, List, Dict, Any
from datetime import datetime

import requests

from .exceptions import (
    SofarCloudError,
    AuthenticationError,
    DeviceNotFoundError,
    RateLimitError,
    DeviceOfflineError,
    ValidationError,
)
from .models import (
    Device,
    DeviceRealTimeData,
    StatisticsData,
    DeviceAlarm,
    DeviceType,
    TimeType,
    AccountType,
)


class SofarCloudClient:
    """Client for interacting with SofarCloud API
    
    API Documentation: Based on SofarCloud OPEN API 2.0 V2.0.3
    
    Rate Limit: 3 requests per second
    
    Args:
        app_id: Application ID (contact SofarCloud to obtain)
        app_secret: Application secret (contact SofarCloud to obtain)
        base_url: Base URL for API (default: EU server)
        auto_retry: Automatically retry failed requests (default: True)
    """

    # Server URLs
    EU_SERVER = "https://eu.sofarcloud.com/api/openapi"

    def __init__(
        self,
        app_id: str,
        app_secret: str,
        base_url: str = None,
        auto_retry: bool = True,
    ):
        self.app_id = app_id
        self.app_secret = app_secret
        self.base_url = base_url or self.EU_SERVER
        self.auto_retry = auto_retry

        self._token: Optional[str] = None
        self._refresh_token: Optional[str] = None
        self._token_expires_at: Optional[float] = None

        self._session = requests.Session()
        self._last_request_time = 0
        self._min_request_interval = 1.0 / 3.0  # 3 requests per second

    def _wait_for_rate_limit(self):
        """Implement rate limiting (3 requests per second)"""
        elapsed = time.time() - self._last_request_time
        if elapsed < self._min_request_interval:
            time.sleep(self._min_request_interval - elapsed)
        self._last_request_time = time.time()

    def _generate_trace_id(self) -> str:
        """Generate a unique trace ID for request tracking"""
        return uuid.uuid4().hex[:16]

    def _make_request(
        self,
        method: str,
        endpoint: str,
        data: Optional[Dict[str, Any]] = None,
        headers: Optional[Dict[str, str]] = None,
        require_auth: bool = True,
    ) -> Dict[str, Any]:
        """Make HTTP request to API with error handling
        
        Args:
            method: HTTP method (GET, POST, etc.)
            endpoint: API endpoint path
            data: Request body data
            headers: Additional headers
            require_auth: Whether authentication is required
            
        Returns:
            Response data dictionary
            
        Raises:
            SofarCloudError: On API errors
            RateLimitError: On rate limit exceeded
        """
        self._wait_for_rate_limit()

        url = f"{self.base_url}{endpoint}"
        request_headers = {"Content-Type": "application/json"}

        if headers:
            request_headers.update(headers)

        if require_auth:
            if not self._token:
                raise AuthenticationError("Not authenticated. Call authenticate() first.")
            request_headers["Authorization"] = f"Bearer {self._token}"

        try:
            response = self._session.request(
                method=method,
                url=url,
                json=data,
                headers=request_headers,
                timeout=30,
            )

            # Parse response
            try:
                response_data = response.json()
            except ValueError:
                raise SofarCloudError(
                    f"Invalid JSON response: {response.text}",
                    code=str(response.status_code),
                )

            # Check for errors
            code = response_data.get("code", "")
            message = response_data.get("message", "Unknown error")
            trace_id = response_data.get("traceId", "")

            if code != "200":
                # Handle specific error codes
                if code == "602002":
                    raise DeviceNotFoundError(message, code, trace_id)
                elif code == "602004":
                    raise DeviceOfflineError(message, code, trace_id)
                elif code.startswith("4"):
                    if "token" in message.lower() or "auth" in message.lower():
                        raise AuthenticationError(message, code, trace_id)
                    raise ValidationError(message, code, trace_id)
                elif code.startswith("5"):
                    raise SofarCloudError(f"Server error: {message}", code, trace_id)
                else:
                    raise SofarCloudError(message, code, trace_id)

            return response_data

        except requests.exceptions.Timeout:
            raise SofarCloudError("Request timeout")
        except requests.exceptions.ConnectionError:
            raise SofarCloudError("Connection error")
        except requests.exceptions.RequestException as e:
            raise SofarCloudError(f"Request failed: {str(e)}")

    def authenticate(
        self,
        account_name: str,
        password: str,
        account_type: AccountType = AccountType.EMAIL,
    ) -> Dict[str, str]:
        """Authenticate with SofarCloud API
        
        Args:
            account_name: Account name (username, mobile, or email)
            password: Account password
            account_type: Type of account identifier
            
        Returns:
            Dictionary with 'token' and 'refreshToken'
            
        Raises:
            AuthenticationError: On authentication failure
        """
        data = {
            "appId": self.app_id,
            "appSecret": self.app_secret,
            "accountName": account_name,
            "accountType": account_type.value,
            "password": password,
        }

        response = self._make_request(
            method="POST",
            endpoint="/account/v2/token",
            data=data,
            require_auth=False,
        )

        token_data = response.get("data", {})
        self._token = token_data.get("token")
        self._refresh_token = token_data.get("refreshToken")
        
        # Tokens expire after 30 days (access) and 60 days (refresh)
        self._token_expires_at = time.time() + (30 * 24 * 60 * 60)

        return {
            "token": self._token,
            "refreshToken": self._refresh_token,
        }

    def get_interfaces(self) -> List[str]:
        """Get list of interfaces (APIs) that the app has permission to access
        
        Returns:
            List of interface paths
        """
        response = self._make_request(
            method="POST",
            endpoint="/account/v2/interface",
            data={"appId": self.app_id, "appSecret": self.app_secret},
        )

        return response.get("data", {}).get("interface", [])

    def get_devices(
        self,
        device_sn: Optional[str] = None,
        device_type: Optional[DeviceType] = None,
        page: int = 1,
        page_size: int = 50,
    ) -> Dict[str, Any]:
        """Get list of devices
        
        Args:
            device_sn: Filter by device serial number (optional)
            device_type: Filter by device type (optional)
            page: Page number (starts from 1)
            page_size: Page size (max 100)
            
        Returns:
            Dictionary with 'total' count and 'rows' list of Device objects
        """
        if page_size > 100:
            raise ValidationError("page_size cannot exceed 100")

        data = {"pageable": {"page": page, "pageSize": page_size}}

        if device_sn:
            data["deviceSn"] = device_sn
        if device_type:
            data["deviceType"] = device_type.value

        response = self._make_request(
            method="POST", endpoint="/device/v2/page", data=data
        )

        result_data = response.get("data", {})
        devices = [Device.from_dict(d) for d in result_data.get("rows", [])]

        return {"total": result_data.get("total", 0), "devices": devices}

    def get_device_realtime_data(self, device_sn: str) -> DeviceRealTimeData:
        """Get real-time data from a device
        
        Args:
            device_sn: Device serial number
            
        Returns:
            DeviceRealTimeData object with current readings
            
        Raises:
            DeviceNotFoundError: If device doesn't exist
            DeviceOfflineError: If device is offline
        """
        data = {"deviceSn": device_sn}

        response = self._make_request(
            method="POST", endpoint="/device/v2/realTime", data=data
        )

        return DeviceRealTimeData.from_dict(response.get("data", {}))

    def get_device_statistics(
        self,
        device_sn: str,
        time_type: TimeType,
        start_time: str,
        end_time: str,
        params: List[str],
    ) -> List[StatisticsData]:
        """Get device statistics data
        
        Args:
            device_sn: Device serial number
            time_type: Type of time aggregation (DAILY, MONTHLY, YEARLY)
            start_time: Start time in format based on time_type
                - DAILY: yyyy-MM
                - MONTHLY: yyyy
                - YEARLY: yyyy
            end_time: End time in same format as start_time
            params: List of parameters to retrieve. Options:
                - generationEnergy: Generation energy (kWh)
                - consumptionEnergy: Consumption energy (kWh)
                - sellingEnergy: Selling energy / grid export (kWh)
                - purchaseEnergy: Purchase energy / grid import (kWh)
                - chargeEnergy: Battery charge energy (kWh)
                - dischargeEnergy: Battery discharge energy (kWh)
                
        Returns:
            List of StatisticsData objects
        """
        data = {
            "deviceSn": device_sn,
            "timeType": time_type.value,
            "startTime": start_time,
            "endTime": end_time,
            "params": params,
        }

        response = self._make_request(
            method="POST", endpoint="/device/v2/statistics", data=data
        )

        statistics = response.get("data", {}).get("statistics", [])
        return [StatisticsData.from_dict(s) for s in statistics]

    def get_device_alarms(
        self,
        device_sn: str,
        start_timestamp: int,
        end_timestamp: int,
        page: int = 1,
        page_size: int = 50,
    ) -> Dict[str, Any]:
        """Get device alarm history
        
        Args:
            device_sn: Device serial number
            start_timestamp: Start time (UTC timestamp in seconds)
            end_timestamp: End time (UTC timestamp in seconds, max 7 days range)
            page: Page number (starts from 1)
            page_size: Page size (max 100)
            
        Returns:
            Dictionary with 'total' count and 'alarms' list of DeviceAlarm objects
        """
        if page_size > 100:
            raise ValidationError("page_size cannot exceed 100")

        # Validate time range (max 7 days)
        if end_timestamp - start_timestamp > 7 * 24 * 60 * 60:
            raise ValidationError("Time range cannot exceed 7 days")

        data = {
            "deviceSn": device_sn,
            "startTimestamp": start_timestamp,
            "endTimestamp": end_timestamp,
            "pageable": {"page": page, "pageSize": page_size},
        }

        response = self._make_request(
            method="POST", endpoint="/device/v2/alarm", data=data
        )

        result_data = response.get("data", {})
        alarms = [DeviceAlarm.from_dict(a) for a in result_data.get("rows", [])]

        return {"total": result_data.get("total", 0), "alarms": alarms}

    def close(self):
        """Close the HTTP session"""
        self._session.close()

    def __enter__(self):
        """Context manager entry"""
        return self

    def __exit__(self, exc_type, exc_val, exc_tb):
        """Context manager exit"""
        self.close()
