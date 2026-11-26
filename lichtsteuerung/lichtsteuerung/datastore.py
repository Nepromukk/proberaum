"""Datenordner: JSON-Dateien in einem Git-Repository.

- devices.json, psus.json, settings.json  → versioniert (Auto-Commit beim Speichern)
- runtime.json                            → letzter Zustand (Master, Testeffekt …), nicht versioniert
- secret.json                             → PIN und Sitzungsschlüssel, nicht versioniert
Später kommen effects/, scenes/, sets/, midi/ dazu.
"""

from __future__ import annotations

import json
import logging
import os
import shutil
import subprocess
import threading
from pathlib import Path
from typing import Any

from pydantic import BaseModel, ValidationError

from .models import DevicesFile, Psu, PsusFile, Device, Settings

log = logging.getLogger(__name__)

GITIGNORE = """\
# Laufzeit-Zustand, ändert sich ständig
runtime.json
# PIN und Sitzungsschlüssel, gehören nicht ins Repo
secret.json
*.tmp
# Audio-Aufnahmen werden groß
recordings/
# Logs des Dienstes
logs/
"""


class DataError(Exception):
    """Datei im Datenordner ist kaputt oder ungültig."""


class DataStore:
    def __init__(self, path: Path, use_git: bool = True):
        self.path = Path(path).expanduser().resolve()
        self.path.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()
        self._git = shutil.which("git") if use_git else None
        self._git_env: dict[str, str] | None = None
        if self._git:
            self._init_git()
        elif use_git:
            log.warning("git nicht gefunden: Datenordner wird nicht versioniert")

    # ---------- Laden ----------

    def load_settings(self) -> Settings:
        return self._load("settings.json", Settings, Settings())

    def load_devices(self) -> list[Device]:
        return self._load("devices.json", DevicesFile, DevicesFile()).devices

    def load_psus(self) -> list[Psu]:
        return self._load("psus.json", PsusFile, PsusFile()).psus

    def load_runtime(self) -> dict[str, Any]:
        p = self.path / "runtime.json"
        if not p.exists():
            return {}
        try:
            return json.loads(p.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as e:
            log.warning("runtime.json unlesbar, starte ohne: %s", e)
            return {}

    def _load(self, name: str, model: type[BaseModel], default: BaseModel):
        p = self.path / name
        if not p.exists():
            # Beim ersten Start Datei mit Standardwerten anlegen
            self._write_json(name, default.model_dump(mode="json"))
            self._commit(f"{name} angelegt")
            return default
        try:
            raw = json.loads(p.read_text(encoding="utf-8"))
            return model.model_validate(raw)
        except json.JSONDecodeError as e:
            raise DataError(f"{p}: kein gültiges JSON (Zeile {e.lineno}): {e.msg}") from e
        except ValidationError as e:
            raise DataError(f"{p}: ungültige Werte:\n{e}") from e

    # ---------- Speichern ----------

    def save_settings(self, settings: Settings, message: str = "Einstellungen geändert") -> None:
        self._save("settings.json", settings.model_dump(mode="json"), message)

    def save_devices(self, devices: list[Device], message: str = "Geräte geändert") -> None:
        data = DevicesFile(devices=devices).model_dump(mode="json")
        self._save("devices.json", data, message)

    def save_psus(self, psus: list[Psu], message: str = "Netzteile geändert") -> None:
        data = PsusFile(psus=psus).model_dump(mode="json")
        self._save("psus.json", data, message)

    # ---------- Einzeldateien in Unterordnern (effects/, scenes/ …) ----------

    def list_json(self, folder: str) -> list[str]:
        d = self.path / folder
        return sorted(p.stem for p in d.glob("*.json")) if d.is_dir() else []

    def read_json(self, rel: str) -> Any:
        p = self.path / rel
        try:
            return json.loads(p.read_text(encoding="utf-8"))
        except FileNotFoundError:
            raise
        except json.JSONDecodeError as e:
            raise DataError(f"{p}: kein gültiges JSON (Zeile {e.lineno}): {e.msg}") from e

    def write_json(self, rel: str, data: Any, message: str) -> None:
        self._save(rel, data, message)

    def commit(self, message: str) -> None:
        with self._lock:
            self._commit(message)

    def delete(self, rel: str, message: str) -> None:
        with self._lock:
            (self.path / rel).unlink(missing_ok=True)
            self._commit(message)

    def save_runtime(self, data: dict[str, Any]) -> None:
        with self._lock:
            self._write_json("runtime.json", data)

    def _save(self, name: str, data: dict, message: str) -> None:
        with self._lock:
            self._write_json(name, data)
            self._commit(message)

    def _write_json(self, name: str, data: Any) -> None:
        # Erst in eine temporäre Datei, dann ersetzen: kein halb geschriebenes JSON bei Absturz
        target = self.path / name
        target.parent.mkdir(parents=True, exist_ok=True)
        tmp = target.with_suffix(target.suffix + ".tmp")
        tmp.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        os.replace(tmp, target)

    # ---------- Git ----------

    def _run_git(self, *args: str) -> subprocess.CompletedProcess:
        return subprocess.run(
            [self._git, *args], cwd=self.path, env=self._git_env,
            capture_output=True, encoding="utf-8", errors="replace", timeout=15,
        )

    def _init_git(self) -> None:
        try:
            # Liegt der Datenordner schon in einem Repo (z. B. proberaum), dieses mitbenutzen.
            # Commits enthalten dann nur Dateien aus dem Datenordner.
            top = self._run_git("rev-parse", "--show-toplevel")
            if top.returncode == 0:
                log.info("Datenordner liegt im Git-Repository %s", top.stdout.strip())
            else:
                self._run_git("init", "-q")
                log.info("Git-Repository im Datenordner angelegt: %s", self.path)
            gi = self.path / ".gitignore"
            if not gi.exists():
                gi.write_text(GITIGNORE, encoding="utf-8")
            else:  # neue Einträge späterer Versionen ergänzen
                have = gi.read_text(encoding="utf-8")
                missing = [ln for ln in GITIGNORE.splitlines() if ln and not ln.startswith("#") and ln not in have.splitlines()]
                if missing:
                    gi.write_text(have.rstrip("\n") + "\n" + "\n".join(missing) + "\n", encoding="utf-8")
            # Ohne konfigurierte Identität würde git commit scheitern: dann eine Ersatz-Identität nutzen
            if self._run_git("config", "user.email").returncode != 0:
                self._git_env = {
                    **os.environ,
                    "GIT_AUTHOR_NAME": "Lichtsteuerung", "GIT_AUTHOR_EMAIL": "lichtsteuerung@localhost",
                    "GIT_COMMITTER_NAME": "Lichtsteuerung", "GIT_COMMITTER_EMAIL": "lichtsteuerung@localhost",
                }
            self._commit("Datenordner angelegt", force=True)
        except (OSError, subprocess.SubprocessError) as e:
            log.warning("Git im Datenordner nicht nutzbar: %s", e)
            self._git = None

    def _commit(self, message: str, force: bool = False) -> None:
        if not self._git:
            return
        if not force and not self.auto_commit:
            return
        try:
            # Nur den Datenordner anfassen ("."), nie andere Änderungen im Repo mitcommitten
            self._run_git("add", "-A", "--", ".")
            if self._run_git("diff", "--cached", "--quiet", "--", ".").returncode == 0:
                return  # nichts geändert
            r = self._run_git("commit", "-q", "-m", message, "--", ".")
            if r.returncode != 0:
                log.warning("git commit fehlgeschlagen: %s", (r.stderr or r.stdout).strip())
        except (OSError, subprocess.SubprocessError) as e:
            log.warning("git commit fehlgeschlagen: %s", e)

    @property
    def auto_commit(self) -> bool:
        p = self.path / "settings.json"
        try:
            return bool(json.loads(p.read_text(encoding="utf-8"))["git"]["auto_commit"])
        except (OSError, ValueError, KeyError, TypeError):
            return True

    @property
    def git_enabled(self) -> bool:
        return self._git is not None
