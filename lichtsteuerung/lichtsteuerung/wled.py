"""WLED-JSON-API, nur im Hintergrund: Erkennung, Status, später Einrichtung und Fallback-Preset."""

from __future__ import annotations

import threading
from typing import Any

import requests

_local = threading.local()


def _session() -> requests.Session:
    # Eigene Session pro Thread. trust_env=False: Anfragen an Geräte im lokalen Netz
    # dürfen nie über einen Proxy aus HTTP(S)_PROXY laufen.
    s = getattr(_local, "session", None)
    if s is None:
        s = requests.Session()
        s.trust_env = False
        _local.session = s
    return s


class WledError(Exception):
    pass


def _url(host: str, port: int, path: str) -> str:
    h = f"[{host}]" if ":" in host else host
    return f"http://{h}:{port}{path}" if port != 80 else f"http://{h}{path}"


def get_json(host: str, path: str, port: int = 80, timeout: float = 1.5) -> dict[str, Any]:
    try:
        r = _session().get(_url(host, port, path), timeout=timeout)
        r.raise_for_status()
        data = r.json()
    except (requests.RequestException, ValueError) as e:
        raise WledError(str(e)) from e
    if not isinstance(data, dict):
        raise WledError("unerwartete Antwort")
    return data


def get_info(host: str, port: int = 80, timeout: float = 1.5) -> dict[str, Any]:
    """/json/info: Name, LED-Anzahl, Version, WLAN-Signal, Realtime-Empfang (live) …"""
    info = get_json(host, "/json/info", port, timeout)
    if "leds" not in info or "ver" not in info:
        raise WledError("kein WLED-Gerät")
    return info


def get_mdns_name(host: str, port: int = 80, timeout: float = 2.0) -> str | None:
    """mDNS-Name aus /json/cfg (id.mdns). Größere Antwort, daher nur bei der Suche."""
    try:
        cfg = get_json(host, "/json/cfg", port, timeout)
        name = cfg.get("id", {}).get("mdns")
        return name if isinstance(name, str) and name else None
    except WledError:
        return None


def leds_count(info: dict[str, Any]) -> int | None:
    n = info.get("leds", {}).get("count")
    return n if isinstance(n, int) and n > 0 else None


def post_json(host: str, path: str, data: dict[str, Any], port: int = 80, timeout: float = 4.0) -> Any:
    try:
        r = _session().post(_url(host, port, path), json=data, timeout=timeout)
        r.raise_for_status()
        return r.json() if r.content else None
    except (requests.RequestException, ValueError) as e:
        raise WledError(str(e)) from e


def get_presets(host: str, port: int = 80, timeout: float = 3.0) -> dict[str, Any]:
    """Inhalt von /presets.json (Preset-ID als Text → Preset)."""
    try:
        r = _session().get(_url(host, port, "/presets.json"), timeout=timeout)
        if r.status_code == 404:
            return {}
        r.raise_for_status()
        data = r.json()
        return data if isinstance(data, dict) else {}
    except (requests.RequestException, ValueError) as e:
        raise WledError(str(e)) from e
