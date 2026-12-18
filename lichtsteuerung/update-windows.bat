@echo off
rem Lichtsteuerung unter Windows aktualisieren (Doppelklick).
rem Schaut auf GitHub nach einem neuen Stand. Gibt es einen, beendet es kurz das Programm,
rem holt den Stand mit git pull, zieht neue Pakete nach und startet wieder so, wie es
rem vorher lief (Autostart oder Fenster). Deine Daten (Ordner daten) bleiben erhalten:
rem Vor dem Holen werden sie kopiert (%LOCALAPPDATA%\Lichtsteuerung\daten-vor-update) und
rem committet. Aendern GitHub und dieser Rechner dieselbe Stelle, gewinnt dieser Rechner.
rem Anderer Port als 8080: update-windows.bat 8081
rem Vom Update-Knopf im Editor gestartet: update-windows.bat 8080 auto (Fenster schliesst nach Erfolg selbst)
rem Schneller Neustart nach "Update laden" im Editor: update-windows.bat 8080 neustart <PID> [pip]
rem   Der neue Stand ist schon geholt, das Programm (Prozess PID) beendet sich selbst. Das Skript wartet
rem   darauf, sichert die Daten, setzt den Stand ein (ohne erneut zu GitHub zu gehen) und startet wieder.
rem   Mit "pip" werden danach noch Pakete erneuert, sonst entfaellt das.
setlocal
title Lichtsteuerung aktualisieren
set "PORT=8080"
if not "%~1"=="" set "PORT=%~1"
set "STARTUP=%APPDATA%\Microsoft\Windows\Start Menu\Programs\Startup"
set "HERE=%~dp0"
cd /d "%HERE%"
echo.
echo === Lichtsteuerung aktualisieren ===
echo.

call :find_git
if errorlevel 1 goto no_install
call :find_miniforge
if not defined MF goto no_install
if not exist "%MF%\envs\licht\python.exe" goto no_install
call "%MF%\Scripts\activate.bat" licht
if errorlevel 1 goto no_install

rem ---------- Gibt es etwas Neues? ----------
call :ensure_identity
call :abort_stuck_rebase
if /i "%~2"=="neustart" goto quick
git rev-parse --abbrev-ref @{u} >nul 2>nul
if errorlevel 1 goto no_upstream
echo Frage GitHub nach dem neuesten Stand ...
git fetch
if errorlevel 1 goto no_fetch
set "NEW=0"
for /f %%n in ('git rev-list --count HEAD..@{u}') do set "NEW=%%n"
if "%NEW%"=="0" goto up_to_date
echo.
echo Neu auf GitHub:
git --no-pager log --oneline --no-merges HEAD..@{u}
echo.

rem ---------- Programm beenden ----------
set "AUTO="
if exist "%STARTUP%\Lichtsteuerung.vbs" set "AUTO=1"
call :is_running
set "WAS=%RUNNING%"
if defined AUTO (
  echo Beende das Programm und den Autostart kurz ...
  python -m lichtsteuerung service uninstall --port %PORT%
) else if defined RUNNING (
  echo Beende das Programm ...
  curl -s -X POST http://127.0.0.1:%PORT%/api/shutdown >nul 2>nul
)
set /a TRIES=0
:wait_stop
call :is_running
if not defined RUNNING goto stopped
set /a TRIES+=1
if %TRIES% geq 15 goto no_stop
timeout /t 1 /nobreak >nul
goto wait_stop
:stopped
if defined WAS if not defined AUTO echo Das alte Programmfenster kannst du schliessen.

rem ---------- Eigene Daten sichern ----------
call :save_data

rem ---------- Neuen Stand holen ----------
echo Hole den neuen Stand ...
rem -X theirs: beim Neuaufbau der eigenen Daten-Commits gewinnt bei Konflikten dieser Rechner
rem (bei rebase ist "theirs" der eigene Commit, der oben drauf gesetzt wird)
git pull --rebase --autostash -X theirs
if errorlevel 1 goto pull_failed

