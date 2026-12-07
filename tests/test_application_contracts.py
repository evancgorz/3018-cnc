from __future__ import annotations

from dataclasses import FrozenInstanceError
from pathlib import Path
import threading

import pytest

from ttc3018_control.application.events import EventLevel, LogEvent, NoticeEvent
from ttc3018_control.application.connection_service import ConnectionService, WifiAttempt
from ttc3018_control.application.generation_service import GenerationService
from ttc3018_control.application.job_service import JobService
from ttc3018_control.application.machine_session import MachineSession
from ttc3018_control.application.state import ApplicationState, ConnectionMode, JobSnapshot
from ttc3018_control.application.wifi_service import WifiProvisioningService
from ttc3018_control.grbl import GrblStatus, Position
from ttc3018_control.machine_state import MachineProfile
from ttc3018_control.work_zero_settings import SavedWorkZero, WorkZeroStore


def test_application_state_is_immutable_and_qt_independent() -> None:
    state = ApplicationState(connection_mode=ConnectionMode.WIFI)

    assert state.connection_mode is ConnectionMode.WIFI
    assert state.connected is False
    with pytest.raises(FrozenInstanceError):
        state.connected = True  # type: ignore[misc]


def test_job_snapshot_reports_progress_without_ui_formatting() -> None:
    assert JobSnapshot(completed=3, total=4).progress == pytest.approx(0.75)
    assert JobSnapshot().progress == 0.0


def test_application_controller_exposes_a_qt_independent_state_snapshot(tmp_path) -> None:
    from ttc3018_control.application.controller import ApplicationController

    controller = ApplicationController(tmp_path)

    snapshot = controller.state

    assert isinstance(snapshot, ApplicationState)
    assert not snapshot.connected
    assert snapshot.job.state == "idle"
    assert snapshot.program is None


def test_application_snapshot_carries_loaded_program_estimate(tmp_path) -> None:
    from ttc3018_control.application.controller import ApplicationController

    controller = ApplicationController(tmp_path)
    controller.load_generated("G21 G90\nG1 X60 F60\n", "timed.nc")

    assert controller.state.program is not None
    assert controller.state.program.estimated_seconds == pytest.approx(60.0)


def test_application_controller_publishes_typed_transient_events(tmp_path) -> None:
    from ttc3018_control.application.controller import ApplicationController

    controller = ApplicationController(tmp_path)
    controller._publish_notice("Ready")  # service callback seam
    controller.publish_log("rx", "ok")

    events = controller.application_events()

    assert isinstance(events[0], NoticeEvent)
    assert events[0].message == "Ready"
    assert isinstance(events[1], LogEvent)
    assert events[1].kind == "rx"
    assert controller.application_events() == ()


def test_controller_reset_can_retain_or_invalidate_reference(tmp_path) -> None:
    from ttc3018_control.application.controller import ApplicationController

    controller = ApplicationController(tmp_path)
    controller.session.profile = MachineProfile(travel_x=100, travel_y=100, travel_z=50, safe_z=3)
    transport = _Transport()
    transport.connected = True
    controller.set_transport_for_testing(transport)
    controller.apply_status(GrblStatus("Idle", machine_position=Position(0, 0, 0)))

    assert controller.establish_reference().accepted
    controller.handle_transport_response("Grbl 1.1h", preserve_reference=True)
    assert controller.reference_trusted
    assert controller.status is None
    assert controller.session.status is None
    assert not controller.can_jog

    controller.handle_transport_response("Grbl 1.1h")
    assert not controller.reference_trusted

    controller.set_transport_for_testing(transport)
    controller.apply_status(GrblStatus("Idle", machine_position=Position(0, 0, 0)))
    assert controller.can_jog
    assert controller.establish_reference().accepted
    controller.disconnect("link lost")
    assert not controller.reference_trusted
    assert controller.status is None
    assert controller.session.status is None
    assert not controller.can_jog


