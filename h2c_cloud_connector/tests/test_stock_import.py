import base64
import io
import tempfile
import unittest
from pathlib import Path

from openpyxl import Workbook

from app.bambu_catalog import load_rfid_catalog
from app.inventory import InventoryError, InventoryStore
from app.stock_import import decode_workbook, parse_workbook

CATALOG = load_rfid_catalog()


def workbook(*rows):
    book = Workbook()
    for row in rows:
        book.active.append(row)
    out = io.BytesIO()
    book.save(out)
    return out.getvalue()


class StockImportTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.store = InventoryStore(str(Path(self.tmp.name) / "inventory.db"))
        self.rows = parse_workbook(workbook(
            [None, None, None, None, None, None, None, "Nachbestellen (Shop)"],
            [None, 101, "Overtune", "PLA", "Matt", "Rot", None, "https://example.com/rot"],
            [None],
            [None, 119, "Bambulab", "PLA", "Matt", "Schwarz"],
            [None, 10502, "Bambu Lab", "PLA", "Basic", "Mistelgrün", None, "ID noch nicht verifiziert"],
        ), CATALOG)

    def test_parse(self):
        self.assertEqual([r["number"] for r in self.rows], ["101", "119", "10502"])
        self.assertEqual(self.rows[0]["product_url"], "https://example.com/rot")
        self.assertEqual([r["is_bambu"] for r in self.rows], [False, False, True])
        self.assertEqual(self.rows[2]["color_name"], "Mistelzweig-Grün")
        self.assertEqual(self.rows[2]["product_url"], "")

    def test_preview_does_not_write(self):
        new, existing = self.store.import_rows(self.rows, True)
        self.assertEqual((len(new), len(existing)), (3, 0))
        self.assertEqual(self.store.spools(), [])

    def test_existing_spool_is_untouched_and_import_is_repeatable(self):
        self.store.create_item({"number": "101", "manufacturer": "Eigener", "material": "PLA"})
        self.store.import_rows(self.rows, False, True)
        spools = {s["inventory_number"]: s for s in self.store.spools()}
        self.assertEqual(set(spools), {"101", "119"})
        self.assertEqual(spools["101"]["manufacturer"], "Eigener")
        self.assertFalse(spools["119"]["is_bambu"])
        self.store.import_rows(self.rows, False, True)
        self.assertEqual(len(self.store.spools()), 2)

    def test_scan_completes_imported_bambu_roll_once(self):
        self.store.import_rows(self.rows, True, True)
        roll = next(s for s in self.store.spools() if s["is_bambu"])
        self.assertIsNone(roll["inventory_number"])
        scan = {"name": "Mistelzweig-Grün", "color_name": "Mistelzweig-Grün", "material": "PLA Basic",
                "color_hex": "3F8E43", "bambu_profile_code": "GFA00"}
        self.assertEqual(self.store.add_bambu_spool({**scan, "bambu_tray_uuid": "AA11"}), roll["id"])
        self.assertNotEqual(self.store.add_bambu_spool({**scan, "bambu_tray_uuid": "BB22"}), roll["id"])
        self.assertEqual(sum(s["is_bambu"] for s in self.store.spools()), 2)

    def test_known_bambu_color_is_skipped(self):
        self.store.add_bambu_spool({"name": "Mein Grün", "material": "PLA Basic",
                                    "color_hex": "3F8E43", "bambu_tray_uuid": "AA11"})
        new, existing = self.store.import_rows(self.rows, True)
        self.assertEqual([r["number"] for r in existing], ["10502"])

    def test_invalid_files(self):
        for payload in ("", "%%%", base64.b64encode(b"kein excel").decode()):
            with self.assertRaises(InventoryError):
                parse_workbook(decode_workbook(payload), CATALOG)
        with self.assertRaises(InventoryError):
            parse_workbook(workbook(["Nur Text"]), CATALOG)


if __name__ == "__main__":
    unittest.main()
