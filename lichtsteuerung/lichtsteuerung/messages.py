"""Protokoll aller Meldungen für den Tab „Meldungen“: Fehler und Hinweise, auch nach einem Neustart noch da.

Woher sie kommen:
- vom Programm selbst: alles, was mit WARNING oder höher geloggt wird, und Threads, die abbrechen (install)
- aus Importen: jede Korrektur im Wortlaut (app.py)
- aus Editor und Live-Ansicht: was dort als Fehler erscheint (static/js/core.js, POST /api/messages/report)

Liegt als logs/meldungen.json im Datenordner, also nur auf diesem Rechner und nicht in Git. Dieselbe Meldung
innerhalb einer Stunde wird gezählt statt wiederholt. Geschrieben wird verzögert in einem eigenen Thread,
damit Render- und Audio-Thread nie auf die Platte warten. In dieser Datei höchstens mit DEBUG loggen, sonst
meldet sich das Protokoll selbst.
"""

from __future__ import annotations

import json
import logging
import sys
import threading
import time
import traceback
from pathlib import Path
from typing import Any

from .datastore import write_file_safely

log = logging.getLogger(__name__)

FILE = "meldungen.json"
MAX_ITEMS = 300
MAX_TEXT, MAX_DETAIL, MAX_DETAILS, MAX_TRACE = 600, 400, 50, 8000
REPEAT_S = 3600.0      # so lange zählt dieselbe Meldung als Wiederholung
WRITE_DELAY_S = 0.5
LEVELS = ("error", "warn")

# Teil des Programms, aus dem eine geloggte Meldung kommt (Anfang des Logger-Namens)
_AREAS = {"audio": "Audio", "midi": "MIDI", "effects": "Effekte", "engine": "Effekte", "library": "Effekte",
          "playlists": "Playlists", "datastore": "Daten", "access": "Zugang", "updater": "Update",
          "monitor": "Geräte", "wled": "Geräte", "wled_setup": "Geräte", "discovery": "Geräte", "ddp": "Geräte"}


def messages_path(data_dir: Path) -> Path:
    return Path(data_dir).expanduser() / "logs" / FILE


def _area(logger: str) -> str:
    parts = logger.split(".")
    area = _AREAS.get(parts[1]) if len(parts) > 1 and parts[0] == "lichtsteuerung" else None
    return f"Programm › {area}" if area else "Programm"


def _cut(text: Any, limit: int) -> str:
    s = str(text).strip()
    return s if len(s) <= limit else s[:limit - 1].rstrip() + "…"


