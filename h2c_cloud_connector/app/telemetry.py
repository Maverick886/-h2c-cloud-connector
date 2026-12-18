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
        # Read-only status refresh request; no print or motion command.
        client.publish(
            f"device/{self.serial}/request",
            json.dumps({"pushing": {"command": "pushall"}}),
            qos=0,
        )
        LOGGER.info("Connected to Bambu Cloud MQTT for device ending %s.", self.serial[-4:])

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
        print_data = state.get("print", {}) if isinstance(state.get("print"), dict) else {}
        ams_data = print_data.get("ams", {}) if isinstance(print_data.get("ams"), dict) else {}
        return {
            "connected": connected,
            "last_message": last_message,
            "error": error,
            "print": print_data,
            "ams": ams_data,
            "raw": state,
        }
