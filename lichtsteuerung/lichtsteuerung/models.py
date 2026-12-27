"""Datenmodell: Geräte, Netzteile, Einstellungen.

Alles liegt als JSON im Datenordner und wird beim Laden mit pydantic geprüft.
Die Raum-Geometrie ist von Anfang an im Modell, genutzt wird sie ab Phase 2.
"""

from __future__ import annotations

import re
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from .timing import TimeUnit

ShapeKind = Literal["line", "point", "matrix", "cylinder"]

ID_PATTERN = r"^[A-Za-z0-9][A-Za-z0-9._-]{0,62}$"


class _Model(BaseModel):
    # Tippfehler in den JSON-Dateien sollen auffallen statt still ignoriert zu werden
    model_config = ConfigDict(extra="forbid")


SurfaceKind = Literal["free", "ceiling", "floor", "wall1", "wall2", "wall3", "wall4"]


class Mount(_Model):
    """Wo ein Gerät hängt. Daraus berechnet das Programm Position und Drehung (geometry.mount_pose).

    Wände in der Draufsicht im Uhrzeigersinn: 1 oben, 2 rechts, 3 unten, 4 links. Auf einer Wand
    zählt alles so, wie man sie von innen sieht: along_m ab dem linken Ende, angle gegen den
    Uhrzeigersinn (0 = waagerecht, Pixel 1 links; 90 = senkrecht, Pixel 1 unten).
    Decke/Boden: x/y und Drehung kommen aus position/rotation (Draufsicht), die Höhe ergibt sich.
    """

    surface: SurfaceKind = "free"
    along_m: float = Field(default=1.0, ge=-50, le=150)   # Wand: Mitte ab dem linken Wandende
    height_m: float = Field(default=1.5, ge=-10, le=30)   # Wand: Höhe der Mitte über dem Boden
    angle: float = Field(default=0.0, ge=-360, le=360)    # Wand: Winkel in Grad
    flip: bool = False                                    # Pixel 1 am anderen Ende
    offset_m: float = Field(default=0.03, ge=0, le=10)    # Abstand zur Fläche (Wand, Decke, Boden)


class Geometry(_Model):
    """Form und Lage eines Geräts im Raum (Meter bzw. Grad)."""

    shape: ShapeKind = "line"
    # x/y = Grundriss, z = Höhe über dem Boden
    position: tuple[float, float, float] = (0.0, 0.0, 0.0)
    # Drehung um x/y/z in Grad
    rotation: tuple[float, float, float] = (0.0, 0.0, 0.0)
    # Montage an Wand/Decke/Boden. Ohne (oder "free") gelten position/rotation wie eingegeben.
    mount: Mount | None = None
    # line
    length_m: float | None = Field(default=None, gt=0)
    # matrix: Pixel pro Zeile, Zeilen, Zickzack-Verkabelung
    width: int | None = Field(default=None, gt=0)
    height: int | None = Field(default=None, gt=0)
    serpentine: bool = False
    spacing_m: float | None = Field(default=None, gt=0)  # matrix: Abstand der Pixel
    # cylinder (z. B. Pflanzentopf mit eingewebter Lichterkette, von oben nach unten)
    radius_m: float | None = Field(default=None, gt=0)
    height_m: float | None = Field(default=None, gt=0)
    turns: float | None = Field(default=None, gt=0)  # cylinder: Windungen der Kette um den Topf


class DeviceType(_Model):
    """Gerätetyp mit Standardwerten. Gilt für eigene und fremde Geräte.

    Ein Typ kann optional eine Ziffer im Namensschema haben (adegan-<Ziffer><Nr>),
    dann wird er bei der Suche automatisch erkannt. Ohne Ziffer wählt man ihn von Hand.
    """

    name: str
    digit: int | None = Field(default=None, ge=0, le=9)
    shape: ShapeKind = "point"
    default_pixels: int | None = Field(default=None, gt=0)
    # Standard-Stromgrenze für diesen Typ; leer = globaler Standard
    current_limit_a: float | None = Field(default=None, gt=0)
    # Standard-Helligkeitsgrenze (0–1); leer = keine
    max_brightness: float | None = Field(default=None, ge=0, le=1)
    # Standard-Farbabgleich (Verstärkung R, G, B je 0–1); leer = keiner
    color_gain: tuple[float, float, float] | None = None
    length_m: float | None = Field(default=None, gt=0)

    @field_validator("color_gain")
    @classmethod
    def _gain_range(cls, v):
        if v is not None and not all(0 <= x <= 1 for x in v):
            raise ValueError("Farbabgleich: Werte zwischen 0 und 1")
        return v


