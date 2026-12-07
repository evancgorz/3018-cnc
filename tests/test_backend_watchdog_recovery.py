from __future__ import annotations

from datetime import datetime
from queue import Queue
from types import SimpleNamespace
import time
import pytest


@pytest.fixture(autouse=True)
def no_real_windows_restart(monkeypatch):
    monkeypatch.setattr("ttc3018_control.usb_device_recovery.UsbDeviceRecovery.begin", lambda self, port: False)

from ttc3018_control.application.controller import ApplicationController
from ttc3018_control.application.machine_session import ActionOutcome
from ttc3018_control.application.state import ConnectionMode
from ttc3018_control.backend import BackendRuntime
from ttc3018_control.backend.dispatcher import ActionDispatcher
from ttc3018_control.backend.watchdog_recovery import JobWatchdogRecovery
from ttc3018_control.connection_settings import ConnectionSettings
from ttc3018_control.grbl import GrblStatus, Position
from ttc3018_control.serial_connection import SerialEvent


class _FakeRecoveryApplication:
    def __init__(self) -> None:
        self.settings = SimpleNamespace(wifi_host="192.168.1.22", wifi_port=23)
        self.connection_service = SimpleNamespace(
            mode=ConnectionMode.WIFI, endpoint="192.168.1.22", port=23,
            wifi_connecting=False,
        )
        self.connected = False
        self.status = None
        self.status_fresh = False
        self.manual_pending_acks = 0
        self.disconnects: list[str] = []
        self.reconnects = 0
        self.stops = 0
        self.status_requests = 0
        self.homes = 0

    def disconnect(self, reason: str):
        self.disconnects.append(reason)
        self.connected = False
        self.connection_service.wifi_connecting = False
        return ActionOutcome(True, "Disconnected")

    def reconnect_saved_wifi(self):
        self.reconnects += 1
        self.connection_service.wifi_connecting = True
        return ActionOutcome(True, "Connecting")

    def stop_spindle(self):
        self.stops += 1
        self.manual_pending_acks += 1
        return ActionOutcome(True, "M5 requested")

    def request_status(self):
        self.status_requests += 1

    def home_machine(self):
        self.homes += 1
        return ActionOutcome(True, "Homing started")


def test_usb_recovery_retries_without_limit_then_requires_stop_and_home():
    app = _FakeRecoveryApplication()
    app._usb_only_operations = True
    app.settings.usb_port = 'COM5'
    app.connection_service.mode = ConnectionMode.USB
    app.connection_service.endpoint = 'COM5'
    app.connection_service.usb_job_mode = True
    app.usb_ports = lambda: [('COM5', 'USB controller')]
    def connect(port, *, job_mode):
        assert port == 'COM5' and job_mode
        app.reconnects += 1
        app.connected = app.reconnects >= 5
        return ActionOutcome(app.connected, 'USB attempt')
    app.connect_usb = connect
    recovery = JobWatchdogRecovery(clock=lambda: 0)
    recovery.start(app, 'controller silence', now=0, auto_home=True)
    for now in (10,20,30,40):
        recovery.poll(app, now=now)
    assert app.reconnects == 5 and app.homes == 0
    recovery.poll(app, now=40.1)
    assert app.stops == 1
    app.manual_pending_acks = 0
    recovery.poll(app, now=41)
    app.status_fresh = True
    app.status = SimpleNamespace(state='Idle', spindle=1000)
    recovery.poll(app, now=42)
    assert app.homes == 0
    app.status = SimpleNamespace(state='Idle', spindle=0)
    recovery.poll(app, now=43)
    assert app.homes == 1
    app.reference_trusted = True
    app.status = SimpleNamespace(state='Idle', spindle=0)
    recovery.poll(app, now=44)
    assert recovery.snapshot()['state'] == 'recovered'
    assert recovery.snapshot()['transport'] == 'USB serial'


def test_usb_boot_banner_rechecks_stop_without_reopening_port():
    app = _FakeRecoveryApplication()
    app._usb_only_operations = True
    app.settings.usb_port = 'COM5'
    app.connection_service.mode = ConnectionMode.USB
    app.connection_service.endpoint = 'COM5'
    def connect(port, *, job_mode):
        app.reconnects += 1
        app.connected = True
        return ActionOutcome(True, 'Connected')
    app.connect_usb = connect
    recovery = JobWatchdogRecovery(clock=lambda: 0)
    recovery.start(app, 'lost', auto_home=True)
    recovery.poll(app)
    assert app.reconnects == 1 and app.stops == 1
    app.manual_pending_acks = 0
    recovery.observe_usb_reset()
    recovery.poll(app)
    assert app.reconnects == 1 and app.stops == 2 and app.homes == 0
    assert recovery.snapshot()['state'] == 'waiting-for-m5-ack'


