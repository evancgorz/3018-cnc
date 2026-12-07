param([Parameter(Mandatory=$true)][ValidatePattern('^COM[0-9]+$')][string]$Port)
$ErrorActionPreference = 'Stop'
$devices = @(Get-PnpDevice -PresentOnly -Class Ports | Where-Object {
    $_.FriendlyName -match "\($Port\)$" -and $_.InstanceId -like 'USB\VID_*'
})
if ($devices.Count -ne 1) { throw 'Cannot uniquely identify the CNC USB device' }
$instance = $devices[0].InstanceId
$sha = [Security.Cryptography.SHA256]::Create()
$hash = [BitConverter]::ToString($sha.ComputeHash([Text.Encoding]::UTF8.GetBytes($instance.ToUpperInvariant()))).Replace('-','').ToLowerInvariant()
$name = 'Pine-USB-Recovery-' + $hash.Substring(0,16)
$action = New-ScheduledTaskAction -Execute "$env:WINDIR\System32\pnputil.exe" -Argument ('/restart-device "' + $instance + '"')
$principal = New-ScheduledTaskPrincipal -UserId ([Security.Principal.WindowsIdentity]::GetCurrent().Name) -LogonType Interactive -RunLevel Highest
$settings = New-ScheduledTaskSettingsSet -ExecutionTimeLimit (New-TimeSpan -Seconds 25) -MultipleInstances IgnoreNew -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries
Register-ScheduledTask -TaskName $name -Action $action -Principal $principal -Settings $settings -Description 'Pine: restart only this CNC USB serial device during recovery.' -Force | Out-Null
