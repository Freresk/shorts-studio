$ErrorActionPreference = 'SilentlyContinue'
$here = Split-Path -Parent $MyInvocation.MyCommand.Path
$urlFile = Join-Path $here 'link_url.txt'
$logFile = Join-Path $here 'link_task.log'
$url = ''
if (Test-Path -LiteralPath $urlFile) {
    $url = [System.IO.File]::ReadAllText($urlFile, [System.Text.Encoding]::UTF8).Trim()
}
Add-Content -LiteralPath $logFile -Encoding UTF8 -Value ((Get-Date -Format 'HH:mm:ss') + ' task start: ' + $url)
if ($url -and $url -match '^https?://') {
    $shell = New-Object -ComObject Shell.Application
    $shell.ShellExecute($url)
    Start-Sleep -Milliseconds 3000
    Add-Content -LiteralPath $logFile -Encoding UTF8 -Value ((Get-Date -Format 'HH:mm:ss') + ' ShellExecute issued')
} else {
    Add-Content -LiteralPath $logFile -Encoding UTF8 -Value 'bad url'
}
