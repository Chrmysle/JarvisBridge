[CmdletBinding()]
param(
    [string]$Directory = (Join-Path $env:LOCALAPPDATA 'WeChat Dot Bridge'),
    [switch]$AtStartup
)

$ErrorActionPreference = 'Stop'
$taskName = 'Jarvis WeChat Dot Bridge'
if (Get-ScheduledTask -TaskName $taskName -ErrorAction SilentlyContinue) {
    throw 'The scheduled task already exists.'
}

$identity = [Security.Principal.WindowsIdentity]::GetCurrent().Name
$root = Split-Path -Parent $PSScriptRoot
$python = Join-Path $root '.venv\Scripts\pythonw.exe'
$Directory = [IO.Path]::GetFullPath($Directory).TrimEnd('\')
if (-not (Test-Path -LiteralPath $python -PathType Leaf)) {
    throw 'Set up the locked Python virtual environment first.'
}
if ($Directory -match '["\r\n]' -or
    -not (Test-Path -LiteralPath (Join-Path $Directory '.env') -PathType Leaf) -or
    -not (Test-Path -LiteralPath (Join-Path $Directory 'bridge.json') -PathType Leaf)) {
    throw 'Initialize and authorize the private tunnel configuration first.'
}

$arguments = '-I -m wechat_dot_bridge.tunnel --directory "{0}" run --background' -f $Directory
$action = New-ScheduledTaskAction -Execute $python -Argument $arguments -WorkingDirectory $root
$settings = New-ScheduledTaskSettingsSet -Hidden -StartWhenAvailable -MultipleInstances IgnoreNew `
    -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -ExecutionTimeLimit ([TimeSpan]::Zero) `
    -RestartCount 999 -RestartInterval (New-TimeSpan -Minutes 1) -Priority 7

if ($AtStartup) {
    $trigger = New-ScheduledTaskTrigger -AtStartup
    $credential = Get-Credential -UserName $identity -Message 'Enter the Windows account password for the startup task.'
    if ($null -eq $credential -or $credential.UserName -ine $identity) {
        throw 'Startup must use the same Windows account that owns the bridge state.'
    }
    Register-ScheduledTask -TaskName $taskName -Action $action -Trigger $trigger -Settings $settings `
        -User $identity -Password ($credential.GetNetworkCredential().Password) -RunLevel Limited | Out-Null
} else {
    $trigger = New-ScheduledTaskTrigger -AtLogOn -User $identity
    $principal = New-ScheduledTaskPrincipal -UserId $identity -LogonType Interactive -RunLevel Limited
    Register-ScheduledTask -TaskName $taskName -Action $action -Trigger $trigger -Settings $settings `
        -Principal $principal | Out-Null
}
Write-Output "Registered: $taskName"
