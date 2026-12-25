"""Generate and compile the small online Inno Setup installer from the archive manifest."""
from __future__ import annotations

import hashlib
import json
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ART = HERE / "artifacts"
VERSION = "1.2.1"
OWNER = "Freresk"
REPO = "shorts-studio"
TAG = f"v{VERSION}"
BASE_URL = f"https://github.com/{OWNER}/{REPO}/releases/download/{TAG}/"
SETUP_NAME = f"ShortsStudio-Setup-{VERSION}.exe"
ISCC = Path(r"C:\Users\PC\AppData\Local\Programs\Inno Setup 6\ISCC.exe")


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while True:
            b = f.read(8 * 1024 * 1024)
            if not b:
                break
            h.update(b)
    return h.hexdigest()


def main() -> None:
    manifest = json.loads((HERE / "payload_manifest.json").read_text(encoding="utf-8"))
    files_lines = []
    for item in manifest:
        name = item["name"]
        files_lines.append(
            f'Source: "{BASE_URL}{name}"; DestName: "{name}"; DestDir: "{{app}}"; '
            f'Hash: "{item["sha256"]}"; ExternalSize: {item["size"]}; '
            f'Flags: external download extractarchive recursesubdirs createallsubdirs ignoreversion'
        )
    files_block = "\n".join(files_lines)
    iss = f'''#define MyAppName "Shorts Студия"
#define MyAppVersion "{VERSION}"
#define MyAppPublisher "{OWNER}"
#define MyAppURL "https://github.com/{OWNER}/{REPO}"

[Setup]
AppId={{{{C9D4B074-7F4F-4FD0-9A13-4EE3A070B678}}
AppName={{#MyAppName}}
AppVersion={{#MyAppVersion}}
AppVerName={{#MyAppName}} {{#MyAppVersion}}
AppPublisher={{#MyAppPublisher}}
AppPublisherURL={{#MyAppURL}}
AppSupportURL={{#MyAppURL}}/issues
AppUpdatesURL={{#MyAppURL}}/releases
VersionInfoVersion={VERSION}.0
VersionInfoProductName={{#MyAppName}}
VersionInfoCompany={{#MyAppPublisher}}
VersionInfoDescription=Shorts Studio installer
DefaultDirName={{localappdata}}\\Programs\\ShortsStudio
DefaultGroupName={{#MyAppName}}
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
OutputDir=artifacts
OutputBaseFilename=ShortsStudio-Setup-{VERSION}
SetupIconFile=payload\\video-tools\\shorts\\assets\\shorts_studio.ico
UninstallDisplayIcon={{app}}\\video-tools\\shorts\\assets\\shorts_studio.ico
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
Name: "russian"; MessagesFile: "compiler:Languages\\Russian.isl"

[Files]
Source: "payload\\shorts-README.md"; DestDir: "{{app}}"; Flags: ignoreversion
Source: "payload\\shorts-README.md"; DestDir: "{{userdesktop}}\\Shorts"; DestName: "Инструкция.md"; Flags: ignoreversion
{files_block}

[Dirs]
Name: "{{userdesktop}}\\Shorts\\Исходники"; Flags: uninsneveruninstall

[Icons]
Name: "{{group}}\\Shorts Студия"; Filename: "{{app}}\\.python313\\pythonw.exe"; Parameters: "-X utf8 ""{{app}}\\video-tools\\shorts\\shorts_gui.py"""; WorkingDir: "{{app}}"; IconFilename: "{{app}}\\video-tools\\shorts\\assets\\shorts_studio.ico"
Name: "{{group}}\\Инструкция"; Filename: "notepad.exe"; Parameters: """{{app}}\\shorts-README.md"""
Name: "{{group}}\\Удалить Shorts Студию"; Filename: "{{uninstallexe}}"
Name: "{{userdesktop}}\\Shorts Студия"; Filename: "{{app}}\\.python313\\pythonw.exe"; Parameters: "-X utf8 ""{{app}}\\video-tools\\shorts\\shorts_gui.py"""; WorkingDir: "{{app}}"; IconFilename: "{{app}}\\video-tools\\shorts\\assets\\shorts_studio.ico"

[Run]
Filename: "powershell.exe"; Parameters: "-NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File ""{{app}}\\video-tools\\shorts\\install_link_agent.ps1"""; Flags: runhidden waituntilterminated; StatusMsg: "Настраиваю открытие ссылок…"
Filename: "{{app}}\\.python313\\pythonw.exe"; Parameters: "-X utf8 ""{{app}}\\video-tools\\shorts\\shorts_gui.py"""; WorkingDir: "{{app}}"; Description: "Запустить Shorts Студию"; Flags: nowait postinstall skipifsilent
Filename: "{{app}}\\.python313\\pythonw.exe"; Parameters: "-X utf8 ""{{app}}\\video-tools\\shorts\\shorts_gui.py"""; WorkingDir: "{{app}}"; Flags: nowait; Check: WizardSilent

[UninstallDelete]
Type: files; Name: "{{userstartup}}\\ShortsStudioLinkAgent.vbs"
'''
    (HERE / "ShortsStudioOnline.iss").write_text(iss, encoding="utf-8-sig")
    print("Wrote ShortsStudioOnline.iss", flush=True)
    r = subprocess.run([str(ISCC), str(HERE / "ShortsStudioOnline.iss")], capture_output=True, text=True,
                       encoding="utf-8", errors="replace")
    print(r.stdout[-3000:])
    if r.returncode != 0:
        print(r.stderr[-2000:])
        raise SystemExit("ISCC failed: " + str(r.returncode))
    setup = ART / SETUP_NAME
    if not setup.exists():
        raise SystemExit("Setup output not found: " + str(setup))
    lines = [f"{sha256(setup)}  {setup.name}", ""]
    for item in manifest:
        lines.append(f"{item['sha256']}  {item['name']}")
    (ART / "SHA256SUMS.txt").write_text("\n".join(lines) + "\n", encoding="ascii")
    print("SETUP", setup, f"{setup.stat().st_size / 1048576:.1f} MB", "sha256", sha256(setup))
    print("SHA256SUMS.txt written", flush=True)


if __name__ == "__main__":
    main()
