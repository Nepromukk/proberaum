"""Band-Profile: Frequenzbänder samt Rollen und Erkennung als benannte Sets speichern, laden, teilen.

Ein Profil enthält nur die Analyse-Einstellungen (PROFILE_KEYS), nichts Rechner-Spezifisches wie
Soundkarte, Verstärkung oder Vorlauf. Eigene Profile liegen als `band-profiles/<id>.json` im Datenordner
(versioniert, von Hand lesbar). Dazu kommen fertige Profile für Musikrichtungen (BUILTIN).

Laden führt die Werte des Profils in die Audio-Einstellungen zusammen. Fehlt in einem Profil ein Wert
(fertige Profile lassen z. B. den Pegelmodus weg), bleibt der aktuelle stehen.

Export-Format (Datei zum Teilen):
    {"format": "lichtsteuerung-band-profile", "version": 1, "name": "…", "description": "…", "audio": {…}}
"""

from __future__ import annotations

import json
import re
from typing import Any

from pydantic import ValidationError

from .models import AudioSettings

FOLDER = "band-profiles"
FORMAT = "lichtsteuerung-band-profile"
MAX_NAME = 40
MAX_DESCRIPTION = 200
MAX_PROFILES = 50

# Was zu einem Profil gehört: Bänder, Rollen, Abschnitts-Erkennung, Beat/Tempo, Pegel-Glättung
PROFILE_KEYS: tuple[str, ...] = (
    "bands", "volume_range", "section_bands", "buildup_bands", "synth_bands", "vocal_bands", "hihat_bands",
    "level_mode", "quiet_db", "buildup_db", "drop_db",
    "breakdown_ratio", "min_breakdown_s", "min_breakdown_unit", "breakdown_measure", "section_model", "quiet_phase_s", "quiet_phase_unit", "drop_ratio", "drop_hold_s", "drop_hold_unit",
    "beat_hp_hz", "beat_min_confidence", "bpm_min", "bpm_max", "default_bpm",
    "level_attack_ms", "level_release_ms",
)


def _band(id_: str, name: str, lo: float, hi: float, lo_db: float = -50, hi_db: float = -20) -> dict:
    return {"id": id_, "name": name, "lo_hz": lo, "hi_hz": hi, "lo_db": lo_db, "hi_db": hi_db}


