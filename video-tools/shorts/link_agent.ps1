# Background helper for Shorts Studio: watches link_url.txt and opens a newly written
# http(s) URL via Shell.Application. It only runs while the user is logged in and is
# started by the task "ShortsStudioLinkAgent" (created by the project installer).
$ErrorActionPreference = 'SilentlyContinue'
$here = Split-Path -Parent $MyInvocation.MyCommand.Path
$urlFile = Join-Path $here 'link_url.txt'
$logFile = Join-Path $here 'link_agent.log'
$heartbeat = Join-Path $here 'link_agent_heartbeat.txt'
$lastWrite = [DateTime]::MinValue
if (Test-Path -LiteralPath $urlFile) {
    $lastWrite = (Get-Item -LiteralPath $urlFile).LastWriteTimeUtc
}
Add-Content -LiteralPath $logFile -Encoding UTF8 -Value ((Get-Date -Format 'yyyy-MM-dd HH:mm:ss') + ' agent started')
while ($true) {
    try {
        [System.IO.File]::WriteAllText($heartbeat, (Get-Date).ToString('o'))
        if (Test-Path -LiteralPath $urlFile) {
            $fi = Get-Item -LiteralPath $urlFile
            $t = $fi.LastWriteTimeUtc
            if ($t -gt $lastWrite) {
                $lastWrite = $t
                $url = [System.IO.File]::ReadAllText($urlFile, [System.Text.Encoding]::UTF8).Trim()
                if ($url -match '^https?://') {
                    $shell = New-Object -ComObject Shell.Application
                    $shell.ShellExecute($url)
                    Add-Content -LiteralPath $logFile -Encoding UTF8 -Value ((Get-Date -Format 'HH:mm:ss') + ' opened: ' + $url)
                    Start-Sleep -Milliseconds 1500
                } else {
                    Add-Content -LiteralPath $logFile -Encoding UTF8 -Value 'ignored non-http url'
                }
            }
        }
    } catch {
        Add-Content -LiteralPath $logFile -Encoding UTF8 -Value ('error: ' + $_.Exception.Message)
    }
    Start-Sleep -Milliseconds 500
}
