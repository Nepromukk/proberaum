"""Datenordner: JSON-Dateien in einem Git-Repository.

- devices.json, psus.json, settings.json  → versioniert
- local-settings.json                     → Einstellungen nur für diesen Rechner (Soundkarte, Port, Git),
                                            nicht versioniert, überschreibt die Werte aus settings.json

Git: Gespeichert wird sofort in die Dateien, committet nur einmal beim Beenden des Programms
(und beim Start, falls vom letzten Mal etwas liegen geblieben ist, z. B. nach hartem Beenden).
Beim Beenden wird danach optional zu GitHub hochgeladen. So entstehen keine Commits während
eines git pull, und Git-Fehler stören nicht bei jedem Speichern.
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
from datetime import datetime
from pathlib import Path
from typing import Any

from pydantic import BaseModel, ValidationError

from .models import LOCAL_SETTING_KEYS, DevicesFile, Psu, PsusFile, Device, Settings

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
# Einstellungen nur für diesen Rechner (Soundkarte, Port, Git)
local-settings.json
"""

LOCAL_FILE = "local-settings.json"


def _get(d: dict, path: str) -> tuple[bool, Any]:
    cur: Any = d
    for k in path.split("."):
        if not isinstance(cur, dict) or k not in cur:
            return False, None
        cur = cur[k]
    return True, cur


def _set(d: dict, path: str, value: Any) -> None:
    *parents, last = path.split(".")
    for k in parents:
        d = d.setdefault(k, {})
    d[last] = value


def _drop(d: dict, path: str) -> bool:
    *parents, last = path.split(".")
    for k in parents:
        if not isinstance(d, dict) or k not in d:
            return False
        d = d[k]
    if isinstance(d, dict) and last in d:
        del d[last]
        return True
    return False


def split_settings(data: dict) -> tuple[dict, dict]:
    """(gemeinsam, nur dieser Rechner) aus einem vollständigen Einstellungs-Dict."""
    shared = json.loads(json.dumps(data))
    local: dict = {}
    for key in LOCAL_SETTING_KEYS:
        found, value = _get(shared, key)
        if found:
            _set(local, key, value)
            _drop(shared, key)
    return shared, local


class DataError(Exception):
    """Datei im Datenordner ist kaputt oder ungültig."""


