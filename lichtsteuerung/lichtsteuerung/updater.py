"""Update-Knopf im Editor: auf GitHub nach einem neuen Stand schauen und das Update starten.

In zwei Schritten, damit das Licht nur kurz aus ist:
1. „Update laden“ (prepare): neuen Stand holen (git fetch) und neue Pakete installieren, während das
   Programm weiterläuft. Am Programmordner ändert sich dabei nichts.
2. „Jetzt neu starten“ (restart): ein Skript wartet, bis sich das Programm beendet hat, sichert die
   Daten, setzt den geholten Stand ein und startet wieder.
   Windows: update-windows.bat im schnellen Modus, in einem eigenen Fenster.
   Linux/macOS: update-unix.sh. Ein eigenes Fenster gibt es dort nicht überall, und systemd beendet mit dem
   Dienst auch alles, was er gestartet hat. Deshalb ersetzt sich das Programm am Ende selbst durch das Skript
   (takeover, exec in __main__) und das Skript sich danach wieder durch das Programm. Klappt etwas nicht,
   startet die alte Version, und der Grund steht im Dialog (prepared: error).

Das komplette Update in einem Rutsch (start, wie per Doppelklick auf update-windows.bat) gibt es nur unter Windows.
"""

from __future__ import annotations

import json
import logging
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from importlib import metadata
from pathlib import Path
from typing import Any

log = logging.getLogger(__name__)

CODE_DIR = Path(__file__).resolve().parent.parent   # Ordner mit den Update-Skripten
SCRIPT_WINDOWS, SCRIPT_UNIX = "update-windows.bat", "update-unix.sh"
FAILED_FILE, LOG_FILE = "update-fehler.txt", "update.log"   # schreibt update-unix.sh in den Ordner logs
LOG_LINES = 15   # so viele Zeilen vom Protokoll zeigt der Dialog
CACHE_S = 600   # GitHub höchstens alle 10 Minuten fragen, außer auf Knopfdruck


def pip_python() -> str:
    """Python der Umgebung für pip, mit Konsole (im Autostart läuft das Programm mit pythonw)."""
    exe = Path(sys.executable)
    if exe.name.lower() == "pythonw.exe" and exe.with_name("python.exe").exists():
        return str(exe.with_name("python.exe"))
    return str(exe)


def installed(name: str) -> bool:
    try:
        metadata.distribution(name)
        return True
    except metadata.PackageNotFoundError:
        return False


