import unittest
import tempfile
from pathlib import Path

from app.bambu_catalog import resolve_bambu_color
from app.inventory import InventoryStore


class BambuCatalogTests(unittest.TestCase):
    def test_exact_rfid_variant_resolves_name_and_product(self):
        item = resolve_bambu_color(
            "S05-C0", "GFS05", "C0", "00000000",
            {"S05-C0": {"id": "S05-C0", "color_name": "Nature",
                        "product": "Support for PLA", "material": "PLA-S",
                        "color_hex": "00000000", "sku": "65102"}},
            {})
        self.assertEqual(item["color_name"], "Nature")
        self.assertEqual(item["material"], "Support for PLA")
        self.assertEqual(item["color_hex"], "00000000")

    def test_profile_catalog_remains_a_fallback(self):
        expected = {"color_name": "Elfenbeinweiß", "material": "PLA Matte"}
        item = resolve_bambu_color("A01-W2", "GFA01", "W2", "FFFFFFFF", {},
                                   {("GFA01", "W2"): expected})
        self.assertEqual(item, expected)

    def test_startup_sync_repairs_legacy_bambu_name_but_preserves_custom_name(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = InventoryStore(str(Path(tmp) / "inventory.db"))
            legacy_id = store.add_bambu_spool({
                "name": "A00-G2", "color_name": "A00-G2", "material": "PLA",
                "bambu_profile_code": "A00", "bambu_variant_code": "G2",
                "bambu_tray_uuid": "AABBCCDD"})
            custom_id = store.add_bambu_spool({
                "name": "Mein Sondername", "color_name": "Mein Sondername", "material": "PLA",
                "bambu_profile_code": "A00", "bambu_variant_code": "G2",
                "bambu_tray_uuid": "AABBCCEE"})
            updated = store.sync_bambu_catalog({
                "A00-G2": {"color_name": "Mistletoe Green", "product": "PLA Basic",
                           "color_hex": "3F8E43FF"}})
            self.assertEqual(updated, 1)
            spools = {s["id"]: s for s in store.spools()}
            self.assertEqual(spools[legacy_id]["name"], "Mistletoe Green")
            self.assertEqual(spools[legacy_id]["material"], "PLA Basic")
            self.assertEqual(spools[custom_id]["name"], "Mein Sondername")

    def test_unknown_variant_returns_no_guessed_name(self):
        self.assertIsNone(resolve_bambu_color("UNKNOWN-X1", "GFA00", "X1",
                                              "ABCDEF", {}, {}))


if __name__ == "__main__":
    unittest.main()