def default_device_types() -> dict[str, DeviceType]:
    return {
        "roehre": DeviceType(name="Röhre", digit=1, shape="line", default_pixels=144,
                             current_limit_a=4.0, length_m=1.0),
        "fackel": DeviceType(name="Fackel", digit=2, shape="point"),
        "vorhang": DeviceType(name="Vorhang-Modul", digit=3, shape="matrix"),
        "deko": DeviceType(name="Kristall/Deko", digit=4, shape="point"),
    }


class Naming(_Model):
    """Optionales Namensschema <präfix>-<Ziffer><Nr> für eigene Geräte."""

    enabled: bool = True
    prefix: str = Field(default="adegan", pattern=r"^[A-Za-z0-9]*$")


class PowerSettings(_Model):
    # Strom pro Farbkanal bei Wert 255 (WS2812B: ca. 20 mA, also 60 mA bei Weiß)
    ma_per_channel: float = Field(default=20.0, gt=0)
    # Ruhestrom pro LED, auch bei Schwarz. Lässt sich nicht wegregeln, wird vom Budget abgezogen.
    idle_ma_per_led: float = Field(default=1.0, ge=0)
    # Grenze pro Gerät, wenn weder Gerät noch Typ eine eigene haben
    default_current_limit_a: float = Field(default=4.0, gt=0)
    # Vorschlag für neue Netzteile: nutzbarer Anteil der Nennleistung
    psu_budget_factor: float = Field(default=0.8, gt=0, le=1)
    # Warnung, wenn mehr als dieser Anteil der Bilder (letzte ~10 s) begrenzt wurde
    warn_ratio: float = Field(default=0.2, ge=0, le=1)


class Room(_Model):
    """Raummaße in Metern für die Raumansicht. x = Breite, y = Tiefe, z = Höhe."""

    width_m: float = Field(default=6.0, gt=0, le=100)
    depth_m: float = Field(default=4.0, gt=0, le=100)
    height_m: float = Field(default=2.6, gt=0, le=20)
    # Namen der Wände in der Draufsicht im Uhrzeigersinn: oben, rechts, unten, links
    wall_names: tuple[str, str, str, str] = ("Wand 1", "Wand 2", "Wand 3", "Wand 4")

    @field_validator("wall_names")
    @classmethod
    def _names(cls, v: tuple[str, str, str, str]) -> tuple[str, str, str, str]:
        out = tuple(x.strip() for x in v)
        if any(not x or len(x) > 40 for x in out):
            raise ValueError("Wandnamen dürfen nicht leer und höchstens 40 Zeichen lang sein")
        return out  # type: ignore[return-value]


class ColorSettings(_Model):
    # Gammakorrektur: Effekte rechnen in empfundener Helligkeit, die LEDs bekommen Wert^gamma.
    # 1.0 = aus. WLED selbst muss dann "Disable realtime gamma correction" an haben.
    gamma: float = Field(default=2.2, ge=1.0, le=3.0)


class BandRange(_Model):
    """Fester Pegelmodus: Eingangspegel (dBFS), der 0 % bzw. 100 % für die Effekte ergibt."""

    lo_db: float = Field(ge=-120, le=0)
    hi_db: float = Field(ge=-120, le=0)

    @model_validator(mode="after")
    def _order(self) -> "BandRange":
        if self.hi_db - self.lo_db < 1:
            raise ValueError("100 % muss mindestens 1 dB über 0 % liegen")
        return self


BAND_ID_PATTERN = r"^[a-z][a-z0-9_]{0,15}$"
# Rollen: aus Bändern zusammengesetzte Pegel-Quellen der Effekte (lautestes der angehakten Bänder)
ROLE_SOURCES = ("synth", "vocal", "hihat")
# Diese Namen sind feste Modulationsquellen der Effekte und als Band-ID gesperrt
# Treffer und Einsätze (audio/hits.py) als Impulse
HIT_SOURCES = ("kick_hit", "snare_hit", "hihat_on", "vocal_on")
RESERVED_SOURCES = ("volume", "beat", "bar", "drop", "buildup", "lfo", "random",
                    "fader1", "fader2", "fader3", "fader4", *ROLE_SOURCES, *HIT_SOURCES,
                    "sec_drop", "sec_buildup", "sec_breakdown", "sec_quiet", "sec_normal", "sec_silence")
