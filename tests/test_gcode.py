from pathlib import Path
import math

import pytest

from ttc3018_control.gcode import GCodeError, Point, parse_gcode, validate_nonnegative_work_xy, validate_rapid_xy_clearance


def test_parses_metric_absolute_program_and_bounds() -> None:
    program = parse_gcode("G21 G90\nG0 X1 Y2 Z3\nG1 X11 Y7 Z-0.5 F100\nM5", Path("job.nc"))
    assert program.commands == ("G21 G90", "G0 X1 Y2 Z3", "G1 X11 Y7 Z-0.5 F100", "M5")
    assert program.bounds.minimum == Point(0, 0, -0.5)
    assert program.bounds.maximum == Point(11, 7, 3)
    assert len(program.segments) == 2


def test_relative_motion_updates_bounds() -> None:
    program = parse_gcode("G21 G91\nG1 X5 Y-2\nG1 X3 Y4")
    assert program.bounds.minimum == Point(0, -2, 0)
    assert program.bounds.maximum == Point(8, 2, 0)


def test_estimate_uses_modal_cutting_feed_and_rapid_assumption() -> None:
    program = parse_gcode("G21 G90\nG0 X30\nG1 X60 F60\nG1 Y60")

    assert program.segments[0].feed is None
    assert program.segments[1].feed == 60
    assert program.segments[2].feed == 60
    assert program.estimated_seconds == pytest.approx(30 / 3000 * 60 + 30 / 60 * 60 + 60 / 60 * 60)


def test_estimate_includes_dwell_and_cutting_fallback() -> None:
    program = parse_gcode("G21 G90\nG1 X60\nG4 P2\nG1 Y60")

    assert program.estimated_seconds == pytest.approx(60 / 300 * 60 + 2 + 60 / 300 * 60)
    assert program.nominal_seconds_by_command == pytest.approx((0, 0, 12, 14, 26))


def test_arc_estimate_is_finite_and_positive() -> None:
    program = parse_gcode("G21 G90\nG1 X1 F60\nG3 X-1 Y0 I-1 J0")

    assert program.estimated_seconds > 0
    assert math.isfinite(program.estimated_seconds)


def test_ij_arc_includes_extrema() -> None:
    program = parse_gcode("G21 G90\nG0 X1 Y0\nG3 X-1 Y0 I-1 J0")
    assert program.bounds.maximum.y == pytest.approx(1, abs=0.01)
    assert program.bounds.minimum.x == pytest.approx(-1, abs=0.01)


def test_work_xy_gate_rejects_negative_arc_extrema_even_when_endpoints_are_safe() -> None:
    program = parse_gcode("G21 G90\nG0 X2 Y0\nG3 X2 Y0 I-1 J0")

    with pytest.raises(GCodeError, match="negative work [XY]"):
        validate_nonnegative_work_xy(program)


def test_work_xy_gate_allows_negative_cutting_z() -> None:
    program = parse_gcode("G21 G90\nG0 X1 Y1 Z1\nG1 X2 Y2 Z-3 F100")

    validate_nonnegative_work_xy(program)


def test_work_xy_gate_rejects_negative_linear_coordinate() -> None:
    program = parse_gcode("G21 G90\nG0 X1 Y1\nG1 X-0.01 Y1 F100")

    with pytest.raises(GCodeError, match="negative work X"):
        validate_nonnegative_work_xy(program)


def test_rapid_xy_clearance_rejects_travel_below_safe_z() -> None:
    program = parse_gcode("G21 G90\nG0 X1 Y1 Z3\nG1 Z-1 F100\nG0 X2 Y2")

    with pytest.raises(GCodeError, match="rapid XY travel below safe Z"):
        validate_rapid_xy_clearance(program, 3)


def test_rapid_xy_clearance_allows_cutting_and_rapid_z_only_motion() -> None:
    program = parse_gcode("G21 G90\nG0 Z3\nG0 X1 Y1\nG1 Z-1 F100\nG0 Z3\nG0 X2 Y2")

    validate_rapid_xy_clearance(program, 3)


@pytest.mark.parametrize(
    ("text", "message"),
    [
        ("G20\nG1 X1", "inch mode"),
        ("$H", "system commands"),
        ("G38.2 Z-5", "unsafe motion"),
        ("M6 T2\nG1 X1", "tool changes"),
        ("G2 X1 Y1 R1", "I/J"),
    ],
)
def test_rejects_unsafe_or_unsupported_programs(text: str, message: str) -> None:
    with pytest.raises(GCodeError, match=message):
        parse_gcode(text)
