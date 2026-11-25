"""Zentrale Aktionen: ein Weg für Browser, später auch MIDI und Set-Steuerung.

Jede Bedienung (Knopf, Fader, Pad) löst eine benannte Aktion mit Parametern aus.
Die Metadaten (Art, Wertebereich) braucht später MIDI-Learn, um Pads und Fader
passend zuzuordnen.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Callable, Literal

Kind = Literal["button", "toggle", "fader", "command"]


class ActionError(Exception):
    pass


@dataclass
class ActionDef:
    name: str
    label: str
    kind: Kind
    handler: Callable[..., Any]
    params: dict[str, dict[str, Any]] = field(default_factory=dict)


class ActionRegistry:
    def __init__(self) -> None:
        self._actions: dict[str, ActionDef] = {}
        self._listeners: list[Callable[[str, dict[str, Any]], None]] = []

    def register(self, name: str, label: str, kind: Kind,
                 params: dict[str, dict[str, Any]] | None = None):
        def deco(fn: Callable[..., Any]):
            self._actions[name] = ActionDef(name, label, kind, fn, params or {})
            return fn
        return deco

    def on_run(self, fn: Callable[[str, dict[str, Any]], None]) -> None:
        self._listeners.append(fn)

    def run(self, name: str, params: dict[str, Any] | None = None) -> Any:
        a = self._actions.get(name)
        if a is None:
            raise ActionError(f"Unbekannte Aktion: {name}")
        params = dict(params or {})
        unknown = set(params) - set(a.params)
        if unknown:
            raise ActionError(f"{name}: unbekannte Parameter {sorted(unknown)}")
        for pname, spec in a.params.items():
            if pname not in params:
                if "default" in spec:
                    params[pname] = spec["default"]
                else:
                    raise ActionError(f"{name}: Parameter '{pname}' fehlt")
        try:
            result = a.handler(**params)
        except KeyError as e:  # z. B. unbekanntes Gerät
            raise ActionError(f"{name}: {e.args[0] if e.args else e}") from e
        except (ValueError, TypeError) as e:
            raise ActionError(f"{name}: {e}") from e
        for fn in self._listeners:
            fn(name, params)
        return result

    def catalog(self) -> list[dict[str, Any]]:
        return [{"name": a.name, "label": a.label, "kind": a.kind, "params": a.params}
                for a in self._actions.values()]
