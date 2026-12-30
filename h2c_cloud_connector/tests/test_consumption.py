import tempfile
import unittest
from pathlib import Path

from app.consumption import ConsumptionStore, task_slot
from app.inventory import InventoryError, InventoryStore

NOW = 1766678400.0  # 2025-12-25T16:00:00Z


def job(key, status=2, end="2025-12-25T15:55:00Z", details=None, start="2025-12-25T14:00:00Z"):
    return {"id": key, "title": "Teil", "status": status, "startTime": start, "endTime": end,
            "amsDetailMapping": details if details is not None else
            [{"amsId": 0, "slotId": 1, "weight": 100.5, "filamentType": "PLA"}]}


class ConsumptionTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.inv = InventoryStore(str(Path(self.tmp.name) / "i.db"))
        self.store = ConsumptionStore(self.inv)
        self.a = self.inv.create_item({"number": "102", "manufacturer": "Overtune", "material": "PLA"})
        self.b = self.inv.create_item({"number": "107", "manufacturer": "3DJake", "material": "PLA"})
        self.inv.assign("P", "0", "1", self.a)
        self.ams = {"ams": [{"id": "0", "tray": [{"id": "1", "state": 11, "tray_type": "PLA"}]}]}
        self.store.process("P", [job("alt")], {}, now=NOW)

    def rest(self, spool):
        return next(s["remaining_weight"] for s in self.inv.spools() if s["id"] == spool)

    def run_jobs(self, *jobs, slots=None, **kw):
        slots = self.store.slots("P", self.ams) if slots is None else slots
        return self.store.process("P", list(jobs), slots, now=kw.pop("now", NOW), **kw)

    def test_jobs_before_first_start_are_not_booked(self):
        self.run_jobs(job("alt"))
        self.assertEqual(self.rest(self.a), 1000)
        self.assertEqual(self.store.usage(), {})

    def test_finished_job_is_booked_once_and_can_be_undone(self):
        self.assertEqual(self.run_jobs(job("1")), 1)
        self.assertEqual(self.run_jobs(job("1")), 0)
        self.assertEqual(self.rest(self.a), 899.5)
        self.store.decide("1", 0, "undo")
        self.assertEqual(self.rest(self.a), 1000)
        with self.assertRaises(InventoryError):
            self.store.decide("1", 0, "undo")
        self.store.decide("1", 0, "book", self.b, "50,5")
        self.assertEqual((self.rest(self.a), self.rest(self.b)), (1000, 949.5))

    def test_spool_seen_while_printing_wins_over_later_change(self):
        self.run_jobs(job("1", status=1))
        self.inv.assign("P", "0", "1", self.b)
        self.run_jobs(job("1"), now=NOW + 7200)
        self.assertEqual((self.rest(self.a), self.rest(self.b)), (899.5, 1000))

    def test_running_job_with_equal_times_waits(self):
        same = job("1", start="2025-12-25T15:55:00Z")
        self.run_jobs(same, gcode_state="RUNNING")
        self.assertEqual(self.rest(self.a), 1000)
        self.run_jobs(job("1"), gcode_state="FINISH")
        self.assertEqual(self.rest(self.a), 899.5)

    def test_uncertain_jobs_stay_open(self):
        self.run_jobs(job("abbruch", status=3), job("unbekannt", details=[{"ams": 2, "weight": 5}]),
                      job("verpasst", end="2025-12-25T12:00:00Z", start="2025-12-25T11:00:00Z"))
        self.assertEqual({k: v[0]["state"] for k, v in self.store.usage().items()},
                         {"abbruch": "open", "unbekannt": "open", "verpasst": "open"})
        self.assertEqual(self.rest(self.a), 1000)

    def test_never_below_zero_and_undo_returns_real_amount(self):
        self.store.set_weight(self.a, 30, 0)
        self.run_jobs(job("1"))
        self.assertEqual(self.rest(self.a), 0)
        self.store.decide("1", 0, "undo")
        self.assertEqual(self.rest(self.a), 30)

    def test_measured_bambu_spool_is_not_booked(self):
        spool = self.inv.add_bambu_spool({"name": "Rot", "material": "PLA Basic", "bambu_tray_uuid": "AA11"})
        ams = {"ams": [{"id": "1", "tray": [{"id": "0", "tray_uuid": "AA11", "tray_weight": "1000", "remain": 64}]}]}
        slots = self.store.slots("P", ams)
        self.store.store_measured(slots)
        self.run_jobs(job("1", details=[{"ams": 4, "weight": 20}]), slots=slots)
        self.assertEqual(self.rest(spool), 640)
        self.assertEqual(self.store.usage()["1"][0]["state"], "measured")

    def test_weight(self):
        self.assertEqual(self.store.set_weight(self.a, "842,5", "200"), 642.5)
        for scale, empty in ((100, 200), ("abc", 0), (-1, 0), ("nan", 0)):
            with self.assertRaises(InventoryError):
                self.store.set_weight(self.a, scale, empty)

    def test_low_stock_is_reported_once_until_refilled(self):
        self.store.set_weight(self.a, 100, 0)
        low = self.store.newly_low(150)
        self.assertEqual([s["id"] for s in low], [self.a])
        self.store.mark_notified([self.a])
        self.assertEqual(self.store.newly_low(150), [])
        self.store.set_weight(self.a, 1000, 0)
        self.store.newly_low(150)
        self.store.set_weight(self.a, 100, 0)
        self.assertEqual(len(self.store.newly_low(150)), 1)

    def test_prices(self):
        self.assertEqual(self.store.prices()["PLA"]["sell_g"], 0.05)
        self.store.set_prices({"petg": {"buy_kg": "19,90", "sell_g": "0,06"}})
        self.assertEqual(self.store.prices(), {"PETG": {"buy_kg": 19.9, "sell_g": 0.06}})
        with self.assertRaises(InventoryError):
            self.store.set_prices({"PLA": {"sell_g": "x"}})

    def test_costs(self):
        self.assertEqual(self.store.costs(), {"watt": 0, "kwh": 0.2173, "wear_hour": 0, "labor_hour": 0, "markup": 0})
        self.store.set_costs({"watt": "200", "kwh": "0,32", "markup": ""})
        self.assertEqual(self.store.costs(), {"watt": 200, "kwh": 0.32, "wear_hour": 0, "labor_hour": 0, "markup": 0})
        with self.inv.connect() as db:
            db.execute("DELETE FROM settings WHERE key='kwh_1_18_1'")
        self.store.set_costs({"watt": "200", "kwh": ""})
        self.assertEqual(ConsumptionStore(self.inv).costs()["kwh"], 0.2173)  # Lost price comes back once.
        self.store.set_costs({"watt": "200", "kwh": "0,32", "markup": ""})
        self.assertEqual(ConsumptionStore(self.inv).costs()["kwh"], 0.32)  # Restart keeps the own price.
        for bad in ({"kwh": "x"}, {"kwh": -1}, {"watt": 9999}, []):
            with self.assertRaises(InventoryError):
                self.store.set_costs(bad)

    def test_slots(self):
        self.assertEqual(task_slot({"ams": 6}), ("1", "2"))
        self.assertEqual(task_slot({"ams": 128}), ("128", "0"))
        self.assertIsNone(task_slot({"ams": 254}))
        self.assertIsNone(task_slot({"amsId": 255, "slotId": 0}))


if __name__ == "__main__":
    unittest.main()
