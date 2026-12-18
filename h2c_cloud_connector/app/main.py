"""H2C Cloud Connector HTTP service."""
import json
import logging
import os
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse

from app.cloud import BambuCloudClient, BambuCloudError

LEVEL = os.getenv("LOG_LEVEL", "info").upper()
logging.basicConfig(level=getattr(logging, LEVEL, logging.INFO),
                    format="%(asctime)s %(levelname)s %(message)s")
LOGGER = logging.getLogger("h2c_cloud_connector")
ACCESS_TOKEN = os.getenv("BAMBU_ACCESS_TOKEN", "").strip()
REGION = os.getenv("BAMBU_REGION", "global").strip().lower()


class Handler(BaseHTTPRequestHandler):
    def _send_json(self, status: int, payload: dict) -> None:
        body = json.dumps(payload).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        path = urlparse(self.path).path
        if path in ("/", "/health"):
            self._send_json(200, {
                "status": "ok",
                "service": "h2c-cloud-connector",
                "cloud_configured": bool(ACCESS_TOKEN),
            })
            return
        if path == "/api/devices":
            if not ACCESS_TOKEN:
                self._send_json(503, {
                    "status": "not_configured",
                    "message": "Add a Bambu Cloud access token in the add-on configuration.",
                })
                return
            try:
                client = BambuCloudClient(ACCESS_TOKEN, REGION)
                devices = client.get_devices()
                self._send_json(200, {
                    "status": "ok",
                    "user_id_available": bool(client.user_id),
                    "devices": devices,
                })
            except BambuCloudError as exc:
                LOGGER.warning("Bambu Cloud device query failed: %s", exc)
                self._send_json(502, {"status": "cloud_error", "message": str(exc)})
            return
        self._send_json(404, {"status": "not_found"})

    def log_message(self, fmt, *args):
        LOGGER.info("%s - %s", self.address_string(), fmt % args)


def main():
    host, port = "0.0.0.0", 8099
    LOGGER.info("Starting H2C Cloud Connector on %s:%s", host, port)
    ThreadingHTTPServer((host, port), Handler).serve_forever()


if __name__ == "__main__":
    main()