def test_abort_owns_one_shot_reference_retention_and_requires_fresh_status(tmp_path) -> None:
    from ttc3018_control.application.controller import ApplicationController

    controller = ApplicationController(tmp_path)
    controller.session.profile = MachineProfile(travel_x=100, travel_y=100, travel_z=50, safe_z=3)
    transport = _Transport()
    transport.connected = True
    controller.set_transport_for_testing(transport)
    controller.apply_status(
        GrblStatus(
            "Idle",
            machine_position=Position(10, 10, 10),
            work_offset=Position(5, 5, 5),
        )
    )
    assert controller.establish_reference().accepted
    controller.session.work_zero_confirmed = True

    controller.abort_job()
    controller.handle_transport_response("Grbl 1.1h")

    assert controller.reference_trusted
    assert controller.status is None
    assert not controller.can_jog
    assert not controller.work_zero_confirmed
    assert controller.session.awaiting_work_zero_report

    controller.apply_status(
        GrblStatus(
            "Idle",
            machine_position=Position(10, 10, 10),
            work_offset=Position(5, 5, 5),
        )
    )
    assert controller.can_jog
    assert controller.work_zero_confirmed


def test_bound_notice_callback_does_not_leave_duplicate_queued_events(tmp_path) -> None:
    from ttc3018_control.application.controller import ApplicationController

    notices: list[str] = []
    controller = ApplicationController(tmp_path, on_notice=notices.append)

    controller._publish_notice("Ready")

    assert notices == ["Ready"]
    assert controller.application_events() == ()


def test_confirmed_work_zero_restores_only_after_matching_fresh_wco(tmp_path) -> None:
    from ttc3018_control.application.controller import ApplicationController

    transport = _Transport()
    transport.connected = True
    first = ApplicationController(tmp_path)
    first.set_transport_for_testing(transport)
    first.apply_status(GrblStatus("Idle", machine_position=Position(20, 20, 5)))
    assert first.set_work_zero("XYZ").accepted
    first.apply_status(
        GrblStatus("Idle", machine_position=Position(20, 20, 5), work_offset=Position(20, 20, 5))
    )
    assert first.work_zero_confirmed

    restored = ApplicationController(tmp_path)
    restored.set_transport_for_testing(transport)
    assert not restored.work_zero_confirmed
    restored.apply_status(
        GrblStatus("Idle", machine_position=Position(21, 20, 5), work_offset=Position(20, 20, 5))
    )
    assert restored.work_zero_confirmed

    mismatch = ApplicationController(tmp_path)
    mismatch.set_transport_for_testing(transport)
    mismatch.apply_status(
        GrblStatus("Idle", machine_position=Position(21, 20, 5), work_offset=Position(19, 20, 5))
    )
    assert not mismatch.work_zero_confirmed


@pytest.mark.parametrize("lifecycle", ["disconnect", "reset"])
def test_stale_wco_cannot_confirm_after_lifecycle_cleanup(tmp_path, lifecycle) -> None:
    from ttc3018_control.application.controller import ApplicationController

    transport = _Transport()
    transport.connected = True
    controller = ApplicationController(tmp_path)
    controller.set_transport_for_testing(transport)
    controller.apply_status(GrblStatus("Idle", machine_position=Position(20, 20, 5)))

    assert controller.set_work_zero("XYZ").accepted
    stale_report = GrblStatus(
        "Idle",
        machine_position=Position(20, 20, 5),
        work_offset=Position(20, 20, 5),
    )

    if lifecycle == "disconnect":
        controller.disconnect("link lost")
    else:
        controller.reset()

    assert not controller._work_zero_request_pending_ack
    assert controller._work_zero_expected_offset is None
    assert controller._work_zero_expected_axes == ""
    controller.apply_status(stale_report)
    assert not controller.work_zero_confirmed


def test_controller_returns_to_persisted_work_zero_without_fresh_wco(tmp_path) -> None:
    from ttc3018_control.application.controller import ApplicationController

    WorkZeroStore(tmp_path / "config" / "work-zero.json").save(SavedWorkZero(35, 40, 12))
    controller = ApplicationController(tmp_path)
    controller.session.profile = MachineProfile(travel_x=300, travel_y=180, travel_z=45, safe_z=30)
    transport = _Transport()
    transport.connected = True
    sent: list[bytes] = []
    transport.send_line = lambda command, display_text=None: sent.append(command)  # type: ignore[method-assign]
    controller.set_transport_for_testing(transport)
    controller.apply_status(GrblStatus("Idle", machine_position=Position(10, 20, 3)))
    assert controller.establish_reference().accepted
    controller.apply_status(GrblStatus("Idle", machine_position=Position(20, 30, 10)))

    outcome = controller.return_to_work_zero()

    assert outcome.accepted
    assert "persisted" in outcome.message
    assert sent == [b"$J=G91 G21 Z23 F500\n"]