def test_initial_usb_boot_banner_does_not_reconnect_or_home(tmp_path, monkeypatch):
    runtime = BackendRuntime(tmp_path)
    app = runtime.application
    app.connection_service.mode = ConnectionMode.USB
    app.connection_service.usb_job_mode = True
    events = Queue()
    events.put(SerialEvent('rx', "Grbl 1.1h ['$' for help]", datetime.now()))
    monkeypatch.setattr(app, 'transport_events', lambda: events)
    runtime._drain_transport_events()
    assert runtime._job_watchdog_recovery.snapshot()['state'] == 'idle'


def test_watchdog_recovery_waits_for_fresh_idle_zero_and_never_auto_homes() -> None:
    app = _FakeRecoveryApplication()
    recovery = JobWatchdogRecovery(clock=lambda: 0.0)

    recovery.start(app, "controller silence", now=10.0)
    assert recovery.snapshot(app)["state"] == "reconnecting"
    assert app.reconnects == 1
    assert app.homes == 0

    app.connected = True
    app.connection_service.wifi_connecting = False
    recovery.poll(app, now=11.0)
    assert recovery.snapshot(app)["state"] == "waiting-for-m5-ack"
    assert app.stops == 1
    assert app.status_requests == 0
    assert app.homes == 0

    app.manual_pending_acks = 0
    recovery.poll(app, now=11.5)
    assert recovery.snapshot(app)["state"] == "waiting-for-idle"
    assert app.status_requests == 1

    app.status = SimpleNamespace(state="Run", spindle=0)
    app.status_fresh = True
    recovery.poll(app, now=12.0)
    assert recovery.snapshot(app)["state"] == "waiting-for-idle"
    assert recovery.snapshot(app)["can_continue_to_home"] is False

    app.status = SimpleNamespace(state="Idle", spindle=1000)
    recovery.poll(app, now=13.0)
    assert recovery.snapshot(app)["state"] == "waiting-for-idle"

    app.status = SimpleNamespace(state="Idle", spindle=0)
    recovery.poll(app, now=14.0)
    snapshot = recovery.snapshot(app)
    assert snapshot["state"] == "ready"
    assert snapshot["can_continue_to_home"] is True
    assert snapshot["can_cancel"] is True
    assert snapshot["automatic_homing"] is False
    assert app.homes == 0

    result = recovery.continue_to_home(app)
    assert result.accepted is True
    assert app.homes == 1
    assert recovery.snapshot(app)["state"] == "home-requested"


def test_recovery_homing_completes_only_after_new_fresh_idle_and_trusted_reference() -> None:
    app = _FakeRecoveryApplication()
    recovery = JobWatchdogRecovery(clock=lambda: 0.0)
    app.connected = True
    app.status_fresh = True
    app.status = SimpleNamespace(state="Idle", spindle=0)
    recovery._state = "ready"
    assert recovery.continue_to_home(app).accepted
    assert recovery.active
    app.reference_trusted = True
    recovery.poll(app)
    assert recovery.snapshot()["state"] == "home-requested"  # pre-home status is insufficient
    app.status = SimpleNamespace(state="Home", spindle=0)
    recovery.poll(app)
    assert recovery.snapshot()["state"] == "home-requested"
    app.status = SimpleNamespace(state="Idle", spindle=0)
    app.reference_trusted = False
    recovery.poll(app)
    assert recovery.snapshot()["state"] == "home-requested"
    app.reference_trusted = True
    app.status_fresh = False
    recovery.poll(app)
    assert recovery.snapshot()["state"] == "home-requested"
    app.status_fresh = True
    recovery.poll(app)
    assert recovery.snapshot()["state"] == "recovered"
    assert not recovery.active
    assert app.homes == 1


