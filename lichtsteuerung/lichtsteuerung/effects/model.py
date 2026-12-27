"""Effekt-Beschreibung als JSON: Grundlage für Editor, Speicherung und KI-Anbindung.

Ein Effekt ist ein Stapel von Ebenen. Jede Ebene hat einen Generator (Farbverlauf,
Welle, Lauflicht, Rauschen, Funkeln) mit eigenen Parametern und wird per Mischmodus
mit den Ebenen darunter verrechnet. Titel und Beschreibungen der Felder landen im
JSON-Schema. Daraus bauen Editor und KI-Prompt ihre Regler bzw. Erklärungen.
"""

from __future__ import annotations

from typing import Annotated, Literal, Union

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from ..timing import TIME_UNIT_LABELS, TimeUnit

SCHEMA_VERSION = 1

Color = Annotated[str, Field(pattern=r"^#[0-9a-fA-F]{6}$", json_schema_extra={"format": "color"})]
Palette = Annotated[list[Color], Field(min_length=1, max_length=8, json_schema_extra={"format": "palette"})]

Blend = Literal["normal", "add", "multiply", "mask"]
Direction = Literal["forward", "backward", "center_out", "center_in"]

SyncPeriod = Literal["free", "1/8", "1/4", "1/2", "1", "2", "4", "8", "16"]
SYNC_LABELS = {"free": "frei", "1/8": "½ Schlag", "1/4": "1 Schlag", "1/2": "½ Takt", "1": "1 Takt",
               "2": "2 Takte", "4": "4 Takte", "8": "8 Takte", "16": "16 Takte"}
SYNC_BARS = {"1/8": 0.125, "1/4": 0.25, "1/2": 0.5, "1": 1.0, "2": 2.0, "4": 4.0, "8": 8.0, "16": 16.0}

# Quellen: die Frequenzbänder aus den Audio-Einstellungen (ihre ID, z. B. "bass", "sub") und diese festen.
# Ein Band, das es nicht (mehr) gibt, liefert 0.
SOURCE_PATTERN = r"^[a-z][a-z0-9_]{0,15}$"
MOD_SOURCE_LABELS = {
    "volume": "Gesamtpegel",
    "synth": "Synth (Rolle)", "vocal": "Vocal (Rolle)", "hihat": "Hi-Hats (Rolle)",
    "beat": "Beat (Impuls)", "bar": "Taktanfang (Impuls)", "drop": "Drop (Impuls)",
    "kick_hit": "Kick (Impuls)", "snare_hit": "Snare (Impuls)",
    "hihat_on": "Hi-Hats setzen ein (Impuls)", "vocal_on": "Vocal setzt ein (Impuls)",
    "buildup": "Build-up (steigt an)",
    "sec_drop": "Drop läuft (Abschnitt)", "sec_buildup": "Build-up läuft (Abschnitt)",
    "sec_breakdown": "Breakdown läuft (Abschnitt)", "sec_quiet": "Ruhige Phase läuft (Abschnitt)",
    "sec_normal": "Normal läuft (Abschnitt)", "sec_silence": "Stille (Abschnitt)",
    "lfo": "LFO (Schwingung)", "random": "Zufall (weich)",
    "fader1": "Fader 1", "fader2": "Fader 2", "fader3": "Fader 3", "fader4": "Fader 4",
}
LfoShape = Literal["sine", "triangle", "saw", "square"]
LFO_LABELS = {"sine": "Sinus", "triangle": "Dreieck", "saw": "Sägezahn", "square": "Rechteck"}

BLEND_LABELS = {"normal": "Überdecken", "add": "Addieren", "multiply": "Multiplizieren", "mask": "Maskieren"}
DIRECTION_LABELS = {"forward": "Vorwärts", "backward": "Rückwärts",
                    "center_out": "Von der Mitte nach außen", "center_in": "Von außen zur Mitte"}


# Ein Effekt auf mehreren Geräten (siehe spread.py)
Spread = Literal["normal", "same", "mirror", "offset", "long"]
SPREAD_LABELS = {"normal": "Normal", "same": "Gleich", "mirror": "Gespiegelt", "offset": "Versetzt",
                 "long": "Ein langes"}
SPREAD_HINTS = {
    "normal": "Alle laufen im Gleichschritt. Zufälliges wie Feuer, Rauschen oder Funkeln sieht auf jedem Gerät anders aus.",
    "same": "Alle zeigen genau dasselbe Bild, auch bei Feuer, Rauschen und Funkeln.",
    "mirror": "Alle zeigen dasselbe Bild, jedes zweite Gerät andersherum.",
    "offset": "Jedes Gerät ist an einer anderen Stelle im Ablauf. Der Takt und alles, was direkt auf die Musik "
              "reagiert, bleibt überall gleichzeitig.",
    "long": "Der Effekt läuft hintereinander über alle Geräte im Ziel, als wären sie eins.",
}


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