def test_return_work_xy_raises_to_home_without_using_saved_z(tmp_path) -> None:
    from ttc3018_control.application.controller import ApplicationController

    WorkZeroStore(tmp_path / "config" / "work-zero.json").save(SavedWorkZero(35, 40, 12))
    controller = ApplicationController(tmp_path)
    controller.session.profile = MachineProfile(travel_x=300, travel_y=180, travel_z=45, safe_z=30)
    transport = _Transport()
    transport.connected = True
    sent = []
    transport.send_line = lambda command, display_text=None: sent.append(command)
    controller.set_transport_for_testing(transport)
    controller.apply_status(GrblStatus("Idle", machine_position=Position(10, 20, 3), spindle=0))
    assert controller.establish_reference().accepted
    controller.apply_status(GrblStatus("Idle", machine_position=Position(20, 30, 10), spindle=0))
    assert controller.return_to_work_xy_at_home().accepted
    assert sent == [b"$J=G91 G21 Z38 F500\n"]
    assert controller.motion._position_queue == [("X", 15, 500), ("Y", 10, 500)]


def test_backend_job_completion_parks_at_configured_home_z_first(tmp_path) -> None:
    from dataclasses import replace
    from ttc3018_control.application.controller import ApplicationController
    from ttc3018_control.machine_config import AxisEnd

    controller = ApplicationController(tmp_path)
    controller.session.profile = MachineProfile(travel_x=300, travel_y=180, travel_z=45, safe_z=30)
    definition = controller.machine_definition
    controller._machine_definition = replace(definition, axes={
        **definition.axes, "X": replace(definition.axes["X"], switch_end=AxisEnd.MIN)})
    transport = _Transport()
    transport.connected = True
    sent = []
    transport.send_line = lambda command, display_text=None: sent.append(command)
    controller.set_transport_for_testing(transport)
    controller.apply_status(GrblStatus("Idle", machine_position=Position(10, 20, 3), spindle=0))
    assert controller.establish_reference().accepted
    offset = Position(35, 40, 12)
    idle = GrblStatus("Idle", machine_position=Position(20, 30, 10), work_offset=offset, spindle=0)
    controller.apply_status(idle)
    assert controller.job.start(("G1 X1", "M5", "M2")).accepted
    assert controller.handle_response("ok")
    controller.apply_status(idle)
    assert sent[-1] == b"M5\n"
    assert not controller.motion_busy
    assert controller.handle_response("ok")
    controller.apply_status(idle)
    assert sent[-1] == b"M5\n"
    assert not controller.motion_busy
    assert controller.handle_response("ok")
    controller.apply_status(GrblStatus("Idle", machine_position=idle.machine_position,
                                     work_offset=offset, spindle=1000))
    assert not controller.motion_busy
    controller.apply_status(idle)
    assert sent[-1] == b"$J=G91 G21 Z38 F500\n"
    assert controller.motion._position_queue == [("X", -10, 500.0), ("Y", 170, 500.0)]
    assert controller.work_offset == offset
    assert not any(line.startswith(b"$H") or b"G10" in line for line in sent)


def test_post_job_home_does_not_move_without_trusted_reference(tmp_path) -> None:
    from ttc3018_control.application.controller import ApplicationController

    notices = []
    controller = ApplicationController(tmp_path, on_notice=notices.append)
    controller.session.profile = MachineProfile(travel_x=300, travel_y=180, travel_z=45, safe_z=30)
    transport = _Transport()
    transport.connected = True
    sent = []
    transport.send_line = lambda command, display_text=None: sent.append(command)
    controller.set_transport_for_testing(transport)
    controller.apply_status(GrblStatus("Idle", machine_position=Position(20, 30, 10), spindle=0))
    controller._return_home_after_job()
    assert sent == []
    assert "return home unavailable" in notices[-1]


