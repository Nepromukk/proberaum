"""Handy verbinden: Adresse für den QR-Code, Prüfung und Reparatur der Windows-Firewall.

Prüfen ist nur lesend: Unter Windows fragt das Programm per PowerShell ab, ob das Netz als „Privat“ eingestellt ist,
ob „Alle eingehenden Verbindungen blocken“ an ist und ob eine Firewall-Regel Python eingehend erlaubt.
Reparieren läuft nur auf Knopfdruck und mit Windows-Adminabfrage (UAC) am Rechner: Sperr-Regeln für das Python
des Programms ausschalten, eigene Erlaubnis-Regeln (Gruppe „Lichtsteuerung“) anlegen, auf Wunsch Netz auf Privat.
"""

from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import time
from pathlib import Path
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


def address(port: int, ip: str | None = None) -> str | None:
    """Adresse der Oberfläche im Netz („192.168.1.103:8080“), None ohne Netz."""
    ip = ip if ip is not None else local_ip()
    return f"{ip}:{port}" if ip else None


def live_url(port: int, ip: str | None = None) -> str | None:
    addr = address(port, ip)
    return f"http://{addr}/live" if addr else None


# ---------- Windows-Firewall ----------

PS_PROFILE = "Get-NetConnectionProfile | Select-Object Name, NetworkCategory | ConvertTo-Json -Compress"
PS_RULES = ("$p = @({progs}); Get-NetFirewallApplicationFilter | Where-Object {{ $p -contains $_.Program }} "
            "| Get-NetFirewallRule | Where-Object {{ $_.Enabled -eq 'True' -and $_.Direction -eq 'Inbound' }} "
            "| Select-Object DisplayName, Action, Profile | ConvertTo-Json -Compress")

PS_FWPROFILES = ("Get-NetFirewallProfile | Select-Object Name, Enabled, AllowInboundRules, DefaultInboundAction "
                 "| ConvertTo-Json -Compress")
RULE_GROUP = "Lichtsteuerung"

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


def _blocks_all(fw_profile: dict) -> bool:
    """„Alle eingehenden Verbindungen blocken, einschließlich der in der Liste zugelassenen Apps“ ist an."""
    enabled = fw_profile.get("Enabled")
    allow = fw_profile.get("AllowInboundRules")
    return enabled in (True, 1, "True") and allow in (False, 0, "False")


def evaluate(profiles: list[dict], rules: list[dict], fw_profiles: list[dict] | None = None) -> dict[str, Any]:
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
    fwp = {str(p.get("Name")): p for p in fw_profiles or []}
    for cat in cats:
        prof = fwp.get("Domain" if cat == "DomainAuthenticated" else cat)
        if prof and _blocks_all(prof):
            problems.append(f"In der Windows-Firewall ist für das Netz „{cat}“ „Alle eingehenden Verbindungen blocken“ "
                            "an. Dann helfen keine Freigaben. „Firewall reparieren“ schaltet das aus.")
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
        try:
            fw_profiles = _as_list(json.loads(run(PS_FWPROFILES) or "null"))
        except ValueError:
            fw_profiles = []
    except (OSError, subprocess.SubprocessError, ValueError) as e:
        return {"supported": True, "ok": None, "problems": [],
                "note": f"Firewall ließ sich nicht abfragen ({e.__class__.__name__}). Prüfen von Hand: Windows-Suche "
                        "„Eine App durch die Windows-Firewall zulassen“."}
    return evaluate(profiles, rules, fw_profiles)


# ---------- Reparieren (Windows, mit Adminabfrage) ----------

def _ps_str(s: str) -> str:
    return "'" + s.replace("'", "''") + "'"


