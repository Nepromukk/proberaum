"""Datenordner: JSON-Dateien in einem Git-Repository.

- devices.json, psus.json, settings.json  → versioniert
- local-settings.json                     → Einstellungen nur für diesen Rechner (Soundkarte, Port, Git),
                                            nicht versioniert, überschreibt die Werte aus settings.json.
                                            Daneben local-settings.backup.json als zweite Kopie: Ist die
                                            Datei kaputt, wird sie als local-settings.kaputt-<Zeit>.json
                                            beiseitegelegt und das Programm startet mit der Kopie bzw.
                                            mit Standardwerten.

Geschrieben wird jede Datei erst in eine temporäre Datei, die auf die Platte geschrieben (fsync) und dann
umbenannt wird. So bleibt auch nach einem Absturz von Windows oder Stromausfall die alte oder die neue
Fassung übrig, keine leere Datei.

Git: Gespeichert wird sofort in die Dateien, committet nur einmal beim Beenden des Programms
(und beim Start, falls vom letzten Mal etwas liegen geblieben ist, z. B. nach hartem Beenden).
Beim Beenden wird danach optional zu GitHub hochgeladen. So entstehen keine Commits während
eines git pull, und Git-Fehler stören nicht bei jedem Speichern.
- runtime.json                            → letzter Zustand (Master, Testeffekt …), nicht versioniert
- secret.json                             → PIN und Sitzungsschlüssel, nicht versioniert
Dazu kommen effects/ und playlists/ (eine Datei pro Eintrag, siehe library.py).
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
# zweite Kopie davon und beiseitegelegte kaputte Fassungen
local-settings.*.json
"""

LOCAL_FILE = "local-settings.json"
LOCAL_BACKUP = "local-settings.backup.json"


def write_file_safely(target: Path, text: str, mode: int | None = None) -> None:
    """Text so schreiben, dass nach einem Absturz die alte oder die neue Fassung dasteht.

    Erst in target.tmp, auf die Platte zwingen (fsync), dann umbenennen. Ohne fsync kann Windows nach einem
    Bluescreen oder Stromausfall die Umbenennung schon kennen, den Inhalt aber noch nicht: die Datei ist
    dann leer oder voller Nullbytes. mode: Dateirechte (z. B. 0o600), gesetzt, bevor etwas drinsteht.
    """
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp = target.with_suffix(target.suffix + ".tmp")
    with open(tmp, "w", encoding="utf-8") as f:
        if mode is not None:
            try:
                os.chmod(tmp, mode)
            except OSError:
                pass
        f.write(text)
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, target)
    if os.name != "nt":   # unter Linux/macOS auch die Umbenennung festschreiben (Windows kann das nicht)
        try:
            fd = os.open(target.parent, os.O_RDONLY)
        except OSError:
            return
        try:
            os.fsync(fd)
        except OSError:
            pass
        finally:
            os.close(fd)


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


def _merge_local(shared: dict, local: dict) -> dict:
    """Gemeinsame Einstellungen mit den Werten dieses Rechners darüber."""
    merged = json.loads(json.dumps(shared))
    for key in LOCAL_SETTING_KEYS:
        found, value = _get(local, key)
        if found:
            _set(merged, key, value)
    return merged


def _first_error(e: ValidationError) -> str:
    err = e.errors()[0]
    where = ".".join(str(x) for x in err.get("loc", ()))
    return f"{where}: {err.get('msg', '')}" if where else str(err.get("msg", ""))


class DataError(Exception):
    """Datei im Datenordner ist kaputt oder ungültig."""


