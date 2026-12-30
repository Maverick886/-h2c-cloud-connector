"""Measure the electricity of finished print jobs with a smart plug in Home Assistant.

The energy meter counts every watt hour but only reports about twice an hour.
The power sensor reports changes at once. So the meter gives the amount, and
the power curve splits the reports in which a print started or ended.
"""
import logging
import re
import time
from datetime import datetime, timezone

import requests

from app.consumption import _timestamp, is_running, task_key

LOGGER = logging.getLogger("h2c_cloud_connector.energy")
API = "http://supervisor/core/api/history/period/"
WAIT_SECONDS = 45 * 60  # Last meter report after a print.
MAX_GAP = 75 * 60  # Longer pauses between meter reports mean missing data.
HISTORY_SECONDS = 9 * 86400  # Home Assistant keeps the raw history for 10 days.
MIN_WATTS = 5  # Less on average: the printer was not on this plug.


def sensor_name(value):
    name = str(value or "").strip().lower()
    return name if re.fullmatch(r"sensor\.[a-z0-9_]+", name) else ""


def _iso(moment):
    return datetime.fromtimestamp(moment, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def parse_history(rows):
    """[(time, value or None)] of one sensor, oldest first."""
    points = []
    for row in rows:
        moment = _timestamp(row.get("last_changed") or row.get("last_updated"))
        if moment is None:
            continue
        try:
            value = float(row.get("state"))
            value = value if 0 <= value < 1e9 else None
        except (TypeError, ValueError):
            value = None
        points.append((moment, value))
    return sorted(points, key=lambda p: p[0])


def power_kwh(power, start, end):
    """Area below the power curve. Every value counts until the next one."""
    total = 0.0
    for index, (moment, watts) in enumerate(power):
        after = power[index + 1][0] if index + 1 < len(power) else end
        seconds = min(after, end) - max(moment, start)
        if watts and seconds > 0:
            total += watts * seconds
    return total / 3_600_000


def print_kwh(meter, power, start, end):
    """Return (kWh, complete) for the time of a print."""
    meter = [p for p in meter if p[1] is not None]
    total, complete = 0.0, True
    for (first, old), (last, new) in zip(meter, meter[1:]):
        left, right = max(first, start), min(last, end)
        if right <= left:
            continue
        used = new - old if new >= old else new  # The counter restarts with Home Assistant.
        if (left, right) != (first, last):
            whole = power_kwh(power, first, last)
            used *= power_kwh(power, left, right) / whole if whole else (right - left) / (last - first)
        total += used
        complete = complete and right - left <= MAX_GAP
    # Parts without meter reports use the power curve only.
    covered = (meter[0][0], meter[-1][0]) if meter else (end, end)
    for left, right in ((start, min(end, covered[0])), (max(start, covered[1]), end)):
        if right > left:
            total += power_kwh(power, left, right)
            complete = complete and right - left <= WAIT_SECONDS
    return total, complete


class EnergyStore:
    def __init__(self, inventory, power_sensor="", energy_sensor="", token=""):
        self.inventory, self.token = inventory, token
        self.power_sensor, self.energy_sensor = sensor_name(power_sensor), sensor_name(energy_sensor)
        with inventory.connect() as db:
            db.execute("""CREATE TABLE IF NOT EXISTS print_energy (
                task_id TEXT PRIMARY KEY, started REAL NOT NULL, ended REAL NOT NULL,
                kwh REAL, complete INTEGER NOT NULL DEFAULT 0)""")

    @property
    def active(self):
        return bool(self.token and (self.power_sensor or self.energy_sensor))

    def _history(self, start, end):
        names = [n for n in (self.energy_sensor, self.power_sensor) if n]
        reply = requests.get(API + _iso(start), timeout=30, headers={"Authorization": f"Bearer {self.token}"},
                             params={"filter_entity_id": ",".join(names), "end_time": _iso(end),
                                     "minimal_response": "", "no_attributes": "", "significant_changes_only": "0"})
        reply.raise_for_status()
        found = {rows[0].get("entity_id"): parse_history(rows) for rows in reply.json() if rows}
        return found.get(self.energy_sensor, []), found.get(self.power_sensor, [])

    def process(self, tasks, gcode_state="", now=None):
        """Store time and energy of finished jobs. Return the number of new measurements."""
        if not self.active:
            return 0
        now = time.time() if now is None else now
        with self.inventory.connect() as db:
            known = {row[0] for row in db.execute("SELECT task_id FROM print_energy")}
        added = 0
        for index, task in enumerate(tasks):
            key, start, end = task_key(task), _timestamp(task.get("startTime")), _timestamp(task.get("endTime"))
            if (not key or key in known or is_running(task, index == 0, gcode_state)
                    or not start or not end or end <= start or now - end > HISTORY_SECONDS):
                continue
            meter, power = self._history(start - 7200, min(now, end + WAIT_SECONDS))
            if now - end < WAIT_SECONDS and not any(p[0] >= end and p[1] is not None for p in meter):
                continue  # The last meter report is still to come.
            kwh, complete = print_kwh(meter, power, start, end)
            if kwh * 3_600_000 / (end - start) < MIN_WATTS:
                kwh, complete = None, False
            with self.inventory.connect() as db:
                db.execute("INSERT OR IGNORE INTO print_energy VALUES(?,?,?,?,?)",
                           (key, start, end, None if kwh is None else round(kwh, 4), int(complete)))
            added += kwh is not None
        return added

    def result(self, task, now=None):
        """What the app shows for a job, or None while nothing is stored."""
        with self.inventory.connect() as db:
            row = db.execute("SELECT * FROM print_energy WHERE task_id=?", (task_key(task),)).fetchone()
        if row:
            return {"state": "none"} if row["kwh"] is None else {
                "state": "measured", "kwh": row["kwh"], "complete": bool(row["complete"]),
                "start": _iso(row["started"]), "end": _iso(row["ended"])}
        end = _timestamp(task.get("endTime"))
        recent = end and (time.time() if now is None else now) - end < WAIT_SECONDS + 600
        return {"state": "waiting" if self.active and recent else "none"}
