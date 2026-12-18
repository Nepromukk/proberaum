"""Audio-Zentrale: Quelle, Analyse, Taktuhr, Aufnahme, Fader. Liefert der Render-Schleife pro Bild
den Kontext (Pegel, Beat/Takt/Drop-Impulse, Build-up, Beat-Position).

Zeitbezug: Die Analyse läuft in Audio-Zeit. Zu jedem verarbeiteten Block merken wir uns, wann er
(monoton gemessen) zu hören war. Daraus ergibt sich die aktuelle Audio-Zeit für die Render-Schleife.

Licht-Vorlauf (latency_comp_ms): So lange braucht ein Bild vom Rechnen bis zu den LEDs (WLAN, WLED,
LED-Ausgabe). Um so viel früher wird gerechnet:
- Taktuhr (Beat, Takt, synchronisierte Ebenen): immer, sie ist ja eine Vorhersage.
- Datei: alles, auch Pegel und Drops, denn die Blöcke sind vor dem Hören schon da.
- Live-Eingang: Pegel und Drops nicht, die Zukunft kennt hier niemand.
"""

from __future__ import annotations

import bisect
import io
import json
import platform
import zipfile
import logging
import math
import re
import threading
import time
from datetime import datetime
from pathlib import Path
from typing import Any

import numpy as np

from ..effects.modulation import ModContext
from ..models import AudioSettings
from . import calibrate, offline, sources
from .analysis import HOP, Analyzer, Snapshot, mono, aubio
from .sources import FilePlayer, LiveInput, Recorder, list_devices, open_input
from .tempo import TempoTracker

log = logging.getLogger(__name__)

AUDIO_EXT = {".wav", ".flac", ".mp3", ".ogg", ".aiff", ".aif"}
SAFE_NAME = re.compile(r"^[^/\\:*?\"<>|]{1,200}$")


class AudioError(ValueError):
    """Bedienfehler oder Gerät nicht verfügbar. Meldung ist für Menschen gedacht."""



# Schläge im Takt (in Beats ab der Takt-Eins). DnB Two-Step: Kick 1, Snare 2, Kick „3 und“, Snare 4.
BEAT_GRIDS = {"straight": (0.0, 1.0, 2.0, 3.0), "twostep": (0.0, 1.0, 2.5, 3.0)}


def grid_crossed(last_b: float, b: float, grid: str) -> bool:
    """Liegt zwischen zwei Positionen (Beats ab Takt-Eins, fortlaufend) ein Schlag des Rasters?"""
    for off in BEAT_GRIDS.get(grid, BEAT_GRIDS["straight"]):
        if math.floor((b - off) / 4.0) > math.floor((last_b - off) / 4.0):
            return True
    return False


def next_grid_in(b: float, grid: str) -> float:
    """Beats bis zum nächsten Schlag des Rasters."""
    in_bar = b % 4.0
    return min(((off - in_bar) % 4.0) or 4.0 for off in BEAT_GRIDS.get(grid, BEAT_GRIDS["straight"]))

