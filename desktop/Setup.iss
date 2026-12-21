[Setup]
#ifdef Isolated
#define AKId "1D755833-1427-46B4-9C23-385ACD122B52"
#else
#define AKId "BC8D38AF-B80A-43EE-91EB-CED42A5271DF"
#endif
AppId={{{#AKId}}
AppName=AlphaKeep
AppVersion=2.0.6
AppVerName=AlphaKeep 2.0.6
AppPublisher=AlphaKeep
VersionInfoVersion=2.0.6.0
DefaultDirName={localappdata}\Programs\AlphaKeep
DefaultGroupName=AlphaKeep
DisableProgramGroupPage=yes
DisableDirPage=no
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0
#ifdef Isolated
OutputDir=build
OutputBaseFilename=Smoke202
#else
OutputDir=dist
OutputBaseFilename=AlphaKeep-2.0.6-Setup-x64
#endif
SetupIconFile=src\icon.ico
UninstallDisplayIcon={app}\AlphaKeep.exe
Compression=lzma2/fast
SolidCompression=yes
WizardStyle=modern
CloseApplications=yes
RestartApplications=no
[Languages]
Name: "chinesesimplified"; MessagesFile: "compiler:Languages\ChineseSimplified.isl"
Name: "english"; MessagesFile: "compiler:Default.isl"
[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"; Flags: unchecked
[Files]
Source: "build\app\AlphaKeep.exe"; DestDir: "{app}"; Flags: ignoreversion
Source: "build\app\*"; DestDir: "{app}\app"; Excludes: "AlphaKeep.exe"; Flags: ignoreversion recursesubdirs createallsubdirs
#ifndef Isolated
[Icons]
Name: "{group}\AlphaKeep"; Filename: "{app}\AlphaKeep.exe"; WorkingDir: "{app}"
Name: "{autodesktop}\AlphaKeep"; Filename: "{app}\AlphaKeep.exe"; Tasks: desktopicon
#endif
[Run]
Filename: "{app}\AlphaKeep.exe"; Description: "{cm:LaunchProgram,AlphaKeep}"; Flags: nowait postinstall skipifsilent
[Code]
function IsNewer(Path: String): Boolean;
var
  MS, LS: Cardinal;
begin
  Result := False;
  if GetVersionNumbers(AddBackslash(Path) + 'AlphaKeep.exe', MS, LS) then
    Result := (MS > $00020000) or ((MS = $00020000) and (LS > $00060000));
end;

function PrepareToInstall(var NeedsRestart: Boolean): String;
var
  Prev: String;
begin
  Result := '';
  if IsNewer(WizardDirValue) or
     (RegQueryStringValue(HKCU, 'Software\Microsoft\Windows\CurrentVersion\Uninstall\{{#AKId}}_is1', 'InstallLocation', Prev) and IsNewer(Prev)) then
  begin
    Result := '检测到更高版本的 AlphaKeep。为保护已有配置，已阻止降级安装。';
    Log('AlphaKeep: downgrade blocked');
  end;
end;

procedure CurUninstallStepChanged(CurUninstallStep: TUninstallStep);
var
  ExitCode: Integer;
begin
  if CurUninstallStep = usUninstall then
  begin
    if not UninstallSilent then
      Exec(ExpandConstant('{app}\AlphaKeep.exe'), '--maintenance',
           ExpandConstant('{app}'), SW_SHOWNORMAL, ewWaitUntilTerminated, ExitCode);
  end;
end;
