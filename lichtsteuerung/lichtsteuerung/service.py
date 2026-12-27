"""Start mit dem Rechner, ohne Adminrechte.

Linux:   systemd-Benutzerdienst (~/.config/systemd/user/lichtsteuerung.service), Neustart bei Absturz.
         Damit er schon vor der Anmeldung läuft: einmalig `sudo loginctl enable-linger <benutzer>`.
macOS:   LaunchAgent (~/Library/LaunchAgents/de.lichtsteuerung.plist), startet bei der Anmeldung, Neustart bei Absturz.
Windows: Skript im Autostart-Ordner des Benutzers, startet das Programm unsichtbar (pythonw)
         und nach einem Absturz neu. Beenden über `service uninstall` oder eine Stopp-Datei.

Nach „Beenden“ im Editor bleibt das Programm überall aus: Linux und macOS starten nur nach einem Ende mit
Fehlercode neu (Absturz oder „Neu starten“, siehe RESTART_EXIT), Windows schaut nach der Stopp-Datei.

Beim Start wird der letzte Zustand (Zuweisungen, Master) aus runtime.json übernommen.
"""

from __future__ import annotations

import logging
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

import requests

NAME = "lichtsteuerung"
MAC_LABEL = "de.lichtsteuerung"
CODE_DIR = Path(__file__).resolve().parent.parent
log = logging.getLogger(__name__)


def python_exe(windowless: bool = False) -> str:
    exe = Path(sys.executable)
    if windowless and os.name == "nt":
        w = exe.with_name("pythonw.exe")
        if w.exists():
            return str(w)
    return str(exe)


def serve_args(data_dir: Path, port: int | None, log_file: Path) -> list[str]:
    args = ["-m", NAME, "serve", "--data", str(data_dir), "--log-file", str(log_file)]
    if port:
        args += ["--port", str(port)]
    return args


# ---------- Linux ----------

def systemd_unit_path() -> Path:
    return Path.home() / ".config" / "systemd" / "user" / f"{NAME}.service"


def systemd_unit(data_dir: Path, port: int | None, log_file: Path) -> str:
    cmd = " ".join(_quote(x) for x in [python_exe(), *serve_args(data_dir, port, log_file)])
    return f"""[Unit]
Description=Lichtsteuerung (WLED)
After=network-online.target sound.target
Wants=network-online.target

[Service]
Type=simple
WorkingDirectory={CODE_DIR}
ExecStart={cmd}
Restart=on-failure
RestartSec=3
Environment=PYTHONUNBUFFERED=1

[Install]
WantedBy=default.target
"""


def _quote(s: str) -> str:
    return f'"{s}"' if (" " in s or not s) else s


def fix_old_unit() -> bool:
    """Beim Programmstart: Dienstdateien von vor v0.58.1 starten auch nach „Beenden“ neu (Restart=always).
    Nur diese Zeile ändern und systemd neu einlesen lassen, das gilt dann schon für den laufenden Dienst."""
    if not sys.platform.startswith("linux"):
        return False
    path = systemd_unit_path()
    try:
        old = path.read_text(encoding="utf-8")
        new = re.sub(r"^Restart=always$", "Restart=on-failure", old, flags=re.M)
        if new == old:
            return False
        path.write_text(new, encoding="utf-8")
        subprocess.run(["systemctl", "--user", "daemon-reload"], check=True, capture_output=True, timeout=10)
    except FileNotFoundError:   # kein Autostart eingerichtet bzw. kein systemd
        return False
    except (OSError, ValueError, subprocess.SubprocessError) as e:
        log.warning("Autostart ließ sich nicht anpassen, nach „Beenden“ startet das Programm evtl. noch einmal: %s", e)
        return False
    log.info("Autostart angepasst: Nach „Beenden“ bleibt das Programm jetzt aus")
    return True


# ---------- macOS ----------

def is_mac() -> bool:
    return sys.platform == "darwin"


def launchd_plist_path() -> Path:
    return Path.home() / "Library" / "LaunchAgents" / f"{MAC_LABEL}.plist"


def launchd_plist(data_dir: Path, port: int | None, log_file: Path) -> str:
    from xml.sax.saxutils import escape
    args = "\n".join(f"    <string>{escape(x)}</string>" for x in [python_exe(), *serve_args(data_dir, port, log_file)])
    return f"""<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>Label</key><string>{MAC_LABEL}</string>
  <key>ProgramArguments</key>
  <array>
{args}
  </array>
  <key>WorkingDirectory</key><string>{escape(str(CODE_DIR))}</string>
  <key>RunAtLoad</key><true/>
  <key>KeepAlive</key><dict><key>SuccessfulExit</key><false/></dict>
  <key>ThrottleInterval</key><integer>3</integer>
  <key>EnvironmentVariables</key><dict><key>PYTHONUNBUFFERED</key><string>1</string></dict>
</dict>
</plist>
"""


# ---------- Windows ----------

def windows_startup_dir() -> Path:
    return Path(os.environ.get("APPDATA", Path.home() / "AppData" / "Roaming")) / \
        "Microsoft" / "Windows" / "Start Menu" / "Programs" / "Startup"


def windows_script_path() -> Path:
    return windows_startup_dir() / "Lichtsteuerung.vbs"


def stop_file(data_dir: Path) -> Path:
    return data_dir / "logs" / "STOP"


