#define MyAppName "Shorts Студия"
#define MyAppVersion "1.1.0"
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
VersionInfoVersion=1.1.0.0
VersionInfoProductName={#MyAppName}
VersionInfoCompany={#MyAppPublisher}
VersionInfoDescription=Shorts Studio installer
DefaultDirName={localappdata}\Programs\ShortsStudio
DefaultGroupName={#MyAppName}
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
OutputDir=artifacts
OutputBaseFilename=ShortsStudio-Setup-1.1.0
SetupIconFile=payload\video-tools\shorts\assets\shorts_studio.ico
UninstallDisplayIcon={app}\video-tools\shorts\assets\shorts_studio.ico
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern dynamic
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0
CloseApplications=yes
RestartApplications=no
UsePreviousAppDir=no
ArchiveExtraction=full

[Languages]
Name: "russian"; MessagesFile: "compiler:Languages\Russian.isl"

[Files]
Source: "payload\shorts-README.md"; DestDir: "{app}"; Flags: ignoreversion
Source: "payload\shorts-README.md"; DestDir: "{userdesktop}\Shorts"; DestName: "Инструкция.md"; Flags: ignoreversion
Source: "https://github.com/Freresk/shorts-studio/releases/download/v1.1.0/ShortsStudio-Payload-1.1.0-Core.7z"; DestName: "ShortsStudio-Payload-1.1.0-Core.7z"; DestDir: "{app}"; Hash: "70281950792792db10edd4355cc239ac9a6249235ca7d7a2331b2f7d448016f9"; ExternalSize: 124835757; Flags: external download extractarchive recursesubdirs createallsubdirs ignoreversion
Source: "https://github.com/Freresk/shorts-studio/releases/download/v1.1.0/ShortsStudio-Payload-1.1.0-Model-large.7z"; DestName: "ShortsStudio-Payload-1.1.0-Model-large.7z"; DestDir: "{app}"; Hash: "18a8e48851a47332f2c87c3bb7068808980ad8a5e8086658e03e46a4021aba78"; ExternalSize: 1461556113; Flags: external download extractarchive recursesubdirs createallsubdirs ignoreversion
Source: "https://github.com/Freresk/shorts-studio/releases/download/v1.1.0/ShortsStudio-Payload-1.1.0-Model-small.7z"; DestName: "ShortsStudio-Payload-1.1.0-Model-small.7z"; DestDir: "{app}"; Hash: "4eb566d35eff7c44883a374229153d059c8874224259197304936a7a454ad30f"; ExternalSize: 441409400; Flags: external download extractarchive recursesubdirs createallsubdirs ignoreversion
Source: "https://github.com/Freresk/shorts-studio/releases/download/v1.1.0/ShortsStudio-Payload-1.1.0-CUDA.7z"; DestName: "ShortsStudio-Payload-1.1.0-CUDA.7z"; DestDir: "{app}"; Hash: "d10b658fa62ccb2452a792c23ac82ca44e986fa59115a0418969f2c13b5ae569"; ExternalSize: 471760080; Flags: external download extractarchive recursesubdirs createallsubdirs ignoreversion
Source: "https://github.com/Freresk/shorts-studio/releases/download/v1.1.0/ShortsStudio-Payload-1.1.0-Media.7z"; DestName: "ShortsStudio-Payload-1.1.0-Media.7z"; DestDir: "{app}"; Hash: "42b6f4f5fdeb46bda42a1624f478253607666be480f08c63f92f348ef90e3260"; ExternalSize: 688238983; Flags: external download extractarchive recursesubdirs createallsubdirs ignoreversion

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
