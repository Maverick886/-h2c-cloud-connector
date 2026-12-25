"""PIN login and sessions for the direct app access outside Home Assistant."""
import hashlib
import hmac
import secrets
import threading
import time

from app.inventory import InventoryError

SESSION_SECONDS = 180 * 24 * 3600
MAX_FAILURES, LOCK_SECONDS = 5, 300
_SCRYPT = {"n": 2 ** 14, "r": 8, "p": 1}


def _hash(token):
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


class AppAccess:
    def __init__(self, inventory):
        self.inventory = inventory
        self.lock = threading.Lock()
        self.failures, self.locked_until = 0, 0.0
        with inventory.connect() as db:
            db.executescript("""
            CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS app_sessions (token TEXT PRIMARY KEY, expires REAL NOT NULL);
            """)

    def _stored(self):
        with self.inventory.connect() as db:
            row = db.execute("SELECT value FROM settings WHERE key='app_pin'").fetchone()
        return row["value"] if row else ""

    def configured(self):
        return bool(self._stored())

    def set_pin(self, pin):
        """Store a new PIN and sign out all devices. An empty PIN disables the app."""
        pin = str(pin or "").strip()
        if pin and not 6 <= len(pin) <= 64:
            raise InventoryError("Die PIN braucht mindestens 6 Zeichen.")
        with self.inventory.connect() as db:
            db.execute("DELETE FROM app_sessions")
            if not pin:
                db.execute("DELETE FROM settings WHERE key='app_pin'")
                return
            salt = secrets.token_bytes(16)
            digest = hashlib.scrypt(pin.encode("utf-8"), salt=salt, **_SCRYPT)
            db.execute("INSERT OR REPLACE INTO settings VALUES('app_pin',?)", (f"{salt.hex()}:{digest.hex()}",))

    def login(self, pin, now=None):
        now = time.time() if now is None else now
        # One attempt at a time, so parallel requests cannot bypass the limit.
        with self.lock:
            if now < self.locked_until:
                raise InventoryError("Zu viele Versuche. Bitte in ein paar Minuten noch einmal probieren.")
            stored = self._stored()
            if not stored:
                raise InventoryError("Lege zuerst in Home Assistant eine App-PIN fest.")
            salt, digest = (bytes.fromhex(part) for part in stored.split(":"))
            attempt = hashlib.scrypt(str(pin or "").strip()[:64].encode("utf-8"), salt=salt, **_SCRYPT)
            if not hmac.compare_digest(attempt, digest):
                self.failures += 1
                if self.failures >= MAX_FAILURES:
                    self.failures, self.locked_until = 0, now + LOCK_SECONDS
                raise InventoryError("Die PIN stimmt nicht.")
            self.failures = 0
        token = secrets.token_urlsafe(32)
        with self.inventory.connect() as db:
            db.execute("DELETE FROM app_sessions WHERE expires<?", (now,))
            db.execute("INSERT INTO app_sessions VALUES(?,?)", (_hash(token), now + SESSION_SECONDS))
        return token

    def valid(self, token, now=None):
        if not token:
            return False
        with self.inventory.connect() as db:
            return bool(db.execute("SELECT 1 FROM app_sessions WHERE token=? AND expires>?",
                                   (_hash(token), time.time() if now is None else now)).fetchone())

    def logout(self, token):
        with self.inventory.connect() as db:
            db.execute("DELETE FROM app_sessions WHERE token=?", (_hash(token or ""),))