# Fertige Profile. Jedes behält die Bänder bass, mid und high (andere Bereiche, gleiche IDs), damit
# vorhandene Effekte, die diese Quellen nutzen, weiter reagieren. Zusätzliche Bänder sind neue Quellen.
BUILTIN: dict[str, dict[str, Any]] = {
    "neurofunk": {
        "name": "Neurofunk / DnB",
        "description": "174 BPM. Sub trägt Drop und ruhige Stellen, Reese-Bass als Synth, Snare eigenes Band.",
        "audio": {
            "bands": [
                _band("sub", "Sub", 25, 60, -45, -12),
                _band("bass", "Reese", 60, 250, -45, -15),
                _band("mid", "Mitten", 250, 2000),
                _band("snare", "Snare", 2000, 5000, -55, -25),
                _band("high", "Höhen", 5000, 14000, -55, -25),
            ],
            "section_bands": ["sub"], "buildup_bands": ["mid", "snare", "high"],
            "synth_bands": ["bass"], "vocal_bands": ["mid"], "hihat_bands": ["high"],
            "bpm_min": 160, "bpm_max": 200, "default_bpm": 174, "beat_hp_hz": 1000,
            "breakdown_ratio": 0.35, "drop_ratio": 0.6, "drop_hold_s": 16, "drop_hold_unit": "bars",
            "min_breakdown_s": 1, "min_breakdown_unit": "beats",
            "section_model": "dnb", "quiet_phase_s": 1, "quiet_phase_unit": "bars",
            "level_attack_ms": 5, "level_release_ms": 120,
        },
    },
    "dubstep": {
        "name": "Dubstep",
        "description": "140 BPM, Halftime. Sub für Drops, Wobble-Bass und Mitten als Synth.",
        "audio": {
            "bands": [
                _band("sub", "Sub", 25, 60, -45, -12),
                _band("bass", "Wobble", 60, 300, -45, -15),
                _band("mid", "Mitten", 300, 2500),
                _band("snare", "Snare", 2500, 6000, -55, -25),
                _band("high", "Höhen", 6000, 14000, -55, -25),
            ],
            "section_bands": ["sub"], "buildup_bands": ["mid", "snare", "high"],
            "synth_bands": ["bass", "mid"], "vocal_bands": ["mid"], "hihat_bands": ["high"],
            "bpm_min": 125, "bpm_max": 160, "default_bpm": 140, "beat_hp_hz": 1500,
            "breakdown_ratio": 0.35, "drop_ratio": 0.6, "drop_hold_s": 16, "drop_hold_unit": "bars",
            "min_breakdown_s": 8, "min_breakdown_unit": "beats",
            "level_attack_ms": 5, "level_release_ms": 150,
        },
    },
    "hiphop": {
        "name": "Hip-Hop",
        "description": "70–110 BPM. Kick/808 als Bass, eigenes Band für die Stimme.",
        "audio": {
            "bands": [
                _band("bass", "Kick/808", 30, 120, -45, -12),
                _band("mid", "Tiefe Mitten", 120, 1000),
                _band("stimme", "Stimme", 1000, 4000, -50, -22),
                _band("high", "Höhen", 6000, 14000, -55, -25),
            ],
            "section_bands": ["bass"], "buildup_bands": ["mid", "high"],
            "synth_bands": ["mid"], "vocal_bands": ["stimme"], "hihat_bands": ["high"],
            "bpm_min": 70, "bpm_max": 110, "default_bpm": 90, "beat_hp_hz": 800,
            "breakdown_ratio": 0.3, "drop_ratio": 0.6, "drop_hold_s": 8, "drop_hold_unit": "bars",
            "min_breakdown_s": 4, "min_breakdown_unit": "bars",
            "level_attack_ms": 5, "level_release_ms": 180,
        },
    },
    "rock": {
        "name": "Rock",
        "description": "90–180 BPM. Kick und Bass unten, Gitarren als Synth, Becken als Hi-Hats.",
        "audio": {
            "bands": [
                _band("bass", "Kick/Bass", 40, 150, -45, -15),
                _band("mid", "Tiefe Mitten", 150, 800),
                _band("gitarre", "Gitarren", 800, 3000, -50, -20),
                _band("high", "Becken", 3000, 12000, -55, -25),
            ],
            "section_bands": ["bass"], "buildup_bands": ["gitarre", "high"],
            "synth_bands": ["gitarre"], "vocal_bands": ["gitarre"], "hihat_bands": ["high"],
            "bpm_min": 90, "bpm_max": 180, "default_bpm": 120, "beat_hp_hz": 1000,
            "breakdown_ratio": 0.3, "drop_ratio": 0.7, "drop_hold_s": 8, "drop_hold_unit": "bars",
            "min_breakdown_s": 4, "min_breakdown_unit": "bars",
            "level_attack_ms": 8, "level_release_ms": 200,
        },
    },
    "disco": {
        "name": "80s/90s Disco",
        "description": "100–135 BPM. Four-to-the-floor-Kick, Bassline als eigenes Band, Offbeat-Hi-Hats.",
        "audio": {
            "bands": [
                _band("bass", "Kick", 40, 120, -45, -15),
                _band("bassline", "Bassline", 120, 400, -48, -18),
                _band("mid", "Mitten", 400, 2500),
                _band("high", "Hi-Hats", 6000, 14000, -55, -25),
            ],
            "section_bands": ["bass"], "buildup_bands": ["mid", "high"],
            "synth_bands": ["bassline", "mid"], "vocal_bands": ["mid"], "hihat_bands": ["high"],
            "bpm_min": 100, "bpm_max": 135, "default_bpm": 120, "beat_hp_hz": 1000,
            "breakdown_ratio": 0.35, "drop_ratio": 0.6, "drop_hold_s": 8, "drop_hold_unit": "bars",
            "min_breakdown_s": 4, "min_breakdown_unit": "bars",
            "level_attack_ms": 5, "level_release_ms": 150,
        },
    },
}


def slug(name: str) -> str:
    s = name.lower().replace("ä", "ae").replace("ö", "oe").replace("ü", "ue").replace("ß", "ss")
    s = re.sub(r"[^a-z0-9]+", "-", s).strip("-")[:40]
    return s or "profil"


def clean_name(name: Any) -> str:
    n = " ".join(str(name or "").split())
    if not n:
        raise ValueError("Bitte einen Namen für das Profil angeben")
    if len(n) > MAX_NAME:
        raise ValueError(f"Name: höchstens {MAX_NAME} Zeichen")
    return n


def extract(audio: dict[str, Any]) -> dict[str, Any]:
    """Nur die Profil-Werte aus den Audio-Einstellungen."""
    return {k: audio[k] for k in PROFILE_KEYS if k in audio}


def merged(current: AudioSettings, profile_audio: dict[str, Any]) -> AudioSettings:
    """Profil in die aktuellen Audio-Einstellungen einsetzen und prüfen. Wirft ValueError mit Klartext."""
    data = current.model_dump(mode="json")
    data.update(extract(profile_audio))
    try:
        return AudioSettings.model_validate(data)
    except ValidationError as e:
        msgs = []
        for err in e.errors():
            where = ".".join(str(x) for x in err.get("loc", ()))
            msg = str(err.get("msg", "")).removeprefix("Value error, ")
            msgs.append(f"{where}: {msg}" if where else msg)
        raise ValueError("Profil passt nicht: " + "; ".join(msgs)) from None


