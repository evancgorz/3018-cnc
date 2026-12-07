"""Qt-independent engraving job lifecycle orchestration."""

from __future__ import annotations

import math
import re
import time
from typing import Callable, Sequence
from pathlib import Path

from ..gcode import GCodeProgram, load_gcode, parse_gcode
from .job_provenance import load_review_bundle
from ..grbl import GrblStatus, REALTIME_HOLD, REALTIME_RESUME, REALTIME_SOFT_RESET
from ..job import JobStreamer
from ..machine_state import check_job_bounds
from .machine_session import ActionOutcome, MachineSession


class JobService:
    """Own acknowledgement-driven streaming and post-job spindle sequencing."""

    DEFAULT_RX_CAPACITY = 127
    MAX_REPORTED_RX_CAPACITY = 4096
    # Limit bursts into the DLC32 TCP bridge independently of the controller's
    # advertised RX capacity. Do not use this limit to infer an empty queue.
    MAX_STREAM_WINDOW = 256
    REQUIRED_SPINDLE_STOP_ACKS = 2
    # Allow short controller/host scheduling stalls before declaring a lost
    # connection. Fresh status and all motion guards remain independent.
    CONTROLLER_SILENCE_TIMEOUT = 10.0
    ETA_SAMPLE_ACTIVE_SECONDS = 20.0
    ETA_SAMPLE_NOMINAL_SECONDS = 10.0
    ETA_SMOOTHING_SECONDS = 120.0

    def __init__(
        self,
        session: MachineSession,
        send_line: Callable[[bytes], None],
        send_realtime: Callable[[bytes], None],
        on_notice: Callable[[str], None] | None = None,
        on_change: Callable[[], None] | None = None,
        on_ready_to_return: Callable[[], None] | None = None,
        clock: Callable[[], float] | None = None,
    ) -> None:
        self.session = session
        self._send_line = send_line
        self._send_realtime = send_realtime
        self._on_notice = on_notice or (lambda _message: None)
        self._on_change = on_change or (lambda: None)
        self._on_ready_to_return = on_ready_to_return or (lambda: None)
        self.streamer = JobStreamer(self._send_line)
        self.program: GCodeProgram | None = None
        self._completion_waiting_for_idle = False
        self._spindle_stop_pending = False
        self._spindle_stop_acks = 0
        self._return_waiting_for_idle = False
        self._reported_rx_capacity = self.DEFAULT_RX_CAPACITY
        self._restart_requires_reload = False
        self._clock = clock or time.monotonic
        self._timing_started_at: float | None = None
        self._elapsed_seconds = 0.0
        self._nominal_seconds: tuple[float, ...] = ()
        self._original_nominal_seconds: float | None = None
        self._eta_scale = 1.0
        self._eta_sample_time = 0.0
        self._eta_sample_nominal = 0.0
        self._eta_preamble_commands = 0
        self._last_controller_activity: float | None = None
        self._controller_state: str | None = None
        self._drain_paused = False
        self._status_sequence = 0
        self._pause_requested_status_sequence: int | None = None

    @property
    def state(self) -> str:
        return self.streamer.state

    @property
    def display_state(self) -> str:
        """Expose controller-drain state without claiming motion is complete."""
        if self._drain_paused:
            return "paused"
        if self._completion_waiting_for_idle and self.streamer.state == "complete":
            return "draining"
        return self.streamer.state

    @property
    def active(self) -> bool:
        return bool(
            self.state in {"running", "paused"}
            or self._completion_waiting_for_idle
            or self._spindle_stop_pending
            or self._return_waiting_for_idle
        )

    @property
    def progress(self) -> float:
        return self.streamer.progress

    @property
    def estimated_seconds(self) -> float:
        if self._original_nominal_seconds is not None:
            return self._original_nominal_seconds
        return self.program.estimated_seconds if self.program is not None else 0.0

    @property
    def elapsed_seconds(self) -> float:
        if self._timing_started_at is None:
            return self._elapsed_seconds
        return max(self._elapsed_seconds, self._elapsed_seconds + self._clock() - self._timing_started_at)

    @property
    def remaining_seconds(self) -> float | None:
        if self.display_state == "complete":
            return 0.0
        if self.display_state not in {"running", "paused"} or not self._nominal_seconds:
            return None
        accepted = self.streamer.acknowledged_count
        remaining = self._nominal_seconds[-1] - self._nominal_seconds[accepted]
        return remaining * self._eta_scale if remaining > 0 else None

    def _sample_eta(self) -> None:
        if self.state != "running" or not self._nominal_seconds:
            return
        elapsed = self.elapsed_seconds
        accepted = self.streamer.acknowledged_count
        nominal = self._nominal_seconds[accepted]
        if self._eta_preamble_commands:
            if accepted >= self._eta_preamble_commands:
                self._eta_preamble_commands = 0
                self._eta_sample_time = elapsed
                self._eta_sample_nominal = nominal
            return
        active_delta = elapsed - self._eta_sample_time
        nominal_delta = nominal - self._eta_sample_nominal
        # ACKs can arrive in bursts and lead the machine's actual position.
        # Learn from a window of motion, not individual ACKs or setup lines.
        if active_delta < self.ETA_SAMPLE_ACTIVE_SECONDS or nominal_delta < self.ETA_SAMPLE_NOMINAL_SECONDS:
            return
        weight = -math.expm1(-active_delta / self.ETA_SMOOTHING_SECONDS)
        self._eta_scale += weight * (active_delta / nominal_delta - self._eta_scale)
        self._eta_sample_time = elapsed
        self._eta_sample_nominal = nominal

    def timing_checkpoint(self) -> tuple[float, float, float]:
        """Active elapsed time, measured slowdown and original nominal duration."""
        return self.elapsed_seconds, self._eta_scale, self.estimated_seconds

    def restore_continuation_timing(self, checkpoint: tuple[float, float, float], preamble_commands: int) -> None:
        """Carry timing into an authorized suffix without counting reconnect downtime."""
        self._elapsed_seconds, self._eta_scale, self._original_nominal_seconds = checkpoint
        self._eta_sample_time = self._elapsed_seconds
        self._eta_preamble_commands = preamble_commands
        self._changed()

    def _reset_eta(self) -> None:
        self._nominal_seconds = ()
        self._original_nominal_seconds = None
        self._eta_scale = 1.0
        self._eta_sample_time = 0.0
        self._eta_sample_nominal = 0.0
        self._eta_preamble_commands = 0

    def load_program(self, path: Path) -> GCodeProgram:
        self._ensure_program_can_be_loaded()
        program = load_review_bundle(path) if path.suffix.lower() == ".json" else load_gcode(path)
        self._prepare_for_loaded_program()
        self.program = program
        self._changed()
        return program

    def load_generated(self, gcode: str, filename: str) -> GCodeProgram:
        self._ensure_program_can_be_loaded()
        program = parse_gcode(gcode, Path(filename))
        self._prepare_for_loaded_program()
        self.program = program
        self._changed()
        return program

    def _ensure_program_can_be_loaded(self) -> None:
        if self.active:
            raise RuntimeError("Cannot load a job while a job operation is active")

    def _prepare_for_loaded_program(self) -> None:
        """Make execution state describe the newly selected program, not its predecessor."""
        self.streamer.reset()
        self._completion_waiting_for_idle = False
        self._spindle_stop_pending = False
        self._spindle_stop_acks = 0
        self._return_waiting_for_idle = False
        self._restart_requires_reload = False
        self._drain_paused = False
        self._pause_requested_status_sequence = None
        self._timing_started_at = None
        self._elapsed_seconds = 0.0
        self._reset_eta()
        self._last_controller_activity = None

    def preflight(self) -> tuple[bool, str]:
        if self.program is None:
            return False, "Load a validated G-code program first."
        if not self.session.envelope.trusted or self.session.envelope.reference is None:
            return False, "Home the machine to establish its trusted reference first."
        if self.session.work_offset is None:
            return False, "A fresh GRBL work-offset report is required."
        return check_job_bounds(
            self.program.bounds.minimum,
            self.program.bounds.maximum,
            self.session.work_offset,
            self.session.envelope.reference,
            self.session.profile,
        )

    @property
    def spindle_stop_pending(self) -> bool:
        return self._spindle_stop_pending

    @property
    def return_waiting_for_idle(self) -> bool:
        return self._return_waiting_for_idle

    @property
    def pause_status_confirmed(self) -> bool:
        """Whether a controller Hold report followed the latest pause request."""
        return bool(
            self.display_state == "paused"
            and self._pause_requested_status_sequence is not None
            and self._status_sequence > self._pause_requested_status_sequence
            and self._controller_state in {"Hold", "Hold:0"}
        )

    @property
    def restart_requires_reload(self) -> bool:
        return self._restart_requires_reload

    def start(self, commands: Sequence[str] | None = None) -> ActionOutcome:
        if self._restart_requires_reload:
            return ActionOutcome(False, "Job not started — reload and review the program after the previous failure")
        if commands is None:
            if self.program is None:
                return ActionOutcome(False, "Job not started — no validated G-code is loaded")
            commands = self.program.commands
        try:
            commands = self._motion_commands_without_terminal_stop(commands)
        except ValueError as exc:
            return ActionOutcome(False, f"Job not started — {exc}")
        try:
            self.streamer.buffer_capacity = min(self._reported_rx_capacity, self.MAX_STREAM_WINDOW)
            self.streamer.start(commands)
        except (RuntimeError, ValueError) as exc:
            return ActionOutcome(False, f"Job not started — {exc}")
        self._completion_waiting_for_idle = False
        self._spindle_stop_pending = False
        self._spindle_stop_acks = 0
        self._return_waiting_for_idle = False
        self._drain_paused = False
        self._pause_requested_status_sequence = None
        self._elapsed_seconds = 0.0
        self._reset_eta()
        if self.program is not None and self.program.commands[:len(commands)] == commands:
            self._nominal_seconds = self.program.nominal_seconds_by_command[:len(commands) + 1]
        self._timing_started_at = self._clock()
        self._last_controller_activity = self._clock()
        self._changed()
        return ActionOutcome(True, "Engraving job started")

    def pause(self) -> ActionOutcome:
        if self._completion_waiting_for_idle and self.streamer.state == "complete":
            if self._controller_state not in {"Run", "Jog"}:
                return ActionOutcome(False, "Pause failed — controller is not running")
            try:
                self._send_realtime(REALTIME_HOLD)
            except RuntimeError as exc:
                return ActionOutcome(False, f"Pause failed — {exc}")
            self._drain_paused = True
            self._pause_requested_status_sequence = self._status_sequence
            self._freeze_timing()
            self._changed()
            return ActionOutcome(True, "Job paused")
        try:
            self._send_realtime(REALTIME_HOLD)
            pause_status_baseline = self._status_sequence
            self.streamer.pause()
        except RuntimeError as exc:
            return ActionOutcome(False, f"Pause failed — {exc}")
        self._pause_requested_status_sequence = pause_status_baseline
        self._freeze_timing()
        self._changed()
        return ActionOutcome(True, "Job paused")

    def resume(self) -> ActionOutcome:
        if self._drain_paused:
            if self._controller_state not in {"Hold", "Hold:0"}:
                return ActionOutcome(False, "Resume failed — controller is not paused")
            try:
                self._send_realtime(REALTIME_RESUME)
            except RuntimeError as exc:
                return ActionOutcome(False, f"Resume failed — {exc}")
            self._drain_paused = False
            self._pause_requested_status_sequence = None
            self._timing_started_at = self._clock()
            self._changed()
            return ActionOutcome(True, "Job resumed")
        try:
            self._send_realtime(REALTIME_RESUME)
            self.streamer.resume()
        except RuntimeError as exc:
            return ActionOutcome(False, f"Resume failed — {exc}")
        self._pause_requested_status_sequence = None
        self._timing_started_at = self._clock()
        self._changed()
        return ActionOutcome(True, "Job resumed")

    def abort(self, reason: str = "Aborted by operator") -> None:
        self.streamer.abort(reason)
        self._freeze_timing()
        self._completion_waiting_for_idle = False
        self._drain_paused = False
        self._pause_requested_status_sequence = None
        self._spindle_stop_pending = False
        self._spindle_stop_acks = 0
        self._return_waiting_for_idle = False
        self._changed()

    def handle_response(self, response: str) -> bool:
        self.note_controller_activity()
        text = response.strip()
        lowered = text.lower()
        if self._spindle_stop_pending:
            if lowered == "ok":
                self._spindle_stop_pending = False
                self._spindle_stop_acks += 1
                self._return_waiting_for_idle = True
                self._on_notice(
                    "Job complete; spindle stop accepted, waiting for GRBL Idle at 0 RPM"
                )
            elif lowered.startswith("error:") or lowered.startswith("alarm:"):
                self._spindle_stop_pending = False
                self._return_waiting_for_idle = False
                reason = f"spindle stop acknowledgement failed — {text}"
                self.streamer.fail(reason)
                self._fail_closed(reason)
            else:
                return False
            self._changed()
            return True

        was_active = self.active
        handled = self.streamer.handle_response(text)
        if not handled:
            return False
        if lowered == "ok":
            self._sample_eta()
        if was_active and self.streamer.state == "complete":
            # Command acknowledgement means accepted, not physically executed.
            # Wait for authoritative Idle before M5 so DLC32 firmware never has
            # to synchronize spindle stop against a populated motion planner.
            self._completion_waiting_for_idle = True
            self._on_notice("Job motion accepted; waiting for GRBL Idle before spindle stop")
        elif was_active and self.streamer.state == "failed":
            reason = self.streamer.error
            index = self.streamer.acknowledged_count
            if reason.lower().startswith("error:") and index < self.streamer.next_index:
                command = self.streamer.commands[index]
                reason = f"{reason} at queued command {index + 1} of {self.streamer.total} — {command}"
                self.streamer.error = reason
            self._fail_closed(reason)
        self._changed()
        return True

    def observe_status(self, status: GrblStatus) -> None:
        self._status_sequence += 1
        self._controller_state = status.state
        self.note_controller_activity()
        reported_capacity = self._rx_capacity_from_status(status)
        if reported_capacity is not None and status.state == "Idle" and not self.active:
            self._reported_rx_capacity = max(self._reported_rx_capacity, reported_capacity)
        # A final acknowledgement only means the line was accepted.  During
        # the controller-drain window the streamer may already report
        # ``complete`` while the physical/twin controller is still running;
        # an Alarm in that window remains a job failure, just as it would
        # during ordinary streaming.
        if (self.active or self._completion_waiting_for_idle) and status.state in {"Alarm", "Door", "Sleep"}:
            reason = f"controller entered {status.state} during the job"
            self.streamer.fail(reason)
            self._fail_closed(reason)
            self._changed()
            return
        # Realtime status can overtake queued G-code, so Idle by itself is not
        # enough. Idle plus a fully free RX window proves GRBL consumed every
        # transmitted line and lets us recover a bridge-dropped final `ok`.
        if (
            status.can_jog
            and self._status_proves_empty_rx(status)
            and self.streamer.reconcile_controller_idle()
        ):
            self._completion_waiting_for_idle = True
            self._on_notice(
                "GRBL finished motion with a missing final acknowledgement; "
                "empty controller queues confirmed"
            )
        if self._completion_waiting_for_idle and status.can_jog:
            self._freeze_timing()
            self._completion_waiting_for_idle = False
            self._request_spindle_stop("Job motion finished; spindle stop sent")
            self._changed()
            return
        # An M5 acknowledgement only confirms that GRBL accepted the command.
        # In particular, DLC32 status traffic can still report Idle while the
        # spindle output remains active. Never begin the automatic return until
        # an authoritative status report confirms both Idle and zero spindle
        # speed.
        if self._return_waiting_for_idle and status.can_jog and status.spindle == 0:
            if self._spindle_stop_acks < self.REQUIRED_SPINDLE_STOP_ACKS:
                self._return_waiting_for_idle = False
                self._request_spindle_stop(
                    "Zero RPM reported; spindle stop verification sent before return motion"
                )
                self._changed()
                return
            self._return_waiting_for_idle = False
            self._on_notice("Job complete; spindle stopped and GRBL Idle, preparing return home")
            self._on_ready_to_return()
            self._changed()

    def reset(self) -> None:
        was_active = self.active
        if was_active:
            self.streamer.abort("Controller reset")
            self._restart_requires_reload = True
        self._freeze_timing()
        self._completion_waiting_for_idle = False
        self._drain_paused = False
        self._spindle_stop_pending = False
        self._spindle_stop_acks = 0
        self._return_waiting_for_idle = False
        self._pause_requested_status_sequence = None
        self._reported_rx_capacity = self.DEFAULT_RX_CAPACITY
        self.streamer.buffer_capacity = self.DEFAULT_RX_CAPACITY
        self._last_controller_activity = None
        self._controller_state = None
        self._changed()

    def note_controller_activity(self) -> None:
        """Record any controller response while a job lifecycle is active."""
        if self.active:
            self._last_controller_activity = self._clock()

    def check_controller_watchdog(self) -> str | None:
        """Fail closed when an active controller stops answering entirely."""
        if not self.active or self._last_controller_activity is None:
            return None
        silent_for = self._clock() - self._last_controller_activity
        if silent_for < self.CONTROLLER_SILENCE_TIMEOUT:
            return None
        reason = (
            f"controller produced no responses for {silent_for:.1f} seconds during the job; "
            "connection or controller power may have been lost"
        )
        self.fail_transport(reason)
        return reason

    def fail_transport(self, reason: str) -> None:
        self.streamer.fail(reason)
        self._fail_closed(reason)
        self._last_controller_activity = None
        self._changed()

    @classmethod
    def _rx_capacity_from_status(cls, status: GrblStatus) -> int | None:
        """Return the usable RX window advertised by GRBL's ``Bf`` field.

        ``Bf`` contains planner slots and currently free serial RX bytes. Idle
        reports expose the controller's full receive window. Keep one byte
        unused for ring-buffer implementations and reject implausible values so
        malformed status text can never make streaming unbounded.
        """
        value = status.fields.get("Bf")
        if value is None:
            return None
        parts = value.split(",", 1)
        if len(parts) != 2:
            return None
        try:
            free_bytes = int(parts[1])
        except ValueError:
            return None
        usable = free_bytes - 1
        if usable < cls.DEFAULT_RX_CAPACITY or usable > cls.MAX_REPORTED_RX_CAPACITY:
            return None
        return usable

    def _status_proves_empty_rx(self, status: GrblStatus) -> bool:
        """Return whether Bf proves no transmitted job bytes remain queued."""
        value = status.fields.get("Bf")
        if value is None:
            return False
        parts = value.split(",", 1)
        if len(parts) != 2:
            return False
        try:
            planner_free, rx_free = (int(part) for part in parts)
        except ValueError:
            return False
        return (self._reported_rx_capacity > self.DEFAULT_RX_CAPACITY
                and planner_free > 0 and rx_free > self._reported_rx_capacity)

    def _changed(self) -> None:
        self._on_change()

    def _freeze_timing(self) -> None:
        if self._timing_started_at is not None:
            self._elapsed_seconds = max(
                self._elapsed_seconds,
                self._elapsed_seconds + self._clock() - self._timing_started_at,
            )
            self._timing_started_at = None

    def _fail_closed(self, reason: str) -> None:
        self._freeze_timing()
        self._restart_requires_reload = True
        self._completion_waiting_for_idle = False
        self._spindle_stop_pending = False
        self._spindle_stop_acks = 0
        self._return_waiting_for_idle = False
        try:
            # A failure can leave later buffered commands queued behind the
            # rejected line. Feed-hold and soft reset are realtime bytes, so
            # they do not wait behind that queue. GRBL reset also forces the
            # spindle output off and invalidates position trust.
            self._send_realtime(REALTIME_HOLD)
            self._send_realtime(REALTIME_SOFT_RESET)
        except (RuntimeError, OSError) as exc:
            self._on_notice(
                f"Job failed — emergency stop command could not be sent ({exc}); remove machine power"
            )
        else:
            self._on_notice(
                f"Job failed — {reason}; motion queue reset and spindle stop requested. "
                "Home the machine and reload the job before restarting."
            )

    def _request_spindle_stop(self, notice: str) -> None:
        """Send one completion-owned M5 or fail closed if it cannot be sent."""
        try:
            self._send_line(b"M5\n")
        except RuntimeError as exc:
            reason = f"spindle stop was not sent — {exc}"
            self.streamer.fail(reason)
            self._fail_closed(reason)
            return
        self._spindle_stop_pending = True
        self._on_notice(notice)

    @staticmethod
    def _motion_commands_without_terminal_stop(commands: Sequence[str]) -> tuple[str, ...]:
        """Remove terminal program/spindle stops so they can run after Idle.

        The DLC32 firmware can freeze while processing M5 against buffered
        motion. Mid-program M5/M2 therefore fails closed; generated jobs place
        both on standalone terminal lines, which this lifecycle owns safely.
        """
        prepared = list(commands)
        if prepared and prepared[-1].strip().upper() == "M2":
            prepared.pop()
        if prepared and prepared[-1].strip().upper() == "M5":
            prepared.pop()
        terminal_code = re.compile(r"(?:^|\s)M(?:0*2|0*5)(?:\.0+)?(?:\s|$)", re.IGNORECASE)
        if any(terminal_code.search(command) for command in prepared):
            raise ValueError("M5 and M2 are supported only as standalone terminal commands")
        if not prepared:
            raise ValueError("job contains no motion or setup commands before its terminal stop")
        return tuple(prepared)

    def bind_callbacks(
        self,
        *,
        on_notice: Callable[[str], None] | None = None,
        on_change: Callable[[], None] | None = None,
        on_ready_to_return: Callable[[], None] | None = None,
    ) -> None:
        """Attach a presentation/event adapter without exposing streamer state."""
        if on_notice is not None:
            self._on_notice = on_notice
        if on_change is not None:
            self._on_change = on_change
        if on_ready_to_return is not None:
            self._on_ready_to_return = on_ready_to_return
