"""Update-Knopf im Editor: auf GitHub nach einem neuen Stand schauen und das Update starten.

Das Update selbst macht update-windows.bat (Daten sichern, Programm beenden, git pull, Pakete,
wieder starten). Der Knopf startet es nur in einem eigenen Fenster, denn das Programm muss
dafür beendet werden und kann sich nicht selbst ersetzen.
"""

from __future__ import annotations

import logging
import os
import shutil
import subprocess
import threading
import time
from pathlib import Path
from typing import Any

log = logging.getLogger(__name__)

CODE_DIR = Path(__file__).resolve().parent.parent   # Ordner mit update-windows.bat
SCRIPT = CODE_DIR / "update-windows.bat"
CACHE_S = 600   # GitHub höchstens alle 10 Minuten fragen, außer auf Knopfdruck


class Updater:
    def __init__(self, code_dir: Path = CODE_DIR, windows: bool | None = None):
        self.code_dir = Path(code_dir)
        self.script = self.code_dir / SCRIPT.name
        self.windows = (os.name == "nt") if windows is None else windows
        self._git = shutil.which("git")
        self._lock = threading.Lock()
        self._last: dict[str, Any] | None = None
        self._last_t = 0.0
        self.started = False

    def _run(self, *args: str, timeout: float = 20) -> subprocess.CompletedProcess:
        env = {**os.environ, "GIT_TERMINAL_PROMPT": "0"}
        return subprocess.run([self._git or "git", *args], cwd=self.code_dir, env=env,
                              capture_output=True, text=True, encoding="utf-8", errors="replace",
                              timeout=timeout)

    def can_run(self) -> str | None:
        """Grund, warum der Knopf hier nicht geht, sonst None."""
        if not self.windows:
            return "Der Knopf geht nur unter Windows. Hier: im Repo-Ordner „git pull“ und das Programm neu starten."
        if not self.script.exists():
            return f"{self.script.name} fehlt im Programmordner."
        return None

    def check(self, force: bool = False) -> dict[str, Any]:
        with self._lock:
            if not force and self._last and time.monotonic() - self._last_t < CACHE_S:
                return {**self._last, "cached": True}
            res = self._check()
            self._last, self._last_t = res, time.monotonic()
            return res

    def _check(self) -> dict[str, Any]:
        res: dict[str, Any] = {"available": False, "behind": 0, "commits": [], "error": None,
                               "can_run": self.can_run() is None, "hint": self.can_run(),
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
        why = self.can_run()
        if why:
            raise RuntimeError(why)
        flags = getattr(subprocess, "CREATE_NEW_CONSOLE", 0) | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
        subprocess.Popen(["cmd.exe", "/c", str(self.script), str(int(port)), "auto"],
                         cwd=self.code_dir, creationflags=flags, close_fds=True)
        self.started = True
        log.info("Update gestartet (%s)", self.script)