echo Ziehe Pakete nach ...
python -m pip install --disable-pip-version-check -q -r requirements.txt
if errorlevel 1 goto pip_failed
echo.
echo === Update fertig ===
echo.
call :restart
echo Im Browser Strg+F5 druecken, auf Tablet und Handy die Seite bzw. App neu oeffnen.
goto done

:up_to_date
echo Schon aktuell, nichts zu tun.
goto done

rem ---------- Schneller Neustart (nach "Update laden" im Editor) ----------
:quick
set "PID=%~3"
set "AUTO="
if exist "%STARTUP%\Lichtsteuerung.vbs" set "AUTO=1"
set "WAS=1"
git rev-parse --abbrev-ref @{u} >nul 2>nul
if errorlevel 1 goto no_upstream
echo Warte, bis das Programm beendet ist ...
set /a TRIES=0
:wait_pid
rem Erst weg, wenn der Port nicht mehr antwortet UND der Prozess (er sichert noch die Daten) beendet ist
call :is_running
if defined RUNNING goto quick_wait_next
if "%PID%"=="" goto quick_stopped
"%SystemRoot%\System32\tasklist.exe" /FI "PID eq %PID%" /NH 2>nul | "%SystemRoot%\System32\find.exe" " %PID% " >nul
if errorlevel 1 goto quick_stopped
:quick_wait_next
set /a TRIES+=1
if %TRIES% geq 30 goto no_stop
timeout /t 1 /nobreak >nul
goto wait_pid
:quick_stopped
if not defined AUTO echo Das alte Programmfenster kannst du schliessen.
call :save_data
set "OLD="
for /f %%h in ('git rev-parse HEAD') do set "OLD=%%h"
echo Setze den neuen Stand ein ...
rem Wie git pull --rebase, nur ohne erneutes Holen: der Stand kam schon mit "Update laden"
git rebase --autostash -X theirs
if errorlevel 1 goto pull_failed
if /i not "%~4"=="pip" goto quick_restart
echo Ziehe Pakete nach ...
python -m pip install --disable-pip-version-check -q -r requirements.txt
if errorlevel 1 goto pip_failed
:quick_restart
call :restart_quick
echo.
echo === Update fertig ===
echo Im Browser laedt die Seite von selbst neu, auf Tablet und Handy die Seite bzw. App neu oeffnen.
goto done

rem ---------- Hilfen ----------
:restart_quick
rem Autostart: das Startskript bleibt liegen, die Stopp-Datei hat den Waechter angehalten.
rem Hat sich das Startskript mit dem Update nicht geaendert, reicht es, es wieder anzustossen.
if not defined AUTO goto restart
if not exist "%STARTUP%\Lichtsteuerung.vbs" goto restart
if not defined OLD goto restart
git diff --quiet %OLD% HEAD -- lichtsteuerung/service.py
if errorlevel 1 goto restart
echo Starte das Programm wieder mit Autostart ...
start "" wscript.exe "%STARTUP%\Lichtsteuerung.vbs"
exit /b 0

:restart
if defined AUTO (
  echo Starte das Programm wieder mit Autostart ...
  python -m lichtsteuerung service install --port %PORT%
  exit /b 0
)
if defined WAS (
  echo Starte das Programm wieder in einem eigenen Fenster ...
  start "Lichtsteuerung" "%HERE%start-windows.bat"
  exit /b 0
)
choice /c JN /m "Programm jetzt starten"
if errorlevel 2 exit /b 0
start "Lichtsteuerung" "%HERE%start-windows.bat"
exit /b 0

:find_git
where git >nul 2>nul
if not errorlevel 1 exit /b 0
rem Mitgeliefertes Git (Setup-Assistent) liegt neben dem Repo
set "GITDIR=%HERE%..\..\git\cmd"
if not exist "%GITDIR%\git.exe" set "GITDIR=%ProgramFiles%\Git\cmd"
if not exist "%GITDIR%\git.exe" set "GITDIR=%LOCALAPPDATA%\Programs\Git\cmd"
if not exist "%GITDIR%\git.exe" exit /b 1
set "PATH=%GITDIR%;%PATH%"
exit /b 0