def test_controller_rejects_overlapping_motion_and_job_start_without_preflight(tmp_path) -> None:
    from ttc3018_control.application.controller import ApplicationController

    controller = ApplicationController(tmp_path)
    controller.session.profile = MachineProfile(travel_x=100, travel_y=100, travel_z=50, safe_z=3)
    transport = _Transport()
    transport.connected = True
    controller.set_transport_for_testing(transport)
    controller.apply_status(GrblStatus("Idle", machine_position=Position(0, 0, 0)))
    assert controller.establish_reference().accepted

    assert controller.jog("X", 1).accepted
    overlapping = controller.jog("X", 1)
    assert not overlapping.accepted
    assert "another motion" in overlapping.message

    assert not controller.start_job().accepted


def test_events_are_typed_data() -> None:
    event = NoticeEvent("Machine ready", EventLevel.INFO)

    assert event.message == "Machine ready"
    assert event.level is EventLevel.INFO
    assert not hasattr(event, "show")


def test_application_modules_are_qt_independent_and_qt_adapter_has_no_transport_ownership() -> None:
    root = Path(__file__).parents[1]
    application_dir = root / "src" / "ttc3018_control" / "application"
    for path in application_dir.glob("*.py"):
        assert "PySide6" not in path.read_text(encoding="utf-8")

    view_model = (root / "src" / "ttc3018_control" / "qt" / "view_model.py").read_text(encoding="utf-8")
    assert "from ..serial_connection" not in view_model
    assert "from ..tcp_connection" not in view_model
    assert "JobStreamer" not in view_model


class _Transport:
    connected = False

    def connect(self, *args, **kwargs) -> None:
        self.connected = True

    def disconnect(self) -> None:
        self.connected = False
        self.disconnect_calls = getattr(self, "disconnect_calls", 0) + 1

    def send_line(self, command: bytes, display_text: str | None = None) -> None:
        pass

    def send_realtime(self, command: bytes) -> None:
        pass

    @property
    def events(self):
        return ()


def test_connection_service_close_releases_active_and_queued_transports() -> None:
    service = ConnectionService(_Transport, _Transport, lambda _port: ())
    active = _Transport()
    active.connected = True
    queued = _Transport()
    queued.connected = True
    service.transport = active
    service._wifi_results.put(WifiAttempt(1, queued, "192.168.4.1", 23))  # type: ignore[attr-defined]

    assert service.close().accepted
    assert not active.connected
    assert not queued.connected
    assert service.transport is None
    assert service._wifi_results.empty()  # type: ignore[attr-defined]
    assert service.close().accepted


def test_connection_service_canceled_wifi_worker_closes_late_socket() -> None:
    started = threading.Event()
    release = threading.Event()
    closed = threading.Event()

    class _LateTransport(_Transport):
        def connect(self, *args, **kwargs) -> None:
            started.set()
            release.wait(timeout=2)
            self.connected = True

        def disconnect(self) -> None:
            super().disconnect()
            closed.set()

    transport = _LateTransport()
    service = ConnectionService(lambda: _Transport(), lambda: transport, lambda _port: ())
    assert service.begin_wifi("192.168.4.1", 23).accepted
    assert started.wait(timeout=1)

    service.disconnect()
    release.set()

    assert closed.wait(timeout=2)
    assert not transport.connected
    assert service.close().accepted


def test_application_controller_close_releases_transport_and_is_idempotent(tmp_path) -> None:
    from ttc3018_control.application.controller import ApplicationController

    controller = ApplicationController(tmp_path)
    transport = _Transport()
    transport.connected = True
    controller.set_transport_for_testing(transport)

    controller.close()
    controller.close()

    assert not transport.connected
    assert controller.transport is None


def test_connection_service_owns_one_usb_transport() -> None:
    service = ConnectionService(_Transport, _Transport, lambda _port: ())

    result = service.connect_usb("COM7")

    assert result.accepted
    assert service.connected
    assert service.endpoint == "COM7"
    assert not service.connect_usb("COM8").accepted
    assert service.disconnect().accepted
    assert not service.connected


def test_connection_service_releases_usb_transport_when_connect_fails() -> None:
    class _PartiallyOpenedTransport(_Transport):
        def connect(self, *args, **kwargs) -> None:
            self.connected = True
            raise RuntimeError("handshake failed")

    transport = _PartiallyOpenedTransport()
    service = ConnectionService(lambda: transport, _Transport, lambda _port: ())

    result = service.connect_usb("COM7")

    assert not result.accepted
    assert not transport.connected
    assert transport.disconnect_calls == 1


