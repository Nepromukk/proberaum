@echo off
rem Lichtsteuerung unter Windows installieren (Doppelklick). Adminrechte braucht nur die
rem Git-Installation, falls Git fehlt (Windows fragt dann nach).
rem Holt bei Bedarf Git und Miniforge, laedt das Repo von GitHub, legt die Python-Umgebung
rem "licht" an und installiert die Pakete. Mehrfach ausfuehren schadet nicht, es wird nur
rem nachgeholt, was fehlt.
rem
rem Liegt die Datei im Repo (proberaum\lichtsteuerung), wird dieses Repo genutzt.
rem Einzeln heruntergeladen landet das Repo in %USERPROFILE%\Documents\Lichtsteuerung,
rem anderes Ziel als Argument: install-windows.bat D:\Licht
setlocal
set "REPO_URL=https://github.com/Nepromukk/proberaum.git"
set "MF_URL=https://github.com/conda-forge/miniforge/releases/latest/download/Miniforge3-Windows-x86_64.exe"
set "STARTUP=%APPDATA%\Microsoft\Windows\Start Menu\Programs\Startup"
echo.
echo === Lichtsteuerung installieren ===
echo.

rem ---------- 1. Git ----------
call :find_git
if not errorlevel 1 goto git_ok
echo [1/5] Git fehlt, wird mit winget installiert ...
where winget >nul 2>nul
if errorlevel 1 goto no_winget
winget install --id Git.Git -e --source winget --accept-package-agreements --accept-source-agreements
call :find_git
if errorlevel 1 goto no_git
:git_ok
echo [1/5] Git: ok

rem ---------- 2. Miniforge ----------
call :find_miniforge
if defined MF goto mf_ok
echo [2/5] Miniforge fehlt, wird heruntergeladen ...
set "MFEXE=%TEMP%\Miniforge3-Windows-x86_64.exe"
curl -L --fail -o "%MFEXE%" %MF_URL%
if errorlevel 1 goto no_download
echo       Installiere nach %USERPROFILE%\miniforge3, das dauert ein paar Minuten ...
start /wait "" "%MFEXE%" /InstallationType=JustMe /RegisterPython=0 /S /D=%USERPROFILE%\miniforge3
del "%MFEXE%" >nul 2>nul
call :find_miniforge
if not defined MF goto no_miniforge
:mf_ok
echo [2/5] Miniforge: %MF%

rem ---------- 3. Repo ----------
set "APP=%~dp0"
if exist "%APP%lichtsteuerung\__main__.py" goto repo_ok
set "BASE=%USERPROFILE%\Documents\Lichtsteuerung"
if not "%~1"=="" set "BASE=%~1"
set "APP=%BASE%\proberaum\lichtsteuerung\"
if exist "%BASE%\proberaum\.git" goto repo_ok
echo [3/5] Lade das Repo nach %BASE%\proberaum ...
echo       Beim ersten Mal oeffnet sich ein Browserfenster: bei GitHub anmelden und Zugriff erlauben.
if not exist "%BASE%" mkdir "%BASE%"
git clone %REPO_URL% "%BASE%\proberaum"
if errorlevel 1 goto no_clone
:repo_ok
cd /d "%APP%"
if errorlevel 1 goto no_clone
echo [3/5] Programmordner: %CD%

rem ---------- 4. Python-Umgebung ----------
if exist "%MF%\envs\licht\python.exe" goto env_ok
echo [4/5] Lege die Python-Umgebung "licht" an (Python 3.11 mit aubio), das dauert ein paar Minuten ...
call "%MF%\condabin\conda.bat" create -y -n licht -c conda-forge python=3.11 aubio "libblas=*=*openblas"
if not exist "%MF%\envs\licht\python.exe" goto no_env
:env_ok
call "%MF%\Scripts\activate.bat" licht
if errorlevel 1 goto no_env
echo [4/5] Umgebung licht: ok

rem ---------- 5. Pakete ----------
echo [5/5] Installiere die Python-Pakete ...
python -m pip install --disable-pip-version-check -r requirements.txt
if errorlevel 1 goto no_pip
python -c "import flask, numpy, aubio"
if errorlevel 1 goto no_pip
git config --global pull.rebase true
call :ensure_identity
echo [5/5] Pakete: ok
echo.
echo === Installation fertig ===
echo.

rem ---------- Starten ----------
call :is_running
if defined RUNNING (
  echo Das Programm laeuft schon. Nach einem Update bitte update-windows.bat nutzen.
  goto done
)
if exist "%STARTUP%\Lichtsteuerung.vbs" (
  echo Autostart ist eingerichtet, starte das Programm ...
  python -m lichtsteuerung service install
  goto done
)
choice /c JN /m "Mit Windows automatisch starten (Autostart)"
if errorlevel 2 goto ask_start
python -m lichtsteuerung service install
goto done
:ask_start
choice /c JN /m "Jetzt starten"
if errorlevel 2 goto done
start "Lichtsteuerung" "%APP%start-windows.bat"

:done
echo.
echo Starten:     Doppelklick auf start-windows.bat
echo Updates:     Doppelklick auf update-windows.bat
echo Programm:    %APP%
echo Oberflaeche: http://localhost:8080/editor
echo.
pause
exit /b 0

rem ---------- Hilfen ----------
:find_git
where git >nul 2>nul
if not errorlevel 1 exit /b 0
set "GITDIR=%ProgramFiles%\Git\cmd"
if not exist "%GITDIR%\git.exe" set "GITDIR=%LOCALAPPDATA%\Programs\Git\cmd"
if not exist "%GITDIR%\git.exe" exit /b 1
set "PATH=%GITDIR%;%PATH%"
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
for /f %%c in ('curl -s -o nul -w "%%{http_code}" --max-time 2 http://127.0.0.1:8080/api/live 2^>nul') do (
  if "%%c"=="200" set "RUNNING=1"
)
exit /b 0

rem ---------- Fehler ----------
:no_winget
echo.
echo FEHLER: winget fehlt. Git von https://git-scm.com/download/win installieren
echo und dieses Skript danach erneut starten.
goto fail
:no_git
echo.
echo FEHLER: Git wurde installiert, ist aber noch nicht zu finden.
echo Dieses Fenster schliessen und das Skript erneut starten.
goto fail
:no_download
echo.
echo FEHLER: Miniforge liess sich nicht herunterladen. Internetverbindung pruefen
echo oder den Installer von https://github.com/conda-forge/miniforge von Hand
echo installieren ("Just Me") und das Skript erneut starten.
goto fail
:no_miniforge
echo.
echo FEHLER: Miniforge ist nach der Installation nicht zu finden.
echo Erwartet in %USERPROFILE%\miniforge3. Von Hand installieren ("Just Me"), dann erneut starten.
goto fail
:no_clone
echo.
echo FEHLER: Das Repo liess sich nicht laden. Bei GitHub angemeldet und Zugriff auf
echo Nepromukk/proberaum? Meldung oben pruefen und das Skript erneut starten.
goto fail
:no_env
echo.
echo FEHLER: Die Umgebung "licht" liess sich nicht anlegen oder aktivieren. Meldung oben pruefen.
goto fail
:no_pip
echo.
echo FEHLER: Die Pakete liessen sich nicht installieren. Meldung oben pruefen.
goto fail
:fail
echo Das Skript kann gefahrlos erneut gestartet werden.
echo.
pause
exit /b 1