class DataStore:
    def __init__(self, path: Path, use_git: bool = True):
        self.path = Path(path).expanduser().resolve()
        self.path.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()
        # Hinweis für die Oberfläche, wenn beim Laden eine kaputte Datei ersetzt werden musste
        self.data_problem: str | None = None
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

        Ist local-settings.json kaputt (leer, kein JSON, ungültige Werte), startet das Programm trotzdem:
        die Datei wird beiseitegelegt, dann gilt die zweite Kopie (local-settings.backup.json) oder,
        wenn auch die nicht taugt, die Standardwerte. Kaputtes in settings.json bricht weiter ab, denn
        die Datei ist versioniert und gilt für alle Rechner.
        """
        p = self.path / "settings.json"
        if not p.exists():
            settings = Settings()
            self.save_settings(settings, "settings.json angelegt")
            return settings
        raw = self._read_settings_file(p)
        shared, from_shared = split_settings(raw)
        try:   # taugt settings.json für sich (mit Standardwerten für den Rechner)?
            Settings.model_validate(shared)
        except ValidationError as e:
            raise DataError(f"{p}: ungültige Werte:\n{e}") from e

        local = self._load_local(shared, from_shared)
        try:   # scheitert nur noch an Rechner-Werten, die (von einem älteren Stand) in settings.json stehen
            settings = Settings.model_validate(_merge_local(shared, local))
        except ValidationError as e:
            raise DataError(f"{p}: ungültige Werte:\n{e}") from e
        if from_shared:   # settings.json ohne Rechner-Werte neu schreiben
            self._save("settings.json", shared, "Rechner-Einstellungen aus settings.json entfernt (jetzt lokal)")
        return settings

    def _load_local(self, shared: dict, from_shared: dict) -> dict:
        """Rechner-Einstellungen lesen; kaputte Datei beiseitelegen und mit Kopie bzw. Standard weiter."""
        lp = self.path / LOCAL_FILE
        bak = self.path / LOCAL_BACKUP
        if not lp.exists():
            self._write_local(from_shared)
            if from_shared:
                log.info("Rechner-Einstellungen (Soundkarte, Port, Git) nach %s übernommen", LOCAL_FILE)
            return from_shared
        local, problem = self._check_local(lp, shared)
        if local is not None:
            if self._read_quiet(bak) != local:   # zweite Kopie anlegen bzw. nachziehen
                with self._lock:
                    self._write_json(LOCAL_BACKUP, local)
            return local

        aside = self._set_aside(lp)
        where = f"Die kaputte Datei liegt jetzt als {aside.name} im Datenordner." if aside else ""
        local = self._check_local(bak, shared)[0] if bak.exists() else None
        if local is not None:
            self._write_local(local, quiet=True)
            self.data_problem = (f"Die Einstellungen für diesen Rechner ({LOCAL_FILE}) waren beschädigt ({problem}). "
                                 f"Sie sind aus der Sicherungskopie wiederhergestellt. Bitte Soundkarte und Port "
                                 f"kurz prüfen. {where}").strip()
        else:
            local = from_shared
            self._write_local(local, quiet=True)
            self.data_problem = (f"Die Einstellungen für diesen Rechner ({LOCAL_FILE}) waren beschädigt ({problem}) "
                                 f"und sind auf Standard zurückgesetzt. Bitte im Tab Audio Soundkarte, ASIO, "
                                 f"Verstärkung und MIDI neu wählen. {where}").strip()
        log.error("%s", self.data_problem)
        return local

    @staticmethod
    def _check_local(lp: Path, shared: dict) -> tuple[dict | None, str | None]:
        """(Inhalt, None) wenn die lokale Einstellungsdatei taugt, sonst (None, was nicht stimmt)."""
        try:
            text = lp.read_text(encoding="utf-8-sig")   # -sig: mit Notepad gespeichert (BOM) geht auch
        except (OSError, UnicodeDecodeError) as e:
            return None, f"nicht lesbar: {e}"
        if not text.strip(" \t\r\n\x00"):
            return None, "Datei leer"
        try:
            raw = json.loads(text)
        except json.JSONDecodeError as e:
            return None, f"kein gültiges JSON in Zeile {e.lineno}: {e.msg}"
        if not isinstance(raw, dict):
            return None, "kein JSON-Objekt"
        try:
            Settings.model_validate(_merge_local(shared, raw))
        except ValidationError as e:
            return None, f"ungültige Werte: {_first_error(e)}"
        return raw, None

    def _set_aside(self, lp: Path) -> Path | None:
        """Kaputte Datei unter neuem Namen aufheben (nicht in Git), damit man nachsehen kann."""
        stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
        target = lp.with_name(f"{lp.stem}.kaputt-{stamp}{lp.suffix}")
        n = 2
        while target.exists():
            target = lp.with_name(f"{lp.stem}.kaputt-{stamp}-{n}{lp.suffix}")
            n += 1
        try:
            os.replace(lp, target)
            return target
        except OSError as e:
            log.warning("%s ließ sich nicht umbenennen: %s", lp.name, e)
            return None

    def _write_local(self, local: dict, quiet: bool = False) -> None:
        try:
            with self._lock:
                self._write_json(LOCAL_FILE, local)
                self._write_json(LOCAL_BACKUP, local)
        except OSError as e:
            if not quiet:
                raise
            # Start nicht daran scheitern lassen: die Werte gelten trotzdem, gespeichert wird beim nächsten Ändern
            log.warning("%s nicht geschrieben: %s", LOCAL_FILE, e)

    @staticmethod
    def _read_quiet(p: Path) -> Any:
        try:
            return json.loads(p.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return None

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
        with self._lock:
            # nicht versioniert, kein Commit; zwei Kopien nacheinander: ein Absturz trifft höchstens eine
            self._write_json(LOCAL_FILE, local)
            self._write_json(LOCAL_BACKUP, local)
            self._write_json("settings.json", shared)
            self._commit(message)

    def save_devices(self, devices: list[Device], message: str = "Geräte geändert") -> None:
        data = DevicesFile(devices=devices).model_dump(mode="json")
        self._save("devices.json", data, message)

    def save_psus(self, psus: list[Psu], message: str = "Netzteile geändert") -> None:
        data = PsusFile(psus=psus).model_dump(mode="json")
        self._save("psus.json", data, message)

    # ---------- Einzeldateien in Unterordnern (effects/, playlists/ …) ----------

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
            write_file_safely(self.path / rel, text)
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
        # Erst in eine temporäre Datei, auf die Platte, dann ersetzen: kein halbes oder leeres JSON nach Absturz
        write_file_safely(self.path / name, json.dumps(data, indent=2, ensure_ascii=False) + "\n")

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
            msg = ("Auf GitHub liegt ein neuerer Stand. Erst aktualisieren (Update-Knopf im Editor), "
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