def test_watchdog_recovery_keeps_retrying_until_canceled() -> None:
    app = _FakeRecoveryApplication()
    recovery = JobWatchdogRecovery(clock=lambda: 0.0)
    recovery.start(app, "controller silence", now=0.0)
    retry_at = 0.0
    for _ in range(20):
        retry_at += 1
        recovery.poll(app, now=retry_at, connection_outcome=ActionOutcome(False, "connection failed"))
        retry_at += recovery.RECONNECT_RETRY_DELAY
        recovery.poll(app, now=retry_at)
    snapshot = recovery.snapshot(app)
    assert app.reconnects == 21
    assert snapshot["state"] == "reconnecting"
    assert snapshot["can_continue_to_home"] is False
    assert recovery.cancel().accepted
    recovery.poll(app, now=retry_at + 100)
    assert app.reconnects == 21
    assert app.homes == 0


def test_watchdog_retries_saved_wifi_and_m5_when_stop_ack_times_out() -> None:
    app = _FakeRecoveryApplication()
    recovery = JobWatchdogRecovery(clock=lambda: 0.0)
    recovery.start(app, "controller silence", now=0.0, auto_home=True)

    app.connected = True
    app.connection_service.wifi_connecting = False
    recovery.poll(app, now=1.0)
    assert app.stops == 1
    assert recovery.snapshot(app)["state"] == "waiting-for-m5-ack"

    recovery.poll(app, now=1.0 + recovery.SAFE_IDLE_TIMEOUT)
    assert recovery.snapshot(app)["state"] == "reconnecting"
    assert app.connected is False
    assert app.reconnects == 1

    recovery.poll(app, now=1.0 + recovery.SAFE_IDLE_TIMEOUT + recovery.RECONNECT_RETRY_DELAY)
    assert app.reconnects == 2
    app.connected = True
    app.connection_service.wifi_connecting = False
    recovery.poll(app, now=2.0 + recovery.SAFE_IDLE_TIMEOUT + recovery.RECONNECT_RETRY_DELAY)
    assert app.stops == 2
    assert recovery.snapshot(app)["state"] == "waiting-for-m5-ack"
    assert app.homes == 0

    app = _FakeRecoveryApplication()
    recovery = JobWatchdogRecovery(clock=lambda: 0.0)
    recovery.start(app, "controller silence", now=0.0)
    app.connected = True
    recovery.poll(app, now=1.0)
    app.manual_pending_acks = 0
    recovery.poll(app, now=1.5)
    app.status = SimpleNamespace(state="Idle", spindle=0)
    app.status_fresh = True
    recovery.poll(app, now=2.0)
    result = recovery.cancel()
    assert result.accepted is True
    assert recovery.snapshot(app)["state"] == "cancelled"
    assert app.homes == 0


def test_detected_reset_auto_homes_only_after_m5_and_fresh_idle_zero() -> None:
    app = _FakeRecoveryApplication()
    recovery = JobWatchdogRecovery(clock=lambda: 0.0)

    recovery.start(app, "GRBL controller reset detected", now=10.0, auto_home=True)
    assert app.disconnects
    assert app.reconnects == 1
    assert app.homes == 0
    assert recovery.snapshot(app)["automatic_homing"] is True

    app.connected = True
    app.connection_service.wifi_connecting = False
    recovery.poll(app, now=11.0)
    assert app.stops == 1
    assert app.homes == 0

    app.manual_pending_acks = 0
    recovery.poll(app, now=11.5)
    assert app.status_requests == 1
    app.status = SimpleNamespace(state="Run", spindle=0)
    app.status_fresh = True
    recovery.poll(app, now=12.0)
    assert app.homes == 0
    app.status = SimpleNamespace(state="Idle", spindle=1000)
    recovery.poll(app, now=12.5)
    assert app.homes == 0
    app.status = SimpleNamespace(state="Idle", spindle=0)
    recovery.poll(app, now=13.0)

    snapshot = recovery.snapshot(app)
    assert app.homes == 1
    assert snapshot["state"] == "home-requested"
    assert snapshot["automatic_homing"] is True
    assert snapshot["can_continue_to_home"] is False
    assert snapshot["can_cancel"] is False