RELEASE_MAX = 11   # kleiner Bereich = feinerer Regler im Sub-Sekunden-Bereich (Wunsch Jan)


class Modulation(_Strict):
    """Koppelt einen Zahlen-Parameter an eine Quelle: Audio, Beat, LFO, Zufall oder Fader."""

    param: str = Field(title="Parameter", description="Name eines Zahlen-Feldes der Ebene, z. B. opacity oder speed")
    source: str = Field(title="Quelle", pattern=SOURCE_PATTERN,
                        description="ID eines Frequenzbands aus den Audio-Einstellungen (z. B. bass) "
                                    "oder eine feste Quelle",
                        json_schema_extra={"labels": MOD_SOURCE_LABELS, "bands": True})
    amount: float = Field(0.5, ge=-1, le=1, title="Stärke",
                          description="Anteil des Wertebereichs, um den die Quelle den Wert anhebt "
                                      "(negativ = absenken)", json_schema_extra={"step": 0.01})
    invert: bool = Field(False, title="Umkehren",
                         description="Quelle umdrehen (1 − Wert): z. B. „Drop läuft“ umgekehrt = immer, wenn kein Drop ist")
    attack: float = Field(0.01, ge=0, le=16, title="Anstieg", description="In der Einheit attack_unit",
                          json_schema_extra={"step": 0.01})
    attack_unit: TimeUnit = Field("s", title="Einheit Anstieg", description="Sekunden, Beats oder Takte",
                                  json_schema_extra={"labels": TIME_UNIT_LABELS})
    release: float = Field(0.3, ge=0, le=RELEASE_MAX, title="Abklingen", description="In der Einheit release_unit",
                           json_schema_extra={"step": 0.01})
    release_unit: TimeUnit = Field("s", title="Einheit Abklingen", description="Sekunden, Beats oder Takte",
                                   json_schema_extra={"labels": TIME_UNIT_LABELS})

    @field_validator("release", mode="before")
    @classmethod
    def _cap_release(cls, v):
        """Ältere Effekt-Dateien durften bis 32: auf das neue Maximum kürzen statt die Datei abzulehnen."""
        return min(v, RELEASE_MAX) if isinstance(v, (int, float)) and not isinstance(v, bool) else v
    rate: float = Field(0.5, ge=0.01, le=20, title="Rate (Hz)", description="Nur LFO/Zufall, wenn nicht im Takt",
                        json_schema_extra={"step": 0.01})
    sync: SyncPeriod = Field("free", title="Im Takt",
                             description="Nur LFO/Zufall: eine Periode pro Takt-Länge statt Rate",
                             json_schema_extra={"labels": SYNC_LABELS})
    shape: LfoShape = Field("sine", title="Form", description="Nur LFO", json_schema_extra={"labels": LFO_LABELS})


def _numeric_fields(model: type[BaseModel]) -> set[str]:
    return {k for k, f in model.model_fields.items() if f.annotation in (float, int)}


class LayerBase(_Strict):
    enabled: bool = Field(True, title="Aktiv")
    blend: Blend = Field(
        "normal", title="Mischmodus",
        description="Wie die Ebene mit den Ebenen darunter verrechnet wird. normal = überdecken "
                    "(dunkle/transparente Stellen lassen durch), add = Licht addieren, "
                    "multiply = einfärben/abdunkeln, mask = nur dort sichtbar lassen, wo diese Ebene hell ist",
        json_schema_extra={"labels": BLEND_LABELS},
    )
    opacity: float = Field(1.0, ge=0, le=1, title="Deckkraft", json_schema_extra={"step": 0.01})
    direction: Direction = Field(
        "forward", title="Richtung",
        description="Laufrichtung bzw. Ausrichtung entlang des Geräts. center_out/center_in spiegeln an der Mitte",
        json_schema_extra={"labels": DIRECTION_LABELS},
    )
    sync: SyncPeriod = Field(
        "free", title="Takt-Sync",
        description="frei = Tempo in Hertz bzw. pro Sekunde. Sonst ein Durchlauf pro Takt-Länge, "
                    "ausgerichtet am Beat (Vorzeichen von speed bestimmt die Richtung, 0 = Stillstand)",
        json_schema_extra={"labels": SYNC_LABELS},
    )
    mods: list[Modulation] = Field(default_factory=list, max_length=8, title="Modulationen")

    @model_validator(mode="after")
    def _check_mods(self):
        allowed = _numeric_fields(type(self))
        for m in self.mods:
            if m.param not in allowed:
                raise ValueError(f"Modulation: Parameter '{m.param}' gibt es nicht oder ist keine Zahl "
                                 f"(möglich: {', '.join(sorted(allowed))})")
        return self


