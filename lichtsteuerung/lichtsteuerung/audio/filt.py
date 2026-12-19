"""Schnelles Bandfilter für kurze Audio-Blöcke.

scipy.signal.sosfilt prüft bei jedem Aufruf Formen, Datentypen und Achsen. Bei 256 Samples pro Block
kostet das ein Vielfaches des eigentlichen Filterns, und die Analyse ruft es rund zehnmal pro Block auf
(etwa 2000-mal pro Sekunde). Auf schwachen Rechnern hält das den Python-Interpreter so lange fest, dass die
Render-Schleife ausgebremst wird. Hier geht der Aufruf direkt an scipys schnellen Filterkern.

Der Kern ist intern in scipy. Fehlt er oder rechnet er beim ersten Aufruf anders als sosfilt, wird bis zum
Programmende wieder sosfilt benutzt: gleiche Ergebnisse, nur langsamer.
"""

from __future__ import annotations

import logging

import numpy as np
from scipy.signal import sosfilt

log = logging.getLogger(__name__)

try:  # pragma: no cover - hängt von der scipy-Version ab
    from scipy.signal._sosfilt import _sosfilt as _kernel
except Exception:  # pragma: no cover
    _kernel = None

_checked = False


def _fast(sos: np.ndarray, x: np.ndarray, zi: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    y = np.array(x, dtype=np.float64, order="C").reshape(1, -1)   # Kopie, wird an Ort und Stelle gefiltert
    z = np.array(zi, dtype=np.float64, order="C").reshape(1, zi.shape[0], 2)
    _kernel(np.ascontiguousarray(sos, dtype=np.float64), y, z)
    return y[0], z[0]


def sosfilt_block(sos: np.ndarray, x: np.ndarray, zi: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Wie scipy.signal.sosfilt(sos, x, zi=zi) für einen einkanaligen Block: (gefiltert, neuer Zustand)."""
    global _kernel, _checked
    if _kernel is not None:
        if _checked:
            return _fast(sos, x, zi)
        try:
            y, z = _fast(sos, x, zi)
            ref_y, ref_z = sosfilt(sos, x, zi=zi)
            if np.allclose(y, ref_y, rtol=1e-9, atol=1e-12) and np.allclose(z, ref_z, rtol=1e-9, atol=1e-12):
                _checked = True
                return y, z
            log.info("Schnelles Bandfilter rechnet anders als scipy, nehme sosfilt")
        except Exception as e:
            log.info("Schnelles Bandfilter nicht nutzbar (%s), nehme sosfilt", e)
        _kernel = None
    return sosfilt(sos, x, zi=zi)
