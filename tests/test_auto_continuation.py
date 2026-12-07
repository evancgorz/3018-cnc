import json
from pathlib import Path
from types import SimpleNamespace as NS

import pytest

from ttc3018_control.backend.auto_continuation import AutomaticContinuation, continuation
from ttc3018_control.gcode import parse_gcode
from ttc3018_control.grbl import Position
from ttc3018_control.work_zero_settings import SavedWorkZero


def program(tmp_path):
    text = 'G21 G17 G90 G94 G54\nG0 Z3\nM3 S1000\nG4 P2\n'
    for i in range(8):
        text += f'G0 Z3\nG0 X{i+10} Y10\nG0 Z0.2\nG1 Z-0.6 F120\n'
        text += ''.join(f'G1 X{i+10} Y{10+j/10} F675\n' for j in range(20))
    text += 'G0 Z3\nM5\nM2\n'
    path = tmp_path / 'source.nc'
    path.write_text(text, newline='\n')
    return parse_gcode(text, path)


def app_for(p):
    app = NS(program=p, machine_id='machine', work_zero_confirmed=True, reference_trusted=True,
             _saved_work_zero=SavedWorkZero(1, 2, 3), job_state='running',
             job=NS(streamer=NS(error='', acknowledged_count=140),
                    timing_checkpoint=lambda: (925.0, 1.25, 2200.0),
                    restore_continuation_timing=lambda *_args: None),
             status=NS(state='Idle', spindle=0), status_fresh=True,
             state=NS(work_position=Position(0, 0, 0), active_operation=''),
             work_offset=Position(1, 2, 3))
    app.return_to_work_zero = lambda: NS(accepted=True)
    app.load_program = lambda path: setattr(app, 'program', parse_gcode(Path(path).read_text(), path))
    app.authorize_job_start = lambda **kwargs: NS(accepted=True, token='one-use')
    app.start_authorized_job = lambda token: NS(accepted=True)
    return app


def test_boundary_is_before_uncertain_queue_and_suffix_exact(tmp_path):
    p = program(tmp_path)
    text, index, preamble = continuation(p, 140)
    output = parse_gcode(text)
    assert index < 140 - 32
    assert output.commands[preamble:] == p.commands[index:]
    assert output.commands[-2:] == ('M5', 'M2')


@pytest.mark.parametrize('accepted', [0, 2, 8, 20, 32])
def test_early_failure_restarts_at_first_verified_entry_without_skipping_cuts(tmp_path, accepted):
    p = program(tmp_path)
    text, index, preamble = continuation(p, accepted)
    assert index == 4
    assert parse_gcode(text).commands[preamble:] == p.commands[index:]


def test_grouped_freecad_identical_setup_headers_preserve_resume_indices(tmp_path):
    original = program(tmp_path)
    commands = list(original.commands)
    commands.insert(120, 'G21 G90 G17 G94 G54')
    grouped = parse_gcode('\n'.join(commands)+'\n')
    text, index, preamble = continuation(grouped, 180)
    assert parse_gcode(text).commands[preamble:] == grouped.commands[index:]
    assert index < 180-32


def test_usb_jobs_can_arm_automatic_continuation(tmp_path):
    app = app_for(program(tmp_path))
    app.connection_service = NS(usb_job_mode=True)
    auto = AutomaticContinuation(tmp_path)
    auto.enable(app)
    assert auto.snapshot()['enabled']


def test_preparation_expiring_status_waits_and_reuses_verified_suffix(tmp_path, monkeypatch):
    import ttc3018_control.backend.auto_continuation as module
    app = app_for(program(tmp_path))
    auto = AutomaticContinuation(tmp_path)
    auto.enable(app)
    original = module.continuation
    calls = []
    def slow_prepare(*args):
        calls.append(True)
        result = original(*args)
        app.status_fresh = False
        return result
    monkeypatch.setattr(module, 'continuation', slow_prepare)
    moves = []
    app.return_to_work_zero = lambda: moves.append(True) or NS(accepted=True)
    app.job_state = 'failed'
    app.job.streamer.error = 'controller produced no responses'
    runtime = NS(application=app, safety_input_blocks_motion=False,
                 _job_watchdog_recovery=NS(snapshot=lambda: {'state':'recovered'}))
    auto.poll(runtime)
    assert auto.policy is not None and auto.state == 'armed' and moves == []
    app.status_fresh = True
    app.status = NS(state='Idle', spindle=0)
    auto.poll(runtime)
    assert auto.state == 'returning' and len(calls) == 1 and moves == [True]