# Richtung wechseln auf Schläge (Lauflichter): Quelle wie bei Modulationen, aber nur Impulse und Pegel
FLIP_PULSES = ("kick_hit", "snare_hit", "beat", "bar", "drop", "hihat_on", "vocal_on")
FLIP_LABELS = {"off": "aus", "kick_hit": "Kick", "snare_hit": "Snare", "beat": "jeder Beat", "bar": "Taktanfang",
               "drop": "Drop", "hihat_on": "Hi-Hats setzen ein", "vocal_on": "Vocal setzt ein",
               "volume": "Gesamtpegel", "synth": "Synth (Rolle)", "vocal": "Vocal (Rolle)", "hihat": "Hi-Hats (Rolle)",
               "fader1": "Fader 1", "fader2": "Fader 2", "fader3": "Fader 3", "fader4": "Fader 4"}


class FlipFields(_Strict):
    """Lauflichter drehen auf Schläge die Richtung um und beim nächsten Schlag wieder zurück."""

    flip_on: str = Field("off", pattern=SOURCE_PATTERN, title="Richtung wechseln bei",
                         description="off = nie. Ein Impuls (kick_hit, snare_hit, beat …) oder ein Pegel "
                                     "(Band-ID wie bass, volume, Rolle, Fader), der die Schwelle überschreitet",
                         json_schema_extra={"labels": FLIP_LABELS, "order": list(FLIP_LABELS), "bands": True,
                                            "pulses": list(FLIP_PULSES)})
    flip_level: float = Field(0.6, ge=0, le=1, title="Schwelle",
                              description="Nur bei Pegeln: so laut muss der Schlag werden, damit er zählt. "
                                          "Impulse (Kick, Snare …) zählen immer", json_schema_extra={"step": 0.01})
    flip_chance: float = Field(1.0, ge=0, le=1, title="Wahrscheinlichkeit",
                               description="Anteil der Schläge, die wirklich umdrehen. Unter 1 = mal kurze, "
                                           "mal lange Strecken", json_schema_extra={"step": 0.05})
    flip_min: float = Field(1.0, ge=0, le=16, title="Mindestabstand (Beats)",
                            description="So lange läuft das Licht nach einem Wechsel mindestens, "
                                        "bevor ein Schlag es wieder umdreht", json_schema_extra={"step": 0.25})
    flip_max: float = Field(0.0, ge=0, le=32, title="Zurück nach (Beats)",
                            description="0 = läuft umgekehrt bis zum nächsten Schlag. Sonst kehrt es nach einer "
                                        "zufälligen Zeit zwischen Mindestabstand und diesem Wert von selbst um",
                            json_schema_extra={"step": 0.25})

    @field_validator("flip_on")
    @classmethod
    def _flip_source(cls, v):
        if v in ("lfo", "random", "buildup") or v.startswith("sec_"):
            raise ValueError(f"Richtung wechseln bei: '{v}' geht nicht, nur Impulse (z. B. kick_hit) oder Pegel (z. B. bass)")
        return v


FLIP_FIELDS = tuple(FlipFields.model_fields)


class GradientLayer(LayerBase):
    """Farbverlauf: Farben über das Gerät verteilt, optional wandernd. Eine Farbe = einfarbig."""

    generator: Literal["gradient"] = "gradient"
    colors: Palette = Field(["#ff3000", "#400000"], title="Farben")
    repeat: float = Field(1.0, ge=0.1, le=10, title="Wiederholungen",
                          description="Wie oft der Verlauf über die Gerätelänge läuft",
                          json_schema_extra={"step": 0.1})
    offset: float = Field(0.0, ge=0, le=1, title="Position", description="Verschiebung des Verlaufs",
                          json_schema_extra={"step": 0.01})
    speed: float = Field(0.0, ge=-2, le=2, title="Tempo",
                         description="Wanderung in Gerätelängen pro Sekunde, 0 = steht still",
                         json_schema_extra={"step": 0.01})
    wrap: bool = Field(False, title="Nahtlos",
                       description="true = letzte Farbe geht in die erste über (z. B. Regenbogen). "
                                   "false = Verlauf läuft hin und zurück")


class WaveLayer(LayerBase):
    """Welle: helle und dunkle Bereiche wandern über das Gerät. Wellen = 0 ergibt Atmen."""

    generator: Literal["wave"] = "wave"
    color: Color = Field("#ff2000", title="Farbe")
    waves: float = Field(1.0, ge=0, le=20, title="Wellen pro Gerät",
                         description="0 = ganzes Gerät pulsiert gleichzeitig (Atmen)",
                         json_schema_extra={"step": 0.1})
    speed: float = Field(0.5, ge=-10, le=10, title="Tempo", description="Wellen pro Sekunde",
                         json_schema_extra={"step": 0.01})
    width: float = Field(0.5, ge=0.05, le=0.95, title="Breite",
                         description="Anteil jeder Welle, der leuchtet", json_schema_extra={"step": 0.01})
    softness: float = Field(1.0, ge=0, le=1, title="Weichheit",
                            description="1 = weiche Sinuswelle, 0 = harte Balken", json_schema_extra={"step": 0.01})
    min: float = Field(0.0, ge=0, le=1, title="Grundhelligkeit",
                       description="Helligkeit in den dunklen Bereichen", json_schema_extra={"step": 0.01})


