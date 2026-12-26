#!/usr/bin/env bash
# Lichtsteuerung für Linux und macOS installieren (oder aktualisieren). Ohne Adminrechte.
#
#   bash install-unix.sh                 fragt nach Ordner, Startmenü und Autostart
#   bash install-unix.sh --yes           alles mit Standardwerten, ohne Fragen
#   Optionen: --dir <ordner>  --autostart | --no-autostart  --no-shortcut  --branch <zweig>  --port <port>
#   Für den Update-Knopf: --nur-pakete --venv <ordner> --requirements <datei> (nur Schritt 3)
#
# Was passiert:
#   1. Prüft Python 3.10+ (mit venv) und git. Fehlt etwas, sagt es, wie man es installiert, und hört auf.
#   2. Lädt das Programm nach <ordner>/proberaum (git clone) bzw. holt den neuesten Stand (git pull).
#   3. Legt eine eigene Python-Umgebung <ordner>/venv an und installiert die Pakete. Hat das System
#      inzwischen ein neueres Python (Arch, CachyOS), wird die Umgebung neu angelegt.
#   4. Startskript <ordner>/lichtsteuerung-starten.sh, Eintrag im Startmenü (Linux) bzw. auf dem
#      Schreibtisch (macOS), auf Wunsch Autostart (systemd bzw. LaunchAgent).
# Deine Daten liegen in <ordner>/proberaum/lichtsteuerung/daten und bleiben bei jedem Update erhalten.
set -euo pipefail

REPO_URL="${LICHT_REPO_URL:-https://github.com/Nepromukk/proberaum.git}"
BRANCH="main"
DIR="$HOME/Lichtsteuerung"
PORT="8080"
YES=0
AUTOSTART=""          # leer = fragen
SHORTCUT=1
ONLY_PACKAGES=0
VENV=""
REQUIREMENTS=""

while [ $# -gt 0 ]; do
  case "$1" in
    --yes|-y) YES=1 ;;
    --dir) DIR="$2"; shift ;;
    --branch) BRANCH="$2"; shift ;;
    --port) PORT="$2"; shift ;;
    --autostart) AUTOSTART=1 ;;
    --no-autostart) AUTOSTART=0 ;;
    --no-shortcut) SHORTCUT=0 ;;
    --nur-pakete) ONLY_PACKAGES=1 ;;
    --venv) VENV="$2"; shift ;;
    --requirements) REQUIREMENTS="$2"; shift ;;
    -h|--help) sed -n '2,16p' "$0"; exit 0 ;;
    *) echo "Unbekannte Option: $1 (Hilfe: --help)"; exit 2 ;;
  esac
  shift
done

OS="$(uname -s)"
case "$OS" in
  Linux) OSNAME="Linux" ;;
  Darwin) OSNAME="macOS" ;;
  *) echo "Dieses Skript ist für Linux und macOS. Unter Windows: Lichtsteuerung-Setup.exe."; exit 1 ;;
esac

say() { printf '\n==> %s\n' "$*"; }
fail() { printf '\nFEHLER: %s\n' "$*" >&2; exit 1; }

ask() {  # ask "Frage" "Standard" → Antwort in REPLY_VALUE
  local q="$1" def="$2"
  if [ "$YES" = 1 ] || [ ! -t 0 ]; then REPLY_VALUE="$def"; return; fi
  printf '%s [%s]: ' "$q" "$def"
  read -r REPLY_VALUE || REPLY_VALUE=""
  [ -n "$REPLY_VALUE" ] || REPLY_VALUE="$def"
}

yesno() {  # yesno "Frage" j|n → 0 = ja
  ask "$1 (j/n)" "$2"
  case "$REPLY_VALUE" in j|J|ja|Ja|y|Y|yes) return 0 ;; *) return 1 ;; esac
}

# Installationsbefehl passend zur Distribution: pkg <Debian/Ubuntu> <Fedora> <Arch/CachyOS>
pkg() {
  if command -v pacman >/dev/null 2>&1; then echo "sudo pacman -S --needed $3"
  elif command -v dnf >/dev/null 2>&1; then echo "sudo dnf install $2"
  else echo "sudo apt install $1"; fi
}

