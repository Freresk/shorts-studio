$ErrorActionPreference = 'SilentlyContinue'
$here = Split-Path -Parent $MyInvocation.MyCommand.Path
$startup = [Environment]::GetFolderPath('Startup')
if (-not (Test-Path -LiteralPath $startup)) { exit 0 }
$agent = Join-Path $here 'link_agent.ps1'
if (-not (Test-Path -LiteralPath $agent)) { exit 0 }
$vbsPath = Join-Path $startup 'ShortsStudioLinkAgent.vbs'
$vbs = @'
' Starts the Shorts Studio link helper at Windows logon.
Dim sh
Set sh = CreateObject("WScript.Shell")
sh.Run "powershell.exe -NoProfile -WindowStyle Hidden -ExecutionPolicy Bypass -File ""__AGENT__""", 0, False
'@
$vbs = $vbs.Replace('__AGENT__', $agent)
Set-Content -LiteralPath $vbsPath -Value $vbs -Encoding ASCII
$existing = Get-CimInstance Win32_Process -Filter "Name='powershell.exe'" | Where-Object {
    $_.CommandLine -like ('*' + $agent + '*') -and $_.CommandLine -notlike '*install_link_agent.ps1*'
}
if (-not $existing) {
    Start-Process -FilePath 'wscript.exe' -ArgumentList ('"' + $vbsPath + '"') -WindowStyle Hidden
}
exit 0