def test_connection_service_shutdown_continues_after_adapter_disconnect_error() -> None:
    class _BrokenTransport(_Transport):
        def disconnect(self) -> None:
            self.disconnect_calls = getattr(self, "disconnect_calls", 0) + 1
            raise OSError("handle already closed")

    service = ConnectionService(_Transport, _Transport, lambda _port: ())
    broken = _BrokenTransport()
    healthy = _Transport()
    broken.connected = True
    healthy.connected = True
    service.transport = broken
    service._wifi_results.put(WifiAttempt(1, healthy, "192.168.4.1", 23))  # type: ignore[attr-defined]

    assert service.close().accepted
    assert not healthy.connected
    assert service.transport is None


def test_connection_service_discards_a_stale_wifi_result_after_disconnect() -> None:
    service = ConnectionService(_Transport, _Transport, lambda _port: ())
    stale_transport = _Transport()
    stale_transport.connected = True
    service._wifi_attempt_id = 2  # type: ignore[attr-defined]
    service._wifi_results.put(WifiAttempt(1, stale_transport, "192.168.4.1", 23))  # type: ignore[attr-defined]

    assert service.poll_wifi() is None
    assert not stale_transport.connected


def test_connection_service_tries_configured_wifi_host_before_discovery() -> None:
    discovery_called = threading.Event()
    connected = threading.Event()

    class _ImmediateWifi(_Transport):
        def connect(self, host: str, port: int, timeout: float = 0) -> None:
            assert host == "192.168.86.36"
            self.connected = True
            connected.set()

    service = ConnectionService(
        _Transport,
        _ImmediateWifi,
        lambda _port: discovery_called.set() or (),
    )

    assert service.begin_wifi("192.168.86.36", 23).accepted
    assert connected.wait(timeout=1)
    outcome = service.poll_wifi()

    assert outcome is not None and outcome.accepted
    assert not discovery_called.is_set()
    service.close()


def test_connection_service_discovers_only_after_configured_host_fails() -> None:
    attempted: list[str] = []
    completed = threading.Event()

    class _FallbackWifi(_Transport):
        def connect(self, host: str, port: int, timeout: float = 0) -> None:
            attempted.append(host)
            if host == "192.168.86.36":
                raise OSError("saved endpoint unavailable")
            self.connected = True
            completed.set()

    service = ConnectionService(
        _Transport,
        _FallbackWifi,
        lambda _port: ("192.168.86.50",),
    )

    assert service.begin_wifi("192.168.86.36", 23).accepted
    assert completed.wait(timeout=1)
    outcome = service.poll_wifi()

    assert outcome is not None and outcome.accepted
    assert attempted == ["192.168.86.36", "192.168.86.50"]
    service.close()


def test_wifi_provisioning_sequences_acknowledged_commands_and_restart_delay() -> None:
    lines: list[tuple[bytes, str | None]] = []
    notices: list[str] = []
    service = WifiProvisioningService(lambda command, display: lines.append((command, display)), notices.append)

    assert service.start("network", "password", 23, now=0).accepted
    assert lines[0][0] == b"[ESP110]STA"

    now = 0.0
    for _ in range(7):
        assert service.handle_response("ok", now)
        now += 0.1
        service.poll(now)
    assert lines[-1][0] == b"[ESP444]RESTART"
    assert service.active

    service.poll(now + 7.9)
    assert service.active
    service.poll(now + 8.0)
    assert not service.active
    assert notices[-1].startswith("Controller Wi-Fi configuration sent")


def test_job_service_streams_and_stops_spindle_before_return() -> None:
    lines: list[bytes] = []
    realtime: list[bytes] = []
    notices: list[str] = []
    ready: list[bool] = []
    service = JobService(MachineSession(), lines.append, realtime.append, notices.append, on_ready_to_return=lambda: ready.append(True))

    assert service.start(("G1 X1", "M5", "M2")).accepted
    assert lines == [b"G1 X1\n"]
    assert service.handle_response("ok")
    assert lines == [b"G1 X1\n"]
    assert service.active
    service.observe_status(GrblStatus("Run"))
    assert lines == [b"G1 X1\n"]
    service.observe_status(GrblStatus("Idle", spindle=0))
    assert lines[-1] == b"M5\n"
    assert service.spindle_stop_pending
    assert service.handle_response("ok")
    service.observe_status(GrblStatus("Idle", spindle=0))
    assert lines[-1] == b"M5\n"
    assert lines.count(b"M5\n") == 2
    assert service.spindle_stop_pending
    assert ready == []
    assert service.handle_response("ok")
    service.observe_status(GrblStatus("Idle", spindle=12000))
    assert ready == []
    assert service.return_waiting_for_idle

    service.observe_status(GrblStatus("Idle", spindle=0))

    assert ready == [True]
    assert any("spindle stopped" in notice for notice in notices)


