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
python -m lichtsteuerung %*
pause
