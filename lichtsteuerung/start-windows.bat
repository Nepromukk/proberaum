@echo off
rem Lichtsteuerung unter Windows starten (Doppelklick). Weitere Optionen werden durchgereicht,
rem z. B.: start-windows.bat serve --port 8081
setlocal
set "ACT="
for %%P in ("%USERPROFILE%\miniforge3" "%LOCALAPPDATA%\miniforge3" "%ProgramData%\miniforge3") do (
  if not defined ACT if exist "%%~P\Scripts\activate.bat" set "ACT=%%~P\Scripts\activate.bat"
)
if not defined ACT (
  echo Miniforge nicht gefunden. Siehe README, Abschnitt Installation.
  pause
  exit /b 1
)
call "%ACT%" licht
if errorlevel 1 (
  echo Umgebung "licht" fehlt. Siehe README, Abschnitt Installation.
  pause
  exit /b 1
)
cd /d "%~dp0"
rem Mitgeliefertes Git (Setup-Assistent) liegt neben dem Repo, falls keins installiert ist
where git >nul 2>nul || if exist "%~dp0..\..\git\cmd\git.exe" set "PATH=%~dp0..\..\git\cmd;%PATH%"
python -m lichtsteuerung %*
:nochmal
rem Knopf "Neu starten" im Editor: Das Programm endet mit Code 3 und startet hier im selben Fenster wieder.
rem (Alles bis zur Zeile mit python bleibt unveraendert: ein laufendes Fenster liest nach einem Update hier weiter.)
if not "%ERRORLEVEL%"=="3" goto ende
echo.
echo Starte neu ...
python -m lichtsteuerung %*
goto nochmal
:ende
pause