def test_job_completion_never_returns_without_reported_spindle_speed() -> None:
    lines: list[bytes] = []
    ready: list[bool] = []
    service = JobService(
        MachineSession(),
        lines.append,
        lambda _command: None,
        on_ready_to_return=lambda: ready.append(True),
    )

    assert service.start(("G1 X1", "M5", "M2")).accepted
    assert service.handle_response("ok")
    service.observe_status(GrblStatus("Idle"))
    assert service.handle_response("ok")
    service.observe_status(GrblStatus("Idle"))

    assert ready == []
    assert service.return_waiting_for_idle


def test_job_completion_stop_send_failure_fails_closed() -> None:
    realtime: list[bytes] = []

    def send_line(command: bytes) -> None:
        if command == b"M5\n":
            raise RuntimeError("transport unavailable")

    service = JobService(MachineSession(), send_line, realtime.append)
    assert service.start(("G1 X1", "M5", "M2")).accepted
    assert service.handle_response("ok")

    service.observe_status(GrblStatus("Idle", spindle=0))

    assert service.state == "failed"
    assert service.restart_requires_reload
    assert realtime[-2:] == [b"!", b"\x18"]


def test_job_service_remaining_time_is_pause_aware_and_stops_at_motion_idle() -> None:
    now = [0.0]
    service = JobService(
        MachineSession(),
        lambda _line: None,
        lambda _realtime: None,
        clock=lambda: now[0],
    )
    service.load_generated("G21 G90\nG1 X30 F60\nG1 X60 F60\nM5\nM2\n", "timed.nc")

    assert service.estimated_seconds == pytest.approx(60.0)
    assert service.start().accepted
    now[0] = 10.0
    assert service.elapsed_seconds == pytest.approx(10.0)
    assert service.remaining_seconds == pytest.approx(60.0)
    assert service.handle_response("ok")
    assert service.remaining_seconds == pytest.approx(60.0)

    assert service.pause().accepted
    now[0] = 30.0
    assert service.elapsed_seconds == pytest.approx(10.0)
    assert service.remaining_seconds == pytest.approx(60.0)
    assert service.resume().accepted
    now[0] = 35.0
    assert service.elapsed_seconds == pytest.approx(15.0)

    assert service.handle_response("ok")
    assert service.remaining_seconds == pytest.approx(30.0)
    assert service.handle_response("ok")
    assert service.remaining_seconds is None
    service.observe_status(GrblStatus("Idle", spindle=0))
    assert service.elapsed_seconds == pytest.approx(15.0)
    assert service.remaining_seconds == 0


def test_continuations_keep_elapsed_and_learned_eta_but_ignore_recovery_time() -> None:
    now = [0.0]
    service = JobService(MachineSession(), lambda _line: None, lambda _realtime: None, clock=lambda: now[0])
    service.load_generated("G21 G90\nG1 X1 F60\nG1 X21 F60\nG1 X101 F60\n", "original.nc")
    assert service.start().accepted
    assert service.handle_response("ok")  # setup has no nominal motion time
    assert service.handle_response("ok")  # one nominal second, no stable measurement yet
    assert service.remaining_seconds == pytest.approx(100)
    now[0] = 60
    assert service.handle_response("ok")  # 21 s nominal completed over 60 s
    learned = service.remaining_seconds / 80
    assert 1.6 < learned < 2
    service.fail_transport("connection lost")
    checkpoint = service.timing_checkpoint()

    for delay in (300, 200):
        now[0] += delay
        service.load_generated("G21 G90\nG4 P2\nG1 X20 F60\nG1 X80 F60\n", "continuation.nc")
        assert service.start().accepted
        service.restore_continuation_timing(checkpoint, preamble_commands=2)
        assert service.elapsed_seconds == pytest.approx(checkpoint[0])
        assert service.estimated_seconds == pytest.approx(101)
        assert service.remaining_seconds == pytest.approx(82 * learned)
        assert service.handle_response("ok")
        now[0] += 2
        assert service.handle_response("ok")
        assert service.remaining_seconds == pytest.approx(80 * learned)
        assert service.elapsed_seconds == pytest.approx(checkpoint[0] + 2)
        service.fail_transport("connection lost again")
        checkpoint = service.timing_checkpoint()

    assert checkpoint[0] == pytest.approx(64)
    service.load_generated("G1 X80 F60\n", "unrelated.nc")
    assert service.start().accepted
    assert service.elapsed_seconds == 0
    assert service.estimated_seconds == pytest.approx(80)
    assert service.remaining_seconds == pytest.approx(80)


