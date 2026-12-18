"""Initial H2C Cloud Connector service.

Only the health endpoint is implemented in this scaffold. Cloud access and
Spoolman synchronization will be added in later, separately testable steps.
"""

import json
import logging
import os
from http.server import BaseHTTPRequestHandler, HTTPServer

LEVEL = os.getenv("LOG_LEVEL", "info").upper()
logging.basicConfig(
    level=getattr(logging, LEVEL, logging.INFO),
    format="%(asctime)s %(levelname)s %(message)s",
)
LOGGER = logging.getLogger("h2c_cloud_connector")


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path not in ("/", "/health"):
            self.send_error(404)
            return

        body = json.dumps(
            {
                "status": "ok",
                "service": "h2c-cloud-connector",
                "integration": "scaffold-only",
            }
        ).encode("utf-8")

        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, fmt, *args):
        LOGGER.info("%s - %s", self.address_string(), fmt % args)


def main():
    host = "0.0.0.0"
    port = 8099
    LOGGER.info("Starting H2C Cloud Connector scaffold on %s:%s", host, port)
    HTTPServer((host, port), Handler).serve_forever()


if __name__ == "__main__":
    main()
