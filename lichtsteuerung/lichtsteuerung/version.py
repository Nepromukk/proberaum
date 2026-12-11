"""Versionsanzeige: Nummer aus __init__ plus Stand im Git (kurzer Commit und Datum), falls vorhanden."""

from __future__ import annotations

import functools
import shutil
import subprocess
from pathlib import Path
from typing import Any

from . import __version__

CODE_DIR = Path(__file__).resolve().parent.parent


@functools.lru_cache(maxsize=1)
def _git() -> tuple[str | None, str | None]:
    git = shutil.which("git")
    if not git:
        return None, None
    try:
        r = subprocess.run([git, "log", "-1", "--format=%h|%cs"], cwd=CODE_DIR, capture_output=True, text=True,
                           timeout=5, encoding="utf-8", errors="replace")
    except (OSError, subprocess.SubprocessError):
        return None, None
    if r.returncode != 0 or "|" not in r.stdout:
        return None, None
    commit, date = r.stdout.strip().split("|", 1)
    return commit, date


def info() -> dict[str, Any]:
    commit, date = _git()
    stage = "Pre-Alpha" if __version__.startswith("0.") else ""
    return {"version": __version__, "label": f"v{__version__.split('-')[0]}" + (f" {stage}" if stage else ""),
            "commit": commit, "date": date}
