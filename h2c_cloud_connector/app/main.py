"""H2C Cloud Connector HTTP service with an authenticated Home Assistant ingress UI."""
import base64
import io
import json
import logging
import os
import re
import secrets
import threading
import time
from http.cookies import CookieError, SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse, parse_qs

import requests
from PIL import Image

from app.cloud import BambuCloudClient, BambuCloudError
from app.telemetry import BambuCloudTelemetry
from app.inventory import InventoryStore, InventoryError
from app.app_access import AppAccess, SESSION_SECONDS
from app.consumption import ConsumptionStore, task_key
from app.energy import EnergyStore
from app import models
from app.stock_import import decode_workbook, parse_workbook
from app.bambu_catalog import load_rfid_catalog, resolve_bambu_color

try:
    with open(Path(__file__).with_name("bambu_color_catalog.json"), encoding="utf-8") as _catalog_file:
        BAMBU_COLOR_CATALOG = json.load(_catalog_file)
except (OSError, ValueError):
    BAMBU_COLOR_CATALOG = []
BAMBU_COLOR_LOOKUP = {(x.get("profile","").upper(), x.get("color_code","").upper()): x for x in BAMBU_COLOR_CATALOG}
BAMBU_RFID_CATALOG = load_rfid_catalog()

LEVEL = os.getenv("LOG_LEVEL", "info").upper()
APP_VERSION = os.getenv("APP_VERSION", "unknown")
logging.basicConfig(level=getattr(logging, LEVEL, logging.INFO),
                    format="%(asctime)s %(levelname)s %(message)s")
LOGGER = logging.getLogger("h2c_cloud_connector")
CONFIG_TOKEN = os.getenv("BAMBU_ACCESS_TOKEN", "").strip()
REGION = os.getenv("BAMBU_REGION", "global").strip().lower()
BASE_URL = "https://api.bambulab.cn" if REGION == "china" else "https://api.bambulab.com"
DATA_DIR = Path("/data")
TOKEN_FILE = DATA_DIR / "bambu_token.json"
PENDING_LOGIN = {}
TELEMETRY = {}
USER_AGENT = "H2C-Filament-Manager/1.0.0"
INVENTORY = InventoryStore(str(DATA_DIR / "filament_inventory.db"))
CONSUMPTION = ConsumptionStore(INVENTORY)
ENERGY = EnergyStore(INVENTORY, os.getenv("POWER_SENSOR"), os.getenv("ENERGY_SENSOR"), os.getenv("SUPERVISOR_TOKEN", ""))
APP_ACCESS = AppAccess(INVENTORY)
WEB_DIR = next((p for p in (Path(__file__).parent / "web", Path(__file__).parents[1] / "web") if p.is_dir()),
               Path(__file__).parent / "web")
APP_FILES = {"/manifest.webmanifest": "application/manifest+json",
             "/app-icon-180.png": "image/png", "/app-icon-512.png": "image/png"}
TELEMETRY_LOCK = threading.Lock()
POLL_SECONDS = 180
NOTIFY_SERVICE = os.getenv("NOTIFY_SERVICE", "").strip().removeprefix("notify.")
if not re.fullmatch(r"[a-z0-9_]+", NOTIFY_SERVICE) or NOTIFY_SERVICE == "null":
    NOTIFY_SERVICE = ""
try:
    LOW_STOCK_GRAMS = int(os.getenv("LOW_STOCK_GRAMS", "150"))
except ValueError:
    LOW_STOCK_GRAMS = 150
try:
    _updated_bambu_spools = INVENTORY.backfill_bambu_catalog(BAMBU_RFID_CATALOG)
    if _updated_bambu_spools:
        LOGGER.info("Updated %s existing Bambu spool names from RFID catalog.", _updated_bambu_spools)
except Exception:
    LOGGER.exception("Could not backfill existing Bambu spool names from RFID catalog.")


def load_token():
    if CONFIG_TOKEN:
        return CONFIG_TOKEN
    try:
        stored = json.loads(TOKEN_FILE.read_text(encoding="utf-8"))
        return str(stored.get("accessToken", "")).strip()
    except (OSError, ValueError, TypeError):
        return ""


def save_token(payload):
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    safe = {
        "accessToken": payload.get("accessToken", ""),
        "refreshToken": payload.get("refreshToken", ""),
        "expiresIn": payload.get("expiresIn"),
    }
    temporary = TOKEN_FILE.with_suffix(".tmp")
    temporary.write_text(json.dumps(safe), encoding="utf-8")
    os.chmod(temporary, 0o600)
    temporary.replace(TOKEN_FILE)
    os.chmod(TOKEN_FILE, 0o600)


