"""Check native V3 sweeps against the protected rim and bulk-tool setback."""

import argparse
from hashlib import sha256
import json
import math
from pathlib import Path

from shapely.geometry import LineString, Point, Polygon
from shapely.ops import unary_union

from ttc3018_control.cam.freecad import preview_program


HERE = Path(__file__).resolve().parent


def region(items):
    return unary_union([Polygon(item["outer"], item["holes"]) for item in items])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("preview", type=Path)
    args = parser.parse_args()
    folder = args.preview.resolve()
    plan = json.loads((folder / "plan.json").read_text())
    native = json.loads((folder / "freecad-paths.json").read_text())
    report = json.loads((folder / "preview-report.json").read_text())
    protected = json.loads((HERE / "protected-geometry.json").read_text())
    assert report["plan_sha256"] == sha256((folder / "plan.json").read_bytes()).hexdigest()
    assert report["native_paths_sha256"] == sha256((folder / "freecad-paths.json").read_bytes()).hexdigest()
    assert not any(item["checks_failed"] for item in report["stages"])
    center = plan["v4_geometry"]["center_xy_mm"]
    maximum_engraving_radius = 0.0
    flat_lines = []
    for stage, record in zip(plan["stages"], native["stages"], strict=True):
        if stage["mode"] == "profile" or stage["name"] == "Hanger hole":
            continue
        program = preview_program(record["commands"])
        for segment in program.segments:
            depth = -min(segment.start.z, segment.end.z)
            if segment.rapid or depth <= 0:
                continue
            radius = stage["diameter_mm"] / 2
            if stage["mode"] in ("v-pocket", "vcarve"):
                radius = stage["tip_mm"] / 2 + depth * math.tan(math.radians(stage["angle_deg"] / 2))
            points = [(segment.start.x, segment.start.y), (segment.end.x, segment.end.y)]
            # The norm is convex on each linearized segment. A 0.005 mm allowance
            # covers the parser's arc-chord approximation in this radial check.
            extent = max(math.hypot(x - center[0], y - center[1]) for x, y in points) + radius + .005
            maximum_engraving_radius = max(maximum_engraving_radius, extent)
            if stage["mode"] == "pocket":
                flat_lines.append(Point(points[0]) if points[0] == points[1] else LineString(points))
    flat_sweep = unary_union(flat_lines).buffer(3.175 / 2 + .005, quad_segs=32)
    outside_setback = flat_sweep.difference(region(protected["flat_allowed"])).area
    aircraft_overlap = flat_sweep.intersection(region(protected["aircraft"])).area
    evidence = {
        "maximum_engraving_radius_mm_conservative": maximum_engraving_radius,
        "minimum_full_height_rim_width_mm_conservative": 50 - maximum_engraving_radius,
        "flat_sweep_outside_approved_setback_mm2": outside_setback,
        "flat_sweep_airplane_overlap_mm2": aircraft_overlap,
        "remaining_stock_below_main_recess_mm": plan["stock_mm"][2] - .60,
        "tab_top_z_mm": -plan["stages"][-1]["depth_mm"] + plan["stages"][-1]["tabs"]["height_above_final_mm"],
        "outside_edge_scoring": False,
        "maximum_depths_mm": [item["minimum_z_mm"] for item in report["stages"]],
        "motion_only_seconds": sum(item["motion"]["feed_based_seconds"] for item in report["stages"]),
        "sampling_note": "Flat buffers include 0.005 mm inflation; radial bound includes 0.005 mm arc allowance.",
    }
    (folder / "boundary-evidence.json").write_text(json.dumps(evidence, indent=2))
    print(json.dumps(evidence, indent=2))
    assert maximum_engraving_radius <= 47.46, "An engraving sweep enters the full-height rim"
    assert outside_setback <= .001, "The flat tool crosses the approved setback"
    assert aircraft_overlap <= .001, "The flat tool enters the airplane"
    assert math.isclose(evidence["tab_top_z_mm"], -2.25)


if __name__ == "__main__":
    main()
