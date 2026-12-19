"""MIDI (Musical Instrument Digital Interface): Controller-Eingang mit MIDI-Learn und Ausgang an andere Programme.

Eingang: Jede Zuordnung verbindet eine Note oder einen Regler (CC, Control Change) mit einer zentralen Aktion
(Szene, Blackout, Flash halten, Master, Fader …). Pads lösen beim Drücken aus, Halten-Aktionen enden beim
Loslassen. Auf Wunsch steuert die Anschlagstärke die Intensität (Effekt-Pads, Flash, Strobo). Optional leuchten
die Pads des Controllers mit (LED-Rückmeldung: dieselbe Note zurück, Wert für an/aus einstellbar = LED-Farbe).

Ausgang: Beat, Takt-Eins, Drop, Build-up, ruhige Stelle, Kick/Snare-Treffer, Einsätze, Szenenwechsel und die
Live-Knöpfe als Noten, die Bandpegel als Regler (CC), dazu optional MIDI Clock (24 Takte pro Viertel). Unter Linux und macOS als eigenes Gerät „Lichtsteuerung“,
unter Windows über einen Loopback-Anschluss (Windows MIDI Services oder loopMIDI).

Zuordnungen und Notennummern liegen in midi.json (versioniert), die Wahl der Anschlüsse in local-settings.json.
"""

from __future__ import annotations

import heapq
import logging
import re
import secrets
import sys
import threading
import time
from collections import deque
from typing import Any, Callable, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator

log = logging.getLogger(__name__)

FILE = "midi.json"
VIRTUAL = "@virtual"          # Ausgang: eigenes Gerät anlegen (nur Linux/macOS)
VIRTUAL_NAME = "Lichtsteuerung"
PULSE_S = 0.06               # so lange klingt eine Ereignis-Note, bevor das Note-Off kommt
SCENE_NOTE_START = 60

# Ereignisse des Ausgangs: Schlüssel → (Anzeige, Standard-Note, gehalten?)
OUT_EVENTS: dict[str, tuple[str, int, bool]] = {
    "beat": ("Beat", 36, False),
    "bar": ("Takt-Eins", 37, False),
    "drop": ("Drop", 38, False),
    "buildup": ("Build-up beginnt", 39, False),
    "breakdown": ("Breakdown beginnt (ruhige Stelle)", 40, False),
    "flash": ("Flash (solange gehalten)", 41, True),
    "strobe": ("Strobo (solange gehalten)", 42, True),
    "blackout": ("Blackout (solange an)", 43, True),
    "frozen": ("Einfrieren (solange an)", 44, True),
    "kick_hit": ("Kick-Treffer", 45, False),
    "snare_hit": ("Snare-Treffer", 46, False),
    "hihat_on": ("Hi-Hats setzen ein", 47, False),
    "vocal_on": ("Vocal setzt ein", 48, False),
    "quiet": ("Ruhige Phase beginnt (DnB-Abschnitte)", 49, False),
    "silence": ("Stille beginnt (keine Musik)", 50, False),
    "music_on": ("Musik setzt nach Stille ein", 51, False),
}
PULSE_EVENTS = ("beat", "bar", "drop", "kick_hit", "snare_hit", "hihat_on", "vocal_on")   # kommen als Auslöser aus dem Bild
FEEDBACK_ACTIONS = ("scene.activate", "blackout.toggle", "live.freeze_toggle", "live.flash", "live.strobe",
                    "group.toggle", "pad.press", "room.toggle")   # Pads, die mitleuchten
VELOCITY_ACTIONS = ("pad.press", "live.flash", "live.strobe")   # können die Anschlagstärke als Intensität nutzen
RATE_EVENTS = ("beat", "bar")   # Signale mit Tempo-Option
RATES = {0.25: "¼ (jedes 4.)", 0.5: "½ (jedes 2.)", 1.0: "1×", 2.0: "2× (doppelt)", 4.0: "4×"}
CC_START = 20                 # erste Regler-Nummer, die beim Einschalten einer Pegel-Quelle vorgeschlagen wird
CC_MIN_S = 0.015              # Pegel höchstens so oft senden (gut 60 Mal pro Sekunde)


# ---------- Datenmodell ----------

class _M(BaseModel):
    model_config = ConfigDict(extra="forbid")


