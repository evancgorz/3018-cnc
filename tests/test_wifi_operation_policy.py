from ttc3018_control.backend.runtime import BackendRuntime
from ttc3018_control.application.state import ConnectionMode
from ttc3018_control.application.controller import ApplicationController


def test_production_usb_is_operating_transport_but_still_requires_fresh_status(tmp_path):
    runtime = BackendRuntime(tmp_path)
    app = runtime.application
    assert app._usb_only_operations
    assert not app.connection_service.usb_setup_only
    assert not app.operation_transport_ready
    assert not app.can_jog
    assert not app.can_home_machine
    assert not app.can_start_job
    assert not app.preflight()[0]
    assert not app.home_machine().accepted
    assert not app.start_spindle(1000).accepted
    assert not app.set_work_zero('XYZ').accepted
    assert not app.resume().accepted
    assert not app.resume_job().accepted
    assert not app.authorize_job_start(review_acknowledged=True, physical_preflight_confirmed=True).accepted
    assert not app.begin_wifi('192.168.1.22', 23).accepted
    runtime.shutdown()


def test_wifi_socket_without_current_status_is_not_operational(tmp_path):
    runtime = BackendRuntime(tmp_path)
    app = runtime.application
    app.connection_service.mode = ConnectionMode.WIFI
    assert not app.status_fresh
    assert not app.operation_transport_ready
    assert not app.preflight()[0]
    runtime.shutdown()


def test_backend_exposes_bootstrap_state_without_hardware(tmp_path):
    runtime = BackendRuntime(tmp_path)
    connection = runtime.snapshot()['connection']
    assert 'wifi_bootstrap' in connection
    assert connection['operation_transport_ready'] is False
    runtime.shutdown()


def test_explicit_usb_job_mode_requires_fresh_status_and_never_bootstraps(tmp_path, monkeypatch):
    from types import SimpleNamespace

    runtime = BackendRuntime(tmp_path)
    app = runtime.application
    sent = []
    transport = SimpleNamespace(connected=True, connect=lambda port: None, disconnect=lambda: None,
                                send_line=lambda command, **kwargs: sent.append(command))
    monkeypatch.setattr(app.connection_service, "_usb_factory", lambda: transport)
    assert app.connect_usb("COM4", job_mode=True).accepted
    assert not app.operation_transport_ready
    monkeypatch.setattr(ApplicationController, "status_fresh", property(lambda self: True))
    assert app.operation_transport_ready
    assert app.poll_wifi() is None
    assert app.connection_service.wifi_bootstrap_snapshot["state"] == "idle"
    app.connection_service.send_line(b"G0 X1")
    assert sent == [b"G0 X1"]
    app.disconnect()
    assert not app.connection_service.usb_job_mode
    runtime.shutdown()


def test_usb_auto_connection_persists_discovered_port_and_never_uses_wifi(tmp_path, monkeypatch):
    from types import SimpleNamespace
    runtime = BackendRuntime(tmp_path)
    app = runtime.application
    transport = SimpleNamespace(connected=True, connect=lambda port: None, disconnect=lambda: None)
    monkeypatch.setattr(app, 'usb_ports', lambda: [('COM9', 'USB controller')])
    monkeypatch.setattr(app.connection_service, '_usb_factory', lambda: transport)
    monkeypatch.setattr(app.connection_service, '_wifi_factory', lambda: (_ for _ in ()).throw(AssertionError('Wi-Fi must not open')))
    assert app.auto_connect_saved().accepted
    assert app.settings.preferred_transport == 'USB serial' and app.settings.usb_port == 'COM9'
    assert app.connection_service.usb_job_mode
    assert 'Wi-Fi TCP' not in runtime._capabilities()['transport_modes']
    assert 'connect-wifi' not in runtime._capabilities()['actions']
    runtime.shutdown()

