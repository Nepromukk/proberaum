; Setup-Assistent für Windows: Lichtsteuerung-Setup.exe
;
; Gebaut von GitHub (.github/workflows/lichtsteuerung-installer.yml) mit Inno Setup 6:
;   ISCC.exe /DAppVersion=0.22.0 lichtsteuerung.iss
; Vorher muss ein MinGit (kleines Git ohne Oberfläche) in build\mingit liegen, das Workflow lädt es.
;
; Ablauf: Ordner wählen, Haken für Desktop-Symbol und Autostart, dann installiert install-windows.bat
; im Hintergrund Miniforge, die Umgebung "licht" (Python 3.11 mit aubio), lädt das Programm von GitHub
; und installiert die Pakete. Git wird mitgeliefert und nur genutzt, wenn keins installiert ist.
; Keine Adminrechte nötig. Updates danach über den Update-Knopf im Editor.

#ifndef AppVersion
  #define AppVersion "0.0.0"
#endif

[Setup]
AppId={{9F3C2A1E-6B7D-4E2A-9C51-3D8F0A7B2E64}
AppName=Lichtsteuerung
AppVersion={#AppVersion}
AppVerName=Lichtsteuerung {#AppVersion}
AppPublisher=Nepromukk
AppPublisherURL=https://github.com/Nepromukk/proberaum
DefaultDirName={userdocs}\Lichtsteuerung
UsePreviousAppDir=yes
DisableDirPage=no
DisableProgramGroupPage=yes
DisableReadyPage=no
PrivilegesRequired=lowest
OutputDir=build
OutputBaseFilename=Lichtsteuerung-Setup
SetupIconFile=lichtsteuerung.ico
UninstallDisplayIcon={app}\setup\lichtsteuerung.ico
UninstallDisplayName=Lichtsteuerung
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
ShowLanguageDialog=no
CloseApplications=no

[Languages]
Name: "de"; MessagesFile: "compiler:Languages\German.isl"

[CustomMessages]
de.Installing=Lade Python, aubio und das Programm und richte alles ein. Das dauert beim ersten Mal 5 bis 15 Minuten, bitte das Fenster offen lassen ...
de.Failed=Die Einrichtung hat nicht geklappt. Die Meldungen stehen in:%n%1%n%nMeist fehlt die Internetverbindung. Das Setup kann gefahrlos noch einmal gestartet werden.%n%nProtokoll jetzt öffnen?

[Tasks]
Name: "desktopicon"; Description: "Symbol auf dem Desktop"
Name: "autostart"; Description: "Mit Windows automatisch starten (läuft unsichtbar im Hintergrund)"; Flags: unchecked

[Files]
Source: "build\mingit\*"; DestDir: "{app}\git"; Flags: ignoreversion recursesubdirs createallsubdirs
Source: "..\install-windows.bat"; DestDir: "{app}\setup"; Flags: ignoreversion
Source: "lichtsteuerung.ico"; DestDir: "{app}\setup"; Flags: ignoreversion

[Icons]
Name: "{userdesktop}\Lichtsteuerung"; Filename: "{app}\proberaum\lichtsteuerung\start-windows.bat"; WorkingDir: "{app}\proberaum\lichtsteuerung"; IconFilename: "{app}\setup\lichtsteuerung.ico"; Tasks: desktopicon
Name: "{userprograms}\Lichtsteuerung\Lichtsteuerung starten"; Filename: "{app}\proberaum\lichtsteuerung\start-windows.bat"; WorkingDir: "{app}\proberaum\lichtsteuerung"; IconFilename: "{app}\setup\lichtsteuerung.ico"
Name: "{userprograms}\Lichtsteuerung\Editor im Browser öffnen"; Filename: "http://localhost:8080/editor"; IconFilename: "{app}\setup\lichtsteuerung.ico"
Name: "{userprograms}\Lichtsteuerung\Aktualisieren"; Filename: "{app}\proberaum\lichtsteuerung\update-windows.bat"; WorkingDir: "{app}\proberaum\lichtsteuerung"
Name: "{userprograms}\Lichtsteuerung\Programmordner"; Filename: "{app}\proberaum\lichtsteuerung"

[Run]
Filename: "{app}\proberaum\lichtsteuerung\start-windows.bat"; WorkingDir: "{app}\proberaum\lichtsteuerung"; Description: "Lichtsteuerung jetzt starten"; Flags: postinstall nowait shellexec skipifsilent; Check: CanStart
; Kurz warten, bis das Programm läuft, dann den Editor öffnen
Filename: "{cmd}"; Parameters: "/c timeout /t 8 /nobreak >nul & start """" http://localhost:8080/editor"; Description: "Editor im Browser öffnen"; Flags: postinstall nowait runhidden skipifsilent; Check: InstallOk

[UninstallRun]
; Autostart entfernen und das laufende Programm beenden. Programm und Daten (Ordner proberaum) bleiben.
Filename: "{%USERPROFILE}\miniforge3\envs\licht\python.exe"; Parameters: "-m lichtsteuerung service uninstall"; WorkingDir: "{app}\proberaum\lichtsteuerung"; Flags: runhidden skipifdoesntexist waituntilterminated; RunOnceId: "service"

[UninstallDelete]
Type: filesandordirs; Name: "{app}\git"
Type: filesandordirs; Name: "{app}\setup"

[Code]
var
  Ok: Boolean;

function InstallOk(): Boolean;
begin
  Result := Ok;
end;

function CanStart(): Boolean;
begin
  { Mit Autostart läuft das Programm schon }
  Result := Ok and not WizardIsTaskSelected('autostart');
end;

procedure RunInstallScript();
var
  Params, LogFile: String;
  Code, Dummy: Integer;
begin
  LogFile := ExpandConstant('{app}\setup\install.log');
  Params := '/c ""' + ExpandConstant('{app}\setup\install-windows.bat') + '" "' + ExpandConstant('{app}') + '" /auto';
  if WizardIsTaskSelected('autostart') then
    Params := Params + ' /autostart';
  Params := Params + ' > "' + LogFile + '" 2>&1"';
  WizardForm.StatusLabel.Caption := CustomMessage('Installing');
  WizardForm.ProgressGauge.Style := npbstMarquee;
  try
    Ok := Exec(ExpandConstant('{cmd}'), Params, ExpandConstant('{app}\setup'), SW_HIDE, ewWaitUntilTerminated, Code) and (Code = 0);
  finally
    WizardForm.ProgressGauge.Style := npbstNormal;
  end;
  Log('install-windows.bat beendet, Rückgabe ' + IntToStr(Code));
  if not Ok then
  begin
    if SuppressibleMsgBox(FmtMessage(CustomMessage('Failed'), [LogFile]), mbError, MB_YESNO, IDNO) = IDYES then
      ShellExec('', LogFile, '', '', SW_SHOWNORMAL, ewNoWait, Dummy);
  end;
end;

procedure CurStepChanged(CurStep: TSetupStep);
begin
  if CurStep = ssPostInstall then
    RunInstallScript();
end;

function NextButtonClick(CurPageID: Integer): Boolean;
begin
  Result := True;
  { Kein Ordner mit Klammern oder Ausrufezeichen: daran scheitert cmd }
  if (CurPageID = wpSelectDir) and
     ((Pos('(', WizardDirValue) > 0) or (Pos(')', WizardDirValue) > 0) or (Pos('!', WizardDirValue) > 0) or (Pos('%', WizardDirValue) > 0)) then
  begin
    MsgBox('Bitte einen Ordner ohne Klammern, Ausrufe- oder Prozentzeichen wählen, z. B. ' + ExpandConstant('{userdocs}\Lichtsteuerung') + '.', mbError, MB_OK);
    Result := False;
  end;
end;
