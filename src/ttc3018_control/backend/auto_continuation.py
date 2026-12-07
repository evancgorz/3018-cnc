"""Opt-in, conservative replay of simple absolute metric milling programs."""
from __future__ import annotations

from dataclasses import asdict, is_dataclass
import hashlib
import json
import math
from pathlib import Path
import re
import time
import uuid

from ..gcode import parse_gcode, validate_rapid_xy_clearance


def continuation(program, accepted: int, overlap: int = 32):
    """Return a self-contained suffix at a retract before the uncertain queue.

    Accept explicit absolute metric linear moves and XY arcs. Accepted lines
    are not executed positions, so rewind before the uncertain planner tail.
    """
    commands = program.commands
    if not commands or set(commands[0].split()) != {'G21', 'G17', 'G90', 'G94', 'G54'}:
        raise ValueError('Explicit metric absolute G54 preamble required')
    if commands[-2:] != ('M5', 'M2'):
        raise ValueError('Automatic continuation requires terminal M5/M2')
    spindle = next((c for c in commands[:8] if re.fullmatch(r'M3 S\d+(?:\.\d+)?', c)), None)
    if spindle is None or float(spindle.split('S')[1]) <= 0:
        raise ValueError('Explicit spindle setting required')
    spindle_index = commands.index(spindle)
    number = r'[-+]?\d+(?:\.\d+)?'
    linear = re.compile(rf'G[01](?: [XYZF]{number})+')
    arc = re.compile(rf'G[23](?: [XYZIJRF]{number})+')
    retract = re.compile(rf'G0 Z({number})')
    before_spindle = commands[1:spindle_index]
    if not before_spindle or any(not retract.fullmatch(c) for c in before_spindle):
        raise ValueError('Explicit full retract required before spindle start')
    safe_z = float(before_spindle[0].split('Z')[1])
    for index, command in enumerate(commands[spindle_index + 1:-2], spindle_index + 1):
        # Grouped FreeCAD stages repeat the same complete setup declaration.
        # Reasserting these exact modes is idempotent; other modal changes and
        # side effects remain prohibited, and source indices remain unchanged.
        words = command.split()
        if len(words) == 5 and set(words) == {'G21', 'G17', 'G90', 'G94', 'G54'}:
            continue
        if index == spindle_index + 1 and re.fullmatch(rf'G4 P{number}', command):
            continue
        if not (linear.fullmatch(command) or arc.fullmatch(command)):
            raise ValueError('Automatic continuation cannot replay modal changes or side effects')

    def coordinates(command):
        return {key: float(value) for key, value in re.findall(rf'([XYZF])({number})', command)}

    limit = max(0, accepted - max(32, overlap))
    # An early loss may leave no entry before the uncertain queue. Rewinding
    # to the verified entry before the very first cut replays the whole job;
    # it cannot skip any material removal, and still requires explicit XY.
    first_cut = next((i for i in range(spindle_index + 1, len(commands) - 2)
                      if commands[i].startswith(('G1 ', 'G2 ', 'G3 '))), spindle_index + 1)
    limit = max(limit, first_cut)
    candidates = []
    for index in range(spindle_index + 1, min(limit, len(commands) - 3)):
        match = retract.fullmatch(commands[index])
        if not match or float(match[1]) < safe_z:
            continue
        position = {'Z': float(match[1])}
        entry = index + 1
        while commands[entry].startswith('G0 '):
            move = coordinates(commands[entry])
            if any(axis in move for axis in 'XY') and (
                not all(axis in position or axis in move for axis in 'XY')
                or min(position['Z'], move.get('Z', position['Z'])) < safe_z
            ):
                break
            position.update(move)
            entry += 1
        plunge = coordinates(commands[entry])
        if (commands[entry].startswith('G1 ') and all(axis in position for axis in 'XY')
                and position['Z'] > 0 > plunge.get('Z', 0) and plunge.get('F', 0) > 0
                and all(plunge.get(axis, position[axis]) == position[axis] for axis in 'XY')):
            candidates.append(index)
    if not candidates:
        raise ValueError('No verified retract boundary before bookmark')
    index = candidates[-1]
    text = '\n'.join(('G21 G17 G90 G94 G54', before_spindle[0], spindle, 'G4 P2', *commands[index:])) + '\n'
    result = parse_gcode(text)
    validate_rapid_xy_clearance(result, safe_z)
    return text, index, 4