def repair_script(progs: list[str], port: int, set_private: bool, public: bool, result_file: str) -> str:
    """PowerShell-Skript, das mit Adminrechten läuft. Schreibt das Ergebnis als JSON in result_file."""
    profiles = "Any" if public else "Private,Domain"
    names = ["Domain", "Private", "Public"] if public else ["Domain", "Private"]
    return f"""$ErrorActionPreference = 'Stop'
$log = New-Object System.Collections.Generic.List[string]
$ok = $true
$progs = @({", ".join(_ps_str(p) for p in progs)})
try {{
  # 1. Sperr-Regeln für das Python des Programms ausschalten (Sperren gewinnen sonst immer)
  $blocks = Get-NetFirewallApplicationFilter | Where-Object {{ $progs -contains $_.Program }} | Get-NetFirewallRule |
    Where-Object {{ $_.Direction -eq 'Inbound' -and $_.Action -eq 'Block' -and $_.Enabled -eq 'True' }}
  foreach ($r in $blocks) {{ Disable-NetFirewallRule -Name $r.Name; $log.Add('Sperr-Regel ausgeschaltet: ' + $r.DisplayName) }}
  # 2. Eigene Erlaubnis-Regeln neu anlegen: je Programmdatei und für den Port
  Get-NetFirewallRule -Group {_ps_str(RULE_GROUP)} -ErrorAction SilentlyContinue | Remove-NetFirewallRule
  foreach ($p in $progs) {{
    if (Test-Path -LiteralPath $p) {{
      New-NetFirewallRule -DisplayName 'Lichtsteuerung (Python)' -Group {_ps_str(RULE_GROUP)} -Direction Inbound `
        -Action Allow -Program $p -Profile {profiles} | Out-Null
      $log.Add('Erlaubt: ' + $p)
    }}
  }}
  New-NetFirewallRule -DisplayName 'Lichtsteuerung (Port {int(port)})' -Group {_ps_str(RULE_GROUP)} -Direction Inbound `
    -Action Allow -Protocol TCP -LocalPort {int(port)} -Profile {profiles} | Out-Null
  $log.Add('Erlaubt: TCP-Port {int(port)} ({profiles})')
  # 3. „Alle eingehenden Verbindungen blocken“ aus
  foreach ($n in @({", ".join(_ps_str(n) for n in names)})) {{
    $fp = Get-NetFirewallProfile -Name $n
    if ($fp.AllowInboundRules -eq 'False') {{
      Set-NetFirewallProfile -Name $n -AllowInboundRules True
      $log.Add('„Alle eingehenden Verbindungen blocken“ aus: ' + $n)
    }}
  }}
""" + ("""  # 4. WLAN von „Öffentlich“ auf „Privat“
  Get-NetConnectionProfile | Where-Object { $_.NetworkCategory -eq 'Public' } | ForEach-Object {
    Set-NetConnectionProfile -InterfaceIndex $_.InterfaceIndex -NetworkCategory Private
    $log.Add('Netz auf Privat gestellt: ' + $_.Name)
  }
""" if set_private else "") + f"""}} catch {{
  $ok = $false
  $log.Add('Fehler: ' + $_.Exception.Message)
}}
@{{ ok = $ok; steps = @($log) }} | ConvertTo-Json -Compress | Set-Content -LiteralPath {_ps_str(result_file)} -Encoding UTF8
"""


ELEVATE = ("try {{ Start-Process powershell -Verb RunAs -Wait -WindowStyle Hidden -ArgumentList "
           "'-NoProfile','-ExecutionPolicy','Bypass','-File',{file}; 'ok' }} catch {{ 'abgelehnt' }}")


def _run_elevated(script: str) -> dict[str, Any]:
    """Skript mit Adminrechten ausführen. Windows zeigt dafür am Rechner die Adminabfrage (UAC)."""
    tmp = Path(tempfile.mkdtemp(prefix="licht-fw-"))
    ps1, out = tmp / "reparieren.ps1", tmp / "ergebnis.json"
    ps1.write_text(script.replace("__RESULT__", str(out)), encoding="utf-8-sig")
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    r = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command",
                        ELEVATE.format(file=_ps_str('"' + str(ps1) + '"'))],
                       capture_output=True, text=True, timeout=180, creationflags=flags)
    if "abgelehnt" in r.stdout:
        raise PermissionError("Die Adminabfrage wurde abgelehnt oder ist abgelaufen.")
    try:
        return json.loads(out.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        raise RuntimeError("Das Reparatur-Skript hat kein Ergebnis geschrieben.") from None


def repair(port: int, set_private: bool = True, public: bool = False, exe: str | None = None,
           platform: str | None = None, elevated: Callable[[str], dict] | None = None,
           check: Callable[[], dict] | None = None) -> dict[str, Any]:
    if (platform or sys.platform) != "win32":
        return {"supported": False, "ok": True, "steps": [], "note": "Nur unter Windows nötig."}
    script = repair_script(programs(exe), port, set_private, public, "__RESULT__")
    try:
        res = (elevated or _run_elevated)(script)
    except PermissionError as e:
        return {"supported": True, "ok": False, "steps": [], "error": str(e)}
    except (OSError, subprocess.SubprocessError, RuntimeError) as e:
        return {"supported": True, "ok": False, "steps": [], "error": f"Reparatur ging nicht: {e}"}
    steps = res.get("steps") or []
    out = {"supported": True, "ok": bool(res.get("ok")), "steps": steps if isinstance(steps, list) else [steps]}
    out["after"] = (check or firewall)(**({} if check else {"exe": exe, "platform": platform}))
    if out["ok"] and out["after"].get("ok") is False:
        out["note"] = ("Die Windows-Firewall ist jetzt eingestellt, die Prüfung findet aber noch etwas. Läuft ein "
                       "Virenschutz mit eigener Firewall (z. B. Avast, Norton, Kaspersky)? Dort Python bzw. den Port "
                       "ebenfalls erlauben. Sonst: Router-Gastnetz oder „AP-Isolation“ trennt Handy und Rechner.")
    return out


def status(port: int, check_firewall: bool = False) -> dict[str, Any]:
    out: dict[str, Any] = {"url": live_url(port), "port": port, "seen": seen()}
    if check_firewall:
        out["firewall"] = firewall()
    return out
