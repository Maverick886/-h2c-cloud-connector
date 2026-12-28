import sqlite3
import tempfile
import unittest
from pathlib import Path

from app.consumption import ConsumptionStore
from app.inventory import InventoryStore

RED = {"id": "1", "state": 11, "tray_type": "PLA", "tray_color": "D01818FF", "tray_info_idx": "GFL99"}
CHIP = "AABBCCDDEEFF00112233445566778899"


class RollChangeTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = str(Path(self.tmp.name) / "i.db")
        self.inv = InventoryStore(self.path)
        self.ids = {n: self.inv.create_item({"number": n, "manufacturer": "Test", "material": m, "color_name": c})
                    for n, m, c in (("101", "PLA", "Rot"), ("103", "PLA", "Blau"), ("111", "PLA Matt", "Weiß"),
                                    ("201", "PETG", "Weiß"), ("503", "TPU", "Blau"))}
        self.inv.assign("P", "0", "1", self.ids["101"], RED)

    def slot(self, **change):
        return self.inv.match("P", {"ams": [{"id": "0", "tray": [{**RED, **change}]}]})[0]

    def test_same_roll_stays_assigned(self):
        self.assertEqual(self.slot()["match_method"], "manual_assignment")
        self.assertEqual(self.slot(remain=40, tag_uid="A1B2")["status"], "matched")

    def test_new_color_asks_and_suggests_fitting_spool(self):
        item = self.slot(tray_color="1040C0FF")
        self.assertEqual((item["status"], item["spool"], item["changes"]), ("changed", None, ["color"]))
        self.assertEqual(item["previous_spool"]["id"], self.ids["101"])
        self.assertEqual([s["id"] for s in item["suggestions"]], [self.ids["103"]])

    def test_umlaut_color_and_finish_are_understood(self):
        self.assertEqual([s["id"] for s in self.slot(tray_color="FFFFFFFF")["suggestions"]], [self.ids["111"]])

    def test_new_material_and_profile_are_detected(self):
        self.assertEqual(self.slot(tray_type="PETG", tray_info_idx="GFG99")["changes"], ["material", "profile"])

    def test_answer_ends_the_question(self):
        blue = {**RED, "tray_color": "1040C0FF"}
        for number in ("103", "101"):
            self.inv.assign("P", "0", "1", self.ids[number], blue)
            self.assertEqual(self.slot(tray_color="1040C0FF")["spool"]["id"], self.ids[number])

    def test_empty_or_unconfigured_slot_does_not_ask(self):
        self.assertEqual(self.slot(state=9)["status"], "empty")
        self.assertEqual(self.slot(tray_type="", tray_color="00000000")["status"], "matched")
        self.assertEqual(self.slot()["status"], "matched")

    def test_number_in_printer_label_is_used_without_asking(self):
        item = self.slot(tray_color="1040C0FF", tray_id_name="Test PLA 103")
        self.assertEqual((item["spool"]["id"], item["match_method"]), (self.ids["103"], "inventory_number"))

    def test_known_chip_is_used_and_unknown_chip_asks(self):
        self.assertEqual(self.slot(tray_uuid=CHIP)["changes"], ["chip"])
        self.assertEqual(self.slot(tray_uuid=CHIP)["suggestions"], [])
        bambu = self.inv.add_bambu_spool({"name": "Rot", "material": "PLA", "bambu_tray_uuid": CHIP})
        self.assertEqual(self.slot(tray_uuid=CHIP)["spool"]["id"], bambu)

    def test_old_database_takes_current_state_first(self):
        with sqlite3.connect(self.path) as db:
            db.execute("ALTER TABLE slot_assignments DROP COLUMN seen")
        self.inv = InventoryStore(self.path)
        self.assertEqual(self.slot(tray_color="1040C0FF")["status"], "matched")
        self.assertEqual(self.slot()["status"], "changed")

    def test_print_after_change_stays_open(self):
        store = ConsumptionStore(self.inv)
        store.process("P", [], {}, now=0)
        ams = {"ams": [{"id": "0", "tray": [{**RED, "tray_color": "1040C0FF"}]}]}
        job = {"id": "7", "status": 2, "startTime": "2025-12-25T14:00:00Z", "endTime": "2025-12-25T15:55:00Z",
               "amsDetailMapping": [{"amsId": 0, "slotId": 1, "weight": 50, "filamentType": "PLA"}]}
        self.assertEqual(store.slots("P", ams), {})
        self.assertEqual(store.process("P", [job], store.slots("P", ams), now=1766678400), 0)
        self.assertEqual(store.usage()["7"][0]["state"], "open")
        self.assertTrue(all(s["remaining_weight"] == 1000 for s in self.inv.spools()))