def test_runtime_starts_auto_home_recovery_only_from_detected_reset_line(tmp_path, monkeypatch) -> None:
    runtime = BackendRuntime(tmp_path, application=ApplicationController(tmp_path))
    app = runtime.application
    events = Queue()
    events.put(SerialEvent("rx", "Grbl 1.1h ['$' for help]", datetime.now()))
    monkeypatch.setattr(app, "transport_events", lambda: events)
    calls: list[str] = []
    monkeypatch.setattr(app, "disconnect", lambda reason: calls.append(f"disconnect:{reason}") or ActionOutcome(True, "ok"))
    monkeypatch.setattr(app, "reconnect_saved_wifi", lambda: calls.append("reconnect") or ActionOutcome(True, "connecting"))

    runtime._drain_transport_events()

    recovery = runtime._job_watchdog_recovery.snapshot(app)
    assert recovery["state"] == "reconnecting"
    assert recovery["automatic_homing"] is True
    assert recovery["reason"] == "GRBL controller reset detected"
    assert calls[0].startswith("disconnect:")
    assert calls[1] == "reconnect"


def test_runtime_watchdog_starts_saved_wifi_recovery_and_exposes_snapshot(tmp_path, monkeypatch) -> None:
    runtime = BackendRuntime(tmp_path, application=ApplicationController(tmp_path))
    app = runtime.application
    calls: list[str] = []
    monkeypatch.setattr(app, "disconnect", lambda reason: calls.append(f"disconnect:{reason}") or ActionOutcome(True, "ok"))
    monkeypatch.setattr(app, "reconnect_saved_wifi", lambda: calls.append("reconnect") or ActionOutcome(True, "connecting"))
    monkeypatch.setattr(app, "check_job_watchdog", lambda: "controller produced no responses")

    snapshot = runtime.poll_once(now=100.0)
    recovery = snapshot["watchdog_recovery"]
    assert recovery["state"] == "reconnecting"
    assert recovery["reconnect_attempts"] == 1
    assert recovery["saved_wifi_host"] == app.settings.wifi_host
    assert recovery["automatic_homing"] is True
    assert calls[0].startswith("disconnect:")
    assert calls[1] == "reconnect"


def test_saved_wifi_reconnect_uses_only_the_configured_endpoint(tmp_path, monkeypatch) -> None:
    app = ApplicationController(tmp_path)
    app.settings = ConnectionSettings("10.0.0.41", 2323, "USB serial", "")
    calls: list[tuple[str, int, bool]] = []
    monkeypatch.setattr(
        app.connection_service, "begin_wifi",
        lambda host, port, *, discover=True: (
            calls.append((host, port, discover)) or ActionOutcome(True, "connecting")
        ),
    )

    result = app.reconnect_saved_wifi()
    assert result.accepted is True
    assert calls == [("10.0.0.41", 2323, False)]


class _ConnectedTransport:
    connected = True


def test_dispatcher_requires_recovery_ready_and_routes_explicit_home_or_cancel(tmp_path, monkeypatch) -> None:
    runtime = BackendRuntime(tmp_path)
    app = runtime.application
    app.connection_service.transport = _ConnectedTransport()
    app.connection_service.mode = ConnectionMode.WIFI
    app.connection_service.endpoint = app.settings.wifi_host
    app.connection_service.port = app.settings.wifi_port
    app.status = GrblStatus("Idle", Position(0, 0, 0), Position(0, 0, 0),
                            Position(0, 0, 0), 0, 0, "", {})
    app._status_generation = app._session_generation
    app._last_status_received_at = time.monotonic()
    monkeypatch.setattr(app, "home_machine", lambda: ActionOutcome(True, "Homing started"))
    recovery = runtime._job_watchdog_recovery
    recovery._state = "ready"
    recovery._status_before_stop = None
    dispatcher = ActionDispatcher(runtime)

    assert runtime._refresh_snapshot()["watchdog_recovery"]["can_continue_to_home"] is True
    assert dispatcher.invoke("continue-to-home")["accepted"] is True
    assert runtime._refresh_snapshot()["watchdog_recovery"]["state"] == "home-requested"

    recovery._state = "ready"
    recovery._status_before_stop = None
    assert dispatcher.invoke("cancel-recovery")["accepted"] is True
    assert runtime._refresh_snapshot()["watchdog_recovery"]["state"] == "cancelled"

    recovery._state = "reconnecting"
    rejected = dispatcher.invoke("continue-to-home")
    assert rejected["accepted"] is False
    assert runtime._refresh_snapshot()["watchdog_recovery"]["state"] == "reconnecting"