class DataStore:
    def __init__(self, path: Path, use_git: bool = True):
        self.path = Path(path).expanduser().resolve()
        self.path.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()
        self._git = shutil.which("git") if use_git else None
        self._git_env: dict[str, str] | None = None
        self._pending: list[str] = []   # Änderungen seit dem letzten Commit (für die Commit-Nachricht)
        self.last_sync: dict[str, Any] | None = None
        self.changes = 0                 # zählt jedes Speichern, damit ein zweiter Sync weiß, ob es Neues gibt
        if self._git:
            self._init_git()
        elif use_git:
            log.warning("git nicht gefunden: Datenordner wird nicht versioniert")

    # ---------- Laden ----------

    def load_settings(self) -> Settings:
        """settings.json (gemeinsam) + local-settings.json (nur dieser Rechner).

        Beim ersten Start mit dieser Aufteilung wandern die Rechner-Werte aus settings.json in die lokale
        Datei. Stehen sie (z. B. nach git pull von einem älteren Stand) wieder in settings.json, gewinnt
        die lokale Datei und settings.json wird bereinigt.
        """
        p = self.path / "settings.json"
        if not p.exists():
            settings = Settings()
            self.save_settings(settings, "settings.json angelegt")
            return settings
        raw = self._read_settings_file(p)
        lp = self.path / LOCAL_FILE
        local = self._read_settings_file(lp) if lp.exists() else None
        shared, from_shared = split_settings(raw)
        if local is None:
            local = from_shared
            self._write_json(LOCAL_FILE, local)
            if from_shared:
                log.info("Rechner-Einstellungen (Soundkarte, Port, Git) nach %s übernommen", LOCAL_FILE)
        merged = json.loads(json.dumps(shared))
        for key in LOCAL_SETTING_KEYS:
            found, value = _get(local, key)
            if found:
                _set(merged, key, value)
        try:
            settings = Settings.model_validate(merged)
        except ValidationError as e:
            raise DataError(f"{p} bzw. {lp}: ungültige Werte:\n{e}") from e
        if from_shared:   # settings.json ohne Rechner-Werte neu schreiben
            self._save("settings.json", shared, "Rechner-Einstellungen aus settings.json entfernt (jetzt lokal)")
        return settings

    def _read_settings_file(self, p: Path) -> dict:
        try:
            raw = json.loads(p.read_text(encoding="utf-8"))
        except json.JSONDecodeError as e:
            raise DataError(f"{p}: kein gültiges JSON (Zeile {e.lineno}): {e.msg}") from e
        if not isinstance(raw, dict):
            raise DataError(f"{p}: Objekt erwartet")
        return raw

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
        shared, local = split_settings(settings.model_dump(mode="json"))
        self._write_json(LOCAL_FILE, local)   # nicht versioniert, kein Commit
        self._save("settings.json", shared, message)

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

    def write_text(self, rel: str, text: str, message: str) -> None:
        """Textdatei (z. B. Markdown) im Datenordner schreiben, wird beim Beenden mit committet."""
        with self._lock:
            target = self.path / rel
            target.parent.mkdir(parents=True, exist_ok=True)
            tmp = target.with_suffix(target.suffix + ".tmp")
            tmp.write_text(text, encoding="utf-8")
            os.replace(tmp, target)
            self._commit(message)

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

    def _run_git(self, *args: str, timeout: float = 15) -> subprocess.CompletedProcess:
        # Nie auf eine Eingabe in der Konsole warten (Programm läuft oft ohne Fenster)
        env = {**(self._git_env or os.environ), "GIT_TERMINAL_PROMPT": "0"}
        return subprocess.run(
            [self._git, *args], cwd=self.path, env=env,
            capture_output=True, encoding="utf-8", errors="replace", timeout=timeout,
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
        except (OSError, subprocess.SubprocessError) as e:
            log.warning("Git im Datenordner nicht nutzbar: %s", e)
            self._git = None
            return
        # Liegengebliebenes vom letzten Mal sichern (z. B. Fenster geschlossen, Rechner aus)
        if self.auto_commit:
            r = self.sync(push=False, title="Daten gesichert (beim Start)")
            if r["error"]:
                log.warning("Daten nicht gesichert: %s", r["error"])

    def _commit(self, message: str, force: bool = False) -> None:
        """Änderung merken. Committet wird erst beim Beenden (sync)."""
        self.changes += 1
        if message and message not in self._pending:
            self._pending.append(message)
            del self._pending[:-30]

    def has_pending(self) -> bool:
        return bool(self._pending)

    def git_problem(self) -> str | None:
        """Steckt das Repo in einem Zustand, in dem Commits scheitern? Dann Klartext mit Lösung."""
        if not self._git:
            return None
        try:
            r = self._run_git("rev-parse", "--absolute-git-dir")
            if r.returncode != 0:
                return None
            gitdir = Path(r.stdout.strip())
            fix = "Programm beenden, im Ordner proberaum\\lichtsteuerung"
            if (gitdir / "MERGE_HEAD").exists():
                return (f"Git steckt in einem unfertigen Merge. {fix} „git merge --abort“ und danach "
                        "„git pull --rebase --autostash“ ausführen.")
            if (gitdir / "rebase-merge").exists() or (gitdir / "rebase-apply").exists():
                return (f"Git steckt in einem unfertigen Rebase. {fix} „git rebase --abort“ und danach "
                        "„git pull --rebase --autostash“ ausführen.")
            if (gitdir / "index.lock").exists():
                return ("Git ist gesperrt (.git/index.lock). Läuft gerade ein anderer Git-Befehl? Sonst Programm "
                        "beenden und die Datei index.lock im Ordner .git des Repos löschen.")
            if self._run_git("symbolic-ref", "-q", "HEAD").returncode != 0:
                return (f"Git ist auf keinem Zweig (detached HEAD). {fix} „git switch main“ ausführen.")
        except (OSError, subprocess.SubprocessError):
            return None
        return None

    def sync(self, push: bool = False, title: str | None = None) -> dict[str, Any]:
        """Datenordner committen (nur Dateien darin) und optional zu GitHub hochladen.

        Ergebnis für Oberfläche und Log: committed, pushed (True/False/None = nichts zu tun),
        error (Commit ging nicht), push_error (Hochladen ging nicht).
        """
        res: dict[str, Any] = {"committed": False, "pushed": None, "error": None, "push_error": None}
        if not self._git:
            res["error"] = "Git ist nicht verfügbar"
            return res
        with self._lock:
            problem = self.git_problem()
            if problem:
                res["error"] = problem
                self.last_sync = res
                return res
            try:
                # Nur den Datenordner anfassen ("."), nie andere Änderungen im Repo mitcommitten
                self._run_git("add", "-A", "--", ".")
                if self._run_git("diff", "--cached", "--quiet", "--", ".").returncode != 0:
                    head = title or f"Daten gesichert ({datetime.now():%d.%m.%Y %H:%M})"
                    body = "\n".join(f"- {m}" for m in self._pending) or "- Änderungen im Datenordner"
                    r = self._run_git("commit", "-q", "-m", head, "-m", body, "--", ".")
                    if r.returncode != 0:
                        res["error"] = (r.stderr or r.stdout).strip() or "git commit fehlgeschlagen"
                        self.last_sync = res
                        return res
                    res["committed"] = True
                self._pending.clear()
            except (OSError, subprocess.SubprocessError) as e:
                res["error"] = f"git: {e}"
                self.last_sync = res
                return res
        if push:
            self._push(res)
        self.last_sync = res
        return res

    def _push(self, res: dict[str, Any]) -> None:
        try:
            if self._run_git("rev-parse", "--abbrev-ref", "--symbolic-full-name", "@{u}").returncode != 0:
                res["pushed"], res["push_error"] = False, "Kein GitHub-Zweig eingerichtet (kein Upstream)"
                return
            ahead = self._run_git("rev-list", "--count", "@{u}..HEAD")
            if ahead.returncode == 0 and ahead.stdout.strip() == "0":
                return   # nichts hochzuladen
            r = self._run_git("push", "--quiet", timeout=90)
        except subprocess.TimeoutExpired:
            res["pushed"], res["push_error"] = False, "GitHub hat nicht rechtzeitig geantwortet. Wird beim nächsten Beenden nachgeholt."
            return
        except (OSError, subprocess.SubprocessError) as e:
            res["pushed"], res["push_error"] = False, f"git push: {e}"
            return
        if r.returncode == 0:
            res["pushed"] = True
            return
        out = (r.stderr or r.stdout).lower()
        if any(x in out for x in ("rejected", "non-fast-forward", "fetch first")):
            msg = ("Auf GitHub liegt ein neuerer Stand. Erst aktualisieren (update-windows.bat), "
                   "danach wird beim nächsten Beenden hochgeladen.")
        elif any(x in out for x in ("authentication", "could not read username", "permission denied", "403")):
            msg = ("Anmeldung bei GitHub fehlt. Einmal im Repo-Ordner „git push“ ausführen und im Browser anmelden.")
        elif any(x in out for x in ("could not resolve", "unable to access", "timed out", "connection")):
            msg = "GitHub nicht erreichbar (kein Internet?). Wird beim nächsten Beenden nachgeholt."
        else:
            msg = (r.stderr or r.stdout).strip().splitlines()[-1] if (r.stderr or r.stdout).strip() else "git push fehlgeschlagen"
        res["pushed"], res["push_error"] = False, msg

    def _git_setting(self, key: str) -> bool:
        for name in (LOCAL_FILE, "settings.json"):   # lokale Datei zuerst, ältere settings.json als Rückfall
            try:
                return bool(json.loads((self.path / name).read_text(encoding="utf-8"))["git"][key])
            except (OSError, ValueError, KeyError, TypeError):
                continue
        return True

    @property
    def auto_commit(self) -> bool:
        """Beim Beenden (und Start) Daten committen."""
        return self._git_setting("auto_commit")

    @property
    def auto_push(self) -> bool:
        """Beim Beenden zu GitHub hochladen."""
        return self._git_setting("push")

    @property
    def git_enabled(self) -> bool:
        return self._git is not None
