[CmdletBinding()]
param(
    [string]$Directory = (Join-Path $env:LOCALAPPDATA 'WeChat Dot Bridge')
)

$ErrorActionPreference = 'Stop'
$taskName = 'Jarvis WeChat Dot Bridge'
$task = Get-ScheduledTask -TaskName $taskName -TaskPath '\' -ErrorAction SilentlyContinue
if ($task) {
    $info = Get-ScheduledTaskInfo -InputObject $task
    [pscustomobject]@{
        ScheduledTask = $task.State.ToString()
        LastRunTime = $info.LastRunTime
        LastTaskResult = $info.LastTaskResult
    } | ConvertTo-Json -Compress
} else {
    Write-Output '{"ScheduledTask":"NotRegistered"}'
}

$config = Join-Path $Directory 'bridge.json'
$database = Join-Path $Directory 'bridge.sqlite3'
if (-not (Test-Path -LiteralPath $config -PathType Leaf) -or
    -not (Test-Path -LiteralPath $database -PathType Leaf)) {
    Write-Output '{"Bridge":"NotInitialized"}'
    exit 0
}
$python = Join-Path (Split-Path -Parent $PSScriptRoot) '.venv\Scripts\python.exe'
& $python -I -m wechat_dot_bridge --config $config status
exit $LASTEXITCODE
