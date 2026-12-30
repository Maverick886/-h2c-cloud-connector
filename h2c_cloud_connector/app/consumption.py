"""Book filament use of finished print jobs and store weights and prices.

Bambu Cloud reports slicer estimates per AMS slot. Finished jobs are booked on
the spool that was in the slot. Everything uncertain (aborted jobs, unknown
spools, jobs missed while Roger was off) stays open for the user to decide.
"""
import json
import logging
import math
import re
import time
from datetime import datetime, timezone

from app.inventory import InventoryError

LOGGER = logging.getLogger("h2c_cloud_connector.consumption")
FINISHED, FAILED = 2, 3
RECENT_SECONDS = 15 * 60
RUNNING_STATES = {"RUNNING", "PAUSE", "PREPARE", "SLICING"}
DEFAULT_PRICES = {"PLA": {"buy_kg": 0, "sell_g": 0.05}}
COST_FIELDS = {"watt": (5000, "Verbrauch"), "kwh": (10, "Strompreis"), "wear_hour": (1000, "Verschleiß"),
               "labor_hour": (1000, "Stundenlohn"), "markup": (10000, "Aufschlag")}
KWH_PRICE = 0.2173  # Euro, as of December 2026


def _timestamp(value):
    try:
        moment = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError:
        return None
    return (moment if moment.tzinfo else moment.replace(tzinfo=timezone.utc)).timestamp()


def _number(value, low, high, message):
    try:
        number = float(str(value).replace(",", "."))
    except (TypeError, ValueError) as exc:
        raise InventoryError(message) from exc
    if not math.isfinite(number) or not low <= number <= high:
        raise InventoryError(message)
    return number


def task_key(task):
    return str(next((task[k] for k in ("id", "task_id", "job_id") if task.get(k)), ""))


def task_slot(item):
    """Return (ams_id, slot_id) as used by the live AMS report, or None."""
    try:
        if item.get("amsId") is not None and item.get("slotId") is not None:
            ams, slot = int(item["amsId"]), int(item["slotId"])
        else:
            position = int(item.get("ams", -1))
            ams, slot = divmod(position, 4) if 0 <= position < 28 else (position, 0)
    except (TypeError, ValueError):
        return None
    return (str(ams), str(slot)) if 0 <= ams < 254 and 0 <= slot < 4 else None


def is_running(task, newest, gcode_state):
    # A job that is still printing can carry endTime == startTime.
    start, end = _timestamp(task.get("startTime")), _timestamp(task.get("endTime"))
    return task.get("status") not in (FINISHED, FAILED) or bool(
        str(gcode_state).upper() in RUNNING_STATES and start and end and end - start < 60 and newest)


def base_material(value):
    return re.split(r"\s", str(value or "").strip().upper())[0]


