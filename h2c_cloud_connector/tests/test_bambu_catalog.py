import unittest

from app.bambu_catalog import resolve_bambu_color


class BambuCatalogTests(unittest.TestCase):

    def test_exact_rfid_variant_returns_german_color_name(self):
        item = resolve_bambu_color(
            "A00-G2", "GFA00", "G2", "3F8E43FF",
            {"A00-G2": {"id": "A00-G2", "color_name": "Mistletoe Green",
                        "product": "PLA Basic", "material": "PLA",
                        "color_hex": "3F8E43FF"}},
            {})
        self.assertEqual(item["color_name"], "Mistelzweig-Grün")
        self.assertEqual(item["color_name_original"], "Mistletoe Green")
        self.assertEqual(item["material"], "PLA Basic")

    def test_exact_rfid_variant_resolves_name_and_product(self):
        item = resolve_bambu_color(
            "S05-C0", "GFS05", "C0", "00000000",
            {"S05-C0": {"id": "S05-C0", "color_name": "Nature",
                        "product": "Support for PLA", "material": "PLA-S",
                        "color_hex": "00000000", "sku": "65102"}},
            {})
        self.assertEqual(item["color_name"], "Natur")
        self.assertEqual(item["material"], "Support for PLA")
        self.assertEqual(item["color_hex"], "00000000")

    def test_profile_catalog_remains_a_fallback(self):
        expected = {"color_name": "Elfenbeinweiß", "material": "PLA Matte"}
        item = resolve_bambu_color("A01-W2", "GFA01", "W2", "FFFFFFFF", {},
                                   {("GFA01", "W2"): expected})
        self.assertEqual(item["color_name"], expected["color_name"])
        self.assertEqual(item["color_name_original"], expected["color_name"])
        self.assertEqual(item["material"], expected["material"])

    def test_unknown_variant_returns_no_guessed_name(self):
        self.assertIsNone(resolve_bambu_color("UNKNOWN-X1", "GFA00", "X1",
                                              "ABCDEF", {}, {}))


if __name__ == "__main__":
    unittest.main()
