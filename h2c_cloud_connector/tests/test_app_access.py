import http.client
import json
import tempfile
import threading
import unittest
from http.server import ThreadingHTTPServer
from pathlib import Path
from unittest.mock import patch

from app.app_access import AppAccess, LOCK_SECONDS, MAX_FAILURES, SESSION_SECONDS
from app.inventory import InventoryError, InventoryStore

_data = tempfile.TemporaryDirectory()
unittest.addModuleCleanup(_data.cleanup)
_init = InventoryStore.__init__
with patch.object(InventoryStore, "__init__", lambda self, path: _init(self, str(Path(_data.name) / "main.db"))):
    from app import main


class AccessTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.access = AppAccess(InventoryStore(str(Path(self.tmp.name) / "i.db")))

    def test_closed_without_pin_and_short_pin_rejected(self):
        for call in (lambda: self.access.login(""), lambda: self.access.set_pin("12345")):
            with self.assertRaises(InventoryError):
                call()

    def test_session_expires_and_new_pin_signs_out(self):
        self.access.set_pin("geheim1")
        token = self.access.login("geheim1", now=0)
        self.assertTrue(self.access.valid(token, now=10))
        self.assertFalse(self.access.valid(token, now=SESSION_SECONDS + 1))
        self.access.set_pin("geheim2")
        self.assertFalse(self.access.valid(token, now=10))

    def test_lock_after_failures(self):
        self.access.set_pin("geheim1")
        for _ in range(MAX_FAILURES):
            with self.assertRaises(InventoryError):
                self.access.login("falsch", now=0)
        with self.assertRaises(InventoryError):
            self.access.login("geheim1", now=LOCK_SECONDS - 1)
        self.assertTrue(self.access.login("geheim1", now=LOCK_SECONDS + 1))


class AppServerTests(unittest.TestCase):
    def setUp(self):
        silent = patch.object(main.AppHandler, "log_message", lambda *a: None)
        silent.start()
        self.addCleanup(silent.stop)
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), main.AppHandler)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)
        main.APP_ACCESS.set_pin("geheim1")

    def ask(self, method, path, data=None, cookie="", kind="application/json"):
        link = http.client.HTTPConnection("127.0.0.1", self.server.server_port, timeout=10)
        link.request(method, path, json.dumps(data) if data is not None else None,
                     {"Cookie": cookie, **({"Content-Type": kind} if data is not None else {})})
        reply = link.getresponse()
        result = reply.status, reply.read(), reply.getheader("Set-Cookie") or ""
        link.close()
        return result

    def test_everything_is_closed_without_login(self):
        for path in ("/api/inventory", "/api/diagnostics", "/api/devices", "/api/print/tasks", "/health", "/cockpit-car.jpg"):
            self.assertEqual(self.ask("GET", path)[0], 401, path)
        for path in ("/api/inventory/item", "/api/inventory/delete", "/api/prices", "/api/app/pin", "/api/auth/logout"):
            self.assertEqual(self.ask("POST", path, {"id": 1})[0], 401, path)
        self.assertIn("App-PIN", self.ask("GET", "/")[1].decode())

    def test_login_flow(self):
        self.assertEqual(self.ask("POST", "/app/login", {"pin": "falsch"})[0], 403)
        status, _, header = self.ask("POST", "/app/login", {"pin": "geheim1"})
        self.assertEqual(status, 200)
        self.assertIn("HttpOnly", header)
        self.assertIn("SameSite=Strict", header)
        cookie = header.split(";")[0]
        self.assertEqual(self.ask("GET", "/api/inventory", cookie=cookie)[0], 200)
        self.assertEqual(self.ask("POST", "/api/app/pin", {"pin": "neue-pin"}, cookie)[0], 403)
        self.assertEqual(self.ask("POST", "/api/auth/login", {}, cookie)[0], 403)
        self.assertEqual(self.ask("POST", "/api/prices", {"prices": {}}, cookie, "text/plain")[0], 415)
        self.ask("POST", "/app/logout", {"x": 1}, cookie)
        self.assertEqual(self.ask("GET", "/api/inventory", cookie=cookie)[0], 401)


if __name__ == "__main__":
    unittest.main()