class ChaseLayer(FlipFields, LayerBase):
    """Lauflicht/Komet: ein oder mehrere Lichter mit auslaufendem Schweif."""

    generator: Literal["chase"] = "chase"
    color: Color = Field("#ff2000", title="Farbe")
    count: int = Field(1, ge=1, le=20, title="Anzahl", description="Lichter gleichzeitig auf dem Gerät")
    length: float = Field(0.15, ge=0.01, le=1, title="Länge", description="Länge eines Lichts in Gerätelängen",
                          json_schema_extra={"step": 0.01})
    tail: float = Field(0.7, ge=0, le=1, title="Schweif", description="Anteil der Länge, der weich ausläuft",
                        json_schema_extra={"step": 0.01})
    speed: float = Field(0.5, ge=-10, le=10, title="Tempo", description="Durchläufe pro Sekunde",
                         json_schema_extra={"step": 0.01})
    bounce: bool = Field(False, title="Pendeln", description="Hin und her statt im Kreis")


class NoiseLayer(LayerBase):
    """Rauschen: fließende, zufällige Strukturen, z. B. Feuer, Glut, Nebel, Wasser."""

    generator: Literal["noise"] = "noise"
    colors: Palette = Field(["#000000", "#5a0a00", "#ff4000", "#ffb000"], title="Farben",
                            description="Von dunkel (wenig Rauschen) nach hell (viel Rauschen)")
    scale: float = Field(4.0, ge=0.2, le=50, title="Körnung", description="Strukturen pro Gerät",
                         json_schema_extra={"step": 0.1})
    speed: float = Field(0.5, ge=0, le=10, title="Tempo", description="Wie schnell sich das Muster verändert",
                         json_schema_extra={"step": 0.01})
    flow: float = Field(0.0, ge=-5, le=5, title="Strömung",
                        description="Bewegung entlang des Geräts in Gerätelängen pro Sekunde, z. B. aufsteigende Flammen",
                        json_schema_extra={"step": 0.01})
    contrast: float = Field(1.0, ge=0.2, le=4, title="Kontrast",
                            description="über 1 = mehr dunkle Bereiche, helle Stellen seltener",
                            json_schema_extra={"step": 0.05})


class TwinkleLayer(LayerBase):
    """Funkeln: einzelne Pixel blitzen zufällig auf und verglimmen."""

    generator: Literal["twinkle"] = "twinkle"
    colors: Palette = Field(["#ffffff"], title="Farben", description="Jedes Funkeln nimmt zufällig eine davon")
    density: float = Field(0.1, ge=0, le=1, title="Dichte", description="Anteil der Pixel, die funkeln",
                           json_schema_extra={"step": 0.01})
    speed: float = Field(1.0, ge=0.05, le=10, title="Tempo", description="Funkel-Durchgänge pro Sekunde",
                         json_schema_extra={"step": 0.05})
    sharpness: float = Field(2.0, ge=0.5, le=8, title="Schärfe", description="höher = kürzeres Aufblitzen",
                             json_schema_extra={"step": 0.1})


# ---------- Nachbauten beliebter WLED-Effekte ----------


class FireLayer(LayerBase):
    """Feuer (WLED „Fire 2012“): Hitze steigt vom Anfang des Geräts auf, kühlt ab, Funken zünden nach."""

    generator: Literal["fire"] = "fire"
    colors: Palette = Field(["#000000", "#ff0000", "#ffa000", "#ffffc0"], title="Farben",
                            description="Von kalt nach heiß")
    cooling: float = Field(0.5, ge=0, le=1, title="Abkühlung", description="hoch = kurze Flammen",
                           json_schema_extra={"step": 0.01})
    sparking: float = Field(0.5, ge=0, le=1, title="Funken", description="hoch = lebhaftes Feuer",
                            json_schema_extra={"step": 0.01})
    speed: float = Field(1.0, ge=0.1, le=4, title="Tempo", json_schema_extra={"step": 0.05})


class CandleLayer(LayerBase):
    """Kerze (WLED „Candle“): ruhiges Flackern, wahlweise jedes Pixel einzeln."""

    generator: Literal["candle"] = "candle"
    color: Color = Field("#ff8a20", title="Farbe")
    intensity: float = Field(0.5, ge=0, le=1, title="Flackerstärke", json_schema_extra={"step": 0.01})
    speed: float = Field(1.0, ge=0.05, le=10, title="Tempo", json_schema_extra={"step": 0.05})
    multi: bool = Field(False, title="Jedes Pixel einzeln", description="false = ganzes Gerät flackert gemeinsam")