class MidiMsg(_M):
    type: Literal["note", "cc"]
    channel: int = Field(ge=1, le=16)
    number: int = Field(ge=0, le=127)


class Binding(_M):
    id: str = Field(pattern=r"^[a-z0-9]{1,16}$")
    action: str
    params: dict[str, Any] = Field(default_factory=dict)
    msg: MidiMsg | None = None
    velocity: bool = False           # Anschlagstärke des Pads als Intensität (nur Effekt-Pads, Flash, Strobo)
    led: int | None = Field(default=None, ge=1, le=127)   # eigene LED-Farbe/-Helligkeit für „an“ (sonst global)


class CcOut(_M):
    on: bool = True
    number: int = Field(ge=0, le=127)


SECTION_CONDITIONS = {   # wann ein Signal laufen darf (Abschnitt der Audio-Analyse)
    "always": "immer", "drop": "nur im Drop", "buildup": "nur im Build-up",
    "breakdown": "nur im Breakdown", "quiet": "nur in der ruhigen Phase", "silence": "nur in Stille",
    "normal": "nur außerhalb (normal)",
}


class OutEvent(_M):
    on: bool = True
    note: int = Field(ge=0, le=127)
    when: Literal["always", "drop", "buildup", "breakdown", "quiet", "silence", "normal"] = "always"
    rate: float = 1.0   # nur Beat/Takt: ¼, ½ = nur jedes 4./2. Mal senden; 2, 4 = zusätzlich dazwischen

    @field_validator("rate")
    @classmethod
    def _rate_ok(cls, v: float) -> float:
        if float(v) not in RATES:
            raise ValueError(f"Tempo muss eins von {sorted(RATES)} sein")
        return float(v)


def _default_events() -> dict[str, OutEvent]:
    return {k: OutEvent(note=n) for k, (_, n, _) in OUT_EVENTS.items()}


class OutConfig(_M):
    channel: int = Field(default=1, ge=1, le=16)
    events: dict[str, OutEvent] = Field(default_factory=_default_events)
    scenes_on: bool = True
    scenes: dict[str, int] = Field(default_factory=dict)   # Szenen-ID → Note
    clock: bool = False
    cc: dict[str, CcOut] = Field(default_factory=dict)   # Pegel-Quelle (Band-ID, Rolle, volume, buildup) → Regler


class MidiConfig(_M):
    bindings: list[Binding] = Field(default_factory=list)
    feedback: bool = True
    feedback_on: int = Field(default=127, ge=1, le=127)    # Anschlagwert für leuchtende Pads (bei vielen Controllern = Farbe)
    feedback_off: int = Field(default=0, ge=0, le=127)     # für dunkle Pads (0 = aus, manche Controller: gedimmte Farbe)
    out: OutConfig = Field(default_factory=OutConfig)


def new_id() -> str:
    return secrets.token_hex(4)


# ---------- Was sich per MIDI steuern lässt ----------

def functions(scenes: list[dict], groups: list[str], playlists: list[dict] | None = None) -> list[dict[str, Any]]:
    """Wählbare Funktionen für Zuordnungen: Aktion, Parameter, Anzeige, Art (pad/hold/fader)."""
    out: list[dict[str, Any]] = []

    def add(group: str, label: str, action: str, kind: str, params: dict | None = None) -> None:
        out.append({"group": group, "label": label, "action": action, "kind": kind, "params": params or {}})

    for s in scenes:
        add("Szenen", f"Szene „{s['name']}“", "scene.activate", "pad", {"scene": s["id"]})
    for i in range(1, 9):
        add("Effekt-Pads der aktiven Szene", f"Effekt-Pad {i}", "pad.press", "hold", {"slot": i})
    add("Live", "Blackout umschalten", "blackout.toggle", "pad")
    add("Live", "Flash (halten)", "live.flash", "hold")
    add("Live", "Strobo (halten)", "live.strobe", "hold")
    add("Live", "Einfrieren umschalten", "live.freeze_toggle", "pad")
    add("Live", "Raumlicht an/aus", "room.toggle", "pad")
    add("Live", "Alle Effekte stoppen", "live.stop", "pad")
    add("Live", "Master", "master.set", "fader")
    for i in range(1, 5):
        add("Fader", f"Fader {i}", "fader.set", "fader", {"index": i})
    for g in groups:
        add("Gruppen", f"Gruppe „{g}“ an/aus", "group.toggle", "pad", {"group": g})
    for p in playlists or []:
        add("Playlists", f"Playlist „{p['name']}“ starten", "playlist.start", "pad", {"playlist": p["id"], "index": 0})
    add("Playlists", "Playlist: weiter", "playlist.next", "pad")
    add("Playlists", "Playlist: zurück", "playlist.prev", "pad")
    add("Playlists", "Playlist anhalten", "playlist.stop", "pad")
    add("Tempo", "Tap", "tempo.tap", "pad")
    add("Tempo", "Tempo automatisch erkennen", "tempo.auto", "pad")
    add("Wiedergabe", "Wiedergabe an/aus", "audio.toggle", "pad")
    add("Wiedergabe", "Zum nächsten Drop", "audio.next_drop", "pad")
    return out