MAX_BANDS = 8


class AudioBand(BandRange):
    """Frequenzband der Analyse. Effekte nutzen die ID als Modulationsquelle (z. B. "sub", "bass")."""

    id: str = Field(pattern=BAND_ID_PATTERN)
    name: str = Field(min_length=1, max_length=20)
    lo_hz: float = Field(ge=10, le=20000)
    hi_hz: float = Field(ge=20, le=24000)
    lo_db: float = Field(default=-50.0, ge=-120, le=0)
    hi_db: float = Field(default=-20.0, ge=-120, le=0)

    @model_validator(mode="after")
    def _band(self) -> "AudioBand":
        if self.id in RESERVED_SOURCES:
            raise ValueError(f"„{self.id}“ ist als Band-ID nicht möglich (feste Quelle der Effekte)")
        if self.hi_hz < self.lo_hz * 1.1:
            raise ValueError(f"Band „{self.name}“: „bis“ muss deutlich über „von“ liegen")
        return self


def default_bands() -> list[AudioBand]:
    # Wie bisher fest im Code, damit bestehende Effekte gleich weiterlaufen
    return [
        AudioBand(id="bass", name="Bass", lo_hz=30, hi_hz=150, lo_db=-45, hi_db=-15),
        AudioBand(id="mid", name="Mitten", lo_hz=150, hi_hz=2000, lo_db=-50, hi_db=-20),
        AudioBand(id="high", name="Höhen", lo_hz=2000, hi_hz=10000, lo_db=-55, hi_db=-25),
    ]


