import hashlib
import json
from pathlib import Path

import pytest

from ttc3018_control.cam.freecad import export, preview_program
from ttc3018_control.cam.pocket_links import optimize_pocket_links


def test_compact_grbl_arc_fits_buffer_without_rounding_motion():
    from ttc3018_control.cam.freecad import _compact_posted_numbers, _motion
    from ttc3018_control.gcode import parse_gcode

    arc = "G2 X120.24691356 Y120.24691356 Z-0.60000000 I-10.12345678 J-10.12345678 F1000.00000000"
    assert len("".join(arc.split())) > 79
    source = "G21 G90 G17 G94 G54\nG0 Z3\nG0 X140.49382712 Y140.49382712\nG1 Z-0.6 F60\n" + arc + "\n"
    compact = _compact_posted_numbers(source)
    assert all(len("".join(line.split())) <= 79 for line in compact.splitlines())
    assert "X120.24691356" in compact and "I-10.12345678" in compact
    assert _motion(parse_gcode(compact)) == _motion(parse_gcode(source))


def test_native_motion_keeps_cut_feed_and_ignores_rapid_feed_metadata():
    program = preview_program([
        ["(operation)", {}], ["G0", {"Z": 3, "F": 0}], ["G0", {"X": 5}],
        ["G1", {"Z": -.5, "F": 80}], ["G1", {"X": 8, "F": 300}],
    ])
    assert program.segments[-1].feed == 300
    assert program.bounds.minimum.z == -.5


def test_rejects_unexpected_native_machine_command():
    with pytest.raises(ValueError, match="Unexpected"):
        preview_program([["G53", {"Z": 0}]])


@pytest.mark.parametrize("review_only", [False, True])
def test_post_refuses_changed_preview_before_invoking_freecad(tmp_path: Path, review_only):
    (tmp_path / "plan.json").write_text("{}")
    (tmp_path / "freecad-paths.json").write_text("{}")
    (tmp_path / "cutter-sweep.svg").write_text("<svg/>")
    evidence = json.dumps({"preview_sha256": "obsolete"}).encode()
    (tmp_path / "preview-report.json").write_bytes(evidence)
    with pytest.raises(ValueError, match="Preview evidence changed"):
        export(tmp_path, tmp_path / "export", tmp_path / "missing-python",
               hashlib.sha256(evidence).hexdigest(), review_only=review_only)
    assert not (tmp_path / "export").exists()


@pytest.mark.parametrize("review_only", [False, True])
def test_post_refuses_failed_geometry_for_review_and_approved_jobs(tmp_path, review_only):
    plan = {"schema_version": 1, "stock_mm": [10, 10, 3], "preview_clearance_mm": 2,
            "unconfirmed": ["Review pending"], "stages": [{
                "name": "Pocket", "mode": "pocket", "depth_mm": .5, "stepdown_mm": .25,
                "diameter_mm": 1, "feed_mm_min": 100, "plunge_mm_min": 30,
                "regions": [{"outer": [[1, 1], [5, 1], [5, 5], [1, 1]], "holes": []}]}]}
    assets = {"plan.json": json.dumps(plan).encode(), "freecad-paths.json": b"{}",
              "cutter-sweep.svg": b"<svg/>"}
    for name, data in assets.items():
        (tmp_path / name).write_bytes(data)
    evidence = json.dumps({
        "plan_sha256": hashlib.sha256(assets["plan.json"]).hexdigest(),
        "native_paths_sha256": hashlib.sha256(assets["freecad-paths.json"]).hexdigest(),
        "preview_sha256": hashlib.sha256(assets["cutter-sweep.svg"]).hexdigest(),
        "stages": [{"checks_failed": ["Cutter overlaps retained geometry"]}],
    }).encode()
    (tmp_path / "preview-report.json").write_bytes(evidence)
    with pytest.raises(ValueError, match="failed preview checks"):
        export(tmp_path, tmp_path / "export", tmp_path / "missing-python",
               hashlib.sha256(evidence).hexdigest(), review_only=review_only)
    assert not (tmp_path / "export").exists()


@pytest.mark.parametrize(
    ("next_x", "link", "expected"),
    [(2, None, "stay_down"), (5, None, None),
     (5, {"z_mm": .5, "bounds_xy_mm": [0, 0, 6, 6]}, "short_lift"),
     (5, {"z_mm": .5, "bounds_xy_mm": [0, 0, 4, 6]}, None)],
)
def test_pocket_links_require_prior_clearance_or_declared_low_plane(next_x, link, expected):
    commands = [
        ["G0", {"Z": 3}], ["G0", {"X": 1}],
        ["G1", {"Z": -.2, "F": 40}], ["G1", {"X": 3, "F": 250}],
        ["G0", {"Z": 3}], ["G0", {"X": next_x}],
        ["G1", {"Z": -.2, "F": 40}], ["G1", {"Y": 1, "F": 250}],
        ["G0", {"Z": 3}],
    ]
    stage = {"mode": "pocket", "diameter_mm": 1}
    output, counts = optimize_pocket_links(commands, stage, {"preview_clearance_mm": 3, "low_link": link})
    assert sum(counts.values()) == (expected is not None)
    if expected is None:
        assert output == commands
    else:
        assert counts[expected] == 1
        assert output[:4] == commands[:4]
        assert output[-2:] == commands[-2:]
