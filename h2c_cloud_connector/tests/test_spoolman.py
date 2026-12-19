import unittest

from app.spoolman import match_ams_to_spools


class SpoolmanMatchingTests(unittest.TestCase):
    def setUp(self):
        self.spools = [
            {
                "id": 21,
                "comment": "Pa304e06",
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
                "comment": "P1117752",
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

    def test_profile_code_matches_spoolman_comment_exactly(self):
        ams = {"ams": [{"id": "1", "tray": [
            {"id": "0", "state": 11, "tray_type": "PLA",
             "tray_info_idx": "Pa304e06", "tray_color": "FFF144FF"}
        ]}]}
        result = match_ams_to_spools(ams, self.spools)
        self.assertEqual(result[0]["status"], "matched")
        self.assertEqual(result[0]["match_method"], "spoolman_comment_profile_code")
        self.assertEqual(result[0]["spool"]["id"], 21)

    def test_profile_code_matching_ignores_color_and_material(self):
        ams = {"ams": [{"id": "0", "tray": [{
            "id": "2", "state": 11, "tray_type": "ABS",
            "tray_info_idx": "P1117752", "tray_color": "000000FF"
        }]}]}
        result = match_ams_to_spools(ams, self.spools)
        self.assertEqual(result[0]["spool"]["id"], 22)
        self.assertEqual(result[0]["match_method"], "spoolman_comment_profile_code")

    def test_duplicate_profile_codes_are_ambiguous(self):
        duplicate = dict(self.spools[0], id=23)
        ams = {"ams": [{"id": "0", "tray": [{
            "id": "0", "state": 11, "tray_info_idx": "Pa304e06"
        }]}]}
        result = match_ams_to_spools(ams, self.spools + [duplicate])
        self.assertEqual(result[0]["status"], "ambiguous")
        self.assertEqual(result[0]["match_method"], "profile_code_conflict")

    def test_no_profile_code_does_not_use_color_suggestion(self):
        ams = {"ams": [{"id": "0", "tray": [{
            "id": "1", "state": 11, "tray_type": "PLA",
            "tray_color": "00A040FF"
        }]}]}
        result = match_ams_to_spools(ams, self.spools)
        self.assertEqual(result[0]["status"], "unmatched")
        self.assertEqual(result[0]["match_method"], "profile_code_unavailable")

    def test_empty_slot_is_not_matched(self):
        ams = {"ams": [{"id": "0", "tray": [{"id": "3", "state": 9}]}]}
        result = match_ams_to_spools(ams, self.spools)
        self.assertEqual(result[0]["status"], "empty")


if __name__ == "__main__":
    unittest.main()
