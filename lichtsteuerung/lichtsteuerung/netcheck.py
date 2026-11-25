"""Funkstrecke messen: Wie lange braucht ein Paket zum Gerät?

Gemessen wird der Verbindungsaufbau zum Webserver des Geräts (TCP, Port 80). Die Antwort darauf
schickt der Netzwerkteil des ESP sofort, ohne dass WLED etwas rechnen muss. Das ist hin und zurück,
die Lichtdaten brauchen ungefähr die Hälfte. Läuft nebenbei der Lichtstrom, wird unter Last gemessen.

Was die Werte sagen:
- Gleichmäßig wenig (wenige ms): passt, den Rest gleicht der Licht-Vorlauf aus.
- Hoch und unregelmäßig (oft 50–150 ms): fast immer der WLAN-Schlafmodus des ESP.
- Meist gut, aber Ausreißer: Funkstörungen, schwaches Signal oder ein volles WLAN.
"""

from __future__ import annotations

import socket
import statistics
import time
from concurrent.futures import ThreadPoolExecutor
from typing import Any

# Bewertung der einfachen Strecke (Hälfte der Hin- und Rückfahrt) in ms
GOOD = (5.0, 12.0)      # Median, 90-%-Wert
OK = (15.0, 30.0)
LED_US_PER_PIXEL = 30   # WS2812B: 24 Bit × 1,25 µs
ESP_MS = 2.0            # WLED-Schleife bis zur Ausgabe, grob


def measure(host: str, port: int = 80, count: int = 20, interval: float = 0.05,
            timeout: float = 1.0) -> dict[str, Any]:
    rtts: list[float] = []
    lost = 0
    for i in range(count):
        t0 = time.perf_counter()
        try:
            with socket.create_connection((host, port), timeout=timeout):
                rtts.append((time.perf_counter() - t0) * 1000.0)
        except OSError:
            lost += 1
        if i + 1 < count:
            time.sleep(interval)
    return summarize(rtts, lost, count)


def summarize(rtts_ms: list[float], lost: int, count: int) -> dict[str, Any]:
    if not rtts_ms:
        return {"ok": False, "count": count, "lost": lost, "rating": "offline",
                "hint": "Keine Antwort. Gerät aus, falsche Adresse oder nicht im selben Netz?"}
    one = sorted(x / 2.0 for x in rtts_ms)
    median = statistics.median(one)
    p90 = one[round(0.9 * (len(one) - 1))]
    res = {"ok": True, "count": count, "lost": lost, "min_ms": round(one[0], 1),
           "median_ms": round(median, 1), "p90_ms": round(p90, 1), "max_ms": round(one[-1], 1)}
    if lost > count * 0.1 or median > OK[0] or p90 > OK[1]:
        rating = "schlecht"
    elif median > GOOD[0] or p90 > GOOD[1]:
        rating = "mittel"
    else:
        rating = "gut"
    res["rating"] = rating
    res["hint"] = _hint(median, p90, lost, count)
    return res


def _hint(median: float, p90: float, lost: int, count: int) -> str:
    if median > OK[0]:
        return ("Dauerhaft langsam: fast sicher der WLAN-Schlafmodus. „Einrichten“ schaltet ihn aus "
                "(Gerät startet dabei neu).")
    if lost > count * 0.1:
        return "Pakete gehen verloren: Signal schwach oder Funkstörungen."
    if p90 > GOOD[1]:
        return "Meist schnell, aber mit Ausreißern: Signal, Kanal oder volles WLAN prüfen."
    return ""


def measure_many(targets: dict[str, tuple[str, int]], **kw: Any) -> dict[str, dict[str, Any]]:
    """Alle Geräte gleichzeitig messen (dauert so lange wie eins, ca. 1 s)."""
    if not targets:
        return {}
    with ThreadPoolExecutor(max_workers=min(16, len(targets))) as pool:
        futures = {k: pool.submit(measure, host, port, **kw) for k, (host, port) in targets.items()}
        return {k: f.result() for k, f in futures.items()}


def suggest_lookahead_ms(results: dict[str, dict[str, Any]], pixels: dict[str, int]) -> int | None:
    """Startwert für den Licht-Vorlauf: langsamstes Gerät (Median) plus ESP und LED-Ausgabe bis zur Mitte.
    Feinabstimmung danach nach Gefühl, siehe README."""
    vals = [r["median_ms"] + ESP_MS + pixels.get(k, 0) * LED_US_PER_PIXEL / 2000.0
            for k, r in results.items() if r.get("ok")]
    if not vals:
        return None
    return max(1, round(max(vals)))