class ConsumptionStore:
    def __init__(self, inventory):
        self.inventory = inventory
        with inventory.connect() as db:
            db.executescript("""
            CREATE TABLE IF NOT EXISTS print_usage (
              task_id TEXT NOT NULL, item INTEGER NOT NULL, title TEXT NOT NULL DEFAULT '',
              slot TEXT NOT NULL DEFAULT '', material TEXT NOT NULL DEFAULT '',
              grams REAL NOT NULL DEFAULT 0, booked REAL NOT NULL DEFAULT 0,
              spool_id INTEGER, state TEXT NOT NULL, PRIMARY KEY(task_id, item));
            CREATE TABLE IF NOT EXISTS print_slots (task_id TEXT PRIMARY KEY, slots TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value TEXT NOT NULL);
            """)
            columns = {row["name"] for row in db.execute("PRAGMA table_info(spools)")}
            if "empty_weight" not in columns:
                db.execute("ALTER TABLE spools ADD COLUMN empty_weight REAL")
            if "low_notified" not in columns:
                db.execute("ALTER TABLE spools ADD COLUMN low_notified INTEGER NOT NULL DEFAULT 0")
            if not db.execute("SELECT 1 FROM settings WHERE key='kwh_1_17'").fetchone():
                # Enter the electricity price once. Later changes in the app stay.
                row = db.execute("SELECT value FROM settings WHERE key='costs'").fetchone()
                costs = {**(json.loads(row["value"]) if row else {}), "kwh": KWH_PRICE}
                db.execute("INSERT OR REPLACE INTO settings VALUES('costs',?)", (json.dumps(costs),))
                db.execute("INSERT INTO settings VALUES('kwh_1_17','1')")
            if not db.execute("SELECT 1 FROM settings WHERE key='kwh_1_18_1'").fetchone():
                # A page from before the update may have saved an empty price.
                row = db.execute("SELECT value FROM settings WHERE key='costs'").fetchone()
                costs = json.loads(row["value"]) if row else {}
                if not costs.get("kwh"):
                    db.execute("INSERT OR REPLACE INTO settings VALUES('costs',?)", (json.dumps({**costs, "kwh": KWH_PRICE}),))
                db.execute("INSERT INTO settings VALUES('kwh_1_18_1','1')")

    # Weights -----------------------------------------------------------------
    def set_weight(self, spool_id, scale, empty):
        scale = _number(scale, 0, 20000, "Bitte ein gültiges Gewicht in Gramm eingeben.")
        empty = _number(empty or 0, 0, 5000, "Bitte ein gültiges Leergewicht in Gramm eingeben.")
        if empty > scale:
            raise InventoryError("Die Leerspule kann nicht schwerer sein als die ganze Rolle.")
        rest = round(scale - empty, 1)
        with self.inventory.connect() as db:
            changed = db.execute("""UPDATE spools SET remaining_weight=?, empty_weight=?,
                                    initial_weight=MAX(initial_weight,?) WHERE id=? AND active=1""",
                                 (rest, empty or None, rest, spool_id)).rowcount
        if not changed:
            raise InventoryError("Spule wurde nicht gefunden.")
        return rest

    def store_measured(self, slots):
        """Keep the last weight the printer measured for Bambu spools."""
        with self.inventory.connect() as db:
            for info in slots.values():
                if info["measured"]:
                    db.execute("UPDATE spools SET initial_weight=?, remaining_weight=? WHERE id=?",
                               (info["initial"], info["rest"], info["spool"]))

    def slots(self, device, ams):
        """Map "ams:slot" to the matched spool of the live AMS report."""
        trays = {}
        for ui, unit in enumerate(ams.get("ams") or []):
            for si, tray in enumerate((unit.get("tray") or []) if isinstance(unit, dict) else []):
                if isinstance(tray, dict):
                    trays[f"{unit.get('id', ui)}:{tray.get('id', si)}"] = tray
        result = {}
        for match in self.inventory.match(device, ams):
            if match["status"] != "matched":
                continue
            key = f"{match['ams_id']}:{match['slot_id']}"
            tray = trays.get(key, {})
            try:
                initial, percent = float(tray.get("tray_weight") or 0), float(tray.get("remain", -1))
            except (TypeError, ValueError):
                initial, percent = 0, -1
            measured = bool(match["spool"]["is_bambu"] and initial > 0 and 0 <= percent <= 100)
            result[key] = {"spool": match["spool"]["id"], "measured": measured,
                           "initial": initial, "rest": round(initial * percent / 100, 1)}
        return result

    # Print jobs --------------------------------------------------------------
    def process(self, device, tasks, slots, gcode_state="", now=None):
        """Handle new cloud jobs. Return the number of automatic bookings."""
        now = time.time() if now is None else now
        booked = 0
        with self.inventory.connect() as db:
            baseline_key = f"baseline:{device}"
            first_run = not db.execute("SELECT 1 FROM settings WHERE key=?", (baseline_key,)).fetchone()
            known = {row[0] for row in db.execute("SELECT DISTINCT task_id FROM print_usage")}
            for task in tasks:
                key = task_key(task)
                if not key or key in known:
                    continue
                end, status = _timestamp(task.get("endTime")), task.get("status")
                running = is_running(task, task is tasks[0], gcode_state)
                row = db.execute("SELECT slots FROM print_slots WHERE task_id=?", (key,)).fetchone()
                seen = json.loads(row["slots"]) if row else {}
                if running or (end and now - end < RECENT_SECONDS):
                    # The spool seen first stays: it was loaded when the job ran.
                    seen = {**slots, **seen}
                if running:
                    db.execute("INSERT OR REPLACE INTO print_slots VALUES(?,?)", (key, json.dumps(seen)))
                    continue
                details = [d for d in task.get("amsDetailMapping") or [] if isinstance(d, dict)]
                title = str(task.get("title") or "Druckauftrag")[:200]
                if first_run or not details:
                    # Jobs from before the first start are never booked afterwards.
                    db.execute("INSERT INTO print_usage(task_id,item,title,state) VALUES(?,0,?,'skipped')", (key, title))
                    continue
                for index, detail in enumerate(details):
                    try:
                        grams = max(0.0, float(detail.get("weight") or 0))
                    except (TypeError, ValueError):
                        grams = 0.0
                    place = task_slot(detail)
                    slot = ":".join(place) if place else ""
                    info = seen.get(slot)
                    material = base_material(detail.get("targetFilamentType") or detail.get("filamentType"))
                    state, amount = "open", 0.0
                    if info and info["measured"]:
                        state = "measured"
                    elif info and status == FINISHED:
                        state, amount = "booked", self._take(db, info["spool"], grams)
                        booked += 1
                    db.execute("INSERT INTO print_usage VALUES(?,?,?,?,?,?,?,?,?)",
                               (key, index, title, slot, material, grams, amount,
                                info["spool"] if info else None, state))
                db.execute("DELETE FROM print_slots WHERE task_id=?", (key,))
            if first_run:
                db.execute("INSERT INTO settings VALUES(?,'1')", (baseline_key,))
        return booked

    @staticmethod
    def _take(db, spool_id, grams):
        row = db.execute("SELECT remaining_weight FROM spools WHERE id=? AND active=1", (spool_id,)).fetchone()
        if not row:
            return 0.0
        amount = min(grams, max(0.0, row["remaining_weight"]))
        db.execute("UPDATE spools SET remaining_weight=ROUND(remaining_weight-?,2) WHERE id=?", (amount, spool_id))
        return amount

    def usage(self):
        result = {}
        with self.inventory.connect() as db:
            for row in db.execute("""SELECT u.*, f.inventory_number, f.color_name, f.manufacturer
                                     FROM print_usage u LEFT JOIN spools s ON s.id=u.spool_id
                                     LEFT JOIN filaments f ON f.id=s.filament_id
                                     WHERE u.state<>'skipped' ORDER BY u.item"""):
                item = dict(row)
                item["spool_label"] = " ".join(str(v) for v in (
                    item.pop("manufacturer"), item.pop("inventory_number") or item["color_name"]) if v)
                item.pop("color_name")
                result.setdefault(item["task_id"], []).append(item)
        return result

    def decide(self, task_id, item, action, spool_id=None, grams=None):
        with self.inventory.connect() as db:
            row = db.execute("SELECT * FROM print_usage WHERE task_id=? AND item=?", (str(task_id), int(item))).fetchone()
            if not row:
                raise InventoryError("Druckeintrag wurde nicht gefunden.")
            if action == "undo" and row["state"] in ("booked", "ignored"):
                if row["state"] == "booked":
                    db.execute("UPDATE spools SET remaining_weight=ROUND(remaining_weight+?,2) WHERE id=?",
                               (row["booked"], row["spool_id"]))
                values = ("open", 0, row["spool_id"], row["grams"])
            elif action == "ignore" and row["state"] == "open":
                values = ("ignored", 0, row["spool_id"], row["grams"])
            elif action == "book" and row["state"] == "open":
                grams = _number(grams, 0, 20000, "Bitte eine gültige Menge in Gramm eingeben.")
                if not db.execute("SELECT 1 FROM spools WHERE id=? AND active=1", (spool_id,)).fetchone():
                    raise InventoryError("Bitte eine Spule auswählen.")
                values = ("booked", self._take(db, spool_id, grams), spool_id, grams)
            else:
                raise InventoryError("Dieser Eintrag wurde schon bearbeitet. Bitte neu laden.")
            db.execute("UPDATE print_usage SET state=?,booked=?,spool_id=?,grams=? WHERE task_id=? AND item=?",
                       (*values, str(task_id), int(item)))

    # Low stock ---------------------------------------------------------------
    def newly_low(self, limit):
        """Return spools that dropped below the limit since the last call."""
        with self.inventory.connect() as db:
            db.execute("UPDATE spools SET low_notified=0 WHERE remaining_weight>?", (limit,))
            rows = [dict(r) for r in db.execute("""SELECT s.id, s.remaining_weight, f.inventory_number,
                f.manufacturer, f.material, f.color_name FROM spools s JOIN filaments f ON f.id=s.filament_id
                WHERE s.active=1 AND s.low_notified=0 AND s.remaining_weight<=?""", (limit,))]
        return rows

    def mark_notified(self, ids):
        with self.inventory.connect() as db:
            db.executemany("UPDATE spools SET low_notified=1 WHERE id=?", [(i,) for i in ids])

    # Prices ------------------------------------------------------------------
    def prices(self):
        with self.inventory.connect() as db:
            row = db.execute("SELECT value FROM settings WHERE key='prices'").fetchone()
        return json.loads(row["value"]) if row else dict(DEFAULT_PRICES)

    def set_prices(self, data):
        if not isinstance(data, dict) or len(data) > 50:
            raise InventoryError("Die Preisliste ist ungültig.")
        prices = {}
        for material, entry in data.items():
            name = base_material(material)[:30]
            if name and isinstance(entry, dict):
                message = f"Bitte gültige Preise für {name} eingeben."
                prices[name] = {"buy_kg": _number(entry.get("buy_kg") or 0, 0, 10000, message),
                                "sell_g": _number(entry.get("sell_g") or 0, 0, 1000, message)}
        with self.inventory.connect() as db:
            db.execute("INSERT OR REPLACE INTO settings VALUES('prices',?)", (json.dumps(prices),))
        return prices

    def costs(self):
        """Fixed values of the cost calculator. 0 means not used."""
        with self.inventory.connect() as db:
            row = db.execute("SELECT value FROM settings WHERE key='costs'").fetchone()
        return {**dict.fromkeys(COST_FIELDS, 0), **(json.loads(row["value"]) if row else {})}

    def set_costs(self, data):
        if not isinstance(data, dict):
            raise InventoryError("Die Kostenwerte sind ungültig.")
        costs = {key: _number(data.get(key) or 0, 0, high, f"{label}: Bitte eine gültige Zahl bis {high} eingeben.")
                 for key, (high, label) in COST_FIELDS.items()}
        with self.inventory.connect() as db:
            db.execute("INSERT OR REPLACE INTO settings VALUES('costs',?)", (json.dumps(costs),))
        return costs
