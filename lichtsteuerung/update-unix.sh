#!/usr/bin/env bash
# Update-Knopf unter Linux und macOS („Jetzt neu starten“ im Editor). Von Hand braucht man das Skript
# nicht: dafür gibt es installer/install-unix.sh, das holt beim erneuten Ausführen auch den neuesten Stand.
#
# Das Programm hat den neuen Stand schon geholt („Update laden“), sich beendet und wird durch dieses Skript
# ersetzt (exec, gleiche Prozessnummer). So bleibt es im selben Terminal bzw. im selben Autostart-Dienst.
#   1. Daten sichern: Kopie nach ~/.local/share/lichtsteuerung/daten-vor-update und Commit
#   2. Pakete erneuern, falls nötig (auch wenn das System inzwischen ein neueres Python hat)
#   3. Neuen Stand einsetzen (git rebase). Ändern GitHub und dieser Rechner dieselbe Stelle, gewinnt dieser Rechner
#   4. Programm mit denselben Optionen wieder starten
# Klappt 1 bis 3 nicht, startet die alte Version wieder. Der Grund steht dann im Editor unter „Update“,
# das Protokoll in <logs>/update.log.
#
# Aufruf: update-unix.sh --python <python> --logs <ordner> [--venv <ordner>] [--pakete] -- <Optionen des Programms>
set -o pipefail
export GIT_TERMINAL_PROMPT=0 GIT_EDITOR=true

PYTHON=""; LOGS=""; VENV=""; PACKAGES=0
CWD="$PWD"
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

failed() {  # Grund für den Editor merken (liest das Programm beim nächsten Start)
  printf '\nFEHLER: %s\n' "$1"
  printf '%s\n' "$1" > "$LOGS/update-fehler.txt"
  return 1
}

env_ok() { "$PYTHON" -c 'import flask, numpy' >/dev/null 2>&1; }

backup_data() {  # Aufnahmen (groß) und Logs fasst das Update nicht an, die bleiben draußen
  local to="${XDG_DATA_HOME:-$HOME/.local/share}/lichtsteuerung/daten-vor-update" f
  mkdir -p "$to" || return 1
  for f in daten/* daten/.gitignore; do
    case "$f" in daten/recordings|daten/logs) continue ;; esac
    [ ! -e "$f" ] || cp -Rp "$f" "$to/" || return 1
  done
}

install_packages() {
  local req rc
  req="$(mktemp -t licht-req.XXXXXX)" || return 1
  if ! git show '@{u}:./requirements.txt' > "$req"; then rm -f "$req"; return 1; fi
  if [ -n "$VENV" ]; then
    bash installer/install-unix.sh --nur-pakete --venv "$VENV" --requirements "$req"
  else
    "$PYTHON" -m pip install --disable-pip-version-check -q -r "$req"
  fi
  rc=$?
  rm -f "$req"
  return $rc
}

update() {
  echo "=== Lichtsteuerung aktualisieren ($(date '+%d.%m.%Y %H:%M')) ==="
  cd "$HERE" || return 1
  # Eigene Daten-Commits neu aufbauen braucht Name und E-Mail. Fehlen sie, gilt für dieses Repo ein Ersatz
  git config user.email >/dev/null || git config user.email "lichtsteuerung@localhost"
  git config user.name >/dev/null || git config user.name "Lichtsteuerung"
  git rev-parse -q --verify '@{u}' >/dev/null \
    || { failed "Dieser Zweig hat kein Gegenstück auf GitHub (zurück mit „git checkout main“)."; return 1; }

  echo "Sichere deine Daten ..."
  if [ -d daten ]; then
    backup_data || { failed "Die Daten ließen sich nicht kopieren (Platte voll?)."; return 1; }
    git add -A -- daten
    git diff --cached --quiet -- daten \
      || git -c commit.gpgsign=false commit -q -m "Daten gesichert (vor dem Update)" -- daten \
      || { failed "Die Daten ließen sich nicht committen."; return 1; }
  fi

  # Pakete zuerst: Klappt das nicht (kein Netz), läuft die alte Version unverändert weiter
  if [ "$PACKAGES" = 1 ] || ! env_ok; then
    echo "Erneuere die Pakete ..."
    install_packages || { failed "Die Pakete ließen sich nicht erneuern (Internet?)."; return 1; }
  fi

  echo "Setze den neuen Stand ein ..."
  # -X theirs: beim Neuaufbau der eigenen Daten-Commits gewinnt bei Konflikten dieser Rechner
  if ! git -c commit.gpgsign=false rebase --autostash -X theirs '@{u}'; then
    git rebase --abort
    failed "Der neue Stand ließ sich nicht einsetzen (git rebase)."
    return 1
  fi
  echo "=== Update fertig, starte das Programm ==="
}

main() {
  while [ $# -gt 0 ]; do
    case "$1" in
      --python) PYTHON="$2"; shift ;;
      --logs) LOGS="$2"; shift ;;
      --venv) VENV="$2"; shift ;;
      --pakete) PACKAGES=1 ;;
      --) shift; break ;;
      *) echo "Unbekannte Option: $1"; exit 2 ;;
    esac
    shift
  done
  if [ -z "$PYTHON" ] || [ -z "$LOGS" ]; then
    echo "Dieses Skript startet der Update-Knopf im Editor. Von Hand aktualisieren: bash $HERE/installer/install-unix.sh"
    exit 2
  fi
  mkdir -p "$LOGS"
  rm -f "$LOGS/update-fehler.txt"
  update 2>&1 | tee "$LOGS/update.log" || echo "Es läuft weiter die alte Version."
  [ -z "$VENV" ] || PYTHON="$VENV/bin/python"   # nach einem Neuanlegen kann python3.x darin anders heißen
  if ! env_ok; then
    echo "Das Programm kann nicht starten, die Python-Umgebung ist unvollständig. Reparieren (mit Internet):"
    if [ -n "$VENV" ]; then
      echo "  bash \"$HERE/installer/install-unix.sh\" --nur-pakete --venv \"$VENV\" --requirements \"$HERE/requirements.txt\""
    else
      echo "  \"$PYTHON\" -m pip install -r \"$HERE/requirements.txt\""
    fi
    [ ! -t 0 ] || read -r -p "Enter schließt das Fenster. " _
    exit 1
  fi
  cd "$CWD" || exit 1
  exec "$PYTHON" -m lichtsteuerung "$@"
}

# Erst ganz einlesen, dann ausführen: das Update ersetzt auch diese Datei
main "$@"