:abort_stuck_rebase
rem Ein frueher abgebrochenes git pull (Meldung "not currently on a branch") aufraeumen:
rem stellt den Stand davor wieder her, deine Daten-Commits bleiben erhalten.
git symbolic-ref -q HEAD >nul 2>nul
if not errorlevel 1 exit /b 0
echo Ein frueheres Update ist haengen geblieben, stelle den Stand davor wieder her ...
git rebase --abort
exit /b 0

:save_data
rem Ungespeicherte Aenderungen und neue Dateien im Datenordner erst kopieren, dann committen.
rem Sonst bricht git pull ab ("would be overwritten by merge"), sobald GitHub dieselben Dateien hat.
echo Sichere deine Daten ...
robocopy daten "%LOCALAPPDATA%\Lichtsteuerung\daten-vor-update" /E /R:1 /W:1 /NFL /NDL /NJH /NJS /NP >nul
git add -A daten
git diff --cached --quiet
if errorlevel 1 git commit -q -m "Daten gesichert (vor dem Update)"
exit /b 0

:ensure_identity
rem git pull --rebase baut die Daten-Commits neu auf und braucht dafuer Name und E-Mail.
rem Fehlen sie, gilt fuer dieses Repo ein Ersatz (wie bei den Auto-Commits des Programms).
git config user.email >nul 2>nul
if errorlevel 1 git config user.email "lichtsteuerung@localhost"
git config user.name >nul 2>nul
if errorlevel 1 git config user.name "Lichtsteuerung"
exit /b 0

:find_miniforge
set "MF="
for %%P in ("%USERPROFILE%\miniforge3" "%LOCALAPPDATA%\miniforge3" "%ProgramData%\miniforge3") do (
  if not defined MF if exist "%%~P\Scripts\activate.bat" set "MF=%%~P"
)
exit /b 0

:is_running
set "RUNNING="
for /f %%c in ('curl -s -o nul -w "%%{http_code}" --max-time 2 http://127.0.0.1:%PORT%/api/live 2^>nul') do (
  if "%%c"=="200" set "RUNNING=1"
)
exit /b 0

rem ---------- Fehler ----------
:no_install
echo FEHLER: Git, Miniforge oder die Umgebung "licht" fehlen. Erst install-windows.bat ausfuehren.
goto fail
:no_upstream
echo FEHLER: Dieser Zweig hat kein Gegenstueck auf GitHub. Zurueck auf den Hauptzweig mit:
echo   git checkout main
goto fail
:no_fetch
echo FEHLER: GitHub nicht erreichbar. Internetverbindung pruefen, dann erneut starten.
goto fail
:no_stop
echo FEHLER: Das Programm laesst sich nicht beenden. Fenster von start-windows.bat
echo von Hand schliessen und dieses Skript erneut starten.
goto fail
:pull_failed
echo.
echo FEHLER: git pull hat nicht geklappt, Meldung siehe oben.
echo Stelle den Stand von vorher wieder her ...
git rebase --abort >nul 2>nul
call :restart
echo Es laeuft weiter die alte Version, deine Daten sind committet.
echo Eine Kopie liegt in %LOCALAPPDATA%\Lichtsteuerung\daten-vor-update
echo Bitte die Meldung oben an Claude schicken.
goto fail
:pip_failed
echo.
echo FEHLER: Die Pakete liessen sich nicht installieren, Meldung siehe oben.
echo Der neue Code ist schon da. Nach dem Beheben: update-windows.bat oder
echo   python -m pip install -r requirements.txt
call :restart
goto fail

:done
echo.
if /i "%~2"=="neustart" (
  echo Dieses Fenster schliesst sich gleich von selbst.
  timeout /t 5 >nul
  exit /b 0
)
if /i "%~2"=="auto" (
  echo Dieses Fenster schliesst sich gleich von selbst.
  timeout /t 15 >nul
  exit /b 0
)
pause
exit /b 0
:fail
echo.
pause
exit /b 1