def kind_of(action: str) -> str:
    if action in ("live.flash", "live.strobe", "pad.press"):
        return "hold"
    if action in ("master.set", "fader.set"):
        return "fader"
    return "pad"


def parse(data: bytes | list[int] | tuple[int, ...]) -> tuple[str, int, int, int] | None:
    """(art, kanal 1–16, nummer, wert) für Note an/aus und CC, sonst None. Note an mit 0 = Note aus."""
    if len(data) < 3:
        return None
    status, a, b = data[0], data[1], data[2]
    kind, ch = status & 0xF0, (status & 0x0F) + 1
    if kind == 0x90:
        return ("note_on" if b > 0 else "note_off", ch, a, b)
    if kind == 0x80:
        return ("note_off", ch, a, 0)
    if kind == 0xB0:
        return ("cc", ch, a, b)
    return None


def velocity_level(val: int) -> float:
    """Anschlagstärke 1–127 → Intensität 0,1–1 (ganz leicht angeschlagen bleibt sichtbar)."""
    return round(max(0.1, min(1.0, val / 127.0)), 3)


def describe(m: MidiMsg | dict | None) -> str:
    if not m:
        return "–"
    m = m if isinstance(m, dict) else m.model_dump()
    return f"{'Note' if m['type'] == 'note' else 'Regler (CC)'} {m['number']}, Kanal {m['channel']}"


def _base_name(port: str) -> str:
    """„APC MINI 0“ / „APC MINI 1“ (Windows) bzw. „APC MINI:APC MINI MIDI 1 20:0“ (Linux) → vergleichbarer Name."""
    name = re.sub(r"\s+\d+(:\d+)?$", "", port.strip())
    return name.split(":")[0].strip().lower()


# ---------- Anschlüsse (mido + python-rtmidi) ----------

class Backend:
    """Dünne Schicht über mido, damit Tests ohne echte Geräte laufen."""

    can_virtual = sys.platform != "win32"

    def __init__(self) -> None:
        import mido   # noqa: F401  (Fehler hier = MIDI nicht verfügbar)
        import rtmidi  # noqa: F401
        self._mido = mido

    def inputs(self) -> list[str]:
        return list(dict.fromkeys(self._mido.get_input_names()))

    def outputs(self) -> list[str]:
        return list(dict.fromkeys(self._mido.get_output_names()))

    def open_input(self, name: str, callback: Callable[[list[int]], None]):
        return self._mido.open_input(name, callback=lambda msg: callback(msg.bytes()))

    def open_output(self, name: str, virtual: bool = False):
        port = self._mido.open_output(name, virtual=virtual)
        mido = self._mido

        class _Out:
            def send(self, data: list[int]) -> None:
                port.send(mido.Message.from_bytes(data))

            def close(self) -> None:
                port.close()
        return _Out()


def default_backend() -> tuple[Backend | None, str | None]:
    try:
        return Backend(), None
    except ImportError as e:
        return None, (f"MIDI-Pakete fehlen ({e.name}). Einmal update-windows.bat ausführen "
                      "oder „python -m pip install -r requirements.txt“")
    except Exception as e:   # z. B. kein ALSA unter Linux
        return None, f"MIDI nicht verfügbar: {e}"


# ---------- Laufzeit ----------