def test_pause_confirmation_requires_a_post_request_complete_hold_report() -> None:
    service = JobService(MachineSession(), lambda _line: None, lambda _realtime: None)
    assert service.start(("G1 X1",)).accepted

    # A previous Hold and the intermediate deceleration report cannot confirm
    # the new pause request.
    service.observe_status(GrblStatus("Hold:0"))
    assert service.pause().accepted
    assert not service.pause_status_confirmed
    service.observe_status(GrblStatus("Hold:1"))
    assert not service.pause_status_confirmed

    service.observe_status(GrblStatus("Hold:0"))
    assert service.pause_status_confirmed
    assert service.resume().accepted
    assert not service.pause_status_confirmed


def test_job_service_rejects_mid_program_spindle_or_program_stop() -> None:
    service = JobService(MachineSession(), lambda _command: None, lambda _command: None)

    for commands in (("G1 X1", "M5", "G1 X2"), ("G1 X1", "M2", "G1 X2")):
        outcome = service.start(commands)
        assert not outcome.accepted
        assert "standalone terminal" in outcome.message


def test_job_service_records_the_rejected_queued_command() -> None:
    service = JobService(MachineSession(), lambda _command: None, lambda _command: None)
    assert service.start(("G1 X1 F100", "G2 X2 Y0 I0.5 J0", "G1 X3")).accepted
    assert service.handle_response("ok")
    assert service.handle_response("error:33")
    assert service.streamer.error == "error:33 at queued command 2 of 3 — G2 X2 Y0 I0.5 J0"


@pytest.mark.parametrize("failure", ["error:2", "ALARM:1"])
def test_job_failure_resets_motion_and_blocks_implicit_restart(failure: str) -> None:
    lines: list[bytes] = []
    realtime: list[bytes] = []
    notices: list[str] = []
    service = JobService(MachineSession(), lines.append, realtime.append, notices.append)

    assert service.start(("M3 S1000", "G1 X1", "G1 X2")).accepted
    assert service.handle_response(failure)

    assert service.state == "failed"
    assert service.restart_requires_reload
    assert realtime[-2:] == [b"!", b"\x18"]
    assert "spindle stop requested" in notices[-1]
    restart = service.start(("G1 X1",))
    assert not restart.accepted
    assert "reload" in restart.message.lower()

    service.load_generated("G21\nG90\nG1 X1 F100\nM5\nM2\n", "reviewed.gcode")
    assert not service.restart_requires_reload
    assert service.state == "idle"
    assert service.streamer.error == ""
    assert service.progress == 0.0
    assert service.streamer.total == 0


def test_job_service_does_not_clear_failure_while_an_operation_is_active() -> None:
    service = JobService(MachineSession(), lambda _command: None, lambda _command: None)
    assert service.start(("G1 X1",)).accepted

    with pytest.raises(RuntimeError, match="job operation is active"):
        service.load_generated("G21 G90\nG1 X2 F100\n", "next.gcode")

    assert service.state == "running"
    assert service.streamer.total == 1


@pytest.mark.parametrize("state", ["Alarm", "Door", "Sleep"])
def test_unsafe_controller_state_fails_active_job_closed(state: str) -> None:
    realtime: list[bytes] = []
    service = JobService(MachineSession(), lambda _command: None, realtime.append)
    assert service.start(("M3 S1000", "G1 X1")).accepted

    service.observe_status(GrblStatus(state))

    assert service.state == "failed"
    assert service.restart_requires_reload
    assert realtime[-2:] == [b"!", b"\x18"]


