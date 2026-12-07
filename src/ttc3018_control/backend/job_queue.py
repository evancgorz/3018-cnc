"""Backend-owned execution of an explicitly authorized same-tool job sequence."""

from dataclasses import dataclass
from hashlib import sha256
from pathlib import Path

from ..application.job_service import JobService
from ..gcode import load_gcode, validate_rapid_xy_clearance
from ..grbl import Position
from ..machine_state import check_job_bounds


@dataclass(frozen=True)
class QueueEntry:
    path: Path
    digest: str
    entry: Position


class JobQueue:
    def __init__(self, clock):
        self.clock = clock
        self.entries = ()
        self.index = 0
        self.state = "idle"
        self.message = "No job queue"

    @property
    def active(self):
        return self.state in {"ready", "homing", "positioning", "running"}

    def snapshot(self):
        return {"state": self.state, "message": self.message, "active": self.active,
                "completed": self.index, "total": len(self.entries),
                "files": [entry.path.name for entry in self.entries]}

    def cancel(self, message="Queue canceled by operator"):
        if self.active:
            self.state, self.message = "canceled", message

    @staticmethod
    def _idle(app):
        status = app.status
        return (app.connected and app.status_fresh and status is not None
                and status.state == "Idle" and status.spindle == 0
                and not app.job_active and not app.motion_busy and not app.homing.active
                and not app.manual_pending_acks)

    def arm(self, app, paths):
        if self.active or not self._idle(app) or not app.reference_trusted or not app.work_zero_confirmed:
            raise ValueError("Queue requires Idle, spindle off, homing and confirmed work zero")
        reference, offset = app.session.envelope.reference, app.work_offset
        if reference is None or offset is None:
            raise ValueError("Queue requires a verified reference and work offset")
        entries = []
        for path in paths:
            path = Path(path).resolve(strict=True)
            program = load_gcode(path)
            JobService._motion_commands_without_terminal_stop(program.commands)
            fits, reason = check_job_bounds(program.bounds.minimum, program.bounds.maximum, offset,
                                            reference, app.session.profile)
            if not fits:
                raise ValueError(f"{path.name}: {reason}")
            segments = [s for s in program.segments if s.start != s.end]
            if len(segments) < 2:
                raise ValueError(f"{path.name}: no clearance move and XY entry")
            lift, traverse = segments[:2]
            if (not lift.rapid or not traverse.rapid or lift.end.z <= 0
                    or (lift.start.x, lift.start.y) != (lift.end.x, lift.end.y)
                    or traverse.start.z != traverse.end.z
                    or (traverse.start.x, traverse.start.y) == (traverse.end.x, traverse.end.y)):
                raise ValueError(f"{path.name}: expected full retract followed by a level XY entry")
            validate_rapid_xy_clearance(program, lift.end.z)
            point = traverse.end
            entries.append(QueueEntry(path, program.source_sha256, Position(point.x, point.y, point.z)))
        self.entries = tuple(entries)
        self.index = 0
        self.offset = offset
        self.machine_id = app.machine_id
        self.state, self.message = "ready", "Same-tool queue armed"

    @staticmethod
    def _accept(outcome):
        if not outcome.accepted:
            raise ValueError(outcome.message)

    def poll(self, runtime):
        if not self.active:
            return
        app = runtime.application
        try:
            if (runtime.safety_input_blocks_motion or not app.connected or app.machine_id != self.machine_id
                    or (app.work_offset is not None and app.work_offset != self.offset)):
                raise ValueError("Safety input, connection, machine or work zero changed")
            entry = self.entries[self.index]
            if self.state == "running":
                if app.program is None or app.program.source_sha256 != entry.digest:
                    raise ValueError("Loaded program changed")
                if app.job_state in {"failed", "aborted", "paused"}:
                    raise ValueError(f"Job {app.job_state}")
                if app.job_state != "complete" or not self._idle(app):
                    return
                self.index += 1
                if self.index == len(self.entries):
                    self.state, self.message = "complete", "Same-tool queue finished"
                    return
                self.before_motion = app.status
                self._accept(app.home_machine())
                self.deadline = self.clock() + 120
                self.state, self.message = "homing", "Homing before the next queued job"
                return
            if self.state in {"homing", "positioning"} and self.clock() > self.deadline:
                raise ValueError(f"Queue {self.state} timed out")
            if self.state == "homing" and app.homing.state.value == "failed":
                raise ValueError("Homing failed before the next queued job")
            if not self._idle(app) or not app.reference_trusted or not app.work_zero_confirmed:
                return
            if app.work_offset != self.offset:
                raise ValueError("Saved work zero could not be verified")
            if self.state in {"homing", "positioning"} and app.status is self.before_motion:
                return
            if self.state in {"ready", "homing"}:
                if sha256(entry.path.read_bytes()).hexdigest() != entry.digest:
                    raise ValueError("Queued file changed")
                reference = app.session.envelope.reference
                self.target = Position(*(getattr(self.offset, a) - getattr(reference, a)
                                         + getattr(entry.entry, a) for a in "xyz"))
                self.before_motion = app.status
                self._accept(app.move_to(self.target))
                self.deadline = self.clock() + 120
                self.state, self.message = "positioning", f"Positioning above {entry.path.name}"
                return
            position = app.virtual_position
            if position is None or any(abs(getattr(position, a) - getattr(self.target, a)) > .025 for a in "xyz"):
                raise ValueError("Queue did not reach the verified entry point")
            if sha256(entry.path.read_bytes()).hexdigest() != entry.digest:
                raise ValueError("Queued file changed")
            program = app.load_program(entry.path)
            if program.source_sha256 != entry.digest:
                raise ValueError("Loaded program hash differs from the queue")
            authorization = app.authorize_job_start(review_acknowledged=True, physical_preflight_confirmed=True)
            self._accept(authorization)
            self._accept(app.start_authorized_job(authorization.token))
            self.state, self.message = "running", f"Running queued job {self.index + 1} of {len(self.entries)}"
        except (OSError, RuntimeError, ValueError) as exc:
            self.state, self.message = "failed", f"Queue stopped: {exc}"