class AudioSettings(_Model):
    """Audio-Eingang und Analyse (Phase 3)."""

    source: Literal["off", "live"] = "off"   # beim Start: Live-Eingang automatisch öffnen?
    input_device: str | None = None          # Name (Teil davon) oder Nummer, leer = Standard
    output_device: str | None = None         # für Datei-Wiedergabe, leer = Standard
    play_output: bool = True                 # Datei hörbar abspielen (sonst stumm, Analyse läuft trotzdem)
    gain_db: float = Field(default=0.0, ge=-24, le=24)
    # Windows: WASAPI im Exklusiv-Modus (geringste Latenz, blockiert das Gerät für andere Programme)
    wasapi_exclusive: bool = False
    # Windows: ASIO-Treiber der Soundkarte nutzen (schnellster Weg). Wirkt nach einem Neustart des Programms
    asio: bool = False
    # Beat-Erkennung (aubio) hört nur oberhalb dieser Frequenz: Snare und Hi-Hats statt Dauer-Bass.
    # Ein lauter Reese-Bass drückt sonst die Sicherheit der Erkennung unter die Schwelle. 0 = ganzes Signal
    beat_hp_hz: float = Field(default=1000.0, ge=0, le=8000)
    # Erkannte Beats zählen erst ab dieser Sicherheit (aubio: sichere Beats meist 2–3)
    beat_min_confidence: float = Field(default=1.0, ge=0, le=5)
    # Eigene Tempo-Erkennung: Schätzungen zählen erst ab dieser Sicherheit (Musik mit Beat meist 0,6–1,8)
    tempo_min_confidence: float = Field(default=0.4, ge=0, le=3)
    # Treffer-Erkennung (Impulse kick_hit, snare_hit): 0 = nur deutliche Schläge, 1 = auch leise
    kick_sensitivity: float = Field(default=0.5, ge=0, le=1)
    snare_sensitivity: float = Field(default=0.5, ge=0, le=1)
    bpm_min: float = Field(default=100.0, ge=40, le=250)
    bpm_max: float = Field(default=200.0, ge=60, le=300)
    default_bpm: float = Field(default=174.0, ge=40, le=300)
    # Takt-Effekte so viel früher auslösen (Weg Ton → Analyse → Licht ausgleichen)
    latency_comp_ms: float = Field(default=30.0, ge=0, le=500)
    level_attack_ms: float = Field(default=5.0, ge=0, le=1000)
    level_release_ms: float = Field(default=150.0, ge=0, le=5000)
    # Breakdown: Bass fällt unter diesen Anteil des üblichen Pegels, mindestens so lange
    breakdown_ratio: float = Field(default=0.35, gt=0, lt=1)
    min_breakdown_s: float = Field(default=4.0, ge=0.1, le=60)
    min_breakdown_unit: TimeUnit = "s"   # Sekunden, Beats oder Takte
    # Wie „Bass weg“ gemessen wird: "short" = kurzer Pegel, die ganze Mindestdauer ohne einen Ausschlag darüber
    # (Breakdown, sobald der Sub z. B. 1 Beat fehlt), "avg" = Durchschnitt der letzten 1,5 s (träger, bis 0.23)
    breakdown_measure: Literal["short", "avg"] = "short"
    # Abschnitte: "classic" = Normal, Breakdown, Build-up, Drop (Drop hält drop_hold, danach Normal).
    # "dnb" = immer einer von Drop, Breakdown, ruhige Phase, Build-up, kein Normal (Drop solange der Bass da ist)
    section_model: Literal["classic", "dnb"] = "classic"
    # Beat-Raster für Beat-Auslöser (Effekte, MIDI): gerade 4/4 oder DnB Two-Step (3. Schlag ½ Beat später)
    beat_grid: Literal["straight", "twostep"] = "straight"
    # DnB: ruhige Phase, wenn so lange keine Kick und keine Snare mehr kam
    quiet_phase_s: float = Field(default=1.0, ge=0.1, le=64)
    quiet_phase_unit: TimeUnit = "bars"
    # Drop: Bass springt nach einem Breakdown wieder über diesen Anteil
    drop_ratio: float = Field(default=0.6, gt=0, le=2)
    drop_hold_s: float = Field(default=8.0, ge=0, le=120)
    drop_hold_unit: TimeUnit = "s"
    noise_floor_db: float = Field(default=-60.0, ge=-120, le=0)
    # Pegelmodus: "auto" passt sich an die Musik an (Spitzenwert je Band sinkt über ca. 20 s),
    # "fixed" nutzt feste Eingangspegel in dBFS. Für abgemischten Sound mit verlässlichem Pegel.
    level_mode: Literal["auto", "fixed"] = "auto"
    # Frequenzbänder (1–8), frei einstellbar. Im festen Modus mit Pegelbereich in dBFS.
    bands: list[AudioBand] = Field(default_factory=default_bands, min_length=1, max_length=MAX_BANDS)
    volume_range: BandRange = Field(default_factory=lambda: BandRange(lo_db=-45, hi_db=-12))
    # Welche Bänder als „Bass“ für ruhige Stelle und Drop zählen und welche für den Build-up
    section_bands: list[str] = Field(default_factory=lambda: ["bass"])
    buildup_bands: list[str] = Field(default_factory=lambda: ["mid", "high"])
    # Rollen als eigene Quellen für Effekte (leer = Quelle liefert 0)
    synth_bands: list[str] = Field(default_factory=lambda: ["mid"])
    vocal_bands: list[str] = Field(default_factory=lambda: ["mid"])
    hihat_bands: list[str] = Field(default_factory=lambda: ["high"])
    # Nur "fixed": Schwellen für die Abschnitte in dBFS
    quiet_db: float = Field(default=-30.0, ge=-120, le=0)    # ruhige Stelle: Bass-Durchschnitt (1,5 s) darunter
    buildup_db: float = Field(default=-35.0, ge=-120, le=0)  # Build-up: Build-up-Bänder (Ø 1 s) darüber
    drop_db: float = Field(default=-20.0, ge=-120, le=0)     # Drop: Bass (kurz) nach ruhiger Stelle darüber

    @model_validator(mode="before")
    @classmethod
    def _rename_reserved(cls, data: Any) -> Any:
        """Ältere Datenordner: Band mit einer ID, die inzwischen eine Rolle ist (z. B. "vocal"), umbenennen."""
        if not isinstance(data, dict) or not isinstance(data.get("bands"), list):
            return data
        renames = {}
        bands = []
        for b in data["bands"]:
            if isinstance(b, dict) and b.get("id") in ROLE_SOURCES:
                new = f"{b['id']}_band"
                renames[b["id"]] = new
                b = {**b, "id": new}
            bands.append(b)
        if not renames:
            return data
        data = {**data, "bands": bands}
        for key in ("section_bands", "buildup_bands", *(f"{r}_bands" for r in ROLE_SOURCES)):
            if isinstance(data.get(key), list):
                data[key] = [renames.get(x, x) for x in data[key]]
        return data

    @model_validator(mode="after")
    def _check(self) -> "AudioSettings":
        ids = [b.id for b in self.bands]
        dup = sorted({i for i in ids if ids.count(i) > 1})
        if dup:
            raise ValueError(f"Band-ID doppelt: {', '.join(dup)}")
        for what, sel in (("ruhige Stelle und Drop", self.section_bands), ("den Build-up", self.buildup_bands)):
            if not sel:
                raise ValueError(f"Mindestens ein Band muss für {what} zählen")
            missing = [x for x in sel if x not in ids]
            if missing:
                raise ValueError(f"Band {', '.join(missing)} für {what} gibt es nicht")
        for role in ROLE_SOURCES:   # Rollen dürfen leer sein, gelöschte Bänder fallen still heraus
            setattr(self, f"{role}_bands", [x for x in getattr(self, f"{role}_bands") if x in ids])
        if self.drop_db <= self.quiet_db:
            raise ValueError("Die Drop-Schwelle muss über der Schwelle für ruhige Stellen liegen")
        return self