def test_loading_continuation_waits_for_status_without_loading_or_counting_twice(tmp_path):
    app = app_for(program(tmp_path))
    auto = AutomaticContinuation(tmp_path)
    auto.enable(app)
    app.job_state = 'failed'
    app.job.streamer.error = 'connection lost'
    runtime = NS(application=app, safety_input_blocks_motion=False,
                 _job_watchdog_recovery=NS(snapshot=lambda: {'state':'recovered'}))
    auto.poll(runtime)
    original = app.load_program
    loads = []
    timing_restores = []
    app.job.restore_continuation_timing = lambda *args: timing_restores.append(args)
    def slow_load(path):
        loads.append(path)
        original(path)
        app.status_fresh = False
    app.load_program = slow_load
    app.status = NS(state='Idle', spindle=0)
    auto.poll(runtime)
    assert auto.state == 'returning' and auto.policy['attempts'] == 1
    assert not timing_restores
    assert json.loads(auto.path.read_text())['timing_checkpoint'] == [925.0, 1.25, 2200.0]
    app.status_fresh = True
    app.status = NS(state='Idle', spindle=0)
    auto.poll(runtime)
    assert auto.state == 'armed' and auto.policy['attempts'] == 1 and len(loads) == 1
    assert timing_restores == [((925.0, 1.25, 2200.0), 4)]


def test_freecad_arcs_replay_after_full_xy_entry_and_duplicate_rapids():
    text = 'G21 G90 G17 G94 G54\nG0 Z3\nM3 S1000\n'
    text += ('G0 Z3\nG0 X10 Y10\nG0 X10 Y10\nG0 Z0.5\n'
             'G1 X10 Y10 Z-0.2 F60\nG3 X12 Y10 I1 J0 F300\n'
             'G3 X10 Y10 I-1 J0 F300\n') * 12
    p = parse_gcode(text + 'G0 Z3\nM5\nM2\n')
    suffix, index, preamble = continuation(p, 72)
    replay = parse_gcode(suffix)
    assert index == 38
    assert replay.commands[preamble:] == p.commands[index:]
    assert any(line.startswith('G3 ') for line in replay.commands)


@pytest.mark.parametrize('extra', ['G91', 'G20', 'G2 X10 Y10 I1 J0', 'M3 S2000', 'G92 X0'])
def test_rejects_non_replayable_modes_and_spindle_changes(tmp_path, extra):
    p = program(tmp_path)
    with pytest.raises(ValueError):
        p = parse_gcode('\n'.join(p.commands[:-2]) + '\n' + extra + '\nM5\nM2\n')
        continuation(p, 140)


def test_recovered_home_waits_for_new_idle_zero_before_start(tmp_path):
    app = app_for(program(tmp_path))
    auto = AutomaticContinuation(tmp_path, lambda: 10)
    runtime = NS(application=app, safety_input_blocks_motion=False,
                 _job_watchdog_recovery=NS(snapshot=lambda: {'state': 'recovered'}))
    auto.enable(app)
    app.job_state = 'failed'
    app.job.streamer.error = 'controller produced no responses for 3.0 seconds'
    auto.poll(runtime)
    assert auto.state == 'returning'
    auto.poll(runtime)
    assert auto.state == 'returning'  # old status must not complete a return
    app.status = NS(state='Idle', spindle=0)
    app.state.work_position = Position(0, 0, 1)
    auto.poll(runtime)
    assert auto.state == 'returning'
    app.state.work_position = Position(0, 0, 0)
    auto.poll(runtime)
    assert auto.state == 'armed'
    assert auto.policy['attempts'] == 1
    assert app.program.path.parent.name == 'automatic-continuations'
    assert auto.policy['original_sha256'] != auto.policy['current_sha256']


@pytest.mark.parametrize('change', ['abort', 'safety', 'zero', 'source', 'tool'])
def test_operator_change_or_hazard_cancels_policy(tmp_path, change):
    app = app_for(program(tmp_path))
    auto = AutomaticContinuation(tmp_path)
    runtime = NS(application=app, safety_input_blocks_motion=False)
    auto.enable(app)
    if change == 'abort': app.job_state = 'aborted'
    if change == 'safety': runtime.safety_input_blocks_motion = True
    if change == 'zero': app._saved_work_zero = SavedWorkZero(2, 2, 3)
    if change == 'source': app.program = None
    if change == 'tool': app.machine_definition = 'different tool configuration'
    auto.poll(runtime)
    assert auto.policy is None


def test_policy_requires_explicit_reenable_after_backend_restart(tmp_path):
    auto = AutomaticContinuation(tmp_path)
    auto.enable(app_for(program(tmp_path)))
    restored = AutomaticContinuation(tmp_path)
    assert not restored.snapshot()['enabled']
    assert restored.snapshot()['restart_requires_reenable']


