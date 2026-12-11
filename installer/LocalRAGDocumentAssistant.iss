; Inno Setup 6 script for the Local RAG Document Assistant.
;
; Design notes:
;  * Per-user install (no administrator prompt) under
;    %LOCALAPPDATA%\Programs\LocalRAGDocumentAssistant.
;  * No model weights are bundled. Ollama stores models in its own directory
;    and the first-run setup downloads them only after explicit consent.
;  * User data lives in %LOCALAPPDATA%\LocalRAGDocumentAssistant (outside the
;    installation directory) and is never removed by this installer or its
;    uninstaller.
;  * Python packages are installed into the user runtime folder on first
;    launch, not into the installation directory.

#define MyAppName "Local RAG Document Assistant"
#define MyAppVersion "1.0.0"
#define MyAppPublisher "Local RAG Document Assistant"
#define MyAppExeName "launch.bat"

[Setup]
AppId={{B7C0C9E2-8F3B-4D76-9B2A-7E4A1C5D8F01}
AppName={#MyAppName}
AppVersion={#MyAppVersion}
AppVerName={#MyAppName} {#MyAppVersion}
AppPublisher={#MyAppPublisher}
DefaultDirName={localappdata}\Programs\LocalRAGDocumentAssistant
DefaultGroupName={#MyAppName}
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
UsePreviousAppDir=yes
SetupMutex=LocalRAGDocumentAssistant.Setup
OutputDir=output
OutputBaseFilename=LocalRAGDocumentAssistant-Setup-{#MyAppVersion}
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
UninstallDisplayName={#MyAppName}
UninstallDisplayIcon={app}\{#MyAppExeName}
CloseApplications=no
AllowNoIcons=yes
MinVersion=10.0

[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "Create a &desktop shortcut"; GroupDescription: "Additional shortcuts:"; Flags: unchecked

[Files]
Source: "..\backend\app\*"; DestDir: "{app}\backend\app"; Flags: ignoreversion; Excludes: "__pycache__\*,*.pyc,*.pyo"
Source: "..\backend\run_server.py"; DestDir: "{app}\backend"; Flags: ignoreversion
Source: "..\backend\requirements.txt"; DestDir: "{app}\backend"; Flags: ignoreversion
Source: "..\launcher\*"; DestDir: "{app}\launcher"; Flags: ignoreversion; Excludes: "__pycache__\*,*.pyc,*.pyo"
Source: "..\model_manager\*"; DestDir: "{app}\model_manager"; Flags: ignoreversion; Excludes: "__pycache__\*,*.pyc,*.pyo"
Source: "..\frontend\dist\*"; DestDir: "{app}\frontend\dist"; Flags: ignoreversion recursesubdirs
Source: "..\setup.py"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\stop.py"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\launch.bat"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\stop.bat"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\cleanup.bat"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\.env.example"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\README.md"; DestDir: "{app}"; Flags: ignoreversion isreadme
Source: "..\docs\*"; DestDir: "{app}\docs"; Flags: ignoreversion recursesubdirs
Source: "..\evaluation\*"; DestDir: "{app}\evaluation"; Flags: ignoreversion recursesubdirs; Excludes: "__pycache__\*,*.pyc,*.pyo,results\*"

[Icons]
Name: "{group}\Local RAG Document Assistant"; Filename: "{app}\{#MyAppExeName}"; WorkingDir: "{app}"; Comment: "Ask questions about your local documents"
Name: "{group}\Stop Local RAG Document Assistant"; Filename: "{app}\stop.bat"; WorkingDir: "{app}"; Comment: "Stop the local server"
Name: "{group}\Documentation"; Filename: "{app}\docs\INSTALLATION.md"
Name: "{group}\Uninstall Local RAG Document Assistant"; Filename: "{uninstallexe}"
Name: "{autodesktop}\Local RAG Document Assistant"; Filename: "{app}\{#MyAppExeName}"; WorkingDir: "{app}"; Tasks: desktopicon

[Run]
Filename: "{app}\{#MyAppExeName}"; Description: "Launch {#MyAppName}"; WorkingDir: "{app}"; Flags: postinstall nowait skipifsilent

[UninstallRun]
Filename: "{app}\stop.bat"; Parameters: "--no-pause"; WorkingDir: "{app}"; Flags: runhidden waituntilterminated skipifdoesntexist
Filename: "{app}\cleanup.bat"; WorkingDir: "{app}"; Flags: runhidden waituntilterminated skipifdoesntexist
Filename: "{app}\cleanup_pycache.bat"; WorkingDir: "{app}"; Flags: runhidden waituntilterminated skipifdoesntexist

[UninstallDelete]
; Intentionally empty: documents, chat history and vector data live under
; %LOCALAPPDATA%\LocalRAGDocumentAssistant and must survive uninstall.

[Code]
function PythonAvailable(): Boolean;
var
  ResultCode: Integer;
begin
  Result :=
    Exec(ExpandConstant('{sys}\cmd.exe'), '/C where py >nul 2>nul', '', SW_HIDE, ewWaitUntilTerminated, ResultCode) and (ResultCode = 0);
  if not Result then
    Result :=
      Exec(ExpandConstant('{sys}\cmd.exe'), '/C where python >nul 2>nul', '', SW_HIDE, ewWaitUntilTerminated, ResultCode) and (ResultCode = 0);
end;

function PrepareToInstall(var NeedsRestart: Boolean): String;
var
  ResultCode: Integer;
begin
  Result := '';

  { Stop a running copy before replacing files, so Windows does not keep the
    old backend locked and the upgrade starts from a clean state. }
  if FileExists(ExpandConstant('{app}\stop.bat')) then
    Exec(
      ExpandConstant('{app}\stop.bat'),
      '--no-pause',
      ExpandConstant('{app}'),
      SW_HIDE,
      ewWaitUntilTerminated,
      ResultCode
    );

  if not PythonAvailable() then
    Result :=
      'Python 3.11 or newer is required but was not found.' + #13#10 + #13#10 +
      'Install Python 3.11 (64-bit) from https://www.python.org/downloads/windows/ ' +
      'and enable "Add python.exe to PATH". Then run this installer again.';
end;

procedure CurUninstallStepChanged(CurUninstallStep: TUninstallStep);
begin
  if (CurUninstallStep = usPostUninstall) and (not UninstallSilent) then
    MsgBox(
      'Your documents, chat history and vector index were kept in:' + #13#10 +
      ExpandConstant('{localappdata}\LocalRAGDocumentAssistant') + #13#10 + #13#10 +
      'Ollama models were not removed. Delete that folder manually if you ' +
      'want to erase all application data.',
      mbInformation,
      MB_OK
    );
end;