class AutomaticContinuation:
    """One explicitly enabled job chain; never enables itself on startup."""
    def __init__(self, root, clock=time.monotonic):
        self.root = Path(root)
        self.clock = clock
        self.path = self.root / 'config' / 'automatic-continuation.json'
        self.preference_path = self.path.with_name('automatic-continuation-preference.json')
        try:
            self.enabled_by_default = json.loads(self.preference_path.read_text(encoding='utf-8'))["enabled"] is True
        except FileNotFoundError:
            self.enabled_by_default = True
        except (ValueError, OSError, KeyError, TypeError):
            self.enabled_by_default = False
        self.policy = None
        self.state = 'disabled'
        self.message = 'Automatic continuation disabled'
        self.before_return = None
        self.deadline = 0.0
        self.return_last_fresh = 0.0
        self._prepared_for = None
        self._waiting_for_fresh_status = False
        self._start_loaded = False

    def snapshot(self):
        return {'state': self.state, 'message': self.message, 'enabled': self.policy is not None,
                'enabled_by_default': self.enabled_by_default,
                'attempts': self.policy.get('attempts', 0) if self.policy else 0,
                'restart_requires_reenable': self.path.exists() and self.policy is None}

    def set_default(self, enabled: bool):
        self.preference_path.parent.mkdir(parents=True, exist_ok=True)
        temporary = self.preference_path.with_suffix('.tmp')
        temporary.write_text(json.dumps({"enabled": enabled}), encoding='utf-8')
        temporary.replace(self.preference_path)
        self.enabled_by_default = enabled
        if not enabled:
            self.disable()

    def arm_started_job(self, app):
        if not self.enabled_by_default or self.policy is not None:
            return
        try:
            self.enable(app)
        except (ValueError, RuntimeError, OSError) as exc:
            self.disable()
            self.state, self.message = 'unavailable', f'Automatic continuation unavailable: {exc}'

    def _save(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        temporary = self.path.with_suffix('.tmp')
        temporary.write_text(json.dumps(self.policy or {}, indent=2), encoding='utf-8')
        temporary.replace(self.path)

    @staticmethod
    def tool_context(app):
        definition = getattr(app, 'machine_definition', None)
        return json.dumps(asdict(definition) if is_dataclass(definition) else str(definition),
                          sort_keys=True, default=str)

    def disable(self, reason='Automatic continuation disabled by operator'):
        if self.policy is None:
            return
        self.policy = None
        self.state, self.message = 'disabled', reason
        self._save()

    def enable(self, app):
        self._prepared_for = None
        self._waiting_for_fresh_status = False
        self._start_loaded = False
        program = app.program
        if program is None or not app.work_zero_confirmed or not app.reference_trusted:
            raise ValueError('Load a program and establish work zero before enabling automatic continuation')
        saved = getattr(app, '_saved_work_zero', None)
        if saved is None or set(saved.confirmed_axes) != set('XYZ'):
            raise ValueError('Confirmed saved XYZ work zero required')
        # Validate dialect and existence of restart entries without moving.
        continuation(program, len(program.commands))
        path = Path(program.path)
        if not path.is_file() or hashlib.sha256(path.read_bytes()).hexdigest() != program.source_sha256:
            raise ValueError('Automatic continuation requires an unchanged saved source file')
        self.policy = {'machine_id': app.machine_id, 'current_sha256': program.source_sha256,
                       'original_sha256': program.source_sha256, 'original_path': str(path),
                       'source_offset': 0, 'preamble_commands': 0, 'attempts': 0,
                       'chain_id': uuid.uuid4().hex,
                       'tool_context': self.tool_context(app),
                       'saved_zero': [saved.x, saved.y, saved.z]}
        self.state, self.message = 'armed', 'Automatic continuation enabled for this job and saved work zero'
        self._save()

    def poll(self, runtime):
        if self.policy is None:
            return
        app = runtime.application
        p = self.policy
        state = str(getattr(app, 'job_state', ''))
        program = app.program
        if state in ('aborted', 'paused', 'complete'):
            self.disable(f'Automatic continuation canceled: job {state}')
            return
        saved = getattr(app, '_saved_work_zero', None)
        zero = [saved.x, saved.y, saved.z] if saved else None
        if (app.machine_id != p['machine_id'] or zero != p['saved_zero']
                or saved is None or set(saved.confirmed_axes) != set('XYZ')
                or self.tool_context(app) != p['tool_context']
                or program is None or program.source_sha256 != p['current_sha256']):
            self.disable('Automatic continuation canceled: machine, source or saved zero changed')
            return
        if runtime.safety_input_blocks_motion:
            self.disable('Automatic continuation canceled by independent safety input')
            return
        if self.state == 'returning':
            if app.status_fresh:
                self.return_last_fresh = self.clock()
            if not getattr(app, 'connected', True) or self.clock() - self.return_last_fresh >= 5:
                reason = 'Controller connection lost during the return to work zero'
                self.state, self.message = 'armed', reason + '; reconnecting before retry'
                runtime._job_watchdog_recovery.start(app, reason, auto_home=True)
                return
            if self.clock() > self.deadline and not self._start_loaded:
                self.disable('Work-zero return did not complete within 120 seconds')
                return
            status = app.status
            view = app.state
            work = view.work_position
            offset = app.work_offset
            if (status is None or status is self.before_return or not app.status_fresh or status.state != 'Idle'
                    or status.spindle != 0 or not app.reference_trusted or not app.work_zero_confirmed
                    or getattr(view, 'active_operation', '') or work is None or offset is None
                    or bool(getattr(app, 'motion_busy', False)) or int(getattr(app, 'manual_pending_acks', 0)) != 0
                    or any(abs(getattr(offset, axis) - p['saved_zero'][i]) > .001 for i, axis in enumerate('xyz'))
                    or any(abs(getattr(work, axis)) > .01 for axis in 'xyz')):
                return
            try:
                self._start(runtime)
            except (ValueError, RuntimeError, OSError) as exc:
                self.disable(f'Automatic continuation stopped: {exc}')
            return
        if (state != 'failed' and not (state == 'idle' and self._start_loaded)) or self.state != 'armed':
            return
        error = str(getattr(app.job.streamer, 'error', ''))
        if not self._start_loaded and not any(term in error.lower() for term in ('no responses', 'connection', 'controller reset')):
            self.disable('Automatic continuation canceled: failure was not a connection loss')
            return
        if runtime._job_watchdog_recovery.snapshot().get('state') != 'recovered':
            return
        if not app.status_fresh or app.status is None or app.status.state != 'Idle' or app.status.spindle != 0 or not app.reference_trusted:
            return
        try:
            key = (program.source_sha256, int(app.job.streamer.acknowledged_count))
            if not self._start_loaded and self._prepared_for != key:
                self.pending = continuation(program, key[1])
                self._prepared_for = key
                self._prepared_status = app.status
            # Preparing a large suffix can outlast status freshness. Retain
            # the verified suffix and let the normal transport poll obtain a
            # new report before asking the guarded motion service to move.
            if not app.status_fresh:
                self._waiting_for_fresh_status = True
                self.message = 'Continuation prepared; waiting for fresh controller status'
                return
            if self._waiting_for_fresh_status and app.status is self._prepared_status:
                return
            self.before_return = app.status
            outcome = app.return_to_work_zero()
            if not outcome.accepted:
                if not app.status_fresh:
                    self._waiting_for_fresh_status = True
                    self.message = 'Continuation prepared; waiting for fresh controller status'
                    return
                raise ValueError(outcome.message)
            self.state, self.message = 'returning', 'Returning to saved work zero before automatic continuation'
            self.return_last_fresh = self.clock()
            self.deadline = self.return_last_fresh + 120
        except (ValueError, RuntimeError, OSError) as exc:
            self.disable(f'Automatic continuation stopped: {exc}')

    def _start(self, runtime):
        app, p = runtime.application, self.policy
        if runtime.safety_input_blocks_motion:
            raise ValueError('Independent safety input blocks motion')
        text, index, preamble = self.pending
        source = Path(p['original_path'])
        if hashlib.sha256(source.read_bytes()).hexdigest() != p['original_sha256']:
            raise ValueError('Original source file changed')
        if not self._start_loaded:
            p['timing_checkpoint'] = app.job.timing_checkpoint()
            p['source_offset'] += max(0, index - p['preamble_commands'])
            p['preamble_commands'] = preamble
            p['attempts'] += 1
            output = self.root / 'artifacts' / 'automatic-continuations' / f"{p['chain_id']}-{p['attempts']}.nc"
            output.parent.mkdir(parents=True, exist_ok=True)
            with output.open('x', encoding='ascii', newline='\n') as stream:
                stream.write(text)
            app.load_program(output)
            p['current_sha256'] = app.program.source_sha256
            self._start_loaded = True
            self.return_last_fresh = self.clock()
            self._save()
        if not app.status_fresh:
            self.message = 'Continuation loaded; waiting for fresh controller status before start'
            return
        authorization = app.authorize_job_start(review_acknowledged=True, physical_preflight_confirmed=True)
        if not authorization.accepted:
            if not app.status_fresh:
                self.message = 'Continuation loaded; waiting for fresh controller status before start'
                return
            raise ValueError(authorization.message)
        outcome = app.start_authorized_job(authorization.token)
        if not outcome.accepted:
            raise ValueError(outcome.message)
        app.job.restore_continuation_timing(p['timing_checkpoint'], preamble)
        self.state, self.message = 'armed', 'Automatically continued from conservative overlap boundary'
        self._prepared_for = None
        self._start_loaded = False
