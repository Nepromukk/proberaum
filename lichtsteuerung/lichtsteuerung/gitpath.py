"""Mitgeliefertes Git finden (Windows-Installer).

Der Installer legt ein kleines Git (MinGit) neben das Repo: <Installationsordner>\\git\\cmd\\git.exe,
das Repo liegt in <Installationsordner>\\proberaum. Ist kein Git im PATH, wird dieses vorne in den PATH
gesetzt. So finden es das Programm (Daten-Versionierung, Update-Knopf) und die Skripte, die es startet.
"""

from __future__ import annotations

import os
import shutil
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent.parent   # …/proberaum


def bundled_git_dir(repo_root: Path = REPO_ROOT) -> Path | None:
    """Ordner mit dem mitgelieferten git(.exe), falls vorhanden."""
    for exe in ("git.exe", "git"):
        d = repo_root.parent / "git" / "cmd"
        if (d / exe).is_file():
            return d
    return None


def ensure_git_on_path(repo_root: Path = REPO_ROOT) -> str | None:
    """Git im PATH sicherstellen. Liefert den Pfad zu git oder None. Ein vorhandenes Git hat Vorrang."""
    found = shutil.which("git")
    if found:
        return found
    d = bundled_git_dir(repo_root)
    if d is None:
        return None
    os.environ["PATH"] = str(d) + os.pathsep + os.environ.get("PATH", "")
    return shutil.which("git")
