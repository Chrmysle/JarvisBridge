$ErrorActionPreference = 'Stop'
$python = Join-Path (Split-Path -Parent $PSScriptRoot) '.venv\Scripts\python.exe'
& $python -I -m wechat_dot_bridge.tunnel @args
exit $LASTEXITCODE