class TheaterLayer(FlipFields, LayerBase):
    """Theater-Lauflicht (WLED „Theater“): jedes n-te Pixel leuchtet, das Muster rückt schrittweise weiter."""

    generator: Literal["theater"] = "theater"
    color: Color = Field("#ff3000", title="Farbe")
    spacing: int = Field(3, ge=2, le=20, title="Abstand (Pixel)")
    width: int = Field(1, ge=1, le=19, title="Breite (Pixel)")
    speed: float = Field(10.0, ge=0, le=60, title="Tempo", description="Schritte pro Sekunde",
                         json_schema_extra={"step": 0.5})


class MeteorLayer(FlipFields, LayerBase):
    """Meteor (WLED „Meteor“): heller Kopf, der Schweif verglimmt zufällig ungleichmäßig."""

    generator: Literal["meteor"] = "meteor"
    color: Color = Field("#ffd0a0", title="Farbe")
    size: float = Field(0.05, ge=0.01, le=0.5, title="Kopfgröße", description="Anteil der Gerätelänge",
                        json_schema_extra={"step": 0.01})
    decay: float = Field(0.15, ge=0.01, le=1, title="Verglimmen", description="hoch = kurzer Schweif",
                         json_schema_extra={"step": 0.01})
    speed: float = Field(0.5, ge=0.05, le=5, title="Tempo", description="Durchläufe pro Sekunde",
                         json_schema_extra={"step": 0.05})


class LightningLayer(LayerBase):
    """Gewitter (WLED „Lightning“): unregelmäßige Folgen kurzer Blitze, an zufälliger Stelle."""

    generator: Literal["lightning"] = "lightning"
    color: Color = Field("#e8f0ff", title="Farbe")
    frequency: float = Field(0.3, ge=0, le=5, title="Häufigkeit", description="Blitzfolgen pro Sekunde (Mittel)",
                             json_schema_extra={"step": 0.05})
    full: bool = Field(False, title="Ganzes Gerät", description="false = Blitz trifft einen zufälligen Abschnitt")


class StrobeLayer(LayerBase):
    """Stroboskop: kurze Blitze, wahlweise als Streifen. Ein Streifen über das ganze Gerät = klassischer Strobo."""

    generator: Literal["strobe"] = "strobe"
    colors: Palette = Field(["#ffffff"], title="Farben", description="Jeder Blitz nimmt die nächste Farbe")
    speed: float = Field(10.0, ge=0.1, le=30, title="Tempo",
                         description="Blitze pro Sekunde. Im Takt: Blitze pro Takt-Länge (gerundet)",
                         json_schema_extra={"step": 0.1})
    duration: float = Field(0.03, ge=0.005, le=0.5, title="Blitzdauer (s)",
                            description="Wie lange ein Blitz leuchtet, höchstens die halbe Pause. "
                                        "Mindestens ein Bild, auch wenn kürzer",
                            json_schema_extra={"step": 0.005})
    count: int = Field(1, ge=1, le=20, title="Anzahl Streifen")
    width: float = Field(1.0, ge=0.01, le=1, title="Streifenbreite", description="Anteil der Gerätelänge, 1 = ganzes Gerät",
                         json_schema_extra={"step": 0.01})
    blur: float = Field(0.0, ge=0, le=1, title="Unschärfe", description="0 = harte Kanten, 1 = Streifen läuft ganz weich aus",
                        json_schema_extra={"step": 0.01})
    random: bool = Field(True, title="Zufällige Stelle",
                         description="Streifen springen bei jedem Blitz woandershin, aus = gleichmäßig verteilt")


class FormulaLayer(FlipFields, LayerBase):
    """Formel: Farbe und Helligkeit jedes Pixels als Rechenausdruck, z. B. Wellen, Muster, Pegelbalken.
    Die Farbe ist eine Stelle im Farbverlauf (0..1), die Helligkeit 0..1. Rechnet pro Gerät."""

    generator: Literal["formula"] = "formula"
    colors: Palette = Field(["#ff2000", "#ffa000", "#400000"], title="Farben",
                            description="Farbverlauf, aus dem die Formel „Farbe“ wählt")
    color: str = Field("x + t", min_length=1, max_length=400, title="Farbe (Formel)",
                       description="Stelle im Farbverlauf 0..1 (läuft rundherum), z. B. x + t",
                       json_schema_extra={"format": "formula"})
    bright: str = Field("wave(x * 3 - t)", min_length=1, max_length=400, title="Helligkeit (Formel)",
                        description="0 = aus (durchsichtig), 1 = voll, z. B. wave(x * 3 - t) * bass",
                        json_schema_extra={"format": "formula"})
    speed: float = Field(0.5, ge=-10, le=10, title="Tempo",
                         description="Wie schnell t läuft (pro Sekunde). Im Takt: ein Durchlauf von t pro Takt-Länge",
                         json_schema_extra={"step": 0.01})
    a: float = Field(0.5, ge=0, le=1, title="Regler A", description="Frei für die Formel (Variable a), modulierbar",
                     json_schema_extra={"step": 0.01})
    b: float = Field(0.5, ge=0, le=1, title="Regler B", description="Frei für die Formel (Variable b), modulierbar",
                     json_schema_extra={"step": 0.01})

    @field_validator("color", "bright")
    @classmethod
    def _check_formula(cls, v: str) -> str:
        from .formula import FormulaError, try_eval
        try:
            try_eval(v)
        except FormulaError as e:
            raise ValueError(str(e)) from None
        return v.strip()


