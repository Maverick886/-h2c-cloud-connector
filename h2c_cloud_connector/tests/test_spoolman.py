import unittest

from app.spoolman import match_ams_to_spools


class SpoolmanMatchingTests(unittest.TestCase):
    def setUp(self):
        self.spools = [
            {
                "id": 21,
                "remaining_weight": 480,
                "initial_weight": 1000,
                "tags": [{"uid": "BD98E33B00000100"}],
                "filament": {
                    "id": 7, "name": "PLA Matte", "material": "PLA",
                    "color_hex": "057748", "vendor": {"name": "Bambu Lab"}
                },
            },
            {
                "id": 22,
                "remaining_weight": 950,
                "initial_weight": 1000,
                "tags": [],
                "filament": {
                    "id": 8, "name": "PLA Basic", "material": "PLA",
                    "color_hex": "00A040", "vendor": {"name": "Bambu Lab"}
                },
            },
        ]

    def test_exact_rfid_tag_match(self):
        ams = {"ams": [{"id": "1", "tray": [{
            "id": "1", "state": 11, "tray_type": "PLA",
            "tray_sub_brands": "PLA Matte", "tag_uid": "BD98E33B00000100",
            "tray_uuid": "1D8882C389D74146874A166B0A1A649F"
        }]}]}
        result = match_ams_to_spools(ams, self.spools)
        self.assertEqual(result[0]["status"], "matched")
        self.assertEqual(result[0]["match_method"], "rfid")
        self.assertEqual(result[0]["spool"]["id"], 21)

    def test_bambu_tray_uuid_is_not_mistaken_for_rfid(self):
        ams = {"ams": [{"id": "0", "tray": [{
            "id": "0", "state": 11, "tray_type": "PLA",
            "tray_sub_brands": "PLA Matte",
            "tray_uuid": "BD98E33B00000100"
        }]}]}
        result = match_ams_to_spools(ams, self.spools)
        self.assertNotEqual(result[0]["match_method"], "rfid")

    def test_color_and_material_create_suggestion(self):
        ams = {"ams": [{"id": "0", "tray": [{
            "id": "1", "state": 11, "tray_type": "PLA",
            "tray_sub_brands": "PLA Basic", "tray_color": "00A040FF",
            "tag_uid": "0000000000000000"
        }]}]}
        result = match_ams_to_spools(ams, self.spools)
        self.assertEqual(result[0]["status"], "suggestion")
        self.assertEqual(result[0]["spool"]["id"], 22)

    def test_empty_slot_is_not_matched(self):
        ams = {"ams": [{"id": "0", "tray": [{"id": "3", "state": 9}]}]}
        result = match_ams_to_spools(ams, self.spools)
        self.assertEqual(result[0]["status"], "empty")


if __name__ == "__main__":
    unittest.main()