def test_default_arms_new_run_and_operator_preference_survives_restart(tmp_path):
    app = app_for(program(tmp_path))
    auto = AutomaticContinuation(tmp_path)
    assert auto.snapshot()['enabled_by_default']
    auto.arm_started_job(app)
    assert auto.snapshot()['enabled']
    auto.set_default(False)
    restored = AutomaticContinuation(tmp_path)
    restored.arm_started_job(app)
    assert not restored.snapshot()['enabled_by_default']
    assert not restored.snapshot()['enabled']
    restored.set_default(True)
    restored = AutomaticContinuation(tmp_path)
    assert restored.snapshot()['enabled_by_default']
    assert not restored.snapshot()['enabled']
    restored.arm_started_job(app)
    assert restored.snapshot()['enabled']


def test_real_controller_state_is_used_for_return_completion(tmp_path, monkeypatch):
    from ttc3018_control.application.controller import ApplicationController
    app = ApplicationController(tmp_path)
    app.load_program(program(tmp_path).path)
    app._saved_work_zero = SavedWorkZero(1, 2, 3)
    from ttc3018_control.grbl import GrblStatus
    app.session.status = GrblStatus(state='Idle', machine_position=Position(1, 2, 3), spindle=0)
    app.session.work_offset = Position(1, 2, 3)
    app.session.confirm_work_zero_axes('XYZ')
    monkeypatch.setattr(ApplicationController, 'reference_trusted', property(lambda self: True))
    monkeypatch.setattr(ApplicationController, 'connected', property(lambda self: True))
    monkeypatch.setattr(ApplicationController, 'status_fresh', property(lambda self: True))
    app.status = GrblStatus(state='Idle', machine_position=Position(1, 2, 3), spindle=0)
    auto = AutomaticContinuation(tmp_path)
    auto.enable(app)
    auto.state = 'returning'
    auto.deadline = auto.clock() + 100
    monkeypatch.setattr(auto, '_start', lambda runtime: setattr(auto, 'state', 'started'))
    auto.poll(NS(application=app, safety_input_blocks_motion=False))
    assert auto.state == 'started'


def test_repeated_loss_preserves_root_mapping_without_attempt_limit(tmp_path):
    original = program(tmp_path)
    app = app_for(original)
    auto = AutomaticContinuation(tmp_path)
    runtime = NS(application=app, safety_input_blocks_motion=False,
                 _job_watchdog_recovery=NS(snapshot=lambda: {'state': 'recovered'}))
    auto.enable(app)
    app.job_state = 'failed'
    app.job.streamer.error = 'connection lost'
    for attempt in range(5):
        auto.poll(runtime)
        assert auto.state == 'returning'
        app.status = NS(state='Idle', spindle=0)
        auto.poll(runtime)
        assert auto.policy['attempts'] == attempt + 1
        mapped = auto.policy['source_offset']
        preamble = auto.policy['preamble_commands']
        assert app.program.commands[preamble:] == original.commands[mapped:]
        app.job.streamer.acknowledged_count = 60
    assert auto.policy['attempts'] == 5


def test_return_timeout_cancels_without_start(tmp_path):
    app = app_for(program(tmp_path))
    auto = AutomaticContinuation(tmp_path, lambda: 1000)
    auto.enable(app)
    auto.state = 'returning'
    auto.deadline = 999
    auto.poll(NS(application=app, safety_input_blocks_motion=False))
    assert auto.policy is None
    assert '120 seconds' in auto.message


@pytest.mark.parametrize("connected", [False, True])
def test_second_connection_loss_during_return_retries_same_checkpoint(tmp_path, connected):
    app = app_for(program(tmp_path))
    now = [10]
    recovery = NS(state='recovered')
    recovery.snapshot = lambda: {'state': recovery.state}

    def reconnect(application, reason, *, auto_home):
        assert application is app and auto_home
        assert 'return to work zero' in reason
        recovery.state = 'reconnecting'

    recovery.start = reconnect
    runtime = NS(application=app, safety_input_blocks_motion=False, _job_watchdog_recovery=recovery)
    auto = AutomaticContinuation(tmp_path, lambda: now[0])
    auto.enable(app)
    app.job_state = 'failed'
    app.job.streamer.error = 'connection lost'
    auto.poll(runtime)
    assert auto.state == 'returning'
    checkpoint = auto.pending
    app.connected, app.status_fresh = connected, False
    now[0] += 5
    auto.poll(runtime)
    assert recovery.state == 'reconnecting'
    assert auto.state == 'armed'
    assert auto.policy['attempts'] == 0
    recovery.state = 'recovered'
    app.connected = app.status_fresh = True
    app.status = NS(state='Idle', spindle=0)
    auto.poll(runtime)
    assert auto.state == 'returning'
    assert auto.pending == checkpoint