class MessageLog:
    def __init__(self, path: Path | None = None):
        self.path = path
        self._lock = threading.Lock()
        self._write_lock = threading.Lock()
        self._items: list[dict[str, Any]] = []   # älteste zuerst, Wiederholte rücken ans Ende
        self._seq = 0                             # zählt jede Änderung, daran sieht der Browser, dass es Neues gibt
        self._dirty = False
        self._timer: threading.Timer | None = None
        self._load()

    # ---------- Eintragen und lesen ----------

    def add(self, level: str, text: Any, source: str = "Programm", details: list[Any] | None = None,
            trace: str = "", age_s: float = 0.0) -> None:
        """Meldung eintragen. details: einzelne Punkte (z. B. Korrekturen), trace: technischer Hergang."""
        now = time.time() - min(max(age_s, 0.0), 86400.0)
        new = {"level": level if level in LEVELS else "error", "source": _cut(source, 80) or "Programm",
               "text": _cut(text, MAX_TEXT) or "Unbekannter Fehler",
               "details": [_cut(d, MAX_DETAIL) for d in (details or [])[:MAX_DETAILS]],
               "trace": trace[-MAX_TRACE:]}
        with self._lock:
            self._seq += 1
            same = next((m for m in reversed(self._items) if now - m["last"] < REPEAT_S
                         and all(m[k] == v for k, v in new.items())), None)
            if same is not None:
                self._items.remove(same)
                same.update(count=same["count"] + 1, last=now, seq=self._seq)
                self._items.append(same)
            else:
                self._items.append({"id": self._seq, "seq": self._seq, **new, "count": 1, "first": now, "last": now})
                del self._items[:-MAX_ITEMS]
            self._schedule()

    def list(self, after: int = 0) -> dict[str, Any]:
        """Meldungen, neueste zuerst. after: nur, was seit diesem Stand (seq) dazukam oder sich wiederholt hat."""
        with self._lock:
            return {"seq": self._seq, "items": [dict(m) for m in reversed(self._items) if m["seq"] > after]}

    @property
    def seq(self) -> int:
        return self._seq

    def clear(self) -> None:
        with self._lock:
            self._items.clear()
            self._seq += 1
            self._schedule()

    # ---------- Datei ----------

    def _load(self) -> None:
        if self.path is None:
            return
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
            items = [{"id": int(m["id"]), "seq": int(m["seq"]), "level": str(m["level"]), "source": str(m["source"]),
                      "text": str(m["text"]), "details": [str(d) for d in m["details"]], "trace": str(m["trace"]),
                      "count": int(m["count"]), "first": float(m["first"]), "last": float(m["last"])}
                     for m in data["items"]]
            self._items = items[-MAX_ITEMS:]
            self._seq = max([int(data["seq"]), *(m["seq"] for m in items)])
        except (OSError, ValueError, KeyError, TypeError) as e:   # fehlt oder kaputt: leer anfangen
            log.debug("%s nicht gelesen: %s", FILE, e)

    def _schedule(self) -> None:
        """Bald schreiben, höchstens zweimal pro Sekunde (mit _lock aufrufen)."""
        self._dirty = True
        if self.path is None or self._timer is not None:
            return
        self._timer = threading.Timer(WRITE_DELAY_S, self.flush)
        self._timer.daemon = True
        try:
            self._timer.start()
        except RuntimeError:   # Programm endet gerade, neue Threads gehen nicht mehr: flush() beim Beenden schreibt
            self._timer = None

    def flush(self) -> None:
        """Ausstehendes sofort schreiben (Timer, Beenden, Absturz)."""
        with self._write_lock:
            with self._lock:
                self._timer = None
                if not self._dirty or self.path is None:
                    return
                self._dirty = False
                text = json.dumps({"seq": self._seq, "items": self._items}, ensure_ascii=False)
            try:
                write_file_safely(self.path, text)
            except OSError as e:
                log.debug("%s nicht geschrieben: %s", FILE, e)

    # ---------- Meldungen des Programms ----------

    def install(self) -> None:
        """Alles ab WARNING mitschreiben, dazu Threads und Programm, die mit einem Fehler abbrechen."""
        logging.getLogger().addHandler(_Handler(self))

        def thread_died(args) -> None:
            if args.exc_type is not SystemExit:
                logging.error("Thread %s abgebrochen", args.thread.name if args.thread else "?",
                              exc_info=(args.exc_type, args.exc_value, args.exc_traceback))

        def crashed(typ, value, tb) -> None:
            if not issubclass(typ, KeyboardInterrupt):
                logging.critical("Programm abgestürzt", exc_info=(typ, value, tb))
            self.flush()

        threading.excepthook = thread_died
        sys.excepthook = crashed


class _Handler(logging.Handler):
    def __init__(self, messages: MessageLog):
        super().__init__(logging.WARNING)
        self.messages = messages

    def emit(self, record: logging.LogRecord) -> None:
        try:
            text, trace = record.getMessage(), ""
            if record.exc_info and record.exc_info[0] is not None:
                typ, value, _ = record.exc_info
                text = f"{text}: {str(value).strip() or typ.__name__}"
                trace = "".join(traceback.format_exception(*record.exc_info))
            self.messages.add("error" if record.levelno >= logging.ERROR else "warn", text,
                              _area(record.name), trace=trace)
        except Exception:   # wie logging selbst: eine Meldung darf nie das Programm stören
            self.handleError(record)
