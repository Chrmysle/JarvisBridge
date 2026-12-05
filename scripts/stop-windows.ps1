[CmdletBinding(SupportsShouldProcess)]
param()

$ErrorActionPreference = 'Stop'
$taskName = 'Jarvis WeChat Dot Bridge'
$task = Get-ScheduledTask -TaskName $taskName -TaskPath '\' -ErrorAction SilentlyContinue
if (-not $task -or $task.State -ne 'Running') {
    Write-Output 'The registered Jarvis Bridge scheduled task is not running.'
    exit 0
}
if ($PSCmdlet.ShouldProcess($taskName, 'Stop the running task')) {
    Stop-ScheduledTask -InputObject $task
    $deadline = [DateTime]::UtcNow.AddSeconds(10)
    do {
        $state = (Get-ScheduledTask -TaskName $taskName -TaskPath '\').State
        if ($state -ne 'Running') {
            Write-Output "Scheduled task stopped ($state)."
            exit 0
        }
        Start-Sleep -Milliseconds 200
    } while ([DateTime]::UtcNow -lt $deadline)
    throw 'The Jarvis Bridge scheduled task still reports Running.'
}
