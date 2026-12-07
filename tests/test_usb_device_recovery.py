import json
import pytest
from ttc3018_control import usb_device_recovery as usb


def test_identity_requires_exact_usb_serial_device(monkeypatch):
    calls = []
    instance = r'USB\VID_1A86&PID_7523\8&1234&0&3'
    monkeypatch.setattr(usb, 'powershell', lambda script: calls.append(script) or json.dumps(instance))
    assert usb.device_instance('COM6') == instance
    assert '\\(COM6\\)$' in calls[0] and '-PresentOnly -Class Ports' in calls[0]
    with pytest.raises(ValueError): usb.device_instance('COM6; Stop-Computer')
    monkeypatch.setattr(usb, 'powershell', lambda script: json.dumps(r'USB\ROOT_HUB30\1234'))
    with pytest.raises(ValueError): usb.device_instance('COM6')


def test_restart_uses_only_fixed_instance_task(monkeypatch):
    instance = r'USB\VID_1A86&PID_7523\8&1234&0&3'
    monkeypatch.setattr(usb.os, 'name', 'nt')
    monkeypatch.setattr(usb, 'device_instance', lambda port: instance)
    calls = []
    monkeypatch.setattr(usb, 'powershell', lambda script: calls.append(script) or '')
    assert 'COM6' in usb.restart_device('COM6')
    assert usb.task_name(instance) in calls[0]
    assert "/restart-device '" + instance + "'" in calls[0]
    assert '/reboot' not in calls[0] and '/deviceid' not in calls[0]


def test_worker_reports_failure_without_blocking(monkeypatch):
    monkeypatch.setattr(usb, 'restart_device', lambda port: (_ for _ in ()).throw(RuntimeError('permission denied')))
    worker = usb.UsbDeviceRecovery()
    try:
        assert worker.begin('COM6')
        assert not worker.begin('COM6')
        worker._future.exception(timeout=2)
        assert worker.poll() == (False, 'permission denied')
    finally:
        worker._executor.shutdown()
