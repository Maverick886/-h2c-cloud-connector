"""H2C Cloud Connector HTTP service with an authenticated Home Assistant ingress UI."""
import json
import logging
import os
import secrets
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse

import requests

from app.cloud import BambuCloudClient, BambuCloudError
from app.telemetry import BambuCloudTelemetry
from app.spoolman import SpoolmanClient, SpoolmanError, match_ams_to_spools

LEVEL = os.getenv("LOG_LEVEL", "info").upper()
logging.basicConfig(level=getattr(logging, LEVEL, logging.INFO),
                    format="%(asctime)s %(levelname)s %(message)s")
LOGGER = logging.getLogger("h2c_cloud_connector")
CONFIG_TOKEN = os.getenv("BAMBU_ACCESS_TOKEN", "").strip()
REGION = os.getenv("BAMBU_REGION", "global").strip().lower()
SPOOLMAN_URL = os.getenv("SPOOLMAN_URL", "").strip()
SUPERVISOR_TOKEN = os.getenv("SUPERVISOR_TOKEN", "").strip()
BASE_URL = "https://api.bambulab.cn" if REGION == "china" else "https://api.bambulab.com"
DATA_DIR = Path("/data")
TOKEN_FILE = DATA_DIR / "bambu_token.json"
PENDING_LOGIN = {}
TELEMETRY = {}
USER_AGENT = "H2C-Cloud-Connector/0.8.9"
MAPPING_FILE = DATA_DIR / "slot_mappings.json"
MAPPING_LOCK = threading.Lock()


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


def discover_spoolman_url() -> str:
    """Use explicit URL if set; otherwise discover the Spoolman add-on via Supervisor."""
    if SPOOLMAN_URL:
        return SPOOLMAN_URL.rstrip("/")
    if not SUPERVISOR_TOKEN:
        raise SpoolmanError("Supervisor-Zugriff fehlt. Add-on-Berechtigung prüfen.")
    try:
        response = requests.get(
            "http://supervisor/addons",
            headers={"Authorization": f"Bearer {SUPERVISOR_TOKEN}"},
            timeout=6,
        )
        response.raise_for_status()
        payload = response.json()
        addons = payload.get("data", {}).get("addons", [])
        match = next((item for item in addons if
                      "spoolman" in str(item.get("name", "")).casefold() or
                      str(item.get("slug", "")).casefold().endswith("spoolman")), None)
        if not match:
            raise SpoolmanError("Home Assistant konnte kein Spoolman-Add-on finden.")
        slug = str(match.get("slug", "")).strip()
        if not slug:
            raise SpoolmanError("Home Assistant hat keine Spoolman-Kennung geliefert.")
        # Supervisor add-on DNS aliases use the repository/slug identifier with hyphens.
        return f"http://{slug.replace('_', '-')}:7912"
    except SpoolmanError:
        raise
    except (requests.RequestException, ValueError, TypeError, AttributeError) as exc:
        LOGGER.warning("Supervisor Spoolman discovery failed (%s).", type(exc).__name__)
        raise SpoolmanError("Spoolman konnte über Home Assistant nicht automatisch gefunden werden.") from exc



def load_mappings():
    try:
        value = json.loads(MAPPING_FILE.read_text(encoding="utf-8"))
        return value if isinstance(value, dict) else {}
    except (OSError, ValueError, TypeError):
        return {}


def save_mappings(value):
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    temporary = MAPPING_FILE.with_suffix(".tmp")
    temporary.write_text(json.dumps(value, ensure_ascii=False, indent=2), encoding="utf-8")
    os.chmod(temporary, 0o600)
    temporary.replace(MAPPING_FILE)
    os.chmod(MAPPING_FILE, 0o600)


def spoolman_client():
    return SpoolmanClient(discover_spoolman_url())


