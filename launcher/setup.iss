[Setup]
AppId={{12E4407E-24A7-4C04-A485-C22A704C1B67}
AppName=伊瑟助手
AppVersion={#Version}
VersionInfoVersion={#Version}.0
DefaultDirName={localappdata}\Programs\EtheriaAssistant
DefaultGroupName=伊瑟助手
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0.19041
OutputDir=..\dist
OutputBaseFilename=EtheriaAssistant-{#Version}-win64-Setup
SetupIconFile=assistant.ico
UninstallDisplayIcon={app}\伊瑟助手.exe
DisableProgramGroupPage=yes
DisableDirPage=no
WizardStyle=modern
Compression=lzma2/fast
SolidCompression=yes
CloseApplications=no
RestartApplications=no
ChangesEnvironment=no
Uninstallable=not IsTestInstall
CreateUninstallRegKey=not IsTestInstall

[Languages]
Name: "zhcn"; MessagesFile: "ChineseSimplified.isl"

[Tasks]
Name: "desktopicon"; Description: "在桌面创建快捷方式"; GroupDescription: "快捷方式"

[Files]
Source: "{#SourceRoot}\*"; DestDir: "{app}"; Excludes: "automation-runs\*,predictions\*,debug\*,__pycache__,*.pyc,*.log,*.sqlite3,preferences.ini"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{group}\伊瑟助手"; Filename: "{app}\伊瑟助手.exe"; WorkingDir: "{app}"
Name: "{userdesktop}\伊瑟助手"; Filename: "{app}\伊瑟助手.exe"; WorkingDir: "{app}"; Tasks: desktopicon

[Run]
Filename: "{app}\伊瑟助手.exe"; Description: "启动伊瑟助手"; Flags: nowait postinstall skipifsilent unchecked

[Messages]
FinishedLabel=伊瑟助手已安装完成。启动时请允许 Windows 管理员权限提示。遇到问题可在左下角导出日志。

[Code]
function IsTestInstall: Boolean;
begin
  Result := ExpandConstant('{param:TestInstall|0}') = '1';
end;