def windows_script(data_dir: Path, port: int | None, log_file: Path) -> str:
    def vb(s: str) -> str:  # Anführungszeichen für VBScript verdoppeln
        return s.replace('"', '""')
    cmd = " ".join(f'""{vb(x)}""' if (" " in x or "\\" in x) else vb(x)
                   for x in [python_exe(windowless=True), *serve_args(data_dir, port, log_file)])
    return f"""' Lichtsteuerung: Autostart ohne Adminrechte. Startet unsichtbar und nach einem Absturz neu.
' Beenden: python -m lichtsteuerung service uninstall  (oder Datei {stop_file(data_dir)} anlegen)
Set sh = CreateObject("WScript.Shell")
Set fs = CreateObject("Scripting.FileSystemObject")
sh.CurrentDirectory = "{vb(str(CODE_DIR))}"
stopFile = "{vb(str(stop_file(data_dir)))}"
If fs.FileExists(stopFile) Then fs.DeleteFile stopFile
Do
  sh.Run "{cmd}", 0, True
  If fs.FileExists(stopFile) Then Exit Do
  WScript.Sleep 3000
Loop
"""


# ---------- Befehle ----------

def _request_shutdown(port: int | None) -> bool:
    s = requests.Session()
    s.trust_env = False
    try:
        s.post(f"http://127.0.0.1:{port or 8080}/api/shutdown", timeout=3)
        return True
    except requests.RequestException:
        return False


def install(data_dir: Path, port: int | None, start_now: bool = True) -> str:
    data_dir = Path(data_dir).resolve()
    log_file = data_dir / "logs" / f"{NAME}.log"
    log_file.parent.mkdir(parents=True, exist_ok=True)
    if os.name == "nt":
        path = windows_script_path()
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(windows_script(data_dir, port, log_file), encoding="utf-16")
        if start_now:
            subprocess.Popen(["wscript.exe", str(path)], close_fds=True)
        return (f"Autostart eingerichtet: {path}\nLog: {log_file}\n"
                f"{'Läuft jetzt. ' if start_now else ''}Startet ab jetzt bei jeder Anmeldung.")
    if is_mac():
        path = launchd_plist_path()
        path.parent.mkdir(parents=True, exist_ok=True)
        subprocess.run(["launchctl", "unload", str(path)], capture_output=True, check=False)
        path.write_text(launchd_plist(data_dir, port, log_file), encoding="utf-8")
        if start_now:
            subprocess.run(["launchctl", "load", "-w", str(path)], capture_output=True, check=False)
        return (f"Autostart eingerichtet: {path}\nLog: {log_file}\n"
                f"{'Läuft jetzt. ' if start_now else ''}Startet ab jetzt bei jeder Anmeldung.")
    path = systemd_unit_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(systemd_unit(data_dir, port, log_file), encoding="utf-8")
    if not shutil.which("systemctl"):
        return f"Dienstdatei geschrieben: {path}\nsystemctl nicht gefunden, bitte von Hand aktivieren."
    subprocess.run(["systemctl", "--user", "daemon-reload"], check=False)
    r = subprocess.run(["systemctl", "--user", "enable", *(["--now"] if start_now else []), f"{NAME}.service"],
                       capture_output=True, text=True)
    msg = f"Dienst eingerichtet: {path}\nLog: {log_file}\n"
    if r.returncode != 0:
        msg += f"systemctl meldet: {(r.stderr or r.stdout).strip()}\n"
    user = os.environ.get("USER", "<benutzer>")
    msg += f"Damit er auch ohne Anmeldung startet, einmalig: sudo loginctl enable-linger {user}"
    return msg


def uninstall(data_dir: Path, port: int | None) -> str:
    data_dir = Path(data_dir).resolve()
    if os.name == "nt":
        stop = stop_file(data_dir)
        stop.parent.mkdir(parents=True, exist_ok=True)
        stop.touch()
        stopped = _request_shutdown(port)
        windows_script_path().unlink(missing_ok=True)
        return "Autostart entfernt." + (" Laufendes Programm beendet." if stopped else "")
    if is_mac():
        path = launchd_plist_path()
        # unload beendet das Programm; vorher sauber beenden, damit die Daten gesichert werden
        stopped = _request_shutdown(port)
        subprocess.run(["launchctl", "unload", "-w", str(path)], capture_output=True, check=False)
        path.unlink(missing_ok=True)
        return "Autostart entfernt." + (" Laufendes Programm beendet." if stopped else "")
    if shutil.which("systemctl"):
        subprocess.run(["systemctl", "--user", "disable", "--now", f"{NAME}.service"], check=False)
    systemd_unit_path().unlink(missing_ok=True)
    if shutil.which("systemctl"):
        subprocess.run(["systemctl", "--user", "daemon-reload"], check=False)
    return "Dienst entfernt."


def status(port: int | None) -> str:
    installed = (windows_script_path() if os.name == "nt" else launchd_plist_path() if is_mac()
                 else systemd_unit_path()).exists()
    s = requests.Session()
    s.trust_env = False
    try:
        s.get(f"http://127.0.0.1:{port or 8080}/api/live", timeout=2).raise_for_status()
        running = True
    except requests.RequestException:
        running = False
    return f"Autostart: {'eingerichtet' if installed else 'nicht eingerichtet'} · Programm: {'läuft' if running else 'läuft nicht'}"
