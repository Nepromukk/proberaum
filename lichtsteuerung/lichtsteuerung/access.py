"""Zugang: PIN für den Editor, die Live-Ansicht bleibt frei.

Gedacht gegen neugierige Gäste, nicht als echte Sicherheit (die Verbindung ist unverschlüsselt).
Vom Rechner selbst (localhost) geht es immer ohne PIN, damit man sich nie aussperrt.

PIN und Sitzungsschlüssel liegen in secret.json im Datenordner. Die Datei ist von Git
ausgenommen, damit die PIN nicht mit den Daten auf GitHub landet.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import logging
import os
import re
import secrets
import threading
from pathlib import Path
from typing import Any

log = logging.getLogger(__name__)

SECRET_FILE = "secret.json"
LOCAL_ADDRS = frozenset({"127.0.0.1", "::1", "::ffff:127.0.0.1"})
PIN_PATTERN = re.compile(r"^[0-9]{4,12}$")
ITERATIONS = 200_000


class PinError(ValueError):
    pass


class Access:
    def __init__(self, data_dir: Path):
        self.path = Path(data_dir) / SECRET_FILE
        self._lock = threading.Lock()
        data = self._load()
        self.session_key: str = data.get("session_key") or secrets.token_hex(32)
        self._pin: dict[str, Any] | None = data.get("pin")
        if "session_key" not in data:
            self._save()

    # ---------- Datei ----------

    def _load(self) -> dict[str, Any]:
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
            return data if isinstance(data, dict) else {}
        except FileNotFoundError:
            return {}
        except (OSError, ValueError) as e:
            log.warning("%s unlesbar, lege neu an (PIN ist damit weg): %s", self.path.name, e)
            return {}

    def _save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps({"session_key": self.session_key, "pin": self._pin}, indent=2), encoding="utf-8")
        try:
            os.chmod(tmp, 0o600)
        except OSError:
            pass
        os.replace(tmp, self.path)

    # ---------- PIN ----------

    @property
    def pin_set(self) -> bool:
        return self._pin is not None

    @staticmethod
    def _hash(pin: str, salt: bytes, iterations: int) -> str:
        return hashlib.pbkdf2_hmac("sha256", pin.encode(), salt, iterations).hex()

    def set_pin(self, pin: str | None) -> None:
        """Neue PIN setzen, None oder "" = PIN entfernen."""
        with self._lock:
            if not pin:
                self._pin = None
            else:
                pin = str(pin).strip()
                if not PIN_PATTERN.match(pin):
                    raise PinError("PIN: 4 bis 12 Ziffern")
                salt = secrets.token_bytes(16)
                self._pin = {"salt": salt.hex(), "hash": self._hash(pin, salt, ITERATIONS), "iterations": ITERATIONS}
            self._save()

    def check(self, pin: str) -> bool:
        p = self._pin
        if p is None:
            return True
        try:
            digest = self._hash(str(pin), bytes.fromhex(p["salt"]), int(p["iterations"]))
        except (KeyError, ValueError, TypeError):
            return False
        return hmac.compare_digest(digest, p["hash"])

    def token(self) -> str | None:
        """Kennung der aktuellen PIN für die Sitzung. Neue PIN = alle anderen sind abgemeldet."""
        return None if self._pin is None else self._pin["hash"][:16]

    def allowed(self, remote_addr: str | None, session_token: str | None) -> bool:
        if self._pin is None or (remote_addr or "") in LOCAL_ADDRS:
            return True
        token = self.token()
        return session_token is not None and token is not None and hmac.compare_digest(session_token, token)