# ---------- Neue Ebenen-Arten (12.12.): Ideen aus WLED, LedFx, Resolume, Chromatik, eigener Code ----------

TRIGGER_LABELS = {"time": "Zeit (Rate)", "beat": "jeder Beat", "bar": "jeder Takt", "drop": "jeder Drop",
                  "kick_hit": "jede Kick", "snare_hit": "jede Snare"}
Trigger = Literal["time", "beat", "bar", "drop", "kick_hit", "snare_hit"]
ORIGIN_LABELS = {"random": "zufällig", "center": "Mitte", "start": "Anfang", "end": "Ende"}
Origin = Literal["random", "center", "start", "end"]


class PlasmaLayer(LayerBase):
    """Plasma: weich fließende Farbfelder aus überlagerten Wellen (wie WLED „Plasma“, Lavalampe)."""

    generator: Literal["plasma"] = "plasma"
    colors: Palette = Field(["#200040", "#a00060", "#ff5000", "#200040"], title="Farben",
                            description="Läuft rundherum, letzte Farbe geht in die erste über")
    scale: float = Field(2.0, ge=0.2, le=12, title="Größe", description="Farbfelder pro Gerät",
                         json_schema_extra={"step": 0.1})
    speed: float = Field(0.2, ge=-5, le=5, title="Tempo", json_schema_extra={"step": 0.01})
    contrast: float = Field(0.4, ge=0, le=1, title="Kontrast",
                            description="0 = nur Farben, 1 = dunkle Täler zwischen den Feldern",
                            json_schema_extra={"step": 0.01})


class ScannerLayer(FlipFields, LayerBase):
    """Scanner: ein Licht gleitet hin und her und zieht einen Schweif (Larson-Scanner, WLED „Scanner“)."""

    generator: Literal["scanner"] = "scanner"
    color: Color = Field("#ff1000", title="Farbe")
    width: float = Field(0.08, ge=0.01, le=0.5, title="Breite", description="Größe des Lichts in Gerätelängen",
                         json_schema_extra={"step": 0.01})
    tail: float = Field(0.5, ge=0, le=1, title="Schweif", description="0 = kein Schweif, 1 = langer Schweif",
                        json_schema_extra={"step": 0.01})
    speed: float = Field(0.5, ge=-5, le=5, title="Tempo", description="Durchgänge (hin und zurück) pro Sekunde",
                         json_schema_extra={"step": 0.01})
    count: int = Field(1, ge=1, le=4, title="Anzahl", description="Mehrere Scanner, versetzt")


class RippleLayer(LayerBase):
    """Pulsringe: Ringe breiten sich von einem Punkt aus und verblassen, auf Wunsch bei jedem Beat oder Drop."""

    generator: Literal["ripple"] = "ripple"
    colors: Palette = Field(["#ffffff", "#5b9cff"], title="Farben", description="Jeder Ring nimmt die nächste Farbe")
    trigger: Trigger = Field("beat", title="Auslöser", description="Wann ein neuer Ring startet",
                             json_schema_extra={"labels": TRIGGER_LABELS})
    rate: float = Field(1.0, ge=0.05, le=10, title="Rate", description="Ringe pro Sekunde, nur bei Auslöser Zeit",
                        json_schema_extra={"step": 0.05})
    origin: Origin = Field("random", title="Ursprung", json_schema_extra={"labels": ORIGIN_LABELS})
    speed: float = Field(1.0, ge=0.05, le=8, title="Tempo", description="Ausbreitung in Gerätelängen pro Sekunde",
                         json_schema_extra={"step": 0.05})
    width: float = Field(0.06, ge=0.01, le=0.5, title="Ringbreite", json_schema_extra={"step": 0.01})
    life: float = Field(0.8, ge=0.1, le=5, title="Lebensdauer (s)", json_schema_extra={"step": 0.05})


class JuggleLayer(FlipFields, LayerBase):
    """Pendel: mehrere farbige Punkte schwingen unterschiedlich schnell hin und her (WLED „Juggle“, „Sinelon“)."""

    generator: Literal["juggle"] = "juggle"
    colors: Palette = Field(["#ff2000", "#ff8000", "#5b9cff"], title="Farben", description="Verteilt auf die Punkte")
    count: int = Field(4, ge=1, le=8, title="Anzahl")
    size: float = Field(0.04, ge=0.005, le=0.3, title="Größe", json_schema_extra={"step": 0.005})
    spread: float = Field(0.25, ge=0, le=1, title="Versatz", description="Wie verschieden schnell die Punkte schwingen",
                          json_schema_extra={"step": 0.01})
    tail: float = Field(0.4, ge=0, le=1, title="Schweif", json_schema_extra={"step": 0.01})
    speed: float = Field(0.3, ge=-5, le=5, title="Tempo", description="Schwingungen pro Sekunde",
                         json_schema_extra={"step": 0.01})