class SetupSettings(_Model):
    """Geräte-Einrichtung (Phase 4): was das Programm auf Knopfdruck in WLED einstellt."""

    # So lange hält WLED ohne Daten das letzte Bild (z. B. beim Neustart oder Update), danach Ausfall-Grundlicht
    realtime_timeout_s: float = Field(default=10.0, ge=0.5, le=60)
    fallback_preset: int = Field(default=250, ge=1, le=250)        # Preset-Platz auf dem Gerät
    fallback_color: str = Field(default="#ff5010", pattern=r"^#[0-9a-fA-F]{6}$")
    fallback_brightness: float = Field(default=0.15, ge=0.01, le=1)
    fallback_effect: Literal["solid", "breathe", "off"] = "solid"   # off = dunkel statt Grundlicht


class GitSettings(_Model):
    auto_commit: bool = True   # beim Beenden (und beim Start, falls etwas liegen geblieben ist) committen
    push: bool = True          # beim Beenden zu GitHub hochladen


class WebSettings(_Model):
    host: str = "0.0.0.0"
    port: int = Field(default=8080, ge=1, le=65535)


class MidiSettings(_Model):
    """MIDI-Anschlüsse dieses Rechners. Zuordnungen und Noten stehen in midi.json."""

    input: str | None = None    # Controller (Name des Eingangs), leer = aus
    output: str | None = None   # an andere Programme: Loopback-Anschluss oder "@virtual" (eigenes Gerät, nicht Windows)


class LiveSettings(_Model):
    """Live-Ansicht: was die Halten-Knöpfe tun."""

    # Effekt aus der Bibliothek, der läuft, solange „Strobo“ gedrückt ist
    strobe_effect: str = Field(default="strobo", min_length=1)
    # Effekt aus der Bibliothek, den der Knopf „Raumlicht“ auf alle Geräte legt
    room_effect: str = Field(default="raumlicht", min_length=1)


class ChainItem(_Model):
    """Platz eines Geräts in der Reihenfolge (für Effekte über mehrere Geräte)."""

    id: str = Field(pattern=ID_PATTERN)
    reverse: bool = False   # läuft vom letzten Pixel zum ersten


# Einstellungen, die nur für einen Rechner gelten (Soundkarte, Port, Git-Verhalten).
# Sie liegen in local-settings.json, die Git ignoriert, und wandern nicht über GitHub mit.
LOCAL_SETTING_KEYS: tuple[str, ...] = (
    "audio.source", "audio.input_device", "audio.output_device", "audio.play_output", "audio.gain_db",
    "audio.wasapi_exclusive", "audio.asio", "audio.latency_comp_ms",
    "web.host", "web.port", "git.auto_commit", "git.push", "midi.input", "midi.output",
)


