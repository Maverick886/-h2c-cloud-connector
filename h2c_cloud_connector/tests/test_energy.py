import tempfile
import unittest
from pathlib import Path
from unittest import mock

from app.energy import EnergyStore, parse_history, power_kwh, print_kwh, sensor_name, _iso
from app.inventory import InventoryStore

T = 1766678400.0  # 2025-12-25T16:00:00Z
H = 3600.0
# 30 W idle, print from 16:10 to 18:10 with 300 W, meter report every 30 minutes.
START, END = T + 600, T + 600 + 2 * H
POWER = [(T - H, 30.0), (START, 300.0), (END, 30.0)]


def meter(until=END + H, reset=None):
    points, value, at = [(T - H, 1.0)], 1.0, T - H
    while at + 1800 <= until:
        step = power_kwh(POWER, at, at + 1800)
        at += 1800
        value = step if reset == at else value + step
        points.append((at, value))
    return points


def rows(name, points):
    return [{"entity_id": name, "state": str(v), "last_changed": _iso(t)} for t, v in points]


class EnergyTests(unittest.TestCase):
    def test_meter_reports_are_split_at_start_and_end(self):
        kwh, complete = print_kwh(meter(), POWER, START, END)
        self.assertAlmostEqual(kwh, 0.6, places=6)
        self.assertTrue(complete)

    def test_counter_restart_does_not_lose_energy(self):
        self.assertAlmostEqual(print_kwh(meter(reset=T + H), POWER, START, END)[0], 0.6, places=6)

    def test_plug_switched_off_after_print_uses_power_for_the_rest(self):
        kwh, complete = print_kwh(meter(until=END), POWER, START, END)
        self.assertAlmostEqual(kwh, 0.6, places=6)
        self.assertTrue(complete)

    def test_power_only_and_missing_reports_are_marked(self):
        kwh, complete = print_kwh([], POWER, START, END)
        self.assertAlmostEqual(kwh, 0.6, places=6)
        self.assertFalse(complete)
        self.assertFalse(print_kwh([p for p in meter() if not T < p[0] < END], POWER, START, END)[1])

    def test_meter_only_splits_by_time(self):
        self.assertGreater(print_kwh(meter(), [], START, END)[0], 0.5)

    def test_bad_states_are_ignored(self):
        self.assertEqual([v for _, v in parse_history([{"state": s, "last_changed": _iso(T)} for s in
                          ("unavailable", "nan", "-1", "2.5")])], [None, None, None, 2.5])
        self.assertEqual((sensor_name("sensor.3d_drucker_leistung"), sensor_name("a/b"), sensor_name("null")),
                         ("sensor.3d_drucker_leistung", "", ""))


class StoreTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.inv = InventoryStore(str(Path(self.tmp.name) / "i.db"))
        self.store = EnergyStore(self.inv, "sensor.w", "sensor.kwh", "t")
        self.task = {"id": 5, "status": 2, "startTime": _iso(START), "endTime": _iso(END)}

    def run_at(self, now, points=None, power=POWER, **kw):
        points = meter(until=now) if points is None else points
        reply = mock.Mock(json=lambda: [rows("sensor.kwh", points), rows("sensor.w", power)])
        with mock.patch("app.energy.requests.get", return_value=reply) as get:
            return self.store.process([self.task], now=now, **kw), get.call_count

    def test_waits_for_last_report_then_stores_once(self):
        self.assertEqual(self.run_at(END + 60), (0, 1))
        self.assertEqual(self.store.result(self.task, END + 60), {"state": "waiting"})
        self.assertEqual(self.run_at(END + 1800), (1, 1))
        self.assertEqual(self.run_at(END + 1900), (0, 0))
        result = self.store.result(self.task)
        self.assertEqual((result["state"], result["kwh"], result["complete"]), ("measured", 0.6, True))
        self.assertEqual((result["start"], result["end"]), (_iso(START), _iso(END)))

    def test_print_on_another_plug_has_no_measurement(self):
        self.assertEqual(self.run_at(END + H, [(T - H, 1.0)], [(T - H, 0.0)])[0], 0)
        self.assertEqual(self.store.result(self.task), {"state": "none"})

    def test_running_old_and_unconfigured_jobs_are_skipped(self):
        self.task["status"] = 1
        self.assertEqual(self.run_at(END + H), (0, 0))
        self.task["status"] = 2
        self.assertEqual(self.run_at(END + 20 * 86400), (0, 0))
        self.store = EnergyStore(self.inv, "", "", "t")
        self.assertEqual(self.run_at(END + H), (0, 0))


if __name__ == "__main__":
    unittest.main()