class AuroraLayer(LayerBase):
    """Polarlicht: langsam wandernde, weiche Lichtvorhänge mit wechselnden Farben (WLED „Aurora“)."""

    generator: Literal["aurora"] = "aurora"
    colors: Palette = Field(["#00ff80", "#00a0ff", "#8000ff"], title="Farben")
    scale: float = Field(2.0, ge=0.3, le=10, title="Größe", description="Vorhänge pro Gerät",
                         json_schema_extra={"step": 0.1})
    speed: float = Field(0.15, ge=0, le=3, title="Tempo", json_schema_extra={"step": 0.01})
    drift: float = Field(0.05, ge=-1, le=1, title="Wandern", description="Bewegung entlang des Geräts pro Sekunde",
                         json_schema_extra={"step": 0.01})
    softness: float = Field(0.6, ge=0, le=1, title="Weichheit", description="0 = scharfe Kanten, 1 = ganz weich",
                            json_schema_extra={"step": 0.01})


class DripLayer(LayerBase):
    """Tropfen: Tropfen lösen sich am Anfang, fallen beschleunigt und glimmen am Ende kurz auf (WLED „Drip“)."""

    generator: Literal["drip"] = "drip"
    color: Color = Field("#40a0ff", title="Farbe")
    rate: float = Field(0.8, ge=0.05, le=10, title="Rate", description="Tropfen pro Sekunde",
                        json_schema_extra={"step": 0.05})
    speed: float = Field(1.0, ge=0.1, le=5, title="Fallgeschwindigkeit", json_schema_extra={"step": 0.05})
    size: float = Field(0.03, ge=0.005, le=0.2, title="Größe", json_schema_extra={"step": 0.005})
    splash: float = Field(0.5, ge=0, le=1, title="Aufprall", description="Wie stark es am Ende aufleuchtet",
                          json_schema_extra={"step": 0.01})


class GlitchLayer(LayerBase):
    """Glitch: digitale Blöcke springen zufällig an und aus, wie ein gestörtes Signal (Neurofunk, Resolume-Stil)."""

    generator: Literal["glitch"] = "glitch"
    colors: Palette = Field(["#ffffff", "#ff0040", "#00e0ff"], title="Farben")
    density: float = Field(0.25, ge=0, le=1, title="Dichte", description="Anteil der Blöcke, die leuchten",
                           json_schema_extra={"step": 0.01})
    blocks: int = Field(12, ge=2, le=64, title="Blöcke", description="Blöcke pro Gerät")
    jitter: float = Field(0.5, ge=0, le=1, title="Zerhacken", description="Wie unregelmäßig die Blöcke sind",
                          json_schema_extra={"step": 0.01})
    speed: float = Field(8.0, ge=0, le=40, title="Tempo", description="Wechsel pro Sekunde. Im Takt: pro Takt-Länge",
                         json_schema_extra={"step": 0.5})


class SparksLayer(LayerBase):
    """Funkenflug: Funken schießen vom Anfang hoch, werden langsamer, fallen zurück und verglühen (Fontäne)."""

    generator: Literal["sparks"] = "sparks"
    colors: Palette = Field(["#ffffff", "#ffc040", "#ff4000"], title="Farben", description="Von jung nach alt")
    rate: float = Field(6.0, ge=0.1, le=40, title="Rate", description="Funken pro Sekunde",
                        json_schema_extra={"step": 0.1})
    height: float = Field(0.7, ge=0.05, le=1, title="Höhe", description="Wie hoch die Funken höchstens fliegen",
                          json_schema_extra={"step": 0.01})
    speed: float = Field(1.0, ge=0.1, le=5, title="Tempo", json_schema_extra={"step": 0.05})
    size: float = Field(0.015, ge=0.003, le=0.1, title="Größe", json_schema_extra={"step": 0.001})


LAYER_TYPES: dict[str, type[LayerBase]] = {
    "gradient": GradientLayer,
    "wave": WaveLayer,
    "chase": ChaseLayer,
    "noise": NoiseLayer,
    "twinkle": TwinkleLayer,
    "fire": FireLayer,
    "candle": CandleLayer,
    "theater": TheaterLayer,
    "meteor": MeteorLayer,
    "lightning": LightningLayer,
    "strobe": StrobeLayer,
    "formula": FormulaLayer,
    "plasma": PlasmaLayer,
    "scanner": ScannerLayer,
    "ripple": RippleLayer,
    "juggle": JuggleLayer,
    "aurora": AuroraLayer,
    "drip": DripLayer,
    "glitch": GlitchLayer,
    "sparks": SparksLayer,
}