class Settings(_Model):
    version: int = 1
    # Bildrate der Ausgabe an die Geräte
    fps: int = Field(default=60, ge=10, le=120)
    # Bildrate der Vorschau im Browser
    preview_fps: int = Field(default=20, ge=1, le=60)
    naming: Naming = Field(default_factory=Naming)
    device_types: dict[str, DeviceType] = Field(default_factory=default_device_types)
    power: PowerSettings = Field(default_factory=PowerSettings)
    color: ColorSettings = Field(default_factory=ColorSettings)
    room: Room = Field(default_factory=Room)
    # Reihenfolge der Geräte für Effekte über mehrere Geräte. Leer = aus der Lage im Raum (geometry.room_chain).
    # Geräte, die hier fehlen, kommen dahinter.
    chain: list[ChainItem] = Field(default_factory=list)
    audio: AudioSettings = Field(default_factory=AudioSettings)
    setup: SetupSettings = Field(default_factory=SetupSettings)
    git: GitSettings = Field(default_factory=GitSettings)
    web: WebSettings = Field(default_factory=WebSettings)
    live: LiveSettings = Field(default_factory=LiveSettings)
    midi: MidiSettings = Field(default_factory=MidiSettings)
    # Abstand der WLED-Statusabfragen in Sekunden
    status_interval_s: float = Field(default=10.0, ge=2)

    @field_validator("chain")
    @classmethod
    def _chain_once(cls, v: list[ChainItem]) -> list[ChainItem]:
        if len({c.id for c in v}) != len(v):
            raise ValueError("Reihenfolge: jedes Gerät darf nur einmal vorkommen")
        return v

    @field_validator("device_types")
    @classmethod
    def _check_types(cls, v: dict[str, DeviceType]) -> dict[str, DeviceType]:
        digits: dict[int, str] = {}
        for key, t in v.items():
            if not re.fullmatch(ID_PATTERN, key):
                raise ValueError(f"Gerätetyp '{key}': nur Buchstaben, Ziffern, '-', '_', '.'")
            if t.digit is not None:
                if t.digit in digits:
                    raise ValueError(f"Ziffer {t.digit} doppelt vergeben ({digits[t.digit]}, {key})")
                digits[t.digit] = key
        return v

    def type_for_digit(self, digit: int) -> str | None:
        return next((k for k, t in self.device_types.items() if t.digit == digit), None)


class Psu(_Model):
    """Netzteil. Alle Geräte daran teilen sich ein Strombudget."""

    id: str = Field(pattern=ID_PATTERN)
    name: str = ""
    voltage: float = Field(default=5.0, gt=0)
    rated_current_a: float = Field(gt=0)
    budget_factor: float = Field(default=0.8, gt=0, le=1)

    @property
    def budget_a(self) -> float:
        return self.rated_current_a * self.budget_factor


class Device(_Model):
    id: str = Field(pattern=ID_PATTERN)  # in der Regel der Hostname, z. B. adegan-101, Segmente adegan-101.1
    name: str = ""
    host: str = ""                        # IP-Adresse oder Hostname, bei Segmenten leer
    ddp_port: int = Field(default=4048, ge=1, le=65535)
    http_port: int = Field(default=80, ge=1, le=65535)
    pixel_count: int = Field(gt=0, le=10000)
    type: str | None = None  # Schlüssel aus settings.device_types, leer = ohne Typ (z. B. Leihgerät)
    enabled: bool = True
    groups: list[str] = Field(default_factory=list)
    psu: str | None = None
    # leer = Standard des Typs bzw. globaler Standard
    current_limit_a: float | None = Field(default=None, gt=0)
    # Helligkeitsgrenze 0–1, z. B. damit die Röhren den Floor nicht überstrahlen.
    # Gilt für alles, was das Gerät zeigt. leer = Standard des Typs bzw. keine Grenze
    max_brightness: float | None = Field(default=None, ge=0, le=1)
    # Farbabgleich: Verstärkung R, G, B je 0–1, damit dasselbe Rot auf allen Geräten gleich aussieht.
    # leer = Standard des Typs bzw. keiner
    color_gain: tuple[float, float, float] | None = None
    geometry: Geometry = Field(default_factory=Geometry)
    mac: str | None = None
    # Segment: Teil der LEDs eines anderen Geräts (Controller), wird wie ein eigenes Gerät behandelt.
    # IP, Ports, Netzteil, Stromgrenze und WLED-Einrichtung kommen dann vom Controller (siehe segments.py).
    controller: str | None = Field(default=None, pattern=ID_PATTERN)
    start: int = Field(default=0, ge=0, le=9999)   # erste LED des Segments am Controller, ab 0

    @model_validator(mode="after")
    def _host_or_controller(self):
        if self.controller is None and not self.host.strip():
            raise ValueError("IP-Adresse oder Hostname fehlt")
        if self.controller == self.id:
            raise ValueError("Ein Gerät kann nicht sein eigenes Segment sein")
        return self

    @field_validator("color_gain")
    @classmethod
    def _gain_range(cls, v):
        if v is not None and not all(0 <= x <= 1 for x in v):
            raise ValueError("Farbabgleich: Werte zwischen 0 und 1")
        return v


