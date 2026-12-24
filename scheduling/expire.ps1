# Register the per-user task for the standard Windows installation.
param([ValidatePattern('^[a-z0-9]+(-[a-z0-9]+)*$')][string]$ProfileName = 'desktop')
$ErrorActionPreference = 'Stop'
$task = 'Skillctl-ExpireInstructions'
$python = (Get-Command pythonw.exe -CommandType Application).Source
$launcher = Join-Path $HOME '.local\bin\skillctl.cmd'
if (!(Test-Path -LiteralPath $launcher -PathType Leaf)) { throw 'skillctl.cmd ausente' }
& $launcher instructions expire --profile $ProfileName --json
if ($LASTEXITCODE) { throw 'Revise a instalação e os blocos antes de agendar.' }
# pythonw and CREATE_NO_WINDOW keep the console hidden, including the .cmd child.
$code = "import subprocess,sys;sys.exit(subprocess.call(sys.argv[1:],creationflags=subprocess.CREATE_NO_WINDOW))"
$argsLine = "-I -B -c `"$code`" `"$launcher`" instructions expire --profile $ProfileName --apply --json"
$action = New-ScheduledTaskAction -Execute $python -Argument $argsLine
$account = [Security.Principal.WindowsIdentity]::GetCurrent().Name
$login = New-ScheduledTaskTrigger -AtLogOn -User $account
$periodic = New-ScheduledTaskTrigger -Once -At (Get-Date).Date -RepetitionInterval (New-TimeSpan -Minutes 5)
$settings = New-ScheduledTaskSettingsSet -StartWhenAvailable -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -MultipleInstances IgnoreNew -ExecutionTimeLimit (New-TimeSpan -Minutes 2)
$principal = New-ScheduledTaskPrincipal -UserId $account -LogonType Interactive -RunLevel Limited
Register-ScheduledTask -TaskName $task -Action $action -Trigger @($login,$periodic) -Principal $principal -Settings $settings
