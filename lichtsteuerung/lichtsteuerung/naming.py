"""Gerätevorschläge aus der Suche, für eigene und fremde WLED-Geräte.

Eigene Geräte können ein Namensschema nutzen: <präfix>-<Ziffer><Nr>, z. B. adegan-101.
Die Ziffer verweist auf einen Gerätetyp (settings.json → device_types → digit).
Das Schema ist optional: Fremde oder geliehene Geräte werden genauso gefunden und
bekommen ihre Werte (Name, Pixelanzahl, Stromgrenze, Matrix-Größe) aus WLED selbst.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any

from .models import Device, Geometry, Settings


@dataclass(frozen=True)
class ParsedName:
    hostname: str  # normalisiert, z. B. "adegan-101"
    digit: int
    number: int


def normalize_hostname(name: str) -> str:
    """'Adegan-101.local.' → 'adegan-101'; Dienstnamen aus mDNS werden ebenfalls gekürzt."""
    n = name.strip().lower().rstrip(".")
    for suffix in ("._wled._tcp.local", "._http._tcp.local", ".local"):
        if n.endswith(suffix):
            n = n[: -len(suffix)]
    return n


def slugify(name: str) -> str:
    """'Bar links (Max)' → 'bar-links-max'"""
    s = name.strip().lower()
    for a, b in (("ä", "ae"), ("ö", "oe"), ("ü", "ue"), ("ß", "ss")):
        s = s.replace(a, b)
    s = re.sub(r"[^a-z0-9._-]+", "-", s).strip("-._")
    return s[:63]


def parse_hostname(name: str, prefix: str = "adegan") -> ParsedName | None:
    if not prefix:
        return None
    n = normalize_hostname(name)
    m = re.fullmatch(rf"{re.escape(prefix.lower())}-(\d)(\d{{2}})", n)
    if not m:
        return None
    return ParsedName(hostname=n, digit=int(m.group(1)), number=int(m.group(2)))


def parse_with_settings(name: str, settings: Settings) -> ParsedName | None:
    if not settings.naming.enabled:
        return None
    return parse_hostname(name, settings.naming.prefix)


def suggest_device(
    *, names: list[str], host: str, settings: Settings, info: dict[str, Any] | None = None,
    http_port: int = 80, ddp_port: int = 4048,
) -> Device:
    """Gerätevorschlag aus gefundenen Namen (mDNS, WLED-Name …) und /json/info."""
    info = info or {}
    leds = info.get("leds") if isinstance(info.get("leds"), dict) else {}
    wled_name = info.get("name") if isinstance(info.get("name"), str) else ""

    parsed = None
    for n in names:
        if n and (parsed := parse_with_settings(n, settings)):
            break
    type_key = settings.type_for_digit(parsed.digit) if parsed else None
    dtype = settings.device_types.get(type_key) if type_key else None

    # ID: Schema-Name > mDNS-Name > WLED-Name > IP
    if parsed:
        dev_id = parsed.hostname
    else:
        candidates = [normalize_hostname(n) for n in names if n] + [slugify(wled_name)]
        dev_id = next((c for c in candidates
                       if c and c != "wled" and re.fullmatch(r"[a-z0-9][a-z0-9._-]{0,62}", c)), None)
        dev_id = dev_id or "wled-" + host.replace(".", "-").replace(":", "-")

    count = leds.get("count") if isinstance(leds.get("count"), int) and leds["count"] > 0 else None
    pixels = count or (dtype.default_pixels if dtype else None) or 1

    if dtype and parsed:
        display = f"{dtype.name} {parsed.number:02d}"
    else:
        display = wled_name if wled_name and wled_name != "WLED" else ""

    # Fremdes Gerät: die Stromgrenze, die der Besitzer in WLED eingestellt hat, übernehmen
    limit = None
    maxpwr = leds.get("maxpwr")
    if dtype is None and isinstance(maxpwr, (int, float)) and maxpwr > 0:
        limit = round(maxpwr / 1000.0, 2)

    matrix = leds.get("matrix") if isinstance(leds.get("matrix"), dict) else None
    if dtype:
        geometry = Geometry(shape=dtype.shape, length_m=dtype.length_m)
    elif matrix and matrix.get("w") and matrix.get("h"):
        geometry = Geometry(shape="matrix", width=int(matrix["w"]), height=int(matrix["h"]))
    else:
        geometry = Geometry(shape="line" if pixels > 1 else "point")

    return Device(
        id=dev_id,
        name=display,
        host=host,
        http_port=http_port,
        ddp_port=ddp_port,
        pixel_count=pixels,
        type=type_key,
        current_limit_a=limit,
        geometry=geometry,
        mac=info.get("mac") or None,
    )
