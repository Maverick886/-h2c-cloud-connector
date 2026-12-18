import unittest

from app.cloud import BambuCloudClient


class DeviceResponseTests(unittest.TestCase):
    def test_extracts_plain_list(self):
        rows = [{"dev_id": "A1"}, {"dev_id": "B2"}]
        self.assertEqual(BambuCloudClient._extract_device_list(rows), rows)

    def test_extracts_devices_envelope(self):
        rows = [{"dev_id": "A1"}]
        self.assertEqual(
            BambuCloudClient._extract_device_list({"devices": rows}),
            rows,
        )

    def test_extracts_nested_data_envelope(self):
        rows = [{"dev_id": "A1"}]
        self.assertEqual(
            BambuCloudClient._extract_device_list({"data": {"devices": rows}}),
            rows,
        )

    def test_ignores_non_device_values(self):
        self.assertEqual(BambuCloudClient._extract_device_list({"message": "ok"}), [])

    def test_first_non_empty_alias(self):
        self.assertEqual(
            BambuCloudClient._first({"dev_id": "", "device_id": "H2C123"}, "dev_id", "device_id"),
            "H2C123",
        )


if __name__ == "__main__":
    unittest.main()
