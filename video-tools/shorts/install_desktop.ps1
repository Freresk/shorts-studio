# Creates the Shorts Studio folder structure on the Desktop and the shortcut.
# Run from PowerShell:  pwsh -File video-tools\shorts\install_desktop.ps1
$ErrorActionPreference = 'Stop'
$here = Split-Path -Parent $MyInvocation.MyCommand.Path
$root = (Resolve-Path (Join-Path $here '..\..')).Path
$desktop = [Environment]::GetFolderPath('Desktop')
$shortsHome = Join-Path $desktop 'Shorts'
$out = Join-Path $shortsHome 'Готовые'
$src = Join-Path $shortsHome 'Исходники'
$store = Join-Path $root 'shorts-output'
New-Item -ItemType Directory -Force -Path $store, $src, $shortsHome | Out-Null

# «Готовые» на рабочем столе — папка-ссылка (junction) на хранилище проекта.
# Так в неё можно писать из Python, даже если Desktop/OneDrive ограничивает запись.
$outItem = Get-Item -LiteralPath $out -Force -ErrorAction SilentlyContinue
if (-not $outItem) {
    New-Item -ItemType Junction -Path $out -Target $store | Out-Null
}
elseif ($outItem.LinkType -ne 'Junction') {
    Get-ChildItem -LiteralPath $out -Force | ForEach-Object {
        Move-Item -LiteralPath $_.FullName -Destination (Join-Path $store $_.Name) -Force
    }
    if ((Get-ChildItem -LiteralPath $out -Force | Measure-Object).Count -eq 0) {
        Remove-Item -LiteralPath $out -Force
        New-Item -ItemType Junction -Path $out -Target $store | Out-Null
    }
}

$sourceReadme = @'
Сюда можно класть исходные видеофайлы.
Их можно перетащить прямо в окно «Shorts Студия» или выбрать кнопкой «Выбрать файл…».
Ссылки на Twitch VOD, YouTube и другие поддерживаемые сайты вставляются в поле «Файл или ссылка» в приложении.
'@
Set-Content -LiteralPath (Join-Path $src 'Куда класть видео.txt') -Value $sourceReadme -Encoding UTF8

$pythonw = Join-Path $root '.python313\pythonw.exe'
$gui = Join-Path $root 'video-tools\shorts\shorts_gui.py'
$icon = Join-Path $root 'video-tools\shorts\assets\shorts_studio.ico'
$lnkPath = Join-Path $desktop 'Shorts Студия.lnk'
$ws = New-Object -ComObject WScript.Shell
$lnk = $ws.CreateShortcut($lnkPath)
$lnk.TargetPath = $pythonw
$lnk.Arguments = '-X utf8 "' + $gui + '"'
$lnk.WorkingDirectory = $root
$lnk.IconLocation = $icon + ',0'
$lnk.Description = 'Shorts Студия — автонарезка Shorts из видео и Twitch VOD'
$lnk.WindowStyle = 1
$lnk.Save()

# Keep a copy of the instruction next to the videos.
$readme = Join-Path $root 'shorts-README.md'
if (Test-Path -LiteralPath $readme) {
    Copy-Item -LiteralPath $readme -Destination (Join-Path $shortsHome 'Инструкция.md') -Force
}

# Background link helper: autostart at logon from the user's Startup folder.
$startup = [Environment]::GetFolderPath('Startup')
if (Test-Path -LiteralPath $startup) {
    $agentPath = Join-Path $here 'link_agent.ps1'
    $vbs = @'
' Starts the Shorts Studio link helper at Windows logon.
Dim sh
Set sh = CreateObject("WScript.Shell")
sh.Run "powershell.exe -NoProfile -WindowStyle Hidden -ExecutionPolicy Bypass -File ""__AGENT__""", 0, False
'@
    $vbs = $vbs.Replace('__AGENT__', $agentPath)
    Set-Content -LiteralPath (Join-Path $startup 'ShortsStudioLinkAgent.vbs') -Value $vbs -Encoding ASCII
}

Write-Output "Shortcut: $lnkPath"
Write-Output "Output:   $out"
Write-Output "Sources:  $src"
