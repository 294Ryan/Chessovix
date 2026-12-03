; ============================================================================
; Chessovix.iss - Inno Setup 6 installer script
;
; Place it in the project root (next to LICENSE and packup.spec). Usage:
;   1. pyinstaller --noconfirm --clean packup.spec        -> produces dist\Chessovix\
;   2. Open this file in the Inno Setup Compiler and compile (or: ISCC.exe Chessovix.iss)
;   Output: installer_output\Chessovix-<version>-Setup.exe (add installer_output\ to .gitignore)
;
; Installer behavior (decided specification):
;   - Installs for the current user only (PrivilegesRequired=lowest, no administrator rights
;     needed); default path %LOCALAPPDATA%\Programs\Chessovix
;   - Shows LICENSE first (InfoBeforeFile: display only, no acceptance required)
;   - The desktop shortcut is an installer option, checked by default; the Start menu shortcut
;     is always created
;   - The installer is English only (built in)
;   - On uninstall, asks whether to also delete settings and data (%APPDATA%\Chessovix);
;     the default answer is "No"
;
; When releasing a new version, change MyAppVersion (it must match app_info.APP_VERSION).
; NEVER change AppId: Inno uses it to recognize "this is an upgrade of the same program"; if it
; changes, the installer treats it as a different program.
; ============================================================================

#define MyAppName      "Chessovix"
#define MyAppVersion   "1.0.0"
#define MyAppPublisher "294Ryan"
#define MyAppURL       "https://github.com/294Ryan/Chessovix"
#define MyAppExeName   "Chessovix.exe"

; Use the official .ico if it exists (not tracked in Git, only on the author's machine),
; otherwise the placeholder icon shipped in the repo (same logic as packup.spec and app_info.py)
#if FileExists("assets\icons\app_official.ico")
  #define MyAppIcon "assets\icons\app_official.ico"
#else
  #define MyAppIcon "assets\icons\app_placeholder.ico"
#endif

[Setup]
AppId={{5232F0D3-410B-4191-8E04-2077A7CF7071}
AppName={#MyAppName}
AppVersion={#MyAppVersion}
AppPublisher={#MyAppPublisher}
AppPublisherURL={#MyAppURL}
AppSupportURL={#MyAppURL}/issues
AppUpdatesURL={#MyAppURL}/releases

; Install for the current user only; no administrator rights needed
PrivilegesRequired=lowest
DefaultDirName={localappdata}\Programs\{#MyAppName}
DisableProgramGroupPage=yes

; The bundled Stockfish is a 64-bit program (x64 is flagged as deprecated since Inno 6.3 but still
; works; versions before 6.3 only accept this spelling)
ArchitecturesAllowed=x64
ArchitecturesInstallIn64BitMode=x64

; Show the license text only; no acceptance required
InfoBeforeFile=LICENSE

SetupIconFile={#MyAppIcon}
UninstallDisplayIcon={app}\{#MyAppExeName}
UninstallDisplayName={#MyAppName}

OutputDir=installer_output
OutputBaseFilename={#MyAppName}-{#MyAppVersion}-Setup
Compression=lzma2
SolidCompression=yes
WizardStyle=modern

[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"

[Tasks]
; No unchecked flag = checked by default
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"

[Files]
Source: "dist\{#MyAppName}\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs
; Also place a copy of the license documents at the top level of the install folder, so users can find them directly
Source: "LICENSE";                DestDir: "{app}"; Flags: ignoreversion
Source: "THIRD_PARTY_NOTICES.md"; DestDir: "{app}"; Flags: ignoreversion
Source: "TRADEMARK.md";           DestDir: "{app}"; Flags: ignoreversion

[Icons]
Name: "{autoprograms}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"
Name: "{autodesktop}\{#MyAppName}";  Filename: "{app}\{#MyAppExeName}"; Tasks: desktopicon

[Run]
Filename: "{app}\{#MyAppExeName}"; Description: "{cm:LaunchProgram,{#StringChange(MyAppName, '&', '&&')}}"; Flags: nowait postinstall skipifsilent

[Code]
{ Uninstall: ask whether to also delete settings and data (%APPDATA%\Chessovix).
  The default answer is "No" (keep); silent uninstalls (/SILENT, /VERYSILENT) do not ask and always keep it. }
procedure CurUninstallStepChanged(CurUninstallStep: TUninstallStep);
var
  DataDir: String;
begin
  if CurUninstallStep = usPostUninstall then
  begin
    DataDir := ExpandConstant('{userappdata}\{#MyAppName}');
    if DirExists(DataDir) and (not UninstallSilent) then
    begin
      if MsgBox('Also delete your settings and saved data?' + #13#10 + #13#10 + DataDir,
                mbConfirmation, MB_YESNO or MB_DEFBUTTON2) = IDYES then
        DelTree(DataDir, True, True, True);
    end;
  end;
end;