def bambu_post(path, payload, session, expect_json=True):
    response = session.post(
        f"{BASE_URL}{path}",
        json=payload,
        timeout=25,
        headers={"User-Agent": USER_AGENT, "Accept": "application/json"},
    )
    if not response.ok:
        # Never log or return the submitted credentials or full server response.
        raise ValueError(f"Bambu Cloud antwortete mit HTTP {response.status_code}.")
    try:
        return response.json()
    except ValueError as exc:
        if not expect_json:
            return {}
        raise ValueError("Bambu Cloud hat eine unerwartete Antwort geliefert.") from exc


def get_telemetry(serial, token):
    """Return the live connection of a printer and open it when needed."""
    with TELEMETRY_LOCK:
        if serial not in TELEMETRY:
            uid = BambuCloudClient(token, REGION).get_user_id()
            client = BambuCloudTelemetry(serial, uid, token, REGION)
            TELEMETRY[serial] = client
            client.start()
        return TELEMETRY[serial]


def notify_low_stock():
    supervisor = os.getenv("SUPERVISOR_TOKEN", "")
    if not NOTIFY_SERVICE or not supervisor:
        return
    low = CONSUMPTION.newly_low(LOW_STOCK_GRAMS)
    if not low:
        return
    lines = [" ".join(str(v) for v in (s["manufacturer"], s["inventory_number"], s["material"], s["color_name"]) if v)
             + f": noch {round(s['remaining_weight'])} g" for s in low]
    response = requests.post(f"http://supervisor/core/api/services/notify/{NOTIFY_SERVICE}",
                             json={"title": "Filament fast leer", "message": "\n".join(lines)},
                             headers={"Authorization": f"Bearer {supervisor}"}, timeout=15)
    if response.ok:
        CONSUMPTION.mark_notified([s["id"] for s in low])
    else:
        LOGGER.warning("Low stock notification failed with HTTP %s.", response.status_code)


def poll_consumption(serials):
    token = load_token()
    if not token:
        return
    cloud = BambuCloudClient(token, REGION)
    for serial in serials or [d["device_id"] for d in cloud.get_devices() if d.get("device_id")]:
        telemetry = get_telemetry(serial, token)
        telemetry.request_refresh()
        snapshot = telemetry.snapshot()
        gcode_state = snapshot["print"].get("gcode_state", "")
        tasks = cloud.get_recent_tasks(serial, 20)
        try:
            measured = ENERGY.process(tasks, gcode_state)
            if measured:
                LOGGER.info("Measured the electricity of %s prints.", measured)
        except (requests.RequestException, ValueError) as exc:
            LOGGER.warning("Electricity history is not available (%s).", type(exc).__name__)
        if not snapshot["connected"] or not snapshot["ready"]:
            continue  # Wait for the live AMS report instead of guessing the slots.
        slots = CONSUMPTION.slots(serial, snapshot["ams"])
        CONSUMPTION.store_measured(slots)
        booked = CONSUMPTION.process(serial, tasks, slots, gcode_state)
        if booked:
            LOGGER.info("Booked filament use for %s AMS slots.", booked)


def consumption_loop():
    while True:
        try:
            poll_consumption([])
        except BambuCloudError as exc:
            LOGGER.warning("Print history is not available: %s", exc)
        except Exception:
            LOGGER.exception("Filament use could not be updated.")
        try:
            notify_low_stock()
        except Exception as exc:
            LOGGER.warning("Low stock notification failed (%s).", type(exc).__name__)
        time.sleep(POLL_SECONDS)


def live_tray(serial, ams_id, slot_id):
    """The slot as the printer reports it now, or None."""
    client = TELEMETRY.get(serial)
    units = (client.snapshot().get("ams") or {}).get("ams") if client else None
    for index, unit in enumerate(units if isinstance(units, list) else []):
        if isinstance(unit, dict) and str(unit.get("id", index)) == ams_id:
            for position, tray in enumerate(unit.get("tray") or []):
                if isinstance(tray, dict) and str(tray.get("id", position)) == slot_id:
                    return tray
    return None


def inventory_items():
    """All spools including their current AMS position."""
    items = INVENTORY.spools()
    places = {}
    for serial, client in list(TELEMETRY.items()):
        for match in INVENTORY.match(serial, client.snapshot().get("ams") or {}):
            if match["spool"]:
                places[match["spool"]["id"]] = f"AMS {int(match['ams_id']) + 1} · Fach {int(match['slot_id']) + 1}" \
                    if match["ams_id"].isdigit() and match["slot_id"].isdigit() else "AMS"
    for item in items:
        item["ams_place"] = places.get(item["id"])
        item["is_low"] = item["remaining_weight"] <= LOW_STOCK_GRAMS
    return items