class AudioEngine:
    # Gerät ausgesteckt: so oft prüfen, ob die Quelle noch liefert, und so oft neu verbinden
    WATCH_S = 0.5
    RETRY_S = 3.0

    def __init__(self, settings: AudioSettings, files_dir: Path):
        self.s = settings
        sources.configure_asio(settings.asio)
        self.files_dir = Path(files_dir)
        self.tracker = TempoTracker(settings.default_bpm, settings.bpm_min, settings.bpm_max)
        self.analyzer: Analyzer | None = None
        self.source: LiveInput | FilePlayer | None = None
        self.recorder: Recorder | None = None
        self._tempo_log: list[dict] | None = None
        self._song_lock = threading.Lock()
        self._calib: tuple[str, str, dict] | None = None   # (Datei, Einstellungs-Schlüssel, Messung)
        self.faders = [0.0, 0.0, 0.0, 0.0]
        self.error: str | None = None
        self._lock = threading.RLock()
        self._mono0 = time.monotonic()
        self._map: tuple[float, float] | None = None   # (monotone Zeit, Audio-Zeit) des letzten Blocks
        self._last_pos: float | None = None
        self._last_bar: float | None = None
        self._last_drops = 0
        self._last_hits: dict[str, int] = {}
        self._timeline: dict | None = None
        self._analysis: dict[str, Any] = {"state": "none"}
        self._analysis_cancel = threading.Event()
        self.wake: Any = None                     # von der Render-Schleife gesetzt: sofort ein Bild rechnen
        self._last_block_mono: float | None = None
        self._lat_avg = 0.0                       # gemessen: Ton am Eingang → Bild gerechnet (ms)
        self._lat_max = 0.0
        self._live_spec: str | None = None        # womit der Live-Eingang gestartet wurde (None = aus Einstellungen)
        # Gerät weg (ausgesteckt): {"kind": "live"|"output", "name", "spec", "since", "next", "player"}
        self._lost: dict[str, Any] | None = None
        self._closing: list[threading.Thread] = []  # tote Streams, die im Hintergrund geschlossen werden
        self._watch_stop = threading.Event()
        threading.Thread(target=self._watchdog, name="audio-watchdog", daemon=True).start()

    # ---------- Zeit ----------

    @property
    def lookahead(self) -> float:
        """Licht-Vorlauf in Sekunden."""
        return self.s.latency_comp_ms / 1000.0

    def audio_now(self, mono_t: float | None = None) -> float:
        mono_t = time.monotonic() if mono_t is None else mono_t
        m = self._map
        if m is None:
            return mono_t - self._mono0
        return m[1] + (mono_t - m[0])  # auch pausiert: die Uhr läuft im letzten Tempo frei weiter

    # ---------- Quellen ----------

    def _new_analyzer(self, sr: int) -> None:
        self.analyzer = Analyzer(sr, self.s, self.tracker, on_event=self._on_analysis_event)
        self._last_drops = 0
        self._last_hits = {}
        self._lat_avg = self._lat_max = 0.0
        self._last_block_mono = None

    def _on_analysis_event(self, kind: str) -> None:
        if self.wake is not None:
            self.wake()

    def stop_source(self) -> None:
        with self._lock:
            self._lost = None   # bewusst gestoppt oder neue Quelle: nicht mehr neu verbinden
            self.stop_recording()
            if self.source is not None:
                try:
                    self.source.stop()
                except Exception:
                    log.exception("Quelle ließ sich nicht sauber stoppen")
            self._detach()

    def _detach(self) -> None:
        """Quelle abhängen: Pegel auf 0, die Uhr läuft nahtlos frei weiter."""
        self.source = None
        self.analyzer = None
        now = time.monotonic()
        t = self.audio_now(now)
        self._map = None
        self._mono0 = now - t

    def start_live(self, device: str | None = None, retry: bool = False) -> None:
        """Live-Eingang öffnen. retry: geht es nicht (Gerät noch nicht da), im Hintergrund weiter versuchen."""
        with self._lock:
            self.stop_source()
            self._live_spec = device
            try:
                self._open_live(device)
            except Exception as e:
                self.error = str(e)
                if retry:
                    self._mark_lost("live", device or self.s.input_device or "Standard")
                raise AudioError(str(e)) from e

    def _open_live(self, device: str | None) -> None:
        src = open_input(device if device is not None else self.s.input_device, self._on_block,
                         exclusive=self.s.wasapi_exclusive)
        self._new_analyzer(src.sr)
        self.analyzer.reset_time(self.audio_now())
        self.source = src
        self.error = None

    # ---------- Gerät ausgesteckt / Geräte neu einlesen ----------

    def _mark_lost(self, kind: str, name: str, player: FilePlayer | None = None) -> None:
        now = time.monotonic()
        self._lost = {"kind": kind, "name": name, "since": now, "next": now + self.RETRY_S, "player": player}
        if kind == "live":
            self.error = (f"Eingang „{name}“ ist weg (ausgesteckt?). Sobald er wieder da ist, geht es von selbst "
                          "weiter. Sonst ↻ neben der Auswahl drücken.")

    def _close_later(self, close) -> None:
        """Totes Gerät im Hintergrund schließen: Manche Treiber hängen dabei, das darf nichts aufhalten."""
        def run():
            try:
                with sources.com_apartment():   # Windows: der Treiber erwartet COM auch beim Schließen
                    close()
            except Exception as e:
                log.info("Getrenntes Audiogerät ließ sich nicht sauber schließen: %s", e)
        t = threading.Thread(target=run, name="audio-close", daemon=True)
        t.start()
        self._closing.append(t)

    def _rescan(self) -> None:
        """Geräte neu einlesen (nur, wenn kein Stream von sounddevice mehr offen ist)."""
        for t in self._closing:
            t.join(timeout=1.0)
        self._closing = [t for t in self._closing if t.is_alive()]
        if self._closing:
            raise AudioError("Der Audio-Treiber hängt nach dem Ausstecken. Bitte das Programm neu starten.")
        try:
            sources.rescan()
        except RuntimeError:
            pass   # kein PortAudio: nur das Mithören, das liest ohnehin frisch ein
        except Exception as e:
            raise AudioError(f"Geräte ließen sich nicht neu einlesen: {e}") from e

    def _watchdog(self) -> None:
        while not self._watch_stop.wait(self.WATCH_S):
            if not self._lock.acquire(timeout=0.2):
                continue   # gerade wird umgeschaltet
            try:
                self._check_source()
            except Exception:
                log.exception("Fehler bei der Überwachung der Audioquelle")
            finally:
                self._lock.release()

    def _check_source(self) -> None:
        src = self.source
        alive = getattr(src, "alive", None)
        if src is not None and src.kind == "live" and alive is not None and not alive():
            log.warning("Audio-Eingang %s liefert nichts mehr (ausgesteckt?)", src.device_name)
            self.stop_recording()
            self._detach()
            self._close_later(src.stop)
            self._mark_lost("live", src.device_name)
        elif isinstance(src, FilePlayer) and src.out is not None and not src.output_alive():
            name = src.out_name or "Standard"
            log.warning("Audio-Ausgabe %s ist weg (ausgesteckt?), Datei läuft stumm weiter", name)
            old = src.drop_output(f"Ausgabe „{name}“ ist weg (ausgesteckt?), spielt stumm weiter. "
                                  "Sobald sie wieder da ist, ist der Ton zurück.")
            self._close_later(lambda: sources._close_stream(old, False))
            self._mark_lost("output", name, src)
        lost = self._lost
        if lost is not None and time.monotonic() >= lost["next"]:
            self._reconnect(lost)

    def _reconnect(self, lost: dict[str, Any]) -> bool:
        """Getrenntes Gerät wieder öffnen. True, wenn es geklappt hat (sonst später noch einmal)."""
        try:
            if lost["kind"] == "live":
                if self.source is not None:   # inzwischen läuft etwas anderes
                    self._lost = None
                    return False
                spec = self._live_spec if self._live_spec is not None else self.s.input_device
                if not sources.loopback.is_loopback(spec):
                    self._rescan()
                self._open_live(self._live_spec)
                log.info("Audio-Eingang %s wieder verbunden", self.source.device_name)
            else:
                p = lost["player"]
                if self.source is not p or p.out is not None:
                    self._lost = None
                    return False
                self._rescan()
                p.attach_output(self.s.output_device)
                log.info("Audio-Ausgabe %s wieder verbunden", p.out_name)
        except Exception as e:
            lost["next"] = time.monotonic() + self.RETRY_S
            lost["last_error"] = str(e)
            return False
        self._lost = None
        return True

    def refresh_devices(self) -> dict:
        """Knopf ↻: Geräte neu einlesen. Ein laufender Eingang bzw. die Ausgabe einer Datei wird dafür kurz
        geschlossen und gleich wieder geöffnet, ein getrenntes Gerät sofort neu gesucht."""
        note = None
        with self._lock:
            src = self.source
            if self._lost is not None:
                ok = self._reconnect(self._lost)
                if ok:
                    note = "Wieder verbunden"
                elif self._lost is not None and self._lost.get("last_error"):
                    note = f"Noch nicht wieder da: {self._lost['last_error']}"
            elif isinstance(src, LiveInput):
                spec, rec = self._live_spec, self.recorder is not None
                self.stop_recording()
                if src.alive():
                    src.stop()
                else:
                    self._close_later(src.stop)
                self._detach()
                try:
                    self._rescan()
                    self._open_live(spec)
                    note = "Eingang neu geöffnet" + (" (Aufnahme dabei beendet)" if rec else "")
                except Exception as e:
                    self._mark_lost("live", src.device_name)
                    note = f"Eingang nicht wieder geöffnet: {e}"
            elif isinstance(src, FilePlayer) and src.play_output:
                alive = src.output_alive()
                old = src.drop_output(None)
                if old is not None and alive:
                    try:
                        sources._close_stream(old, True)
                    except Exception:
                        pass
                elif old is not None:
                    self._close_later(lambda: sources._close_stream(old, False))
                try:
                    self._rescan()
                    src.attach_output(self.s.output_device)
                except Exception as e:
                    src.out_error = f"Ausgabe nicht geöffnet, spielt stumm: {e}"
                    self._mark_lost("output", self.s.output_device or "Standard", src)
                    note = src.out_error
            else:
                self._rescan()
        return {**list_devices(), "result": note}

    def open_file(self, name: str) -> dict:
        path = self._file_path(name)
        with self._lock:
            self.stop_source()
            try:
                player = FilePlayer(path, self._on_block, self.s.output_device, self.s.play_output,
                                    on_jump=self._on_jump, lookahead=self.lookahead)
            except Exception as e:
                self.error = f"Datei lässt sich nicht öffnen: {e}"
                raise AudioError(self.error) from e
            self._new_analyzer(player.sr)
            self.analyzer.reset_time(0.0)
            self.tracker.reset_phase(0.0)
            self._map = (time.monotonic(), 0.0)
            self.source = player
            self.error = None
            self._timeline = offline.load_cached(path, self.s)
            if self._timeline is None:
                self._start_analysis(path)
            else:
                self._analysis = {"state": "done", "progress": 1.0}
            return player.status()

    def _on_jump(self, t: float) -> None:
        if self.analyzer is not None:
            self.analyzer.reset_time(t)
            self._restore(t)
        self._map = (time.monotonic(), t)
        self._last_pos = None
        self._last_bar = None

    def _restore(self, t: float) -> None:
        """Nach einem Sprung in der Datei: Vorgeschichte aus der Vorab-Analyse übernehmen.

        Sonst wüsste die Analyse nach dem Springen nicht, wie laut der Bass normalerweise ist
        oder dass gerade ein Breakdown läuft, und würde den nächsten Drop verpassen.
        Die Taktuhr rastet auf den bekannten Taktstrich ein.
        """
        tl = self._timeline
        if not tl or not tl.get("states") or self.analyzer is None:
            return
        states = tl["states"]
        i = bisect.bisect_right([st["t"] for st in states], t) - 1
        if i < 0:
            return
        st = states[i]
        self.analyzer.import_state(st, t)
        if not self.tracker.manual:
            bars = tl.get("bars") or []
            j = bisect.bisect_right(bars, t) - 1
            self.tracker.bar_offset = st["bar_offset"]
            if j >= 0 and t - bars[j] < 8 * 240.0 / max(st["bpm"], 1):
                # Taktstrich bei bars[j]: dort ist die Beat-Position ein Vielfaches von 4 (+ Versatz)
                self.tracker.align_bar(bars[j], st["bpm"], st["bar_offset"])

    def _on_block(self, block: np.ndarray, mono_end: float, audio_end: float | None) -> None:
        a = self.analyzer
        if a is None:
            return
        due = mono_end
        if isinstance(self.source, FilePlayer):
            # Datei: um den Licht-Vorlauf vor dem Hören auswerten, dann leuchtet es genau mit dem Ton
            due = mono_end - self.lookahead
            delay = due - time.monotonic()
            if 0 < delay < 1.0:
                time.sleep(delay)
        m = mono(block)
        if audio_end is not None and abs((audio_end - len(m) / a.sr) - a.t) > 0.05:
            a.reset_time(audio_end - len(m) / a.sr)
        a.process(m)
        self._map = (mono_end, a.t)
        self._last_block_mono = due
        rec = self.recorder
        if rec is not None:
            rec.write(block)
            tlog = self._tempo_log
            if tlog is not None and (not tlog or a.t - tlog[-1]["t"] >= 0.5):
                tr, snap = self.tracker, a.snapshot()
                tlog.append({"t": round(a.t, 2), "bpm": round(tr.bpm, 2), "conf": round(tr.tempo_confidence, 2),
                            "src": tr.source, "manual": tr.manual, "aubio_conf": round(tr.confidence, 2),
                            "db": round(snap.level_db, 1), "section": snap.section})

    # ---------- Datei-Steuerung ----------

    def _player(self) -> FilePlayer:
        if not isinstance(self.source, FilePlayer):
            raise AudioError("Keine Datei geöffnet")
        return self.source

    def play(self, on: bool) -> None:
        p = self._player()
        if on and not p.playing:
            # Uhr auf die Dateiposition setzen, damit die Phase nicht springt
            self._on_jump(p.position)
        p.play(on)

    def seek(self, t: float) -> None:
        self._player().seek(t)

    def set_loop(self, start: float | None, end: float | None) -> None:
        self._player().set_loop(start, end)

    def jump_to_next_drop(self, lead_bars: float = 4) -> float | None:
        """Ein paar Takte vor den nächsten Drop springen (zum Feintuning)."""
        p = self._player()
        tl = self._timeline or {}
        drops = [e["t"] for e in tl.get("events", []) if e["kind"] == "drop"]
        lead = lead_bars * 4 * 60.0 / max(self.tracker.bpm, 1)
        upcoming = [d for d in drops if d - lead > p.position + 0.5] or drops
        if not upcoming:
            return None
        target = max(0.0, upcoming[0] - lead)
        p.seek(target)
        return target

    # ---------- Aufnahme ----------

    def start_recording(self) -> str:
        with self._lock:
            if getattr(self.source, "kind", None) != "live":
                raise AudioError("Aufnehmen geht nur vom Live-Eingang")
            if self.recorder is not None:
                return self.recorder.path.name
            name = datetime.now().strftime("aufnahme-%Y-%m-%d-%H%M%S.flac")
            self.recorder = Recorder(self.files_dir / name, self.source.sr, self.source.channels)
            self._tempo_log = []
            return name

    def stop_recording(self) -> str | None:
        with self._lock:
            rec, self.recorder = self.recorder, None
            tlog, self._tempo_log = self._tempo_log, None
        if rec is None:
            return None
        rec.close()
        # Tempo-Protokoll neben der Aufnahme: damit lässt sich die Erkennung später genau nachvollziehen
        info = {"file": rec.path.name, "samplerate": rec.sr, "aubio": aubio is not None,
                "python": platform.python_version(), "system": platform.platform(),
                "settings": self.s.model_dump(mode="json"), "log": tlog or []}
        try:
            rec.path.with_name(rec.path.name + ".tempo.json").write_text(json.dumps(info, ensure_ascii=False, indent=1),
                                                                         encoding="utf-8")
        except OSError:
            log.exception("Tempo-Protokoll nicht geschrieben")
        return rec.path.name

    # ---------- Tempo & Fader ----------

    def tap(self) -> None:
        self.tracker.tap(self.audio_now())

    def set_bpm(self, bpm: float) -> None:
        self.tracker.set_bpm(float(bpm), self.audio_now(), manual=True)

    def auto_tempo(self) -> None:
        self.tracker.auto()

    def set_fader(self, index: int, value: float) -> None:
        if not 1 <= index <= 4:
            raise AudioError("Fader 1–4")
        self.faders[index - 1] = float(min(1.0, max(0.0, value)))

    def update_settings(self, s: AudioSettings) -> None:
        changed = offline.settings_key(s) != offline.settings_key(self.s)
        self.s = s
        sources.configure_asio(s.asio)
        self.tracker.lo, self.tracker.hi = s.bpm_min, s.bpm_max
        if self.analyzer is not None:
            self.analyzer.s = s
        # Zeitleiste (Breakdowns, Drops) passt nicht mehr zu den neuen Schwellen: neu analysieren
        p = self.source
        if changed and isinstance(p, FilePlayer):
            cached = offline.load_cached(p.path, s)
            if cached is not None:
                self._analysis_cancel.set()
                self._timeline = cached
                self._analysis = {"state": "done", "progress": 1.0}
            else:
                self._start_analysis(p.path)

    # ---------- Für die Render-Schleife ----------

    def next_event_in(self) -> float | None:
        """Sekunden bis zum nächsten Beat (inkl. Licht-Vorlauf), damit genau dann ein Bild entsteht."""
        bpm = self.tracker.bpm
        if bpm <= 0:
            return None
        b = self.tracker.bar_position(self.audio_now() + self.lookahead) * 4.0
        return next_grid_in(b, self.s.beat_grid) * 60.0 / bpm

    def context(self, dt: float) -> ModContext:
        a = self.analyzer
        if a is not None and self._last_block_mono is not None:
            age = (time.monotonic() - self._last_block_mono) * 1000.0
            if 0 <= age < 1000:
                self._lat_avg = age if self._lat_avg == 0 else self._lat_avg * 0.98 + age * 0.02
                self._lat_max = max(age, self._lat_max * 0.995)
        snap = a.snapshot() if a is not None else Snapshot()
        active = a is not None and (not isinstance(self.source, FilePlayer) or self.source.playing)
        now = self.audio_now() + self.lookahead
        pos = self.tracker.position(now)
        bar = self.tracker.bar_position(now)
        triggers = set()
        if (self._last_pos is not None and self._last_bar is not None and 0 < pos - self._last_pos < 1.5
                and grid_crossed(self._last_bar * 4.0, bar * 4.0, self.s.beat_grid)):
            triggers.add("beat")
        if self._last_bar is not None and 0 < bar - self._last_bar < 0.5 and math.floor(bar) > math.floor(self._last_bar):
            triggers.add("bar")
        if snap.drops > self._last_drops:
            triggers.add("drop")
        self._last_drops = snap.drops
        for k, n in snap.hits.items():
            if n > self._last_hits.get(k, n):
                triggers.add(k)
        self._last_hits = dict(snap.hits)
        self._last_pos, self._last_bar = pos, bar
        levels = snap.levels if active else {k: 0.0 for k in snap.levels}
        buildup = snap.buildup if active and snap.section in ("breakdown", "buildup") else 0.0
        return ModContext(levels=dict(levels), triggers=frozenset(triggers), buildup=buildup,
                          beat_pos=bar * 4.0, bpm=self.tracker.bpm, faders=tuple(self.faders),
                          section=snap.section if active else "silence")

    # ---------- Zustand ----------

    def status(self) -> dict:
        a = self.analyzer
        snap = a.snapshot() if a is not None else Snapshot()
        now = self.audio_now()
        src = self.source.status() if self.source is not None else {"kind": "off"}
        lost = self._lost
        return {
            "source": src,
            "error": self.error,
            # Gerät ausgesteckt, wird gesucht: was und seit wann (Sekunden)
            "reconnecting": {"kind": lost["kind"], "device": lost["name"],
                             "seconds": round(time.monotonic() - lost["since"])} if lost else None,
            "asio": sources.asio_status(),
            "aubio": aubio is not None,
            "bpm": round(self.tracker.bpm, 2),
            "manual": self.tracker.manual,
            "confidence": round(self.tracker.tempo_confidence, 2),
            "tempo_outside": a.tempo_outside if a is not None else None,   # Tempo wohl außerhalb BPM min/max
            "beat_confidence": round(self.tracker.confidence, 2),
            "tempo_source": self.tracker.source,
            "beat_pos": round(self.tracker.bar_position(now) * 4.0, 4),
            "levels": snap.levels,
            "level_mode": self.s.level_mode,
            "db": snap.db,
            "bass_slow_db": snap.bass_slow_db,
            "bass_fast_db": snap.bass_fast_db,
            "hm_db": snap.hm_db,
            "ratio_fast": snap.ratio_fast,
            "ratio_slow": snap.ratio_slow,
            "level_db": round(snap.level_db, 1),
            "spectrum": a.spectrum() if a is not None and self.source is not None else [],
            "clipping": snap.clipping,
            "section": snap.section,
            "buildup": round(snap.buildup, 3),
            "drops": snap.drops,
            "hits": a.hit_status() if a is not None else None,
            "recording": {"file": self.recorder.path.name, "seconds": round(self.recorder.seconds, 1)}
            if self.recorder else None,
            "faders": self.faders,
            "latency": {
                "input_ms": src.get("latency_ms") if src.get("kind") == "live" else 0.0,
                "block_ms": round(HOP / (a.sr if a else 44100) * 1000, 1),
                "to_frame_avg_ms": round(self._lat_avg, 1),
                "to_frame_max_ms": round(self._lat_max, 1),
                "lookahead_ms": round(self.s.latency_comp_ms),
                # Datei: Analyse wirklich so früh möglich, wie der Ausgabepuffer erlaubt?
                "lookahead_ok": not isinstance(self.source, FilePlayer) or self.source.out is None
                or self.source.latency >= self.lookahead,
            },
            "analysis": self._analysis,
        }

    # ---------- Dateien ----------

    def _file_path(self, name: str) -> Path:
        if not SAFE_NAME.match(name) or name.startswith("."):
            raise AudioError("Ungültiger Dateiname")
        p = (self.files_dir / name).resolve()
        if p.parent != self.files_dir.resolve() or not p.is_file():
            raise AudioError(f"Datei '{name}' gibt es nicht")
        return p

    def song(self, name: str) -> dict:
        """Song analysieren (aus dem Zwischenspeicher oder jetzt): Pegel pro Takt, Aufbau, Log für die KI."""
        p = self._file_path(name)
        with self._song_lock:
            result = offline.load_cached(p, self.s) or offline.analyze_file(p, self.s)
        song = result.get("song") or {}
        return {"file": p.name, "duration": result["duration"], "bpm": result["bpm"],
                "keys": song.get("keys", []), "names": song.get("names", {}),
                "per_bar": song.get("per_bar", []), "structure": offline.song_structure(result),
                "text": offline.song_log_text(result)}

    # ---------- Pegel einmessen ----------

    def _calib_key(self) -> str:
        s = self.s
        return json.dumps([[(b.id, b.lo_hz, b.hi_hz) for b in s.bands], s.gain_db, s.level_attack_ms,
                           s.level_release_ms, s.noise_floor_db, s.section_bands, s.buildup_bands,
                           s.breakdown_ratio, s.min_breakdown_s, s.min_breakdown_unit, s.drop_ratio])

    def _measure(self, name: str) -> tuple[Path, dict]:
        p = self._file_path(name)
        key = self._calib_key()
        with self._song_lock:
            if self._calib is None or self._calib[:2] != (p.name, key):
                self._calib = (p.name, key, calibrate.collect(p, self.s))
            return p, self._calib[2]

    def calibrate(self, name: str, punch: str = "normal", values: dict | None = None) -> dict:
        """Pegel einmessen: Vorschlag (oder übergebene Werte) mit Vorschau vorher/nachher."""
        punch = punch if punch in calibrate.PUNCH else "normal"
        p, m = self._measure(name)
        proposal = calibrate.suggest(m, self.s, punch)
        try:
            proposed = calibrate.merged(self.s, values if values is not None else proposal)
        except ValueError as e:
            raise AudioError(f"Werte ungültig: {e}") from None
        shown = {"level_mode": "fixed", "bands": [b.model_dump(mode="json") for b in proposed.bands],
                 "volume_range": proposed.volume_range.model_dump(mode="json"),
                 **{k: getattr(proposed, k) for k in calibrate.SECTION_KEYS}}
        with self._song_lock:
            prev = calibrate.preview(p, m, self.s, proposed)
        return {"file": p.name, "duration": m["duration"], "punch": punch, "keys": m["keys"], "names": m["names"],
                "stats": calibrate.stats(m), "proposal": shown, "preview": prev,
                "current": {"level_mode": self.s.level_mode, "bands": [b.model_dump(mode="json") for b in self.s.bands],
                            "volume_range": self.s.volume_range.model_dump(mode="json"),
                            **{k: getattr(self.s, k) for k in calibrate.SECTION_KEYS}}}

    def calibrate_prompt(self, name: str, punch: str, wish: str) -> str:
        _, m = self._measure(name)
        punch = punch if punch in calibrate.PUNCH else "normal"
        return calibrate.prompt_text(m, self.s, calibrate.suggest(m, self.s, punch), wish)

    def calibrate_answer(self, name: str, text: str, punch: str = "normal") -> dict:
        """KI-Antwort: was sie weglässt, kommt aus dem Programm-Vorschlag (den zeigt auch der Prompt)."""
        _, m = self._measure(name)
        punch = punch if punch in calibrate.PUNCH else "normal"
        try:
            base = calibrate.merged(self.s, calibrate.suggest(m, self.s, punch))
            values, why, notes = calibrate.read_answer(text, base)
        except ValueError as e:
            raise AudioError(str(e)) from None
        return self.calibrate(name, punch, values=values) | {"why": why, "notes": notes}

    def diagnose_zip(self, name: str) -> bytes:
        """Aufnahme plus Tempo-Protokoll als ZIP (zum Weitergeben, wenn die Erkennung spinnt)."""
        p = self._file_path(name)
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w", zipfile.ZIP_STORED) as z:
            z.write(p, p.name)
            extra = p.with_name(p.name + ".tempo.json")
            if extra.is_file():
                z.write(extra, extra.name)
        return buf.getvalue()

    def list_files(self) -> list[dict]:
        if not self.files_dir.is_dir():
            return []
        out = []
        for p in sorted(self.files_dir.iterdir(), key=lambda x: x.stat().st_mtime, reverse=True):
            if p.suffix.lower() in AUDIO_EXT and p.is_file():
                cached = offline.load_cached(p, self.s)
                out.append({"name": p.name, "size": p.stat().st_size,
                            "duration": cached["duration"] if cached else None,
                            "bpm": cached["bpm"] if cached else None,
                            "drops": sum(1 for e in cached["events"] if e["kind"] == "drop") if cached else None,
                            "open": isinstance(self.source, FilePlayer) and self.source.path.name == p.name})
        return out

    def save_upload(self, name: str, stream) -> str:
        name = Path(name).name
        if Path(name).suffix.lower() not in AUDIO_EXT:
            raise AudioError(f"Nur {', '.join(sorted(AUDIO_EXT))}")
        if not SAFE_NAME.match(name):
            raise AudioError("Ungültiger Dateiname")
        self.files_dir.mkdir(parents=True, exist_ok=True)
        target = self.files_dir / name
        stream.save(str(target))
        return name

    def delete_file(self, name: str) -> None:
        p = self._file_path(name)
        if isinstance(self.source, FilePlayer) and self.source.path == p:
            self.stop_source()
        p.unlink()
        offline.cache_path(p).unlink(missing_ok=True)
        p.with_name(p.name + ".tempo.json").unlink(missing_ok=True)

    def timeline(self) -> dict | None:
        """Zeitleiste für die Oberfläche (ohne die internen Analysezustände)."""
        if not self._timeline:
            return None
        return {k: v for k, v in self._timeline.items() if k != "states"}

    def _start_analysis(self, path: Path) -> None:
        self._analysis_cancel.set()
        cancel = threading.Event()
        self._analysis_cancel = cancel
        self._analysis = {"state": "running", "progress": 0.0}
        settings = self.s

        def run():
            try:
                def prog(x):
                    self._analysis = {"state": "running", "progress": round(x, 3)}
                result = offline.analyze_file(path, settings, prog, cancel.is_set)
                if not cancel.is_set():
                    self._timeline = result
                    self._analysis = {"state": "done", "progress": 1.0}
                    p = self.source
                    if isinstance(p, FilePlayer) and p.path == path:
                        self._restore(p.position)
            except InterruptedError:
                pass
            except Exception as e:
                log.exception("Analyse fehlgeschlagen")
                self._analysis = {"state": "error", "error": str(e)}
        threading.Thread(target=run, name="audio-offline", daemon=True).start()

    def devices(self) -> dict:
        return list_devices()

    def check_asio(self, enable: bool) -> dict:
        """ASIO ein-/ausschalten. Beim Einschalten erst testen, ob es auf diesem Rechner sicher lädt."""
        probe = None
        if enable:
            probe = sources.probe_asio()
            if not probe["ok"]:
                raise AudioError(probe["error"])
        sources.configure_asio(enable, probe)
        return sources.asio_status()

    def shutdown(self) -> None:
        self._watch_stop.set()
        self._analysis_cancel.set()
        self.stop_source()
