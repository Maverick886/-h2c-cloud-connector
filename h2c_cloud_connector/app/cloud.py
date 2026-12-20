"""Read-only Bambu Lab Cloud API client.

Uses a user-supplied access token. The token is never logged or returned by
the HTTP API. This module intentionally performs no printer-control actions.
"""
from __future__ import annotations

import base64
import json
import logging
from typing import Any

import requests

LOGGER = logging.getLogger("h2c_cloud_connector.cloud")
BASE_URLS = {
    "global": "https://api.bambulab.com",
    "china": "https://api.bambulab.cn",
}


class BambuCloudError(Exception):
    """Raised when Bambu Cloud cannot be queried."""


def _jwt_payload(token: str) -> dict[str, Any]:
    """Decode token claims for metadata only; this does not verify the JWT."""
    try:
        parts = token.split(".")
        if len(parts) != 3:
            return {}
        payload = parts[1] + "=" * (-len(parts[1]) % 4)
        value = json.loads(base64.urlsafe_b64decode(payload).decode("utf-8"))
        return value if isinstance(value, dict) else {}
    except (ValueError, UnicodeError):
        return {}


class BambuCloudClient:
    def __init__(self, access_token: str, region: str = "global") -> None:
        self.access_token = access_token.strip()
        self.base_url = BASE_URLS.get(region, BASE_URLS["global"])
        self.session = requests.Session()
        self.session.headers.update({
            "Authorization": f"Bearer {self.access_token}",
            "Accept": "application/json",
            "Content-Type": "application/json",
            "User-Agent": "H2C-Cloud-Connector/0.2.0",
        })

    @property
    def user_id(self) -> str | None:
        claims = _jwt_payload(self.access_token)
        for key in ("user_id", "uid", "sub"):
            if claims.get(key) is not None:
                return str(claims[key])
        return None

    @staticmethod
    def _extract_device_list(data: Any) -> list[dict[str, Any]]:
        """Accept the response envelopes observed across Bambu API versions."""
        candidate = data
        for _ in range(4):
            if isinstance(candidate, list):
                return [item for item in candidate if isinstance(item, dict)]
            if not isinstance(candidate, dict):
                return []
            next_value = None
            for key in ("devices", "device_list", "deviceList", "data", "result"):
                value = candidate.get(key)
                if isinstance(value, (list, dict)):
                    next_value = value
                    break
            if next_value is None:
                # Some API responses wrap the actual result in a single object.
                if len(candidate) == 1:
                    next_value = next(iter(candidate.values()))
                else:
                    return []
            candidate = next_value
        return [item for item in candidate if isinstance(item, dict)] if isinstance(candidate, list) else []

    @staticmethod
    def _first(item: dict[str, Any], *keys: str) -> Any:
        for key in keys:
            value = item.get(key)
            if value not in (None, ""):
                return value
        return None

    def get_user_id(self) -> str:
        """Retrieve the numeric Bambu account UID from the preference API."""
        if not self.access_token:
            raise BambuCloudError("Bambu Cloud access token is not configured.")
        try:
            response = self.session.get(
                f"{self.base_url}/v1/design-user-service/my/preference",
                timeout=20,
            )
        except requests.RequestException as exc:
            LOGGER.warning("Bambu Cloud account lookup failed (%s).", type(exc).__name__)
            raise BambuCloudError("Could not retrieve the Bambu account ID.") from exc
        if response.status_code in (401, 403):
            raise BambuCloudError("Bambu Cloud rejected the access token; please sign in again.")
        if not response.ok:
            raise BambuCloudError(f"Bambu Cloud account lookup returned HTTP {response.status_code}.")
        try:
            data = response.json()
        except ValueError as exc:
            raise BambuCloudError("Bambu Cloud account lookup returned invalid JSON.") from exc
        # Some API versions wrap the preference object in a data envelope.
        if isinstance(data, dict) and isinstance(data.get("data"), dict):
            data = data["data"]
        uid = data.get("uid") if isinstance(data, dict) else None
        if uid is None and isinstance(data, dict):
            uid = data.get("user_id") or data.get("userId")
        if uid is None:
            raise BambuCloudError("Bambu Cloud did not return an account UID.")
        return str(uid)

    def get_devices(self) -> list[dict[str, Any]]:
        if not self.access_token:
            raise BambuCloudError("Bambu Cloud access token is not configured.")
        try:
            response = self.session.get(
                f"{self.base_url}/v1/iot-service/api/user/bind",
                timeout=20,
            )
        except requests.RequestException as exc:
            LOGGER.warning("Bambu Cloud device request failed (%s).", type(exc).__name__)
            raise BambuCloudError("Could not reach Bambu Cloud. Check the add-on network connection.") from exc

        if response.status_code in (401, 403):
            raise BambuCloudError(
                "Bambu Cloud rejected the access token; it may be invalid or expired. Please sign in again."
            )
        if not response.ok:
            raise BambuCloudError(f"Bambu Cloud returned HTTP {response.status_code}.")
        try:
            data = response.json()
        except ValueError as exc:
            raise BambuCloudError("Bambu Cloud returned invalid JSON.") from exc

        devices = self._extract_device_list(data)
        normalized = []
        for device in devices:
            device_id = self._first(device, "dev_id", "device_id", "deviceId", "serial")
            name = self._first(device, "name", "dev_name", "device_name", "deviceName")
            model = self._first(
                device, "dev_product_name", "dev_model_name", "product_name",
                "model_name", "model", "productName"
            )
            online = self._first(device, "online", "is_online", "online_status")
            status = self._first(device, "print_status", "printStatus", "gcode_state", "status")
            normalized.append({
                "device_id": str(device_id) if device_id is not None else None,
                "name": str(name) if name is not None else (str(model) if model is not None else "Bambu-Drucker"),
                "online": online,
                "model": model,
                "print_status": status,
            })
        return normalized

    def get_recent_tasks(self, device_id: str, limit: int = 20) -> list[dict[str, Any]]:
        """Return recent Bambu Cloud print tasks for one bound printer.

        Task usage values are slicer estimates. Callers must never treat an
        incomplete task as actual consumed filament.
        """
        if not self.access_token:
            raise BambuCloudError("Bambu Cloud access token is not configured.")
        serial = str(device_id or "").strip()
        if not serial or len(serial) > 64:
            raise BambuCloudError("A valid printer ID is required.")
        try:
            response = self.session.get(
                f"{self.base_url}/v1/user-service/my/tasks",
                params={"deviceId": serial, "limit": max(1, min(int(limit), 50))},
                timeout=20,
            )
        except requests.RequestException as exc:
            LOGGER.warning("Bambu Cloud print history lookup failed (%s).", type(exc).__name__)
            raise BambuCloudError("Could not retrieve Bambu Cloud print history.") from exc
        if response.status_code in (401, 403):
            raise BambuCloudError("Bambu Cloud rejected the access token; please sign in again.")
        if not response.ok:
            raise BambuCloudError(f"Bambu Cloud print history returned HTTP {response.status_code}.")
        try:
            data = response.json()
        except ValueError as exc:
            raise BambuCloudError("Bambu Cloud print history returned invalid JSON.") from exc
        hits = data.get("hits", []) if isinstance(data, dict) else []
        if not isinstance(hits, list):
            raise BambuCloudError("Bambu Cloud print history has an unexpected format.")
        return [task for task in hits if isinstance(task, dict)]

