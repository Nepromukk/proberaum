"""Handy verbinden: Adresse für den QR-Code und Prüfung der Windows-Firewall.

Nur lesend. Unter Windows fragt das Programm per PowerShell ab, ob das Netz als „Privat“ eingestellt ist und ob
eine Firewall-Regel Python eingehend erlaubt. Ändern muss Jan selbst (dafür braucht Windows Adminrechte).
"""

from __future__ import annotations

import json
import subprocess
import sys
import time
from pathlib import PureWindowsPath
from typing import Any, Callable

from .discovery import local_ip

TIMEOUT_S = 15.0
SEEN_S = 15 * 60          # ein Handy gilt so lange als „zuletzt verbunden“

# Wer sich zuletzt von einem anderen Gerät aus gemeldet hat (IP → Zeitpunkt). Wird von der App befüllt.
_seen: dict[str, float] = {}


def note_remote(ip: str | None) -> None:
    if ip and ip not in ("127.0.0.1", "::1", "localhost"):
        _seen[ip] = time.time()
        if len(_seen) > 50:
            for k in sorted(_seen, key=_seen.get)[:-50]:
                _seen.pop(k, None)


def seen(now: float | None = None) -> list[dict[str, Any]]:
    now = time.time() if now is None else now
    return [{"ip": ip, "ago_s": round(now - t)} for ip, t in sorted(_seen.items(), key=lambda kv: -kv[1])
            if now - t <= SEEN_S]


def live_url(port: int, ip: str | None = None) -> str | None:
    ip = ip if ip is not None else local_ip()
    return f"http://{ip}:{port}/live" if ip else None


# ---------- Windows-Firewall ----------

PS_PROFILE = "Get-NetConnectionProfile | Select-Object Name, NetworkCategory | ConvertTo-Json -Compress"
PS_RULES = ("$p = @({progs}); Get-NetFirewallApplicationFilter | Where-Object {{ $p -contains $_.Program }} "
            "| Get-NetFirewallRule | Where-Object {{ $_.Enabled -eq 'True' -and $_.Direction -eq 'Inbound' }} "
            "| Select-Object DisplayName, Action, Profile | ConvertTo-Json -Compress")

# PowerShell liefert Aufzählungen je nach Version als Text oder Zahl
CATEGORY = {0: "Public", 1: "Private", 2: "DomainAuthenticated"}
ACTION = {2: "Allow", 4: "Block"}
PROFILE_BITS = {1: "Domain", 2: "Private", 4: "Public"}


def _as_list(data: Any) -> list[dict]:
    if data is None:
        return []
    return data if isinstance(data, list) else [data]


def _profiles(value: Any) -> set[str]:
    """Profile einer Regel: „Any“, „Private, Public“ oder Bitmaske."""
    if isinstance(value, int):
        return {"Any"} if value in (0, 7, 2147483647) else {n for b, n in PROFILE_BITS.items() if value & b}
    return {p.strip() for p in str(value).split(",") if p.strip()}


def _category(value: Any) -> str:
    return CATEGORY.get(value, str(value)) if isinstance(value, int) else str(value)


def programs(exe: str | None = None) -> list[str]:
    """python.exe und pythonw.exe derselben Umgebung: Regeln gelten je Programmdatei."""
    p = PureWindowsPath(exe or sys.executable)
    names = {p.name, "python.exe", "pythonw.exe"}
    return sorted({str(p.with_name(n)) for n in names}, key=str.lower)


def evaluate(profiles: list[dict], rules: list[dict]) -> dict[str, Any]:
    """Aus Netzprofil und Regeln: erreicht ein Handy das Programm? Block-Regeln gewinnen in Windows."""
    cats = sorted({_category(p.get("NetworkCategory")) for p in profiles})
    norm = [{"name": r.get("DisplayName", ""), "action": ACTION.get(r.get("Action"), str(r.get("Action"))),
             "profiles": sorted(_profiles(r.get("Profile")))} for r in rules]

    def covers(rule: dict, cat: str) -> bool:
        ps = set(rule["profiles"])
        return "Any" in ps or ("Domain" if cat == "DomainAuthenticated" else cat) in ps

    problems: list[str] = []
    if not cats:
        problems.append("Der Rechner hat gerade kein Netzwerk.")
    for cat in cats:
        blocked = [r for r in norm if r["action"] == "Block" and covers(r, cat)]
        allowed = [r for r in norm if r["action"] == "Allow" and covers(r, cat)]
        name = {"Public": "öffentlich", "Private": "privat", "DomainAuthenticated": "Firmennetz"}.get(cat, cat)
        if blocked:
            problems.append(f"Eine Firewall-Regel blockiert Python im Netz „{name}“. Windows-Suche „Eine App durch die "
                            "Windows-Firewall zulassen“ → „Einstellungen ändern“ → bei Python den Haken setzen, "
                            "doppelte Einträge mit gesperrtem Haken entfernen.")
        elif not allowed:
            problems.append(f"Python ist für das Netz „{name}“ nicht freigegeben. Windows-Suche „Eine App durch die "
                            "Windows-Firewall zulassen“ → „Einstellungen ändern“ → bei Python den Haken bei "
                            f"„{'Öffentlich' if cat == 'Public' else 'Privat'}“ setzen.")
    if "Public" in cats:
        problems.append("Das WLAN ist in Windows als „Öffentliches Netzwerk“ eingestellt. Einstellungen → Netzwerk und "
                        "Internet → WLAN → dein Netz → Netzwerkprofil „Privat“. Dann reicht der Haken bei „Privat“.")
    return {"supported": True, "ok": not problems, "categories": cats, "rules": norm, "problems": problems}


Runner = Callable[[str], str]


def _powershell(cmd: str) -> str:
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    r = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", cmd], capture_output=True,
                       text=True, timeout=TIMEOUT_S, creationflags=flags)
    return r.stdout.strip()


def firewall(run: Runner | None = None, exe: str | None = None, platform: str | None = None) -> dict[str, Any]:
    if (platform or sys.platform) != "win32":
        return {"supported": False, "ok": True, "problems": [],
                "note": "Nur unter Windows nötig. Unter Linux und macOS blockt meist keine Firewall."}
    run = run or _powershell
    try:
        profiles = _as_list(json.loads(run(PS_PROFILE) or "null"))
        progs = ", ".join("'" + p.replace("'", "''") + "'" for p in programs(exe))
        rules = _as_list(json.loads(run(PS_RULES.format(progs=progs)) or "null"))
    except (OSError, subprocess.SubprocessError, ValueError) as e:
        return {"supported": True, "ok": None, "problems": [],
                "note": f"Firewall ließ sich nicht abfragen ({e.__class__.__name__}). Prüfen von Hand: Windows-Suche "
                        "„Eine App durch die Windows-Firewall zulassen“."}
    return evaluate(profiles, rules)


def status(port: int, check_firewall: bool = False) -> dict[str, Any]:
    out: dict[str, Any] = {"url": live_url(port), "port": port, "seen": seen()}
    if check_firewall:
        out["firewall"] = firewall()
    return out
