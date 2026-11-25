"""Genaues Timing unter Windows.

Windows weckt wartende Threads standardmäßig nur alle 15,6 ms. Für die Render-Schleife ist das zu grob:
Bilder kämen bis zu 15 ms zu spät, und die Bildrate schwankt. Deshalb wird der Timer auf 1 ms gestellt.

Windows 11 ignoriert diesen Wunsch bei Programmen, die gerade nicht sichtbar sind (minimiert oder als
Dienst ohne Fenster), außer das Programm meldet sich davon ab. Das passiert hier gleich mit, ebenso für
die Stromspar-Drosselung (EcoQoS), die Hintergrundprogramme sonst auf Akku verlangsamt.
"""

from __future__ import annotations

import logging
import os

log = logging.getLogger(__name__)

_done = False

# SetProcessInformation(ProcessPowerThrottling, PROCESS_POWER_THROTTLING_STATE)
_PROCESS_POWER_THROTTLING = 4
_THROTTLING_VERSION = 1
_EXECUTION_SPEED = 0x1          # EcoQoS
_IGNORE_TIMER_RESOLUTION = 0x4  # Windows 11: Timer-Wunsch im Hintergrund ignorieren


def precise_timing() -> None:
    """Einmal pro Prozess aufrufen, auf anderen Systemen ohne Wirkung."""
    global _done
    if _done or os.name != "nt":
        return
    _done = True
    try:
        import ctypes
        from ctypes import wintypes
    except Exception:  # pragma: no cover
        return
    try:
        ctypes.WinDLL("winmm").timeBeginPeriod(1)
    except Exception as e:  # pragma: no cover - nur Windows
        log.warning("Timer-Auflösung nicht gesetzt: %s", e)

    class _State(ctypes.Structure):
        _fields_ = [("Version", wintypes.ULONG), ("ControlMask", wintypes.ULONG), ("StateMask", wintypes.ULONG)]

    try:
        k32 = ctypes.WinDLL("kernel32", use_last_error=True)
        k32.GetCurrentProcess.restype = wintypes.HANDLE
        k32.SetProcessInformation.argtypes = [wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD]
        k32.SetProcessInformation.restype = wintypes.BOOL
    except Exception as e:  # pragma: no cover - nur Windows
        log.debug("Drosselung nicht abschaltbar: %s", e)
        return
    # Einzeln setzen: Ältere Windows-10-Versionen kennen den Timer-Schalter noch nicht.
    for mask, what in ((_EXECUTION_SPEED, "Stromspar-Drosselung"), (_IGNORE_TIMER_RESOLUTION, "Timer-Drosselung")):
        state = _State(_THROTTLING_VERSION, mask, 0)   # StateMask 0 = Drosselung aus
        if not k32.SetProcessInformation(k32.GetCurrentProcess(), _PROCESS_POWER_THROTTLING,
                                         ctypes.byref(state), ctypes.sizeof(state)):
            log.debug("%s nicht abgeschaltet (Windows-Fehler %s)", what, ctypes.get_last_error())
