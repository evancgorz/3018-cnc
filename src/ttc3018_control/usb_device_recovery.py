"""Windows device restart, scoped to the USB device owning one serial port.

Slow Windows commands run in a worker; backend status polling stays responsive.
An optional highest-privilege scheduled task grants only this fixed-device action.
"""
from __future__ import annotations

import base64
import hashlib
import json
import os
import re
import subprocess
from concurrent.futures import ThreadPoolExecutor


def powershell(script: str, *, timeout: float = 35) -> str:
    encoded = base64.b64encode(script.encode('utf-16-le')).decode('ascii')
    result = subprocess.run(
        ['powershell.exe', '-NoProfile', '-NonInteractive', '-EncodedCommand', encoded],
        capture_output=True, text=True, timeout=timeout,
        creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
    if result.returncode:
        raise RuntimeError((result.stderr or result.stdout).strip()[-1200:])
    return result.stdout.strip()


def device_instance(port: str) -> str:
    if not re.fullmatch(r'COM[0-9]+', port, re.I):
        raise ValueError('A specific Windows COM port is required')
    # Never choose a hub, root controller, wildcard, or another serial device.
    data = powershell("$ErrorActionPreference='Stop'; "
        "$devices=@(Get-PnpDevice -PresentOnly -Class Ports | Where-Object {"
        f"$_.FriendlyName -match '\\({port}\\)$' -and $_.InstanceId -like 'USB\\VID_*'}}); "
        "if($devices.Count -ne 1){throw 'Cannot uniquely identify the CNC USB device'}; "
        "$devices[0].InstanceId | ConvertTo-Json -Compress")
    instance = json.loads(data)
    if not isinstance(instance, str) or not re.fullmatch(r'USB\\VID_[0-9A-F]{4}&PID_[0-9A-F]{4}[^\r\n]*\\[^\r\n]+', instance, re.I):
        raise ValueError('Unsupported USB device identity')
    return instance


def task_name(instance: str) -> str:
    return 'Pine-USB-Recovery-' + hashlib.sha256(instance.upper().encode()).hexdigest()[:16]


def inspect_windows_port(port: str) -> list[dict]:
    """Read PnP state for one port. Called only by the diagnostics worker."""
    if not re.fullmatch(r'COM[0-9]+', port, re.I):
        raise ValueError('A specific Windows COM port is required')
    data = powershell("$ErrorActionPreference='Stop'; "
        "$devices=@(Get-PnpDevice -PresentOnly -Class Ports | Where-Object {"
        f"$_.FriendlyName -match '\\({port}\\)$' -and $_.InstanceId -like 'USB\\VID_*'}} | "
        "Select-Object Status,Problem,FriendlyName,InstanceId -First 4); "
        "ConvertTo-Json -InputObject $devices -Compress", timeout=8)
    return json.loads(data)


def restart_device(port: str) -> str:
    if os.name != 'nt':
        raise RuntimeError('Windows USB-device restart is unavailable on this platform')
    instance = device_instance(port)
    # PowerShell single-quote escaping; identity is data, never executable text.
    quoted = "'" + instance.replace("'", "''") + "'"
    task = task_name(instance)
    powershell("$ErrorActionPreference='Stop'; "
        "$admin=([Security.Principal.WindowsPrincipal][Security.Principal.WindowsIdentity]::GetCurrent()).IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator); "
        f"if($admin){{ & \"$env:WINDIR\\System32\\pnputil.exe\" /restart-device {quoted}; "
        "if($LASTEXITCODE -ne 0){throw 'Windows rejected USB-device restart'} } else { "
        f"$task=Get-ScheduledTask -TaskName '{task}' -ErrorAction SilentlyContinue; "
        "if(!$task){throw 'USB-device restart needs one-time Windows administrator setup'}; "
        "$started=Get-Date; Start-ScheduledTask -InputObject $task; "
        "do { Start-Sleep -Milliseconds 250; $info=$task | Get-ScheduledTaskInfo; "
        "$state=($task | Get-ScheduledTask).State } "
        "while((($info.LastRunTime -lt $started.AddSeconds(-1)) -or $state -eq 'Running') -and ((Get-Date)-$started).TotalSeconds -lt 20); "
        "if($info.LastRunTime -lt $started.AddSeconds(-1) -or $state -eq 'Running' -or $info.LastTaskResult -ne 0){throw 'Windows USB-device restart task did not complete successfully'} }")
    return f'Windows restarted the CNC USB device on {port}'


class UsbDeviceRecovery:
    def __init__(self):
        self._executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix='usb-device-recovery')
        self._future = None

    def begin(self, port: str) -> bool:
        if self._future is not None:
            return False
        self._future = self._executor.submit(restart_device, port)
        return True

    def poll(self):
        if self._future is None or not self._future.done():
            return None
        future, self._future = self._future, None
        try:
            return True, future.result()
        except Exception as exc:
            return False, str(exc)