def test_silent_usb_resets_same_connection_before_reopening():
    app = _FakeRecoveryApplication()
    app._usb_only_operations = True
    app.settings.usb_port = 'COM5'
    app.connection_service.mode = ConnectionMode.USB
    app.connection_service.endpoint = 'COM5'
    app.connect_usb = lambda *a, **k: ActionOutcome(True, 'opened')
    resets = []
    app.soft_reset = lambda: (resets.append(True) or ActionOutcome(True, 'reset'))
    r = JobWatchdogRecovery(clock=lambda: 0)
    r.start(app, 'silence', now=0, auto_home=True)
    app.connected = True
    r.poll(app, now=1)
    r.poll(app, now=13)
    assert resets == [True] and r.snapshot()['state'] == 'waiting-for-reset'
    assert app.homes == 0
    r.poll(app, now=16)
    assert app.stops == 2
    r.poll(app, now=28)
    assert r.snapshot()['state'] == 'reconnecting'
    assert len(resets) == 1 and app.homes == 0


def test_silent_usb_escalates_hardware_reset_but_never_homes_without_reply():
    app = _FakeRecoveryApplication()
    app._usb_only_operations = True
    app.settings.usb_port = 'COM5'
    app.connection_service.mode = ConnectionMode.USB
    app.connection_service.endpoint = 'COM5'
    app.connect_usb = lambda *a, **k: ActionOutcome(True, 'opened')
    resets = []
    app.soft_reset = lambda: (resets.append('soft') or ActionOutcome(True, 'reset'))
    app.reset_usb_controller = lambda: (resets.append('hardware') or ActionOutcome(True, 'reset'))
    r = JobWatchdogRecovery(clock=lambda: 0)
    r.start(app, 'silence', now=0, auto_home=True)
    app.connected = True
    for now in (1,13,16,28): r.poll(app, now=now)
    assert resets == ['soft','hardware']
    assert r.snapshot()['state'] == 'waiting-for-reset' and app.homes == 0
    for now in (31,43): r.poll(app, now=now)
    assert r.snapshot()['state'] == 'reconnecting' and app.homes == 0


def test_serial_hardware_reset_releases_boot_and_reset_lines(monkeypatch):
    from ttc3018_control.serial_connection import GrblConnection
    import ttc3018_control.serial_connection as module
    changes = []
    class Port:
        is_open = True
        def __setattr__(self, key, value): changes.append((key,value))
    c = GrblConnection()
    c._serial = Port()
    monkeypatch.setattr(module.time, 'sleep', lambda seconds: None)
    c.reset_controller()
    assert changes == [('dtr',False),('rts',True),('rts',False)]


def test_explicit_recovery_action_rejects_active_job():
    calls = []
    app = SimpleNamespace(job_active=True)
    runtime = SimpleNamespace(application=app, _job_watchdog_recovery=SimpleNamespace(start=lambda *a, **k: calls.append(k)))
    dispatcher = ActionDispatcher(runtime)
    assert not dispatcher._action_recover_controller({}).accepted
    assert not calls
    app.job_active = False
    assert dispatcher._action_recover_controller({}).accepted
    assert calls == [{'auto_home': True}]


def test_windows_restart_is_nonblocking_and_waits_for_rediscovery():
    app = _FakeRecoveryApplication()
    r = JobWatchdogRecovery(clock=lambda: 0)
    r._usb = True
    r._serial_port = 'COM6'
    r._attempts = 2
    calls = []
    results = [None, (True, 'Device restarted')]
    r._windows_usb = SimpleNamespace(begin=lambda port: calls.append(port) or True, poll=lambda: results.pop(0))
    r._retry_or_fail(app, 10, 'silent')
    assert calls == ['COM6'] and r.active
    assert r.snapshot()['state'] == 'restarting-usb-device'
    r.poll(app, now=11)
    assert r.snapshot()['state'] == 'restarting-usb-device' and app.homes == 0
    r.poll(app, now=12)
    assert r.snapshot()['state'] == 'reconnecting' and r._next_attempt_at == 22
    r._retry_or_fail(app, 23, 'still silent')
    assert calls == ['COM6']  # no rapid OS-reset loop


def test_windows_restart_permission_failure_keeps_retrying():
    app = _FakeRecoveryApplication()
    r = JobWatchdogRecovery(clock=lambda: 0)
    r._state = 'restarting-usb-device'
    r._windows_usb = SimpleNamespace(poll=lambda: (False, 'Administrator setup required'))
    r.poll(app, now=5)
    assert r.snapshot()['state'] == 'reconnecting'
    assert 'Administrator setup required' in r.snapshot()['windows_usb_restart']
    assert r._next_attempt_at == 15 and app.homes == 0