class Updater:
    def __init__(self, code_dir: Path = CODE_DIR, windows: bool | None = None, log_dir: Path | None = None):
        self.code_dir = Path(code_dir)
        self.windows = (os.name == "nt") if windows is None else windows
        self.script = self.code_dir / (SCRIPT_WINDOWS if self.windows else SCRIPT_UNIX)
        self.log_dir = Path(log_dir) if log_dir else self.code_dir / "daten" / "logs"
        self.takeover: list[str] | None = None   # Linux/macOS: dadurch ersetzt sich das Programm nach dem Beenden
        self._git = shutil.which("git")
        self._lock = threading.Lock()
        self._last: dict[str, Any] | None = None
        self._last_t = 0.0
        self.started = False
        self._prep: dict[str, Any] = self._last_failure() or {"state": "idle"}
        self._prep_lock = threading.Lock()

    def _run(self, *args: str, timeout: float = 20) -> subprocess.CompletedProcess:
        env = {**os.environ, "GIT_TERMINAL_PROMPT": "0"}
        return subprocess.run([self._git or "git", *args], cwd=self.code_dir, env=env,
                              capture_output=True, text=True, encoding="utf-8", errors="replace",
                              timeout=timeout)

    def can_run(self) -> str | None:
        """Grund, warum der Knopf hier nicht geht, sonst None."""
        if not self.script.exists():
            return f"{self.script.name} fehlt im Programmordner."
        if not self.windows and not shutil.which("bash"):
            return "Für das Update fehlt bash."
        return None

    def _last_failure(self) -> dict[str, Any] | None:
        """Hat das Update vor diesem Start nicht geklappt (Linux/macOS)? Einmal melden, die Datei kommt danach weg."""
        f = self.log_dir / FAILED_FILE
        try:
            why = f.read_text(encoding="utf-8", errors="replace").strip()
            f.unlink()
        except OSError:
            return None
        try:
            lines = (self.log_dir / LOG_FILE).read_text(encoding="utf-8", errors="replace").splitlines()
        except OSError:
            lines = []
        log.warning("Das Update hat nicht geklappt, es läuft weiter die alte Version: %s", why)
        return {"state": "error", "error": f"Das letzte Update hat nicht geklappt: {why} Es läuft weiter die alte "
                "Version, deine Daten sind noch da.", "log": lines[-LOG_LINES:], "t": time.time()}

    def check(self, force: bool = False) -> dict[str, Any]:
        with self._lock:
            if not force and self._last and time.monotonic() - self._last_t < CACHE_S:
                return {**self._last, "cached": True}
            res = self._check()
            self._last, self._last_t = res, time.monotonic()
            return res

    def _check(self) -> dict[str, Any]:
        res: dict[str, Any] = {"available": False, "behind": 0, "commits": [], "error": None,
                               "can_run": self.can_run() is None, "hint": self.can_run(), "window": self.windows,
                               "checked": time.time()}
        if not self._git:
            res["error"] = "Git ist auf diesem Rechner nicht installiert."
            return res
        try:
            if self._run("rev-parse", "--is-inside-work-tree", timeout=5).returncode != 0:
                res["error"] = "Der Programmordner ist kein Git-Repo, ein Update per Knopf geht nicht."
                return res
            res["current"] = self._run("log", "-1", "--format=%h %cs", timeout=5).stdout.strip()
            if self._run("rev-parse", "--abbrev-ref", "@{u}", timeout=5).returncode != 0:
                res["error"] = "Dieser Zweig hat kein Gegenstück auf GitHub (zurück mit „git checkout main“)."
                return res
            f = self._run("fetch", "-q")
            if f.returncode != 0:
                res["error"] = "GitHub nicht erreichbar: " + ((f.stderr or "").strip().splitlines() or ["?"])[-1]
                return res
            n = self._run("rev-list", "--count", "HEAD..@{u}", timeout=5).stdout.strip()
            res["behind"] = int(n) if n.isdigit() else 0
            if res["behind"]:
                out = self._run("log", "--no-merges", "--format=%s", "-n", "15", "HEAD..@{u}", timeout=5).stdout
                res["commits"] = [ln for ln in out.splitlines() if ln.strip()]
            res["available"] = res["behind"] > 0
        except (OSError, subprocess.SubprocessError) as e:
            res["error"] = f"Git-Fehler: {e}"
        return res

    def start(self, port: int) -> None:
        """update-windows.bat in einem eigenen Fenster starten. Es beendet dieses Programm selbst."""
        if not self.windows:
            raise RuntimeError("In einem Rutsch geht es nur unter Windows. Hier: „Update laden“, dann „Jetzt neu starten“.")
        why = self.can_run()
        if why:
            raise RuntimeError(why)
        flags = getattr(subprocess, "CREATE_NEW_CONSOLE", 0) | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
        subprocess.Popen(["cmd.exe", "/c", str(self.script), str(int(port)), "auto"],
                         cwd=self.code_dir, creationflags=flags, close_fds=True)
        self.started = True
        log.info("Update gestartet (%s)", self.script)

    # ---------- In zwei Schritten: erst laden, dann auf Knopfdruck neu starten ----------

    def prepared(self) -> dict[str, Any]:
        """Stand von „Update laden“: idle, loading (mit step), ready, none (schon aktuell), error (nach einem
        misslungenen Update unter Linux/macOS mit log), restarting."""
        return dict(self._prep)

    def prepare(self) -> dict[str, Any]:
        """„Update laden“ im Hintergrund starten. Das Licht läuft dabei weiter."""
        why = self.can_run()
        if why:
            raise RuntimeError(why)
        with self._prep_lock:
            if self._prep.get("state") in ("loading", "restarting"):
                return dict(self._prep)
            self._prep = {"state": "loading", "step": "Frage GitHub nach dem neuesten Stand …", "t": time.time()}
        threading.Thread(target=self._prepare, name="update-laden", daemon=True).start()
        return dict(self._prep)

    def _prepare(self) -> None:
        try:
            res = self.check(force=True)
            if res["error"]:
                self._prep = {"state": "error", "error": res["error"], "t": time.time()}
                return
            if not res["available"]:
                self._prep = {"state": "none", "t": time.time()}
                return
            self._prep = {**self._prep, "step": "Prüfe, ob neue Pakete nötig sind …"}
            after_stop, added = self._prepare_packages()
            self._prep = {"state": "ready", "behind": res["behind"], "commits": res["commits"],
                          "target": self._rev("@{u}"), "req": self._rev("@{u}:./requirements.txt"),
                          "pip_after_stop": after_stop, "installed": added, "t": time.time()}
            log.info("Update geladen (%s Änderungen%s)", res["behind"],
                     ", Pakete erst beim Neustart" if after_stop else "")
        except Exception as e:   # Hintergrund-Thread: jeder Fehler landet im Dialog, nicht im Nichts
            log.exception("Update laden fehlgeschlagen")
            self._prep = {"state": "error", "error": f"Laden ging nicht: {e}", "t": time.time()}

    def _rev(self, ref: str) -> str | None:
        r = self._run("rev-parse", "-q", "--verify", ref, timeout=5)
        if r.returncode != 0:
            return None
        return r.stdout.strip() or None

    def _pip(self, *args: str, timeout: float = 600) -> subprocess.CompletedProcess:
        return subprocess.run([pip_python(), "-m", "pip", "--disable-pip-version-check", *args],
                              cwd=self.code_dir, capture_output=True, text=True, encoding="utf-8",
                              errors="replace", timeout=timeout,
                              creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))

    def _env_fits(self) -> bool:
        """Findet das Python der Umgebung seine Pakete noch? Nach einem Python-Update des Systems (Arch, CachyOS)
        nicht mehr. Das laufende Programm merkt davon nichts, der nächste Start schon."""
        try:
            return subprocess.run([pip_python(), "-c", "import flask, numpy"], cwd=self.code_dir,
                                  capture_output=True, timeout=60).returncode == 0
        except (OSError, subprocess.SubprocessError):
            return False

    def _prepare_packages(self) -> tuple[bool, list[str]]:
        """Pakete für den neuen Stand. Rückgabe: (pip erst nach dem Beenden nötig, schon installierte Pakete).

        Ganz neue Pakete werden gleich installiert, das laufende Programm benutzt sie ja noch nicht.
        Müsste ein vorhandenes Paket erneuert werden, wartet das bis nach dem Beenden: Windows sperrt
        Dateien, die das Programm geladen hat, und sonst mischt es beim Nachladen alte und neue. Dann ist die
        Pause beim Neustart länger."""
        if not self.windows and not self._env_fits():
            return True, []   # update-unix.sh legt die Umgebung neu an
        if self._rev("HEAD:./requirements.txt") == self._rev("@{u}:./requirements.txt"):
            return False, []
        req = self._run("show", "@{u}:./requirements.txt", timeout=10)
        if req.returncode != 0:
            return True, []
        fd, tmp = tempfile.mkstemp(prefix="licht-req-", suffix=".txt")
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                f.write(req.stdout)
            plan = self._pip("install", "--dry-run", "--quiet", "--report", "-", "-r", tmp)
            if plan.returncode != 0:
                return True, []
            try:
                todo = [i["metadata"]["name"] for i in json.loads(plan.stdout or "{}").get("install", [])]
            except (ValueError, KeyError, TypeError, AttributeError):
                return True, []
            if not todo:
                return False, []
            if any(installed(n) for n in todo):
                return True, []
            self._prep = {**self._prep, "step": "Installiere neue Pakete: " + ", ".join(todo)}
            if self._pip("install", "-q", "-r", tmp).returncode != 0:
                return True, []
            return False, todo
        finally:
            Path(tmp).unlink(missing_ok=True)

    def restart(self, port: int, pid: int | None = None) -> dict[str, Any]:
        """„Jetzt neu starten“: das Update-Skript starten (Windows) bzw. für danach vormerken (takeover).

        Windows: Das Skript wartet, bis dieser Prozess (pid) beendet ist. Beenden muss sich das Programm danach
        selbst (macht die App). Rückgabe: pip = Pakete werden erst nach dem Beenden erneuert."""
        why = self.can_run()
        if why:
            raise RuntimeError(why)
        prep = self._prep
        if prep.get("state") != "ready":
            raise RuntimeError("Erst „Update laden“, dann neu starten.")
        req = self._rev("@{u}:./requirements.txt")
        if req == prep.get("req"):
            pip = bool(prep.get("pip_after_stop"))
        else:   # seit dem Laden kam noch etwas auf GitHub dazu, das andere Pakete will
            pip = req != self._rev("HEAD:./requirements.txt")
        if self.windows:
            args = ["cmd.exe", "/c", str(self.script), str(int(port)), "neustart", str(int(pid or os.getpid()))]
            if pip:
                args.append("pip")
            flags = getattr(subprocess, "CREATE_NEW_CONSOLE", 0) | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
            subprocess.Popen(args, cwd=self.code_dir, creationflags=flags, close_fds=True)
        else:
            self.takeover = self._unix_command(pip)
        self.started = True
        self._prep = {**prep, "state": "restarting"}
        log.info("Neustart für das Update gestartet (%s)", self.script)
        return {"pip": pip}

    def _unix_command(self, pip: bool) -> list[str]:
        """Aufruf von update-unix.sh. Hinter „--“ stehen die Optionen, mit denen dieses Programm lief."""
        cmd = [shutil.which("bash") or "bash", str(self.script), "--python", sys.executable, "--logs", str(self.log_dir)]
        if sys.prefix != sys.base_prefix:   # eigene Umgebung (venv): das Skript darf sie neu anlegen
            cmd += ["--venv", sys.prefix]
        if pip:
            cmd.append("--pakete")
        return [*cmd, "--", *sys.argv[1:]]