class BandProfiles:
    def __init__(self, store):
        self.store = store

    # ---------- Lesen ----------

    def _user(self) -> dict[str, dict[str, Any]]:
        out = {}
        for pid in self.store.list_json(FOLDER):
            try:
                data = self.store.read_json(f"{FOLDER}/{pid}.json")
            except Exception:   # kaputte Datei: auslassen statt alles zu blockieren
                continue
            if isinstance(data, dict) and isinstance(data.get("audio"), dict):
                out[pid] = data
        return out

    def list(self) -> list[dict[str, Any]]:
        items = [{"id": f"builtin:{k}", "name": v["name"], "description": v["description"], "builtin": True,
                  "bands": [b["name"] for b in v["audio"]["bands"]],
                  "band_ids": [b["id"] for b in v["audio"]["bands"]]} for k, v in BUILTIN.items()]
        for pid, data in sorted(self._user().items(), key=lambda kv: str(kv[1].get("name", kv[0])).lower()):
            items.append({"id": pid, "name": str(data.get("name") or pid), "description": str(data.get("description") or ""),
                          "builtin": False,
                          "bands": [str(b.get("name", "")) for b in data["audio"].get("bands", []) if isinstance(b, dict)],
                          "band_ids": [str(b.get("id", "")) for b in data["audio"].get("bands", []) if isinstance(b, dict)]})
        return items

    def get(self, pid: str) -> dict[str, Any]:
        if pid.startswith("builtin:"):
            data = BUILTIN.get(pid.removeprefix("builtin:"))
        else:
            data = self._user().get(pid) if re.fullmatch(r"[a-z0-9-]{1,40}", pid) else None
        if data is None:
            raise KeyError(pid)
        return {"name": data.get("name", pid), "description": data.get("description", ""), "audio": extract(data["audio"])}

    def export(self, pid: str) -> dict[str, Any]:
        p = self.get(pid)
        return {"format": FORMAT, "version": 1, **p}

    # ---------- Schreiben ----------

    def _write(self, name: str, description: str, audio: dict[str, Any], overwrite: bool,
               pid: str | None = None) -> str:
        pid = pid or slug(name)
        existing = self._user()
        if not overwrite:
            base, n = pid, 2
            while pid in existing:
                pid = f"{base[:36]}-{n}"
                n += 1
        if pid not in existing and len(existing) >= MAX_PROFILES:
            raise ValueError(f"Höchstens {MAX_PROFILES} eigene Profile")
        self.store.write_json(f"{FOLDER}/{pid}.json",
                              {"name": name, "description": description, "audio": extract(audio)},
                              f"Band-Profil {name} gespeichert")
        return pid

    def save_current(self, name: Any, description: Any, audio: AudioSettings) -> str:
        """Aktuelle Einstellungen als Profil speichern. Gleicher Name überschreibt."""
        name = clean_name(name)
        desc = " ".join(str(description or "").split())[:MAX_DESCRIPTION]
        return self._write(name, desc, audio.model_dump(mode="json"), overwrite=True)

    def import_data(self, data: Any, current: AudioSettings, replace: str | None = None) -> tuple[str, list[str]]:
        """Exportierte Datei (JSON-Objekt oder Text) als eigenes Profil anlegen. Liefert ID und Hinweise.
        replace: ID eines eigenen Profils, das stattdessen überschrieben wird (Mehrfach-Import)."""
        name, desc, audio, notes = self.read_import(data, current)
        if replace is not None and replace not in self._user():
            raise ValueError(f"Band-Profil {replace} gibt es nicht")
        return self._write(name, desc, audio, overwrite=replace is not None, pid=replace), notes

    def read_import(self, data: Any, current: AudioSettings) -> tuple[str, str, dict[str, Any], list[str]]:
        """Profil-Datei prüfen, ohne zu speichern. Liefert Name, Beschreibung, audio und Hinweise."""
        if isinstance(data, str):
            try:
                data = json.loads(data)
            except json.JSONDecodeError as e:
                raise ValueError(f"Keine gültige Profil-Datei (Zeile {e.lineno}): {e.msg}") from None
        if not isinstance(data, dict):
            raise ValueError("Keine gültige Profil-Datei")
        audio = data.get("audio")
        if not isinstance(audio, dict):
            # Auch ein nacktes audio-Objekt aus settings.json annehmen
            if "bands" in data:
                audio = data
            else:
                raise ValueError("In der Datei fehlt „audio“ mit den Bändern")
        notes = []
        if data.get("format") not in (None, FORMAT):
            notes.append(f"Unbekanntes Format „{data.get('format')}“, versuche es trotzdem")
        ignored = sorted(k for k in audio if k not in PROFILE_KEYS)
        if ignored:
            notes.append(f"Nicht übernommen (gehört nicht zu einem Profil): {', '.join(ignored)}")
        merged(current, audio)   # prüft, wirft ValueError
        name = clean_name(data.get("name") or "Importiertes Profil")
        desc = " ".join(str(data.get("description") or "").split())[:MAX_DESCRIPTION]
        return name, desc, audio, notes

    def delete(self, pid: str) -> None:
        if pid.startswith("builtin:"):
            raise ValueError("Fertige Profile lassen sich nicht löschen")
        if pid not in self._user():
            raise KeyError(pid)
        self.store.delete(f"{FOLDER}/{pid}.json", f"Band-Profil {pid} gelöscht")