class Midi:
    """Ein- und Ausgang. Alle Methoden sind thread-sicher."""

    def __init__(self, store, run_action: Callable[[str, dict], Any], state_fn: Callable[[], dict],
                 tempo_fn: Callable[[], tuple[float, float]] | None = None, backend: Backend | None = None,
                 backend_error: str | None = None, levels_fn: Callable[[], dict[str, float]] | None = None) -> None:
        self.store = store
        self.run_action = run_action
        self.state_fn = state_fn            # {"scene", "blackout", "flash", "strobe", "frozen", "groups_off", "section"}
        self.tempo_fn = tempo_fn            # () → (bpm, Position in Beats inkl. Licht-Vorlauf)
        self.levels_fn = levels_fn          # () → {Quelle: 0..1} für die Pegel als Regler (CC)
        self.backend, self.backend_error = (backend, backend_error) if backend or backend_error else default_backend()
        self.config = self._load()
        self._lock = threading.RLock()
        self._in = None
        self._in_name: str | None = None
        self._fb = None                     # Rückmeldung an den Controller
        self._fb_name: str | None = None
        self._out = None
        self._out_name: str | None = None
        self.errors: dict[str, str] = {}
        self.last_in: dict[str, Any] | None = None
        self._learning: str | None = None
        self._learn_result: dict[str, Any] | None = None
        self._held: dict[tuple, str] = {}   # (kanal, nummer) → Binding-ID einer gehaltenen Aktion
        self._cc_down: set[tuple] = set()
        self._triggers: deque[frozenset] = deque(maxlen=64)
        self._offs: list[tuple[float, tuple[int, int, int]]] = []
        self._last_state: dict[str, Any] = {}
        self._fb_sent: dict[tuple, int] = {}
        self._cc_sent: dict[int, int] = {}   # Regler-Nummer → zuletzt gesendeter Wert
        self._cc_t = 0.0
        self._rate_n: dict[str, int] = {}          # Beat/Takt: Zähler für ½ und ¼
        self._rate_t: dict[str, float] = {}        # Beat/Takt: Zeit des letzten echten Signals
        self._rate_sched: dict[str, list[float]] = {}   # Beat/Takt: geplante Zwischen-Signale (2×, 4×)
        self._wake = threading.Event()
        self._stop = threading.Event()
        self._threads: list[threading.Thread] = []
        self._save_lock = threading.Lock()
        self._save_data: dict | None = None   # neuester noch nicht geschriebener Stand (Lernen speichert im Hintergrund)

    # ---------- Konfiguration ----------

    def _load(self) -> MidiConfig:
        try:
            raw = self.store.read_json(FILE)
        except FileNotFoundError:
            return MidiConfig()
        except Exception as e:
            log.warning("%s unlesbar, MIDI ohne Zuordnungen: %s", FILE, e)
            return MidiConfig()
        try:
            cfg = MidiConfig.model_validate(raw)
        except ValidationError as e:
            log.warning("%s ungültig, MIDI ohne Zuordnungen: %s", FILE, e)
            return MidiConfig()
        for k, ev in _default_events().items():   # neue Ereignisse späterer Versionen ergänzen
            cfg.out.events.setdefault(k, ev)
        return cfg

    def config_dict(self) -> dict[str, Any]:
        with self._lock:
            return self.config.model_dump(mode="json")

    def set_config(self, data: Any, message: str = "MIDI-Zuordnung geändert") -> dict[str, Any]:
        cfg = MidiConfig.model_validate(data)   # ValidationError → Aufrufer
        ids = [b.id for b in cfg.bindings]
        if len(ids) != len(set(ids)):
            raise ValueError("Doppelte Zuordnungs-ID")
        with self._lock:
            self.config = cfg
            self._fb_sent.clear()
            self._cc_sent.clear()
            self._save_data = None   # ein noch wartender Lern-Stand ist hiermit überholt
        with self._save_lock:
            self.store.write_json(FILE, cfg.model_dump(mode="json"), message)
        self._wake.set()
        return self.config_dict()

    def ensure_scene_notes(self, scene_ids: list[str]) -> bool:
        """Jede Szene bekommt eine feste Note (nächste freie ab 60). True, wenn sich etwas geändert hat."""
        with self._lock:
            notes = self.config.out.scenes
            changed = False
            for sid in [s for s in notes if s not in scene_ids]:
                del notes[sid]
                changed = True
            used = set(notes.values()) | {e.note for e in self.config.out.events.values()}
            nxt = SCENE_NOTE_START
            for sid in scene_ids:
                if sid in notes:
                    continue
                while nxt in used and nxt < 127:
                    nxt += 1
                notes[sid] = nxt
                used.add(nxt)
                changed = True
            if changed:
                data = self.config.model_dump(mode="json")
        if changed:
            self.store.write_json(FILE, data, "MIDI-Noten für Szenen vergeben")
        return changed

    # ---------- Anschlüsse ----------

    def ports(self) -> dict[str, list[str]]:
        if not self.backend:
            return {"inputs": [], "outputs": []}
        try:
            return {"inputs": self.backend.inputs(), "outputs": self.backend.outputs()}
        except Exception as e:
            return {"inputs": [], "outputs": [], "error": str(e)}

    def connect(self, input_name: str | None, output_name: str | None) -> None:
        """Anschlüsse öffnen bzw. wechseln. Fehler landen in self.errors und im Status."""
        with self._lock:
            if input_name != self._in_name or (input_name and self._in is None):
                self._close("_in")
                self._close("_fb")
                self._in_name, self._fb_name = input_name, None
                self.errors.pop("input", None)
                if input_name and self.backend:
                    try:
                        self._in = self.backend.open_input(input_name, self._on_message)
                    except Exception as e:
                        self.errors["input"] = f"Eingang „{input_name}“ lässt sich nicht öffnen: {e}"
                    self._open_feedback(input_name)
            if output_name != self._out_name or (output_name and self._out is None):
                self._close("_out")
                self._out_name = output_name
                self.errors.pop("output", None)
                if output_name and self.backend:
                    try:
                        if output_name == VIRTUAL:
                            if not self.backend.can_virtual:
                                raise RuntimeError("Unter Windows geht das nicht. Einen Loopback-Anschluss anlegen "
                                                   "und hier auswählen (siehe README)")
                            self._out = self.backend.open_output(VIRTUAL_NAME, virtual=True)
                        else:
                            self._out = self.backend.open_output(output_name)
                        if self.config.out.clock:
                            self._send([0xFA])   # Start
                    except Exception as e:
                        self.errors["output"] = f"Ausgang lässt sich nicht öffnen: {e}"
            self._last_state = {}
            self._fb_sent.clear()
            self._cc_sent.clear()
        self._wake.set()

    def _open_feedback(self, input_name: str) -> None:
        if not self.backend:
            return
        try:
            base = _base_name(input_name)
            match = next((o for o in self.backend.outputs() if _base_name(o) == base), None)
            if match:
                self._fb = self.backend.open_output(match)
                self._fb_name = match
        except Exception as e:
            log.info("Keine LED-Rückmeldung an %s: %s", input_name, e)
            self._fb, self._fb_name = None, None

    def _close(self, attr: str) -> None:
        port = getattr(self, attr)
        setattr(self, attr, None)
        if port is not None:
            try:
                port.close()
            except Exception:
                pass

    def start(self) -> None:
        self._stop.clear()
        for target, name in ((self._worker, "midi-out"), (self._clock, "midi-clock")):
            t = threading.Thread(target=target, name=name, daemon=True)
            t.start()
            self._threads.append(t)

    def stop(self) -> None:
        self._stop.set()
        self._wake.set()
        for t in self._threads:
            t.join(timeout=2)
        with self._lock:
            if self._out is not None and self.config.out.clock:
                self._send([0xFC])   # Stop
            self._close("_in")
            self._close("_fb")
            self._close("_out")

    def status(self) -> dict[str, Any]:
        with self._lock:
            res = self._learn_result
            return {
                "available": self.backend is not None, "error": self.backend_error,
                "can_virtual": bool(self.backend and self.backend.can_virtual), "windows": sys.platform == "win32",
                "input": self._in_name, "input_open": self._in is not None,
                "feedback_port": self._fb_name,
                "output": self._out_name, "output_open": self._out is not None,
                "errors": dict(self.errors), "last_in": self.last_in,
                "learning": self._learning, "learned": res,
            }

    # ---------- Eingang ----------

    def learn(self, binding_id: str | None) -> None:
        """Nächste Note oder nächster Regler wird dieser Zuordnung zugewiesen. None = abbrechen."""
        with self._lock:
            self._learning = binding_id
            self._learn_result = None

    def _on_message(self, data) -> None:
        msg = parse(list(data))
        if msg is None:
            return
        kind, ch, num, val = msg
        with self._lock:
            self.last_in = {"type": "note" if kind != "cc" else "cc", "on": kind != "note_off", "channel": ch,
                            "number": num, "value": val, "t": time.time()}
            if self._learning and kind in ("note_on", "cc"):
                self._finish_learn(MidiMsg(type="note" if kind == "note_on" else "cc", channel=ch, number=num))
                return
            mtype = "cc" if kind == "cc" else "note"
            matches = [b for b in self.config.bindings
                       if b.msg and b.msg.type == mtype and b.msg.channel == ch and b.msg.number == num]
        for b in matches:
            try:
                self._dispatch(b, kind, ch, num, val)
            except Exception as e:
                log.warning("MIDI %s → %s: %s", describe(b.msg), b.action, e)

    def _finish_learn(self, m: MidiMsg) -> None:
        bid = self._learning
        self._learning = None
        b = next((x for x in self.config.bindings if x.id == bid), None)
        if b is None:
            return
        # Dieselbe Taste war schon belegt: dort lösen, damit ein Pad nicht zwei Dinge tut
        taken = [x for x in self.config.bindings if x.id != bid and x.msg == m]
        for x in taken:
            x.msg = None
        b.msg = m
        self._learn_result = {"id": bid, "msg": m.model_dump(), "freed": [x.id for x in taken]}
        self._save_later(self.config.model_dump(mode="json"))
        self._fb_sent.clear()
        self._wake.set()

    def _save_later(self, data: dict) -> None:
        """Im Hintergrund speichern, ohne den MIDI-Empfang aufzuhalten. Mehrere schnelle Lern-Vorgänge
        dürfen sich nicht überholen: es wird immer der neueste Stand geschrieben, einer nach dem anderen."""
        with self._lock:
            self._save_data = data

        def run() -> None:
            with self._save_lock:
                with self._lock:
                    latest, self._save_data = self._save_data, None
                if latest is not None:
                    self.store.write_json(FILE, latest, "MIDI-Zuordnung gelernt")
        threading.Thread(target=run, daemon=True).start()

    def _dispatch(self, b: Binding, kind: str, ch: int, num: int, val: int) -> None:
        k = kind_of(b.action)
        params = dict(b.params)
        if k == "fader":
            if kind != "cc" and kind != "note_on":
                return
            params["value"] = round(val / 127.0, 4)
            self.run_action(b.action, params)
            return
        # Taste: Note an / CC ≥ 64 = gedrückt, Note aus / CC < 64 = losgelassen
        key = (ch, num, kind == "cc")
        if kind == "cc":
            pressed = val >= 64
            was = key in self._cc_down
            if pressed == was:
                return
            (self._cc_down.add if pressed else self._cc_down.discard)(key)
        else:
            pressed = kind == "note_on"
        if b.velocity and pressed and kind == "note_on" and b.action in VELOCITY_ACTIONS:
            params["level"] = velocity_level(val)
        if k == "hold":
            self.run_action(b.action, {**params, "on": pressed})
        elif pressed:
            self.run_action(b.action, params)

    # ---------- Ausgang ----------

    def triggers(self, trig: frozenset) -> None:
        """Aus der Render-Schleife: Beat/Takt/Drop dieses Bilds. Muss schnell zurückkehren."""
        if trig and self._out is not None:
            self._triggers.append(trig)
            self._wake.set()

    def send_test(self, what: str) -> None:
        """Ein Signal von Hand senden, zum Anlernen im Zielprogramm."""
        with self._lock:
            if self._out is None:
                raise RuntimeError("Kein Ausgang offen")
            if what.startswith("cc:"):
                c = self.config.out.cc.get(what[3:])
                if c is None:
                    raise KeyError(what)
                # Voll ausschlagen; der echte Pegel kommt danach von selbst wieder (Wert vergessen)
                self._send([0xB0 | (self.config.out.channel - 1), c.number, 127])
                self._cc_sent.pop(c.number, None)
                return
            if what.startswith("scene:"):
                note = self.config.out.scenes.get(what[6:])
                if note is None:
                    raise KeyError(what)
            elif what in self.config.out.events:
                note = self.config.out.events[what].note
            else:
                raise KeyError(what)
            self._pulse(note)

    def _send(self, data: list[int]) -> None:
        if self._out is None:
            return
        try:
            self._out.send(data)
        except Exception as e:
            self.errors["output"] = f"Senden fehlgeschlagen: {e}"
            self._close("_out")

    def _note(self, note: int, on: bool) -> None:
        ch = self.config.out.channel - 1
        self._send([(0x90 if on else 0x80) | ch, note, 127 if on else 0])

    def _pulse(self, note: int) -> None:
        self._note(note, True)
        heapq.heappush(self._offs, (time.monotonic() + PULSE_S, (note, self.config.out.channel, 0)))
        self._wake.set()

    def _worker(self) -> None:
        while not self._stop.is_set():
            timeout = 0.02
            due = [t for ts in self._rate_sched.values() for t in ts[:1]]
            if self._offs:
                due.append(self._offs[0][0])
            if due:
                timeout = max(0.0, min(timeout, min(due) - time.monotonic()))
            self._wake.wait(timeout)
            self._wake.clear()
            try:
                self._step()
            except Exception as e:   # nie den Thread verlieren
                log.warning("MIDI: %s", e)

    def _step(self) -> None:
        now = time.monotonic()
        if self._out is None and self._fb is None and not self._offs:
            self._triggers.clear()
            self._last_state = {}
            return   # nichts angeschlossen: Zustand gar nicht erst abfragen
        try:
            state = self.state_fn()
        except Exception:
            state = {}
        with self._lock:
            while self._offs and self._offs[0][0] <= now:
                _, (note, _ch, _) = heapq.heappop(self._offs)
                self._note(note, False)
            if self._out is not None:
                ev = self.config.out.events
                sec = state.get("section")
                ok = lambda name: name in ev and ev[name].on and ev[name].when in ("always", sec)   # noqa: E731
                for name, times in self._rate_sched.items():
                    while times and times[0] <= now:
                        times.pop(0)
                        if ok(name):
                            self._pulse(ev[name].note)
                while self._triggers:
                    trig = self._triggers.popleft()
                    if "bar" in trig:
                        self._rate_n["beat"] = -1   # die Eins zählt als erster Beat: ½ sendet auf 1 und 3
                    for name in PULSE_EVENTS:
                        if name in trig and ok(name):
                            if name in RATE_EVENTS and ev[name].rate != 1.0:
                                self._rate_pulse(name, ev[name], now)
                            else:
                                self._pulse(ev[name].note)
                last = self._last_state
                prev_sec = last.get("section")
                if prev_sec is not None and sec != prev_sec:
                    if sec == "buildup" and ok("buildup"):
                        self._pulse(ev["buildup"].note)
                    if sec == "breakdown" and ok("breakdown"):
                        self._pulse(ev["breakdown"].note)
                    if sec == "quiet" and ok("quiet"):
                        self._pulse(ev["quiet"].note)
                    if sec == "silence" and ok("silence"):
                        self._pulse(ev["silence"].note)
                    if prev_sec == "silence" and "music_on" in ev and ev["music_on"].on \
                            and ev["music_on"].when in ("always", sec):
                        self._pulse(ev["music_on"].note)
                for name in ("flash", "strobe", "blackout", "frozen"):
                    on, before = bool(state.get(name)), bool(last.get(name))
                    if name in last and on != before and ev[name].on:
                        self._note(ev[name].note, on)
                scene = state.get("scene")
                if "scene" in last and scene != last.get("scene") and scene and self.config.out.scenes_on:
                    note = self.config.out.scenes.get(scene)
                    if note is not None:
                        self._pulse(note)
                self._last_state = dict(state)
                self._send_levels(now)
            else:
                self._triggers.clear()
            if self._fb is not None and self.config.feedback:
                self._feedback(state)

    def _period(self, name: str, now: float) -> float | None:
        """Abstand zwischen zwei Beats bzw. Takten: aus dem erkannten Tempo, sonst aus dem letzten Abstand."""
        last = self._rate_t.get(name)
        self._rate_t[name] = now
        bpm = 0.0
        if self.tempo_fn is not None:
            try:
                bpm = float(self.tempo_fn()[0])
            except Exception:
                bpm = 0.0
        if bpm > 20:
            return 60.0 / bpm * (4 if name == "bar" else 1)
        if last is not None and 0.1 < now - last < 10:
            return now - last
        return None

    def _rate_pulse(self, name: str, e: OutEvent, now: float) -> None:
        """Beat/Takt mit Tempo-Option: ½/¼ lassen Signale aus, 2×/4× planen Zwischen-Signale bis zum nächsten."""
        period = self._period(name, now)
        n = self._rate_n.get(name, -1) + 1
        self._rate_n[name] = n
        if e.rate < 1:
            if n % round(1 / e.rate) == 0:
                self._pulse(e.note)
            return
        self._pulse(e.note)
        steps = round(e.rate)
        self._rate_sched[name] = [now + period * k / steps for k in range(1, steps)] if period else []
        self._wake.set()

    def _send_levels(self, now: float) -> None:
        """Bandpegel als Regler (CC, 0–127) an andere Programme. Nur geänderte Werte, höchstens alle CC_MIN_S."""
        cc = {k: c for k, c in self.config.out.cc.items() if c.on}
        if not cc or self.levels_fn is None or now - self._cc_t < CC_MIN_S:
            return
        try:
            levels = self.levels_fn()
        except Exception:
            return
        self._cc_t = now
        ch = self.config.out.channel - 1
        for key, c in cc.items():
            val = max(0, min(127, round(float(levels.get(key, 0.0)) * 127)))
            if self._cc_sent.get(c.number) == val:
                continue
            self._cc_sent[c.number] = val
            self._send([0xB0 | ch, c.number, val])

    def _feedback(self, state: dict) -> None:
        """Pads des Controllers leuchten lassen: Note mit feedback_on (Standard 127) = an, feedback_off = aus.
        Bei vielen Controllern wählt der Wert die LED-Farbe; pro Zuordnung lässt sich ein eigener Wert setzen."""
        off_groups = set(state.get("groups_off") or [])
        for b in self.config.bindings:
            if not b.msg or b.msg.type != "note":
                continue
            if b.action == "scene.activate":
                lit = state.get("scene") == b.params.get("scene")
            elif b.action == "blackout.toggle":
                lit = bool(state.get("blackout"))
            elif b.action == "live.freeze_toggle":
                lit = bool(state.get("frozen"))
            elif b.action == "live.flash":
                lit = bool(state.get("flash"))
            elif b.action == "live.strobe":
                lit = bool(state.get("strobe"))
            elif b.action == "group.toggle":
                lit = b.params.get("group") not in off_groups
            elif b.action == "pad.press":
                lit = b.params.get("slot") in (state.get("pads") or [])
            elif b.action == "room.toggle":
                lit = bool(state.get("room"))
            else:
                continue
            key = (b.msg.channel, b.msg.number)
            val = (b.led or self.config.feedback_on) if lit else self.config.feedback_off
            if self._fb_sent.get(key) == val:
                continue
            self._fb_sent[key] = val
            try:
                ch = b.msg.channel - 1
                # Note-On mit Wert > 0 färbt, Note-Off löscht; ein „aus“-Wert > 0 (gedimmt) braucht Note-On
                self._fb.send([(0x90 if val > 0 else 0x80) | ch, b.msg.number, val])
            except Exception as e:
                log.info("LED-Rückmeldung fehlgeschlagen: %s", e)
                self._close("_fb")
                self._fb_name = None
                return

    def _clock(self) -> None:
        """MIDI Clock: 24 Impulse pro Viertel, im Gleichschritt mit der Taktuhr (inkl. Licht-Vorlauf)."""
        last_tick: int | None = None
        while not self._stop.is_set():
            if self._out is None or not self.config.out.clock or self.tempo_fn is None:
                last_tick = None
                self._stop.wait(0.05)
                continue
            try:
                bpm, pos = self.tempo_fn()
            except Exception:
                self._stop.wait(0.05)
                continue
            if bpm <= 0:
                self._stop.wait(0.05)
                continue
            tick = int(pos * 24)
            if last_tick is None or tick < last_tick or tick - last_tick > 48:
                last_tick = tick        # Sprung (Tap, Spulen): ohne Nachholen weiter
            while last_tick < tick:
                last_tick += 1
                with self._lock:
                    self._send([0xF8])
            # bis kurz vor den nächsten Impuls schlafen
            wait = ((tick + 1) / 24 - pos) * 60.0 / bpm
            self._stop.wait(min(max(wait, 0.0005), 0.02))
