"""Read-only Bambu Cloud MQTT telemetry receiver."""
from __future__ import annotations

import json
import logging
import ssl
import threading
import time
from typing import Any

import paho.mqtt.client as mqtt

LOGGER = logging.getLogger("h2c_cloud_connector.mqtt")
# Full status requests are comparatively expensive for the printer.
RETRY_SECONDS = 8      # while AMS data is still missing
REFRESH_SECONDS = 60   # manual refresh although data is already present


def _merge(target: dict[str, Any], update: dict[str, Any]) -> dict[str, Any]:
    for key, value in update.items():
        if isinstance(value, dict) and isinstance(target.get(key), dict):
            _merge(target[key], value)
        else:
            target[key] = value
    return target


class BambuCloudTelemetry:
    """Subscribes to one bound printer report stream; never sends print controls."""

    def __init__(self, serial: str, user_id: str, token: str, region: str = "global"):
        self.serial = serial
        self.user_id = user_id
        self.token = token
        self.host = "cn.mqtt.bambulab.com" if region == "china" else "us.mqtt.bambulab.com"
        self._lock = threading.RLock()
        self._state: dict[str, Any] = {}
        self._connected = False
        self._last_message = None
        self._error = None
        self._last_request = None
        self.client = mqtt.Client(
            callback_api_version=mqtt.CallbackAPIVersion.VERSION2,
            client_id=f"h2c-ha-{serial[-8:]}",
            protocol=mqtt.MQTTv311,
        )
        self.client.username_pw_set(f"u_{user_id}", token)
        self.client.tls_set(cert_reqs=ssl.CERT_REQUIRED)
        self.client.on_connect = self._on_connect
        self.client.on_disconnect = self._on_disconnect
        self.client.on_message = self._on_message
        self.client.on_subscribe = self._on_subscribe

    def start(self) -> None:
        self.client.connect_async(self.host, 8883, keepalive=60)
        self.client.loop_start()

    def stop(self) -> None:
        try:
            self.client.loop_stop()
            self.client.disconnect()
        except Exception:
            LOGGER.debug("MQTT shutdown completed with a non-fatal error.")

    def _on_connect(self, client, userdata, flags, reason_code, properties):
        if reason_code.is_failure:
            with self._lock:
                self._error = f"MQTT connection refused ({reason_code})."
            LOGGER.warning("Bambu Cloud MQTT connection refused (%s).", reason_code)
            return
        with self._lock:
            self._connected = True
            self._error = None
        client.subscribe(f"device/{self.serial}/report", qos=0)
        LOGGER.info("Connected to Bambu Cloud MQTT for device ending %s.", self.serial[-4:])

    def _on_subscribe(self, client, userdata, mid, reason_code_list, properties):
        # Ask only after the subscription is confirmed, otherwise the reply
        # can be sent before this client is listening and is lost.
        self._request_full_status()

    def _request_full_status(self) -> None:
        with self._lock:
            self._last_request = time.monotonic()
        # Read-only status refresh request; no print or motion command.
        self.client.publish(
            f"device/{self.serial}/request",
            json.dumps({"pushing": {"sequence_id": "0", "command": "pushall"}}),
            qos=0,
        )

    def _has_ams(self) -> bool:
        print_data = self._state.get("print")
        ams = print_data.get("ams") if isinstance(print_data, dict) else None
        return bool(isinstance(ams, dict) and ams.get("ams"))

    def request_refresh(self, force: bool = False) -> bool:
        """Repeat the full status request while AMS data is missing, or on demand."""
        with self._lock:
            ready = self._has_ams()
            if not self._connected or (ready and not force):
                return False
            wait = REFRESH_SECONDS if ready else RETRY_SECONDS
            if self._last_request is not None and time.monotonic() - self._last_request < wait:
                return False
        self._request_full_status()
        return True

    def _on_disconnect(self, client, userdata, disconnect_flags, reason_code, properties):
        with self._lock:
            self._connected = False
            if reason_code.is_failure:
                self._error = "MQTT connection interrupted."

    def _on_message(self, client, userdata, message):
        try:
            payload = json.loads(message.payload.decode("utf-8"))
            if not isinstance(payload, dict):
                return
            with self._lock:
                _merge(self._state, payload)
                self._last_message = time.time()
        except (UnicodeDecodeError, json.JSONDecodeError):
            LOGGER.debug("Ignored non-JSON Bambu MQTT report.")

    def snapshot(self) -> dict[str, Any]:
        with self._lock:
            state = json.loads(json.dumps(self._state))
            connected = self._connected
            last_message = self._last_message
            error = self._error
            ready = self._has_ams()
        print_data = state.get("print", {}) if isinstance(state.get("print"), dict) else {}
        ams_data = print_data.get("ams", {}) if isinstance(print_data.get("ams"), dict) else {}
        return {
            "connected": connected,
            "last_message": last_message,
            "error": error,
            "ready": ready,
            "print": print_data,
            "ams": ams_data,
            "raw": state,
        }