def check_segments(devices: list[Device]) -> None:
    """Segmente prüfen: Controller vorhanden, Bereich passt, keine Überschneidung. ValueError sonst."""
    by_id = {d.id: d for d in devices}
    ranges: dict[str, list[tuple[int, int, str]]] = {}
    for d in devices:
        if d.controller is None:
            continue
        c = by_id.get(d.controller)
        if c is None:
            raise ValueError(f"Segment {d.id}: Gerät '{d.controller}' gibt es nicht")
        if c.controller is not None:
            raise ValueError(f"Segment {d.id}: {c.id} ist selbst ein Segment")
        end = d.start + d.pixel_count
        if end > c.pixel_count:
            raise ValueError(f"Segment {d.id}: LED {d.start + 1}–{end} liegt hinter dem Ende von {c.id} "
                             f"({c.pixel_count} LEDs)")
        ranges.setdefault(c.id, []).append((d.start, end, d.id))
    for rs in ranges.values():
        rs.sort()
        for (a0, a1, ai), (b0, b1, bi) in zip(rs, rs[1:]):
            if b0 < a1:
                raise ValueError(f"Segmente {ai} und {bi} überschneiden sich (LED {b0 + 1}–{min(a1, b1)})")


class DevicesFile(_Model):
    version: int = 1
    devices: list[Device] = Field(default_factory=list)

    @field_validator("devices")
    @classmethod
    def _unique_ids(cls, v: list[Device]) -> list[Device]:
        seen: set[str] = set()
        for d in v:
            if d.id in seen:
                raise ValueError(f"Geräte-ID doppelt: {d.id}")
            seen.add(d.id)
        check_segments(v)
        return v


class PsusFile(_Model):
    version: int = 1
    psus: list[Psu] = Field(default_factory=list)

    @field_validator("psus")
    @classmethod
    def _unique_ids(cls, v: list[Psu]) -> list[Psu]:
        seen: set[str] = set()
        for p in v:
            if p.id in seen:
                raise ValueError(f"Netzteil-ID doppelt: {p.id}")
            seen.add(p.id)
        return v


def device_type(device: Device, settings: Settings) -> DeviceType | None:
    return settings.device_types.get(device.type) if device.type else None


def device_limit_a(device: Device, settings: Settings) -> float:
    """Stromgrenze eines Geräts: Gerät > Typ > globaler Standard."""
    if device.current_limit_a is not None:
        return device.current_limit_a
    t = device_type(device, settings)
    if t is not None and t.current_limit_a is not None:
        return t.current_limit_a
    return settings.power.default_current_limit_a


def device_max_brightness(device: Device, settings: Settings) -> float:
    """Helligkeitsgrenze eines Geräts: Gerät > Typ > 1.0 (keine)."""
    if device.max_brightness is not None:
        return device.max_brightness
    t = device_type(device, settings)
    if t is not None and t.max_brightness is not None:
        return t.max_brightness
    return 1.0


def device_color_gain(device: Device, settings: Settings) -> tuple[float, float, float]:
    """Farbabgleich eines Geräts: Gerät > Typ > keiner."""
    if device.color_gain is not None:
        return device.color_gain
    t = device_type(device, settings)
    if t is not None and t.color_gain is not None:
        return t.color_gain
    return (1.0, 1.0, 1.0)
