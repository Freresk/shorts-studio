#define MyAppName "Shorts Студия"
#define MyAppVersion "1.0.0"
#define MyAppPublisher "Freresk"
#define MyAppURL "https://github.com/Freresk/shorts-studio"

[Setup]
AppId={{C9D4B074-7F4F-4FD0-9A13-4EE3A070B678}
AppName={#MyAppName}
AppVersion={#MyAppVersion}
AppVerName={#MyAppName} {#MyAppVersion}
AppPublisher={#MyAppPublisher}
AppPublisherURL={#MyAppURL}
AppSupportURL={#MyAppURL}/issues
AppUpdatesURL={#MyAppURL}/releases
VersionInfoVersion={#MyAppVersion}.0
VersionInfoProductName={#MyAppName}
VersionInfoCompany={#MyAppPublisher}
VersionInfoDescription=Shorts Studio installer
DefaultDirName={localappdata}\Programs\ShortsStudio
DefaultGroupName={#MyAppName}
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
OutputDir=artifacts
OutputBaseFilename=ShortsStudio-Setup-{#MyAppVersion}
SetupIconFile=payload\video-tools\shorts\assets\shorts_studio.ico
UninstallDisplayIcon={app}\video-tools\shorts\assets\shorts_studio.ico
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0
CloseApplications=yes
RestartApplications=no
UsePreviousAppDir=no

[Languages]
Name: "russian"; MessagesFile: "compiler:Languages\Russian.isl"

[Files]
Source: "payload\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs
Source: "payload\shorts-README.md"; DestDir: "{userdesktop}\Shorts"; DestName: "Инструкция.md"; Flags: ignoreversion

[Dirs]
Name: "{userdesktop}\Shorts\Исходники"; Flags: uninsneveruninstall

[Icons]
Name: "{group}\Shorts Студия"; Filename: "{app}\.python313\pythonw.exe"; Parameters: "-X utf8 ""{app}\video-tools\shorts\shorts_gui.py"""; WorkingDir: "{app}"; IconFilename: "{app}\video-tools\shorts\assets\shorts_studio.ico"
Name: "{group}\Инструкция"; Filename: "notepad.exe"; Parameters: """{app}\shorts-README.md"""
Name: "{group}\Удалить Shorts Студию"; Filename: "{uninstallexe}"
Name: "{userdesktop}\Shorts Студия"; Filename: "{app}\.python313\pythonw.exe"; Parameters: "-X utf8 ""{app}\video-tools\shorts\shorts_gui.py"""; WorkingDir: "{app}"; IconFilename: "{app}\video-tools\shorts\assets\shorts_studio.ico"

[Run]
Filename: "powershell.exe"; Parameters: "-NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File ""{app}\video-tools\shorts\install_link_agent.ps1"""; Flags: runhidden waituntilterminated; StatusMsg: "Настраиваю открытие ссылок…"
Filename: "{app}\.python313\pythonw.exe"; Parameters: "-X utf8 ""{app}\video-tools\shorts\shorts_gui.py"""; WorkingDir: "{app}"; Description: "Запустить Shorts Студию"; Flags: nowait postinstall skipifsilent
Filename: "{app}\.python313\pythonw.exe"; Parameters: "-X utf8 ""{app}\video-tools\shorts\shorts_gui.py"""; WorkingDir: "{app}"; Flags: nowait; Check: WizardSilent

[UninstallDelete]
Type: files; Name: "{userstartup}\ShortsStudioLinkAgent.vbs"
