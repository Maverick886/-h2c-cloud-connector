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

    def get_devices(self) -> list[dict[str, Any]]:
        if not self.access_token:
            raise BambuCloudError("Bambu Cloud access token is not configured.")
        try:
            response = self.session.get(
                f"{self.base_url}/v1/iot-service/api/user/bind",
                timeout=20,
            )
        except requests.RequestException as exc:
            raise BambuCloudError(f"Could not reach Bambu Cloud: {exc}") from exc

        if response.status_code in (401, 403):
            raise BambuCloudError(
                "Bambu Cloud rejected the access token; it may be invalid or expired."
            )
        if not response.ok:
            raise BambuCloudError(f"Bambu Cloud returned HTTP {response.status_code}.")
        try:
            data = response.json()
        except ValueError as exc:
            raise BambuCloudError("Bambu Cloud returned invalid JSON.") from exc

        if isinstance(data, list):
            devices = data
        elif isinstance(data, dict):
            devices = data.get("devices") or data.get("data") or []
            if isinstance(devices, dict):
                devices = devices.get("devices") or []
        else:
            devices = []
        if not isinstance(devices, list):
            raise BambuCloudError("Unexpected device-list response from Bambu Cloud.")

        return [{
            "device_id": d.get("dev_id") or d.get("device_id"),
            "name": d.get("name"),
            "online": d.get("online"),
            "model": d.get("dev_product_name") or d.get("dev_model_name"),
            "print_status": d.get("print_status"),
        } for d in devices if isinstance(d, dict)]