python_env() {  # Schritt 3: Umgebung $VENV anlegen bzw. reparieren, Pakete aus $REQUIREMENTS installieren
  # Nach einem Python-Update des Systems (z. B. 3.14 → 3.15) findet die alte Umgebung ihre Pakete nicht mehr
  if [ -f "$VENV/pyvenv.cfg" ] && ! "$VENV/bin/python" -m pip --version >/dev/null 2>&1; then
    say "Die Python-Umgebung passt nicht mehr zum Python des Systems, lege sie neu an"
    rm -rf "$VENV"
  fi
  if [ ! -x "$VENV/bin/python" ]; then
    say "Lege die Python-Umgebung an ($VENV)"
    "$PY" -m venv "$VENV"
  fi
  VPY="$VENV/bin/python"
  say "Installiere die Pakete (dauert beim ersten Mal ein paar Minuten)"
  "$VPY" -m pip install --disable-pip-version-check -q --upgrade pip
  "$VPY" -m pip install --disable-pip-version-check -q -r "$REQUIREMENTS" \
    || fail "Pakete ließen sich nicht installieren (Meldung oben)."
  # Beat-Erkennung: aubio ist optional und muss evtl. gebaut werden. Klappt es nicht, läuft alles andere trotzdem.
  if ! "$VPY" -c 'import aubio' >/dev/null 2>&1; then
    if "$VPY" -m pip install --disable-pip-version-check -q aubio >/dev/null 2>&1; then
      echo "aubio (Beat-Erkennung) installiert"
    else
      echo "Hinweis: aubio (automatische Beat-Erkennung) ließ sich nicht installieren. Alles andere läuft."
      if [ "$OSNAME" = Linux ]; then
        echo "  Nachrüsten: $(pkg "build-essential python3-dev" "gcc python3-devel" base-devel), dann: $VPY -m pip install aubio"
      else
        echo "  Nachrüsten: xcode-select --install, dann: $VPY -m pip install aubio"
      fi
    fi
  fi
  # MIDI: Für Python 3.13+ gibt es python-rtmidi nicht fertig, requirements.txt lässt es dort aus. Selbst bauen.
  if ! "$VPY" -c 'import rtmidi' >/dev/null 2>&1; then
    if "$VPY" -m pip install --disable-pip-version-check -q python-rtmidi >/dev/null 2>&1; then
      echo "python-rtmidi (MIDI) installiert"
    else
      echo "Hinweis: python-rtmidi (MIDI-Controller) ließ sich nicht installieren. Alles andere läuft."
      if [ "$OSNAME" = Linux ]; then
        echo "  Nachrüsten: $(pkg "build-essential python3-dev libasound2-dev" "gcc-c++ python3-devel alsa-lib-devel" "base-devel alsa-lib"), dann: $VPY -m pip install python-rtmidi"
      else
        echo "  Nachrüsten: xcode-select --install, dann: $VPY -m pip install python-rtmidi"
      fi
    fi
  fi
  if [ "$OSNAME" = Linux ] && ! "$VPY" -c 'import sounddevice' >/dev/null 2>&1; then
    echo "Hinweis: Für Audio fehlt PortAudio. Installieren: $(pkg libportaudio2 portaudio portaudio)"
  fi
}

[ "$ONLY_PACKAGES" = 1 ] || echo "Lichtsteuerung installieren ($OSNAME)"

# ---------- 1. Voraussetzungen ----------

PY=""
for c in python3.12 python3.11 python3.10 python3 python3.13; do
  if command -v "$c" >/dev/null 2>&1 \
     && "$c" -c 'import sys; sys.exit(0 if sys.version_info >= (3, 10) else 1)' 2>/dev/null; then
    PY="$(command -v "$c")"; break
  fi
done
if [ -z "$PY" ]; then
  if [ "$OSNAME" = macOS ]; then
    fail "Python 3.10 oder neuer fehlt. Installieren von https://www.python.org/downloads/macos/ (oder: brew install python@3.12), dann dieses Skript nochmal starten."
  else
    fail "Python 3.10 oder neuer fehlt. Installieren: $(pkg "python3 python3-venv" python3 python)"
  fi
fi
if ! "$PY" -c 'import venv, ensurepip' >/dev/null 2>&1; then
  fail "Python-Modul venv fehlt. Installieren: $(pkg python3-venv python3 python) (Ubuntu/Debian evtl. python3.X-venv passend zu $("$PY" -V))"
fi
if ! command -v git >/dev/null 2>&1; then
  if [ "$OSNAME" = macOS ]; then
    fail "git fehlt. Im Terminal: xcode-select --install (installiert git), dann dieses Skript nochmal starten."
  else
    fail "git fehlt. Installieren: $(pkg git git git)"
  fi
fi
echo "Python: $("$PY" -V 2>&1) ($PY) · git: $(git --version | cut -d' ' -f3)"

