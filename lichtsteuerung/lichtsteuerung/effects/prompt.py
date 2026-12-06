"""Prompt für „KI nach Wahl" per Copy & Paste.

Der Text enthält alles, was eine beliebige KI braucht: Format, Beispiele, Geräte im
Raum, den aktuellen Effekt und den Wunsch. Zurück kommt ein JSON-Effekt, den der
Editor tolerant prüft und erst in der Vorschau zeigt.
"""

from __future__ import annotations

import json

from ..models import Device, Settings
from .docs import reference_markdown
from .model import Effect, compact


def build_prompt(wish: str, current: Effect | None, examples: list[Effect],
                 devices: list[Device], settings: Settings) -> str:
    dev_lines = []
    for d in devices:
        t = settings.device_types.get(d.type).name if d.type in settings.device_types else "ohne Typ"
        dev_lines.append(f"- {d.id}: {t}, {d.pixel_count} Pixel, Form {d.geometry.shape}")
    ex = "\n\n".join(json.dumps(compact(e), ensure_ascii=False, indent=2) for e in examples)

    parts = [
        "Du erstellst einen Lichteffekt für eine LED-Lichtsteuerung (WLED-Geräte: LED-Röhren, Fackeln, "
        "Pflanzen mit Lichterketten). Der Effekt wird als JSON beschrieben.",
        "",
        "Regeln:",
        "- Antworte mit genau einem JSON-Objekt in einem ```json-Codeblock. Kurze Erklärung danach ist ok.",
        "- Nutze nur die unten beschriebenen Felder und Generatoren. Weggelassene Felder bekommen den Standardwert.",
        "- Farben als #rrggbb. Dunkle Farben ergeben dunkles Licht. Schwarz (#000000) ist aus.",
        "- Die Stimmung im Raum ist eher düster (Dungeon): lieber gezielte Akzente als Dauergeflacker.",
        "",
        "# Format",
        "",
        reference_markdown(settings.audio.bands),
        "# Beispiele",
        "",
        ex,
        "",
    ]
    if dev_lines:
        parts += ["# Geräte im Raum", "", *dev_lines, ""]
    if current is not None:
        parts += [
            "# Aktueller Effekt",
            "",
            "Ändere diesen Effekt entsprechend dem Wunsch. Behalte alles bei, was der Wunsch nicht betrifft.",
            "",
            "```json",
            json.dumps(compact(current), ensure_ascii=False, indent=2),
            "```",
            "",
        ]
    parts += ["# Wunsch", "", wish.strip() or "(bitte hier beschreiben, was der Effekt tun soll)"]
    return "\n".join(parts) + "\n"
