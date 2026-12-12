@echo off
rem Lichtsteuerung in Claude Desktop eintragen (Doppelklick, einmal pro Rechner).
rem Danach kann Claude Desktop Effekte und Playlists direkt im Programm anlegen, ohne Copy und Paste.
rem Anderer Port als 8080: claude-desktop-einrichten.bat --port 8081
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
echo.
echo === Lichtsteuerung in Claude Desktop eintragen ===
echo.
python -m lichtsteuerung claude-einrichten --schreiben %*
echo.
pause
