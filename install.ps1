$ErrorActionPreference = 'Stop'
& python -I -B (Join-Path $PSScriptRoot 'install.py') @args
exit $LASTEXITCODE