def test_job_watchdog_fails_closed_after_controller_silence() -> None:
    now = [100.0]
    realtime: list[bytes] = []
    notices: list[str] = []
    service = JobService(
        MachineSession(),
        lambda _command: None,
        realtime.append,
        notices.append,
        clock=lambda: now[0],
    )
    assert service.start(("M3 S1000", "G1 X20 F100")).accepted

    now[0] += service.CONTROLLER_SILENCE_TIMEOUT - 0.01
    assert service.check_controller_watchdog() is None
    service.handle_response("ok")
    now[0] += service.CONTROLLER_SILENCE_TIMEOUT - 0.01
    assert service.check_controller_watchdog() is None

    now[0] += 0.02
    reason = service.check_controller_watchdog()

    assert reason is not None and "no responses" in reason
    assert service.state == "failed"
    assert service.restart_requires_reload
    assert realtime[-2:] == [b"!", b"\x18"]
    assert "connection or controller power may have been lost" in notices[-1]
    assert service.check_controller_watchdog() is None


def test_job_service_uses_dlc32_reported_rx_capacity() -> None:
    lines: list[bytes] = []
    service = JobService(MachineSession(), lines.append, lambda _command: None)
    service.observe_status(GrblStatus("Idle", fields={"Bf": "15,1200"}))

    assert service.start(tuple("G1 X1" for _ in range(200))).accepted

    assert service.streamer.buffer_capacity == 256
    assert len(lines) == 42
    assert service.streamer.buffered_bytes == 252


def test_job_service_recovers_missing_final_ack_only_from_idle_empty_dlc32() -> None:
    lines: list[bytes] = []
    notices: list[str] = []
    service = JobService(
        MachineSession(), lines.append, lambda _command: None, notices.append
    )
    service.observe_status(GrblStatus("Idle", fields={"Bf": "15,1200"}))
    assert service.start(("M3 S1000", "G1 X1 F100")).accepted
    assert service.streamer.awaiting_ack
    service.observe_status(GrblStatus("Idle", fields={"Bf": "15,512"}))
    assert service.state == "running"
    assert service.streamer.awaiting_ack

    service.observe_status(
        GrblStatus("Idle", fields={"Bf": "15,1200", "FS": "0,1000"})
    )

    assert service.state == "complete"
    assert service.spindle_stop_pending
    assert lines[-1] == b"M5\n"
    assert any("missing final acknowledgement" in notice for notice in notices)


def test_job_service_does_not_infer_empty_queue_from_idle_without_full_bf() -> None:
    lines: list[bytes] = []
    service = JobService(MachineSession(), lines.append, lambda _command: None)
    assert service.start(("M3 S1000", "G1 X1 F100")).accepted

    service.observe_status(GrblStatus("Idle", fields={"Bf": "15,128"}))

    assert service.state == "running"
    assert not service.spindle_stop_pending
    assert lines[-1] != b"M5\n"


def test_job_service_keeps_standard_grbl_capacity_and_resets_detection() -> None:
    service = JobService(MachineSession(), lambda _command: None, lambda _command: None)
    service.observe_status(GrblStatus("Idle", fields={"Bf": "15,128"}))
    assert service.start(("G1 X1",)).accepted
    assert service.streamer.buffer_capacity == 127

    service.reset()
    service.observe_status(GrblStatus("Idle", fields={"Bf": "invalid"}))
    assert service.streamer.buffer_capacity == 127


def test_generation_service_returns_stable_artifact_metadata() -> None:
    artifact = GenerationService().text("A", font="Simple", text_height=8, depth=-0.3)

    assert artifact.kind == "Text"
    assert artifact.filename == "generated-text.gcode"
    assert artifact.gcode.startswith("; Generated by Pine")
    assert artifact.strokes


def test_generation_service_uses_auto_plane_when_step_plane_is_omitted(monkeypatch, tmp_path) -> None:
    from ttc3018_control.application import generation_service

    selected: list[tuple[Path, str]] = []
    expected = object()

    def fake_import(path: Path, plane: str = "Auto (largest planar face)"):
        selected.append((path, plane))
        return expected

    monkeypatch.setattr(generation_service, "load_step_isolated", fake_import)
    path = tmp_path / "part.step"

    result = GenerationService().import_step(path)

    assert result is expected
    assert selected == [(path, "Auto (largest planar face)")]