if [ "$ONLY_PACKAGES" = 1 ]; then
  [ -n "$VENV" ] && [ -f "$REQUIREMENTS" ] || { echo "--nur-pakete braucht --venv und --requirements"; exit 2; }
  python_env
  exit 0
fi

ask "Installationsordner" "$DIR"
DIR="${REPLY_VALUE/#\~/$HOME}"
mkdir -p "$DIR"
DIR="$(cd "$DIR" && pwd)"
REPO="$DIR/proberaum"
APP="$REPO/lichtsteuerung"
VENV="$DIR/venv"
REQUIREMENTS="$APP/requirements.txt"

# ---------- 2. Programm laden ----------

if [ -d "$REPO/.git" ]; then
  say "Programm ist schon da, hole den neuesten Stand"
  # Eigene Daten zuerst committen. git braucht dafür Name und E-Mail, fehlen sie, gilt für dieses Repo ein Ersatz
  git -C "$REPO" config user.email >/dev/null || git -C "$REPO" config user.email "lichtsteuerung@localhost"
  git -C "$REPO" config user.name >/dev/null || git -C "$REPO" config user.name "Lichtsteuerung"
  if ! git -C "$REPO" symbolic-ref -q HEAD >/dev/null; then
    echo "Ein früheres Update ist hängen geblieben, stelle den Stand davor wieder her"
    git -C "$REPO" rebase --abort || true
  fi
  git -C "$REPO" add -A -- lichtsteuerung/daten
  git -C "$REPO" diff --cached --quiet -- lichtsteuerung/daten \
    || git -C "$REPO" commit -q -m "Daten gesichert (vor dem Update)" -- lichtsteuerung/daten
  # -X theirs: ändern GitHub und dieser Rechner dieselbe Stelle, gewinnt dieser Rechner
  if ! git -C "$REPO" pull --rebase --autostash -X theirs; then
    git -C "$REPO" rebase --abort >/dev/null 2>&1 || true
    fail "git pull hat nicht geklappt (Meldung oben)."
  fi
else
  say "Lade das Programm nach $REPO"
  git clone --branch "$BRANCH" "$REPO_URL" "$REPO" || fail "git clone hat nicht geklappt (Internet?)."
fi

# ---------- 3. Python-Umgebung ----------

python_env

# ---------- 4. Start, Verknüpfung, Autostart ----------

START="$DIR/lichtsteuerung-starten.sh"
cat > "$START" <<EOF
#!/usr/bin/env bash
# Startet die Lichtsteuerung und öffnet den Editor im Browser.
cd "$APP"
( sleep 3; URL="http://localhost:$PORT/editor"; command -v xdg-open >/dev/null && xdg-open "\$URL" >/dev/null 2>&1 || open "\$URL" >/dev/null 2>&1 ) &
exec "$VPY" -m lichtsteuerung serve --port $PORT
EOF
chmod +x "$START"

if [ "$SHORTCUT" = 1 ]; then
  if [ "$OSNAME" = Linux ]; then
    APPS="${XDG_DATA_HOME:-$HOME/.local/share}/applications"
    mkdir -p "$APPS"
    cat > "$APPS/lichtsteuerung.desktop" <<EOF
[Desktop Entry]
Type=Application
Name=Lichtsteuerung
Comment=WLED-Lichtsteuerung starten
Exec=$START
Terminal=true
Categories=AudioVideo;
EOF
    echo "Startmenü: Lichtsteuerung"
  else
    DESK="$HOME/Desktop/Lichtsteuerung.command"
    printf '#!/usr/bin/env bash\nexec "%s"\n' "$START" > "$DESK"
    chmod +x "$DESK"
    echo "Schreibtisch: Lichtsteuerung.command (Doppelklick startet)"
  fi
fi

if [ -z "$AUTOSTART" ]; then
  if yesno "Mit dem Rechner starten (Autostart)?" n; then AUTOSTART=1; else AUTOSTART=0; fi
fi
if [ "$AUTOSTART" = 1 ]; then
  say "Richte den Autostart ein"
  (cd "$APP" && "$VPY" -m lichtsteuerung service install --port "$PORT") || echo "Autostart ging nicht (Meldung oben)."
fi

say "Fertig"
echo "Starten: $START"
echo "Editor:  http://localhost:$PORT/editor   · Handy: im Editor auf das Handy-Symbol"
echo "Update:  im Editor oben rechts auf den Pfeil nach unten (oder dieses Skript nochmal ausführen, Daten bleiben)."