GENERATOR_LABELS = {"gradient": "Farbverlauf", "wave": "Welle", "chase": "Lauflicht",
                    "noise": "Rauschen (Feuer/Nebel)", "twinkle": "Funkeln",
                    "fire": "Feuer (WLED)", "candle": "Kerze (WLED)", "theater": "Theater (WLED)",
                    "meteor": "Meteor (WLED)", "lightning": "Gewitter (WLED)", "strobe": "Strobo",
                    "formula": "Formel", "plasma": "Plasma", "scanner": "Scanner", "ripple": "Pulsringe",
                    "juggle": "Pendel", "aurora": "Polarlicht", "drip": "Tropfen", "glitch": "Glitch",
                    "sparks": "Funkenflug"}

Layer = Annotated[
    Union[GradientLayer, WaveLayer, ChaseLayer, NoiseLayer, TwinkleLayer,
          FireLayer, CandleLayer, TheaterLayer, MeteorLayer, LightningLayer, StrobeLayer, FormulaLayer,
          PlasmaLayer, ScannerLayer, RippleLayer, JuggleLayer, AuroraLayer, DripLayer, GlitchLayer, SparksLayer],
    Field(discriminator="generator"),
]


class Effect(_Strict):
    version: int = Field(SCHEMA_VERSION, title="Schema-Version")
    name: str = Field(min_length=1, max_length=60, title="Name")
    description: str = Field("", max_length=500, title="Beschreibung")
    tags: list[str] = Field(default_factory=list, max_length=12, title="Schlagwörter",
                            description="Kategorien zum Filtern in der Bibliothek, z. B. Drop, ruhig, rot")
    brightness: float = Field(1.0, ge=0, le=1, title="Helligkeit", description="Gesamthelligkeit des Effekts",
                              json_schema_extra={"step": 0.01})
    speed: float = Field(1.0, ge=0, le=5, title="Tempo-Faktor",
                         description="Multipliziert das Tempo aller Ebenen", json_schema_extra={"step": 0.01})
    spread: Spread = Field("normal", title="Mehrere Geräte",
                           description="Wie sich der Effekt auf mehrere Geräte verteilt. normal = im Gleichschritt, "
                                       "Zufall je Gerät anders; same = exakt dasselbe Bild; mirror = jedes zweite Gerät "
                                       "andersherum; offset = jedes Gerät an einer anderen Stelle im Ablauf; "
                                       "long = alle hintereinander wie ein langes Gerät",
                           json_schema_extra={"labels": SPREAD_LABELS, "order": list(SPREAD_LABELS),
                                              "hints": SPREAD_HINTS})
    offset: float = Field(0.38, ge=0.02, le=1, title="Versatz",
                          description="Nur bei spread = offset: Abstand von Gerät zu Gerät als Anteil eines Durchlaufs. "
                                      "Klein = der Effekt wandert von Gerät zu Gerät, 0.38 = alle deutlich verschieden, "
                                      "0.5 = immer zwei im Wechsel. Ebenen im Takt rasten auf Beats ein",
                          json_schema_extra={"step": 0.01})
    layers: list[Layer] = Field(default_factory=list, max_length=8, title="Ebenen",
                                description="Unterste Ebene zuerst. Leere Liste = schwarz")
    mods: list[Modulation] = Field(default_factory=list, max_length=8, title="Modulationen",
                                   description="Für brightness oder speed des ganzen Effekts")

    @field_validator("tags", mode="before")
    @classmethod
    def _clean_tags(cls, v):
        """Leerzeichen weg, leere und doppelte (Groß/klein egal) raus."""
        if not isinstance(v, list):
            return v
        out, seen = [], set()
        for t in v:
            t = " ".join(t.split()) if isinstance(t, str) else t
            if isinstance(t, str) and (not t or t.lower() in seen):
                continue
            if isinstance(t, str):
                if len(t) > 24:
                    raise ValueError(f"Schlagwort „{t[:24]}…“ ist zu lang (höchstens 24 Zeichen)")
                seen.add(t.lower())
            out.append(t)
        return out

    @model_validator(mode="after")
    def _check_mods(self):
        for m in self.mods:
            if m.param not in ("brightness", "speed"):
                raise ValueError(f"Modulation auf Effekt-Ebene: nur brightness oder speed, nicht '{m.param}'")
        return self


def compact(effect: Effect) -> dict:
    """JSON ohne Standardwerte (kürzer für Prompt und Beispiele), 'generator' bleibt immer drin."""
    data = effect.model_dump(mode="json", exclude_defaults=True)
    data["name"] = effect.name
    data["layers"] = [
        {"generator": layer.generator, **layer.model_dump(mode="json", exclude_defaults=True)}
        for layer in effect.layers
    ]
    for holder, src in [(data, effect), *zip(data["layers"], effect.layers)]:
        if src.mods:  # Modulationen ebenfalls kompakt, 'param' und 'source' bleiben
            holder["mods"] = [{"param": m.param, "source": m.source, **m.model_dump(mode="json", exclude_defaults=True)}
                              for m in src.mods]
    return data