class Handler(BaseHTTPRequestHandler):
    direct_app = False

    def _send(self, status, payload, content_type="application/json; charset=utf-8"):
        body = payload if isinstance(payload, bytes) else json.dumps(payload).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def _body(self, max_length=16384):
        try:
            length = int(self.headers.get("Content-Length", "0"))
            if length < 1 or length > max_length:
                raise ValueError
            value = json.loads(self.rfile.read(length))
            if not isinstance(value, dict):
                raise ValueError
            return value
        except (ValueError, json.JSONDecodeError):
            raise ValueError("Ungültige Anfrage.")

    def do_GET(self):
        path = urlparse(self.path).path
        if path in APP_FILES:
            self._send(200, (WEB_DIR / path[1:]).read_bytes(), APP_FILES[path])
            return
        if path == "/cockpit-car.jpg":
            try:
                image = (WEB_DIR / "cockpit-car.jpg").read_bytes()
                self._send(200, image, "image/jpeg")
            except OSError:
                self._send(404, {"status":"not_found"})
            return
        if path in ("/", "/index.html"):
            try:
                page = (WEB_DIR / "index.html").read_bytes()
                self._send(200, page, "text/html; charset=utf-8")
            except OSError:
                self._send(500, {"status": "error", "message": "Weboberfläche fehlt."})
            return
        if path == "/health":
            self._send(200, {
                "status": "ok",
                "service": "h2c-cloud-connector",
                "cloud_configured": bool(load_token()),
            })
            return
        if path == "/api/auth/status":
            self._send(200, {
                "status": "connected" if load_token() else "disconnected",
                "managed_by_addon": bool(CONFIG_TOKEN),
                "app": self.direct_app,
                "version": APP_VERSION,
                "app_configured": APP_ACCESS.configured(),
            })
            return

        if path == "/api/inventory":
            self._send(200, {"status":"ok","items":inventory_items(),"low_limit":LOW_STOCK_GRAMS,"prices":CONSUMPTION.prices(),"costs":CONSUMPTION.costs()})
            return
        if path == "/api/diagnostics":
            result = {"service":"H2C Filament Manager","version":APP_VERSION,"region":REGION,
                      "cloud_token_configured":bool(load_token()),"inventory":"local_sqlite",
                      "inventory_filaments":len(INVENTORY.filaments()),"inventory_spools":len(INVENTORY.spools()),
                      "telemetry_devices":[]}
            for serial, client in list(TELEMETRY.items()):
                snap=client.snapshot()
                ams=snap.get("ams") or {}
                units=ams.get("ams",[]) if isinstance(ams,dict) else []
                print_data=snap.get("print") or {}
                # Include printer-reported print telemetry for diagnosis, but never
                # expose MQTT credentials, account identifiers, or the full raw state.
                slot_details=[]
                for i,unit in enumerate(units):
                    if not isinstance(unit,dict):
                        continue
                    for j,tray in enumerate(unit.get("tray") or []):
                        if not isinstance(tray,dict):
                            continue
                        slot_details.append({
                            "ams_id":str(unit.get("id",i)),
                            "slot_id":str(tray.get("id",j)),
                            "state":tray.get("state"),
                            "tray_type":tray.get("tray_type"),
                            "tray_id_name":tray.get("tray_id_name"),
                            "tray_sub_brands":tray.get("tray_sub_brands"),
                            "tray_info_idx":tray.get("tray_info_idx"),
                            "tray_weight":tray.get("tray_weight"),
                            "remain":tray.get("remain"),
                            "tray_uuid_present":bool(tray.get("tray_uuid")),
                            "tag_uid_present":bool(tray.get("tag_uid")),
                        })
                result["telemetry_devices"].append({
                    "device_id_suffix":serial[-4:],
                    "mqtt_connected":bool(snap.get("connected")),
                    "last_message":snap.get("last_message"),
                    "ams_count":len(units),
                    "slots":[{"ams_id":str(unit.get("id",i)),"slot_ids":[str(t.get("id",j)) for j,t in enumerate(unit.get("tray") or []) if isinstance(t,dict)]}
                             for i,unit in enumerate(units) if isinstance(unit,dict)],
                    "ams_slot_details":slot_details,
                    "print_fields":sorted(print_data.keys()) if isinstance(print_data,dict) else [],
                    "print_snapshot":{key:print_data[key] for key in (
                        "gcode_state","mc_percent","percent","task_id","subtask_id","job_id",
                        "mapping","ams_mapping","ams_mapping2","vir_slot","ams"
                    ) if key in print_data} if isinstance(print_data,dict) else {},
                })
            self._send(200,result)
            return
        if path == "/api/print/tasks":
            token = load_token()
            if not token:
                self._send(503, {"status":"not_configured","message":"Bitte zuerst Bambu Cloud verbinden."})
                return
            query = parse_qs(urlparse(self.path).query)
            serial = (query.get("device_id") or [""])[0].strip()
            try:
                tasks = BambuCloudClient(token, REGION).get_recent_tasks(serial, 20)
                # Expose only fields needed to compare completed jobs with AMS slots.
                safe_tasks = []
                usage = CONSUMPTION.usage()
                for task in tasks:
                    safe_tasks.append({key:task.get(key) for key in (
                        "title","status","startTime","endTime","start_time","end_time",
                        "job_id","task_id","subtask_id","amsDetailMapping","weight","costTime"
                    ) if key in task} | {"usage":usage.get(task_key(task),[]),"energy":ENERGY.result(task)})
                self._send(200,{"status":"ok","tasks":safe_tasks})
            except BambuCloudError as exc:
                self._send(502,{"status":"error","message":str(exc)})
            return
        if path == "/api/status":
            token = load_token()
            if not token:
                self._send(503, {"status": "not_configured", "message": "Bitte zuerst Bambu Cloud verbinden."})
                return
            query = parse_qs(urlparse(self.path).query)
            serial = query.get("device_id", [""])[0].strip()
            if not serial or len(serial) > 64:
                self._send(400, {"status": "error", "message": "Keine gültige Geräte-ID angegeben."})
                return
            try:
                get_telemetry(serial, token)
            except BambuCloudError as exc:
                LOGGER.warning("Bambu account UID lookup failed: %s", exc)
                self._send(502, {"status": "error", "message": str(exc)})
                return
            # First poll of a manual refresh may force a new report; later polls
            # only repeat the request while AMS data is still missing.
            TELEMETRY[serial].request_refresh(force=query.get("refresh", ["0"])[0] == "1")
            self._send(200, {"status": "ok", "telemetry": TELEMETRY[serial].snapshot()})
            return
        if path == "/api/inventory/bambu-candidates":
            existing={s.get("bambu_tray_uuid") for s in INVENTORY.spools() if s.get("bambu_tray_uuid")}
            existing_rfid={s.get("rfid_uid") for s in INVENTORY.spools() if s.get("rfid_uid")}
            candidates=[]; seen=set(); stats={"slots_seen":0,"occupied":0,"valid_uuid":0,"skipped_existing_uuid":0,"skipped_existing_rfid":0,"missing_uuid":0,"missing_name":0}
            color_names={"Mistletoe Green":"Mistelzweig-Grün","Mistletoe Green Matte":"Mistelzweig-Grün Matt",
                         "Jade White":"Jadeweiß","Beige":"Beige","White":"Weiß","Black":"Schwarz",
                         "Gray":"Grau","Dark Gray":"Dunkelgrau","Blue":"Blau","Red":"Rot",
                         "Green":"Grün","Yellow":"Gelb","Orange":"Orange","Pink":"Rosa",
                         "Purple":"Lila","Brown":"Braun","Silver":"Silber","Gold":"Gold"}
            for serial,client in list(TELEMETRY.items()):
                ams=client.snapshot().get("ams") or {}
                units=ams.get("ams",[]) if isinstance(ams,dict) else []
                for ui,unit in enumerate(units if isinstance(units,list) else []):
                    if not isinstance(unit,dict): continue
                    for si,tray in enumerate(unit.get("tray") or []):
                        if not isinstance(tray,dict): continue
                        stats["slots_seen"]+=1
                        if tray.get("state")==9: continue
                        stats["occupied"]+=1
                        raw_uuid=str(tray.get("tray_uuid") or "").replace(":","").replace("-","").strip().upper()
                        tray_uuid=raw_uuid if raw_uuid and set(raw_uuid)!={"0"} else None
                        raw_rfid=str(tray.get("tag_uid") or "").replace(":","").replace("-","").strip().upper()
                        rfid_uid=raw_rfid if raw_rfid and set(raw_rfid)!={"0"} else None
                        if tray_uuid: stats["valid_uuid"]+=1
                        else: stats["missing_uuid"]+=1
                        # A real Bambu tray UUID is the physical spool identity. Do not let a
                        # reused/colliding RFID UID hide a different, not-yet-imported Bambu spool.
                        if tray_uuid:
                            if tray_uuid in existing:
                                stats["skipped_existing_uuid"]+=1
                                continue
                        elif rfid_uid and rfid_uid in existing_rfid:
                            stats["skipped_existing_rfid"]+=1
                            continue
                        key=tray_uuid or f"{serial}:{unit.get('id',ui)}:{tray.get('id',si)}"
                        if key in seen: continue
                        seen.add(key)
                        raw_name=str(tray.get("tray_id_name") or "").strip()
                        profile_code=str(tray.get("tray_info_idx") or "").strip().upper()
                        variant_code=raw_name.split("-")[-1].upper() if "-" in raw_name else ""
                        tray_hex=str(tray.get("tray_color") or (tray.get("cols") or [""])[0] or "").strip().upper()
                        catalog_item=resolve_bambu_color(
                            raw_name, profile_code, variant_code, tray_hex,
                            BAMBU_RFID_CATALOG, BAMBU_COLOR_LOOKUP)
                        name=(catalog_item or {}).get("color_name") or color_names.get(raw_name,raw_name)
                        # A valid Bambu tray UUID is enough to offer the physical spool
                        # for import. AMS may omit the display/color name; user enters it.
                        if not name and not tray_uuid:
                            stats["missing_name"]+=1
                            continue
                        if not name: name="Farbname noch einzutragen"
                        raw_color=str(tray.get("tray_color") or (tray.get("cols") or [""])[0] or "").strip()
                        color_hex=raw_color.lstrip("#")[:6].upper() if raw_color else ""
                        candidates.append({"device_id":serial,"ams_id":str(unit.get("id",ui)),
                          "slot_id":str(tray.get("id",si)),"name":name,
                          "material":(catalog_item or {}).get("material") or str(tray.get("tray_type") or "").strip(),
                          "series":str(tray.get("tray_sub_brands") or "").strip(),
                          "official_name":name,"variant_code":variant_code,
                          "color_hex":color_hex,"profile_code":profile_code,
                          "tray_uuid":tray_uuid,"rfid_uid":rfid_uid or ""})
            self._send(200,{"status":"ok","candidates":candidates,"scan_stats":stats})
            return
        if path == "/api/model/file":
            try:
                content = models.printables_file((parse_qs(urlparse(self.path).query).get("id") or [""])[0])
                self._send(200, content, "application/octet-stream")
            except models.ModelError as exc:
                self._send(502, {"status": "error", "message": str(exc)})
            return
        if path == "/api/inventory/match":
            serial = parse_qs(urlparse(self.path).query).get("device_id", [""])[0]
            if not serial or len(serial)>64:
                self._send(400,{"status":"error","message":"Keine gültige Geräte-ID angegeben."}); return
            telemetry=TELEMETRY.get(serial)
            if telemetry is None:
                self._send(409,{"status":"not_ready","message":"Bitte zuerst Live-Status und AMS lesen."}); return
            self._send(200,{"status":"ok","matches":INVENTORY.match(serial,telemetry.snapshot().get("ams") or {})})
            return
        if path == "/api/devices":
            token = load_token()
            if not token:
                self._send(503, {"status": "not_configured", "message": "Bitte zuerst Bambu Cloud verbinden."})
                return
            try:
                devices = BambuCloudClient(token, REGION).get_devices()
                self._send(200, {"status": "ok", "devices": devices})
            except BambuCloudError as exc:
                LOGGER.warning("Bambu Cloud device query failed: %s", exc)
                self._send(502, {"status": "cloud_error", "message": str(exc)})
            return
        self._send(404, {"status": "not_found"})

    def do_POST(self):
        path = urlparse(self.path).path
        try:
            data = self._body(4_300_000 if path in ("/api/inventory/analyze-image", "/api/inventory/item", "/api/inventory/update", "/api/inventory/import") else 16384)

            if path == "/api/inventory/analyze-image":
                raw = str(data.get("image", ""))
                if not raw.startswith("data:image/") or "," not in raw:
                    raise ValueError("Bitte ein gültiges Bild hochladen.")
                header, encoded = raw.split(",", 1)
                if not any(kind in header.lower() for kind in ("image/jpeg", "image/png", "image/webp")):
                    raise ValueError("Erlaubt sind JPG, PNG und WebP.")
                try:
                    payload = base64.b64decode(encoded, validate=True)
                    if len(payload) > 3_000_000:
                        raise ValueError
                    image = Image.open(io.BytesIO(payload)).convert("RGB")
                    if image.width > 6000 or image.height > 6000 or image.width * image.height > 20_000_000:
                        raise ValueError
                    image.thumbnail((600, 600))
                    pixels = list(image.resize((60, 60)).getdata())
                    pixels = [p for p in pixels if max(p)-min(p)>8 and 35<sum(p)/3<235] or pixels
                    rgb = tuple(sorted(p[i] for p in pixels)[len(pixels)//2] for i in range(3))
                except Exception as exc:
                    raise ValueError("Das Bild konnte nicht sicher gelesen werden.") from exc
                red, green, blue = rgb
                if max(rgb)-min(rgb)<18:
                    color_name = "Schwarz" if max(rgb)<55 else ("Weiß" if min(rgb)>205 else "Grau")
                elif red>green*1.18 and red>blue*1.18:
                    color_name = "Rot" if green<100 else "Orange"
                elif green>red*1.15 and green>blue*1.10:
                    color_name = "Grün"
                elif blue>red*1.15 and blue>green*1.08:
                    color_name = "Blau"
                elif red>150 and green>100 and blue<100:
                    color_name = "Gelb"
                elif red>120 and blue>100 and green<120:
                    color_name = "Violett"
                else:
                    color_name = "Farbton prüfen"
                self._send(200, {"status":"ok", "color_name":color_name, "color_hex":"#%02X%02X%02X" % rgb, "note":"Farbvorschlag aus dem Bild – bitte vor dem Speichern prüfen."}); return

            if path == "/api/app/pin":
                APP_ACCESS.set_pin(data.get("pin"))
                self._send(200,{"status":"ok","configured":APP_ACCESS.configured()}); return
            if path == "/api/inventory/weight":
                rest=CONSUMPTION.set_weight(int(data.get("id",0)),data.get("scale"),data.get("empty"))
                self._send(200,{"status":"ok","remaining":rest}); return
            if path == "/api/print/usage":
                CONSUMPTION.decide(data.get("task_id"),data.get("item",0),data.get("action"),
                                   int(data.get("spool_id") or 0),data.get("grams"))
                self._send(200,{"status":"ok"}); return
            if path == "/api/prices":
                self._send(200,{"status":"ok","prices":CONSUMPTION.set_prices(data.get("prices"))}); return
            if path == "/api/model":
                self._send(200,{"status":"ok","model":models.load(data.get("url"))}); return
            if path == "/api/costs":
                self._send(200,{"status":"ok","costs":CONSUMPTION.set_costs(data.get("costs"))}); return
            if path == "/api/inventory/import":
                rows=parse_workbook(decode_workbook(data.get("file")), BAMBU_RFID_CATALOG)
                commit=data.get("commit") is True
                include_bambu=data.get("include_bambu") is True
                new,existing=INVENTORY.import_rows(rows,include_bambu,commit)
                added=sum(1 for row in new if include_bambu or not row["is_bambu"]) if commit else 0
                self._send(200,{"status":"ok","new":new,"existing":len(existing),"added":added}); return
            if path == "/api/inventory/item":
                sid=INVENTORY.create_item(data)
                self._send(201,{"status":"ok","id":sid}); return
            if path == "/api/inventory/update":
                sid=int(data.get("id",0))
                INVENTORY.update_item(sid,data)
                self._send(200,{"status":"ok","message":"Spule wurde aktualisiert."}); return
            if path == "/api/inventory/delete":
                sid=int(data.get("id",0))
                INVENTORY.delete_item(sid)
                self._send(200,{"status":"ok","message":"Spule wurde gelöscht."}); return
            if path == "/api/inventory/bambu-color":
                sid=int(data.get("id",0))
                INVENTORY.update_bambu_color(sid,data.get("color_name"))
                self._send(200,{"status":"ok","message":"Bambu-Farbname wurde aktualisiert."}); return
            if path == "/api/inventory/bambu":
                sid=INVENTORY.add_bambu_spool({"name":data.get("name"),"material":data.get("material"),
                    "color_name":data.get("name"),"color_hex":data.get("color_hex"),"series":data.get("series"),
                    "bambu_profile_code":data.get("profile_code"),"bambu_variant_code":data.get("variant_code"),"bambu_tray_uuid":data.get("tray_uuid"),
                    "rfid_uid":data.get("rfid_uid")})
                self._send(201,{"status":"ok","id":sid,"message":"Bambu-Spule wurde gespeichert."}); return
            if path == "/api/inventory/profile-unmap":
                sid=int(data.get("spool_id",0))
                INVENTORY.clear_profile_code(sid)
                self._send(200,{"status":"ok","message":"Profilzuordnung wurde aufgehoben."}); return
            if path == "/api/inventory/assign":
                device=str(data.get("device_id","")).strip()
                ams=str(data.get("ams_id","")).strip()
                slot=str(data.get("slot_id","")).strip()
                spool_id=int(data.get("spool_id",0))
                if not device or len(device)>64 or not ams or not slot:
                    raise ValueError("Drucker, AMS und Fach müssen angegeben werden.")
                INVENTORY.assign(device,ams,slot,spool_id,live_tray(device,ams,slot))
                self._send(200,{"status":"ok","message":"AMS-Fach wurde dauerhaft zugeordnet."}); return
            if path == "/api/inventory/unassign":
                device=str(data.get("device_id","")).strip()
                ams=str(data.get("ams_id","")).strip()
                slot=str(data.get("slot_id","")).strip()
                if not device or not ams or not slot:
                    raise ValueError("Drucker, AMS und Fach müssen angegeben werden.")
                INVENTORY.unassign(device,ams,slot)
                self._send(200,{"status":"ok","message":"AMS-Fach-Zuordnung wurde aufgehoben."}); return
            if path == "/api/inventory/profile-map":
                sid=int(data.get("spool_id",0))
                INVENTORY.map_profile_code(sid,data.get("profile_code"))
                self._send(200,{"status":"ok","message":"Profilkennung wurde dauerhaft zugeordnet."}); return
            if path == "/api/inventory/filament":
                fid=INVENTORY.add_filament(data)
                self._send(201,{"status":"ok","id":fid}); return
            if path == "/api/inventory/spool":
                sid=INVENTORY.add_spool(data)
                self._send(201,{"status":"ok","id":sid}); return
            if path == "/api/auth/logout":
                if CONFIG_TOKEN:
                    raise ValueError("Das Token ist in der Add-on-Konfiguration hinterlegt. Entferne es dort, um dich abzumelden.")
                for client in list(TELEMETRY.values()):
                    client.stop()
                TELEMETRY.clear()
                try:
                    TOKEN_FILE.unlink(missing_ok=True)
                except OSError:
                    raise ValueError("Das gespeicherte Cloud-Token konnte nicht entfernt werden.")
                PENDING_LOGIN.clear()
                self._send(200, {"status": "disconnected", "message": "Du bist von Bambu Cloud abgemeldet."})
                return
            if path == "/api/auth/code":
                account = str(data.get("account", "")).strip()
                provider = str(data.get("provider", "")).strip().lower()
                if not account or len(account) > 320:
                    raise ValueError("Bitte die E-Mail-Adresse deines Bambu-Kontos eingeben.")
                if provider not in ("google", "apple"):
                    raise ValueError("Unbekannter Anmeldeweg.")
                session = requests.Session()
                bambu_post("/v1/user-service/user/sendemail/code",
                           {"email": account, "type": "codeLogin"}, session, expect_json=False)
                challenge = secrets.token_urlsafe(24)
                PENDING_LOGIN[challenge] = {"account": account}
                self._send(200, {"status": "code_required", "challenge": challenge,
                                 "message": "Bambu hat einen Bestätigungscode angefordert. Bitte Posteingang prüfen."})
                return
            if path == "/api/auth/login":
                account = str(data.get("account", "")).strip()
                password = str(data.get("password", ""))
                if not account or len(account) > 320 or len(password) > 1024:
                    raise ValueError("Bitte Bambu-Konto und Passwort eingeben.")
                session = requests.Session()
                result = bambu_post("/v1/user-service/user/login",
                                    {"account": account, "password": password, "apiError": ""},
                                    session, expect_json=bool(password))
                if not password and not result:
                    challenge = secrets.token_urlsafe(24)
                    PENDING_LOGIN[challenge] = {"account": account}
                    self._send(200, {"status": "code_required", "challenge": challenge,
                                     "message": "Bambu hat den Bestätigungscode angefordert. Bitte E-Mail prüfen."})
                    return
                token = result.get("accessToken")
                if token:
                    save_token(result)
                    self._send(200, {"status": "connected", "message": "Bambu Cloud ist verbunden."})
                    return
                login_type = result.get("loginType")
                if login_type == "tfa":
                    raise ValueError("Bambu verlangt eine TOTP-Zwei-Faktor-Anmeldung. Diese Variante unterstützen wir noch nicht; bitte noch keinen Code eingeben.")
                if login_type == "verifyCode" or not password:
                    # Use the API-host email-code flow; avoids the separate website TFA
                    # endpoint that has had intermittent CSRF failures.
                    bambu_post("/v1/user-service/user/sendemail/code",
                               {"email": account, "type": "codeLogin"}, session,
                               expect_json=False)
                    challenge = secrets.token_urlsafe(24)
                    PENDING_LOGIN[challenge] = {"account": account}
                    self._send(200, {"status": "code_required", "challenge": challenge,
                                     "message": "Bestätigungscode wurde angefordert. Bitte E-Mail prüfen."})
                    return
                raise ValueError("Anmeldung nicht bestätigt. Bitte Zugangsdaten prüfen.")
            if path == "/api/auth/verify":
                challenge = str(data.get("challenge", ""))
                code = str(data.get("code", "")).strip()
                pending = PENDING_LOGIN.get(challenge)
                if not pending or len(code) < 4 or len(code) > 12:
                    raise ValueError("Bestätigungscode oder Sitzung ist ungültig.")
                result = bambu_post("/v1/user-service/user/login",
                                    {"account": pending["account"], "code": code},
                                    requests.Session())
                if not result.get("accessToken"):
                    raise ValueError("Bambu Cloud hat den Code nicht akzeptiert.")
                save_token(result)
                PENDING_LOGIN.pop(challenge, None)
                self._send(200, {"status": "connected", "message": "Bambu Cloud ist verbunden."})
                return
            self._send(404, {"status": "not_found"})
        except (ValueError, InventoryError, TypeError) as exc:
            LOGGER.warning("Request rejected on %s: %s", path, str(exc))
            self._send(400, {"status": "error", "message": str(exc)})
        except requests.RequestException:
            self._send(502, {"status": "error", "message": "Bambu Cloud ist derzeit nicht erreichbar."})

    def log_message(self, fmt, *args):
        # Do not log request bodies; passwords and verification codes are sent via POST.
        LOGGER.info("%s - %s", self.address_string(), fmt % args)


class AppHandler(Handler):
    """Direct access for the phone app. Everything except the login needs a session."""
    direct_app = True
    timeout = 30

    def end_headers(self):
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Referrer-Policy", "no-referrer")
        super().end_headers()

    def _token(self):
        try:
            cookie = SimpleCookie(self.headers.get("Cookie", "")).get("roger")
        except CookieError:
            return ""
        return cookie.value if cookie else ""

    def _login_result(self, token, seconds):
        body = b'{"status": "ok"}'
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("Set-Cookie", f"roger={token}; Path=/; Max-Age={seconds}; HttpOnly; SameSite=Strict")
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        path = urlparse(self.path).path
        if path in APP_FILES or APP_ACCESS.valid(self._token()):
            super().do_GET()
        elif path in ("/", "/index.html"):
            self._send(200, (WEB_DIR / "login.html").read_bytes(), "text/html; charset=utf-8")
        else:
            self._send(401, {"status": "login_required", "message": "Bitte die App neu öffnen und anmelden."})

    def do_POST(self):
        path = urlparse(self.path).path
        if self.headers.get_content_type() != "application/json":
            self._send(415, {"status": "error", "message": "Ungültige Anfrage."})
        elif path == "/app/login":
            try:
                self._login_result(APP_ACCESS.login(self._body(1024).get("pin")), SESSION_SECONDS)
            except ValueError as exc:
                self._send(403, {"status": "error", "message": str(exc)})
        elif not APP_ACCESS.valid(self._token()):
            self._send(401, {"status": "login_required", "message": "Bitte die App neu öffnen und anmelden."})
        elif path == "/app/logout":
            APP_ACCESS.logout(self._token())
            self._login_result("", 0)
        elif path.startswith(("/api/auth/", "/api/app/")):
            # The Bambu login and the PIN stay inside Home Assistant.
            self._send(403, {"status": "error", "message": "Das geht nur in Home Assistant."})
        else:
            super().do_POST()


def main():
    host, port = "0.0.0.0", 8099
    LOGGER.info("Starting H2C Cloud Connector on %s:%s", host, port)
    threading.Thread(target=consumption_loop, name="consumption", daemon=True).start()
    app_server = ThreadingHTTPServer((host, 8100), AppHandler)
    threading.Thread(target=app_server.serve_forever, name="app", daemon=True).start()
    ThreadingHTTPServer((host, port), Handler).serve_forever()


if __name__ == "__main__":
    main()

