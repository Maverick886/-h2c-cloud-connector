import json
import unittest
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from app import telemetry


def message(payload):
    return SimpleNamespace(payload=json.dumps(payload).encode("utf-8"))


FULL = {"print": {"gcode_state": "IDLE", "ams": {"ams": [{"id": "0", "tray": []}]}}}


class TelemetryRefreshTests(unittest.TestCase):
    def setUp(self):
        patcher = patch.object(telemetry.mqtt, "Client", return_value=MagicMock())
        patcher.start()
        self.addCleanup(patcher.stop)
        clock = patch.object(telemetry.time, "monotonic", side_effect=lambda: self.now)
        self.now = 1000.0
        clock.start()
        self.addCleanup(clock.stop)
        self.t = telemetry.BambuCloudTelemetry("SERIAL0001", "1", "token")
        self.publish = self.t.client.publish

    def connect(self):
        self.t._on_connect(self.t.client, None, None, SimpleNamespace(is_failure=False), None)

    def test_requests_status_only_after_subscription(self):
        self.connect()
        self.publish.assert_not_called()
        self.t._on_subscribe(self.t.client, None, 1, [], None)
        self.publish.assert_called_once()
        self.assertEqual(json.loads(self.publish.call_args.args[1])["pushing"]["command"], "pushall")

    def test_message_without_ams_is_not_ready_and_is_retried(self):
        self.connect()
        self.t._on_subscribe(self.t.client, None, 1, [], None)
        self.t._on_message(None, None, message({"print": {"wifi_signal": "-50dBm"}}))
        self.assertIsNotNone(self.t.snapshot()["last_message"])
        self.assertFalse(self.t.snapshot()["ready"])
        self.assertFalse(self.t.request_refresh())
        self.now += telemetry.RETRY_SECONDS
        self.assertTrue(self.t.request_refresh())

    def test_ready_data_is_only_refreshed_on_demand_with_limit(self):
        self.connect()
        self.t._on_subscribe(self.t.client, None, 1, [], None)
        self.t._on_message(None, None, message(FULL))
        self.assertTrue(self.t.snapshot()["ready"])
        self.now += telemetry.RETRY_SECONDS
        self.assertFalse(self.t.request_refresh(force=True))
        self.now += telemetry.REFRESH_SECONDS
        self.assertFalse(self.t.request_refresh())
        self.assertTrue(self.t.request_refresh(force=True))

    def test_no_request_while_disconnected(self):
        self.assertFalse(self.t.request_refresh(force=True))
        self.publish.assert_not_called()


if __name__ == "__main__":
    unittest.main()