class Handler(BaseHTTPRequestHandler):
    def _send(self, status, payload, content_type="application/json; charset=utf-8"):
        body = payload if isinstance(payload, bytes) else json.dumps(payload).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def _body(self):
        try:
            length = int(self.headers.get("Content-Length", "0"))
            if length < 1 or length > 16384:
                raise ValueError
            value = json.loads(self.rfile.read(length))
            if not isinstance(value, dict):
                raise ValueError
            return value
        except (ValueError, json.JSONDecodeError):
            raise ValueError("Ungültige Anfrage.")

    def do_GET(self):
        path = urlparse(self.path).path
        if path in ("/", "/index.html"):
            try:
                page = (Path(__file__).parent / "web" / "index.html").read_bytes()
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
            })
            return

        if path == "/api/spoolman/spools":
            try:
                safe = []
                for item in spoolman_client().spools():
                    if item.get("archived"):
                        continue
                    filament = item.get("filament") or {}
                    vendor = filament.get("vendor") or {}
                    safe.append({"id": item.get("id"), "name": filament.get("name"),
                                 "vendor": vendor.get("name") if isinstance(vendor, dict) else vendor,
                                 "remaining_weight": item.get("remaining_weight")})
                self._send(200, {"status": "ok", "spools": safe})
            except SpoolmanError as exc:
                self._send(502, {"status": "spoolman_error", "message": str(exc)})
            return
        if path == "/api/diagnostics":
            result = {"service": "H2C Cloud Connector", "version": "0.9.0",
                      "region": REGION, "cloud_token_configured": bool(load_token()),
                      "supervisor_access_configured": bool(SUPERVISOR_TOKEN),
                      "telemetry_devices": [], "spoolman": {"reachable": False},
                      "manual_mapping_devices": len(load_mappings())}
            for serial, client in list(TELEMETRY.items()):
                snap = client.snapshot()
                ams = snap.get("ams") or {}
                units = ams.get("ams", []) if isinstance(ams, dict) else []
                result["telemetry_devices"].append({
                    "device_id_suffix": serial[-4:], "mqtt_connected": bool(snap.get("connected")),
                    "last_message": snap.get("last_message"), "ams_count": len(units),
                    "slots": [{"ams_id": str(unit.get("id", index)),
                               "slot_ids": [str(t.get("id", ti)) for ti, t in enumerate(unit.get("tray") or [])
                                            if isinstance(t, dict)],
                               "slot_data": [{key: tray.get(key) for key in (
                                   "id", "tray_type", "tray_sub_brands", "tray_id_name",
                                   "tray_color", "cols", "tag_uid", "tray_uuid", "tray_weight",
                                   "remain", "state", "tray_info_idx", "setting_id", "ctype",
                                   "tray_diameter", "nozzle_temp_min", "nozzle_temp_max"
                               ) if key in tray}
                                   for tray in (unit.get("tray") or []) if isinstance(tray, dict)]}
                              for index, unit in enumerate(units) if isinstance(unit, dict)]})
            try:
                client = spoolman_client()
                info, spools = client.info(), client.spools()
                result["spoolman"] = {"reachable": True, "version": info.get("version"),
                                      "spool_count": len(spools)}
            except SpoolmanError as exc:
                result["spoolman"] = {"reachable": False, "error": str(exc)}
            self._send(200, result)
            return
        if path == "/api/status":
            token = load_token()
            if not token:
                self._send(503, {"status": "not_configured", "message": "Bitte zuerst Bambu Cloud verbinden."})
                return
            serial = urlparse(self.path).query
            serial = serial.removeprefix("device_id=")
            if not serial or len(serial) > 64:
                self._send(400, {"status": "error", "message": "Keine gültige Geräte-ID angegeben."})
                return
            try:
                uid = BambuCloudClient(token, REGION).get_user_id()
            except BambuCloudError as exc:
                LOGGER.warning("Bambu account UID lookup failed: %s", exc)
                self._send(502, {"status": "error", "message": str(exc)})
                return
            if serial not in TELEMETRY:
                client = BambuCloudTelemetry(serial, uid, token, REGION)
                TELEMETRY[serial] = client
                client.start()
            self._send(200, {"status": "ok", "telemetry": TELEMETRY[serial].snapshot()})
            return
        if path == "/api/spoolman/match":
            token = load_token()
            if not token:
                self._send(503, {"status": "not_configured", "message": "Bitte zuerst Bambu Cloud verbinden."})
                return
            query = dict(part.split("=", 1) for part in urlparse(self.path).query.split("&") if "=" in part)
            serial = query.get("device_id", "")
            if not serial or len(serial) > 64:
                self._send(400, {"status": "error", "message": "Keine gültige Geräte-ID angegeben."})
                return
            telemetry = TELEMETRY.get(serial)
            if telemetry is None:
                self._send(409, {"status": "not_ready", "message": "Bitte zuerst Live-Status und AMS lesen."})
                return
            try:
                spoolman_url = discover_spoolman_url()
                client = SpoolmanClient(spoolman_url)
                info = client.info()
                spools = client.spools()
                snapshot = telemetry.snapshot()
                matches = match_ams_to_spools(snapshot.get("ams") or {}, spools, load_mappings().get(serial, {}))
                self._send(200, {
                    "status": "ok",
                    "spoolman": {"url": spoolman_url, "version": info.get("version"), "spools": len(spools)},
                    "matches": matches,
                    "write_enabled": False,
                    "manual_assignments_enabled": False,
                })
            except SpoolmanError as exc:
                LOGGER.warning("Spoolman match query failed: %s", exc)
                self._send(502, {"status": "spoolman_error", "message": str(exc)})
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
            data = self._body()

            if path == "/api/spoolman/assign":
                serial = str(data.get("device_id", "")).strip()
                ams_id = str(data.get("ams_id", "")).strip()
                slot_id = str(data.get("slot_id", "")).strip()
                spool_id = str(data.get("spool_id", "")).strip()
                if not serial or len(serial) > 64 or not ams_id.isdigit() or not slot_id.isdigit() or not spool_id.isdigit():
                    raise ValueError("Drucker, AMS, Slot oder Spoolman-Spule ist ungültig.")
                spool = next((s for s in spoolman_client().spools()
                              if str(s.get("id")) == spool_id and not s.get("archived")), None)
                if not spool:
                    raise ValueError("Diese Spule wurde in Spoolman nicht gefunden oder ist archiviert.")
                with MAPPING_LOCK:
                    mappings = load_mappings()
                    mappings.setdefault(serial, {})[f"{ams_id}:{slot_id}"] = int(spool_id)
                    save_mappings(mappings)
                self._send(200, {"status": "ok", "message": "Slot-Zuordnung wurde gespeichert."})
                return
            if path == "/api/spoolman/unassign":
                serial = str(data.get("device_id", "")).strip()
                ams_id = str(data.get("ams_id", "")).strip()
                slot_id = str(data.get("slot_id", "")).strip()
                if not serial or len(serial) > 64 or not ams_id.isdigit() or not slot_id.isdigit():
                    raise ValueError("Drucker, AMS oder Slot ist ungültig.")
                with MAPPING_LOCK:
                    mappings = load_mappings()
                    mappings.get(serial, {}).pop(f"{ams_id}:{slot_id}", None)
                    save_mappings(mappings)
                self._send(200, {"status": "ok", "message": "Manuelle Zuordnung entfernt."})
                return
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
        except ValueError as exc:
            LOGGER.warning("Request rejected on %s: %s", path, str(exc))
            self._send(400, {"status": "error", "message": str(exc)})
        except requests.RequestException:
            self._send(502, {"status": "error", "message": "Bambu Cloud ist derzeit nicht erreichbar."})

    def log_message(self, fmt, *args):
        # Do not log request bodies; passwords and verification codes are sent via POST.
        LOGGER.info("%s - %s", self.address_string(), fmt % args)


def main():
    host, port = "0.0.0.0", 8099
    LOGGER.info("Starting H2C Cloud Connector on %s:%s", host, port)
    ThreadingHTTPServer((host, port), Handler).serve_forever()


if __name__ == "__main__":
    main()
