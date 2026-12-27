#!/usr/bin/env bash
# Installiert die projectM-Bedienung für den angemeldeten Nutzer (Arch, CachyOS und andere mit pacman).
# Aus einem Ordner mit dem Quelltext:  ./install.sh
# Direkt aus dem Netz:                 curl -fsSL <Adresse dieser Datei> | bash
set -euo pipefail

STAND="${STAND:-main}"
QUELLE="${QUELLE:-https://codeload.github.com/Nepromukk/proberaum/tar.gz/refs/heads/$STAND}"
ZIEL="${XDG_DATA_HOME:-$HOME/.local/share}/projectm-bedienung"
STARTER="$HOME/.local/bin/projectm-bedienung"
MENUE="${XDG_DATA_HOME:-$HOME/.local/share}/applications"
PY="${PYTHON:-/usr/bin/python3}"
PAKETE=(pyside6 qt6-declarative qt6-wayland qt6-svg python-numpy libprojectm projectm libpulse)

sag() { printf '\n%s\n' "$*"; }
halt() { printf '\nAbgebrochen: %s\n' "$*" >&2; exit 1; }

[ "$(id -u)" != 0 ] || halt "Bitte ohne sudo starten. Nach dem Passwort wird gefragt, wenn es nötig ist."

if command -v pacman >/dev/null; then
    fehlen=()
    for p in "${PAKETE[@]}"; do pacman -Qq "$p" >/dev/null 2>&1 || fehlen+=("$p"); done
    if [ ${#fehlen[@]} -gt 0 ]; then
        sag "Diese Pakete fehlen noch: ${fehlen[*]}"
        eingabe=/dev/stdin; [ -t 0 ] || eingabe=/dev/tty
        sudo pacman -S --needed "${fehlen[@]}" < "$eingabe" ||
            halt "pacman hat nicht alles installiert. Erst das System aktualisieren (sudo pacman -Syu), dann nochmal starten."
    fi
else
    sag "Kein pacman gefunden. Nötig sind: PySide6, Qt 6 Declarative, numpy, libprojectM 4, parec und pactl."
fi

"$PY" - <<'PRUEFEN' || halt "Es fehlt noch etwas (siehe oben). Oft hilft: sudo pacman -Syu, dann nochmal starten."
import ctypes, shutil, sys
fehler = []
try:
    import numpy
    from PySide6 import QtOpenGL, QtQml, QtQuick
except ImportError as e:
    fehler.append(f"Python: {e}")
try:
    ctypes.CDLL("libprojectM-4.so.4")
except OSError as e:
    fehler.append(f"projectM: {e}")
fehler += [f"{p} fehlt (Paket libpulse)" for p in ("parec", "pactl") if not shutil.which(p)]
print("\n".join(fehler), file=sys.stderr)
sys.exit(bool(fehler))
PRUEFEN

tmp="$(mktemp -d)"
trap 'rm -rf "${tmp:?}"' EXIT
hier="$(cd "$(dirname "${BASH_SOURCE[0]:-/}")" 2>/dev/null && pwd || true)"
if [ -f "$hier/programm/bedienung.py" ]; then
    von="$hier"
else
    sag "Lade das Programm …"
    curl -fsSL "$QUELLE" | tar -xz -C "$tmp" --strip-components=1 --wildcards '*/projectm-bedienung/*'
    von="$tmp/projectm-bedienung"
fi
[ -f "$von/programm/bedienung.py" ] || halt "Programmdateien nicht gefunden."

# Neue Fassung danebenlegen und dann tauschen. Der Ordner „visuals“ daneben gehört dem Nutzer und bleibt.
mkdir -p "$ZIEL/visuals" "$MENUE" "$(dirname "$STARTER")"
rm -rf "${ZIEL:?}/app.neu" "${ZIEL:?}/app.alt"
mkdir "$ZIEL/app.neu"
cp -R "$von/programm" "$von/visuals" "$ZIEL/app.neu/"
[ ! -d "$ZIEL/app" ] || mv "$ZIEL/app" "$ZIEL/app.alt"
mv "$ZIEL/app.neu" "$ZIEL/app"
rm -rf "${ZIEL:?}/app.alt"

cat > "$STARTER" <<STARTEN
#!/bin/sh
exec "$PY" "$ZIEL/app/programm/bedienung.py" "\$@"
STARTEN
chmod +x "$STARTER"

cat > "$MENUE/projectm-bedienung.desktop" <<EINTRAG
[Desktop Entry]
Type=Application
Name=projectM Bedienung
Comment=Visuals zur Musik, Bild und Bedienung in getrennten Fenstern
Exec="$STARTER"
Icon=$ZIEL/app/programm/symbol.svg
Categories=AudioVideo;Audio;
StartupWMClass=projectm-bedienung
EINTRAG

sag "Fertig. Starten: „projectM Bedienung“ im Startmenü oder im Terminal: $STARTER"
