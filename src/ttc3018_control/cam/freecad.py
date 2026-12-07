"""Run FreeCAD CAM offline and inspect its native paths before approval."""

from __future__ import annotations

import argparse
from hashlib import sha256
import json
import math
from pathlib import Path
import re
import subprocess

from ..gcode import parse_gcode, validate_nonnegative_work_xy, validate_rapid_xy_clearance
from ..job_analysis import analyze_program
from .pocket_links import inside_link_bounds, optimize_pocket_links, validate_low_link


def _compact_posted_numbers(text: str) -> str:
    """Remove decimal padding without rounding any posted coordinate or feed."""
    return re.sub(r"([XYZIJKRFSP])([+-]?\d+\.\d+)(?![\d.eE])",
                  lambda match: match[1] + match[2].rstrip("0").rstrip("."), text)


def preview_program(commands):
    """Decode native path geometry in memory for Pine's existing parser."""
    lines = ["G21 G90 G17 G94 G54"]
    for name, parameters in commands:
        if name.startswith("("):
            continue
        if name not in {"G0", "G1", "G2", "G3"}:
            raise ValueError(f"Unexpected native FreeCAD path command {name}")
        if name == "G0":
            parameters = {key: value for key, value in parameters.items() if key != "F"}
        if name in {"G2", "G3"} and parameters.get("K") == 0:
            parameters = {key: value for key, value in parameters.items() if key != "K"}
        if not parameters:
            continue
        if any(key not in "XYZIJRF" or len(key) != 1 or not math.isfinite(value)
               for key, value in parameters.items()):
            raise ValueError(f"Unexpected parameters in {name}: {parameters}")
        lines.append(name + " " + " ".join(f"{key}{value:.8f}" for key, value in sorted(parameters.items())))
    return parse_gcode("\n".join(lines))


def _svg(plan, programs):
    width, height, thickness = plan["stock_mm"]
    colors = {"pocket": "#633711", "vcarve": "#96552d", "v-pocket": "#96552d", "profile": "#314e66"}
    lines = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}mm" height="{height}mm" viewBox="0 0 {width} {height}">',
        '<title>FreeCAD CAM tool sweep preview</title>',
        f'<rect width="{width}" height="{height}" fill="#f0d8ae"/>',
    ]
    for stage, program in zip(plan["stages"], programs, strict=True):
        for seg in program.segments:
            if seg.rapid or min(seg.start.z, seg.end.z) >= 0:
                continue
            depth = -min(seg.start.z, seg.end.z)
            diameter = stage["diameter_mm"]
            if stage["mode"] in ("vcarve", "v-pocket"):
                diameter = stage["tip_mm"] + 2 * depth * math.tan(math.radians(stage["angle_deg"] / 2))
            x, y = seg.start.x, height - seg.start.y
            x2, y2 = seg.end.x, height - seg.end.y
            color = "#4899ae" if stage["mode"] == "profile" and depth < thickness else colors[stage["mode"]]
            if x == x2 and y == y2:
                lines.append(f'<circle cx="{x:.4f}" cy="{y:.4f}" r="{diameter/2:.4f}" fill="{color}"/>')
            else:
                lines.append(f'<path d="M{x:.4f} {y:.4f}L{x2:.4f} {y2:.4f}" stroke="{color}" stroke-width="{diameter:.4f}" stroke-linecap="round"/>')
    return "\n".join((*lines, "</svg>"))


def _geometry_evidence(stage, program, stock):
    from collections import defaultdict
    from shapely.geometry import LineString, Point, Polygon, box
    from shapely.ops import unary_union

    max_radii = {}
    for seg in program.segments:
        if seg.rapid or min(seg.start.z, seg.end.z) >= 0:
            continue
        a, b = seg.start, seg.end
        depth = -min(a.z, b.z)
        radius = stage["diameter_mm"] / 2
        if stage["mode"] in ("vcarve", "v-pocket"):
            radius = stage["tip_mm"] / 2 + depth * math.tan(math.radians(stage["angle_deg"] / 2))
        x, y = (a.x, a.y), (b.x, b.y)
        endpoints = tuple(sorted((x, y)))
        max_radii[endpoints] = max(max_radii.get(endpoints, 0), math.ceil(radius * 100) / 100)
    grouped = defaultdict(list)
    for (x, y), radius in max_radii.items():
        cell = (math.floor(x[0] / 4), math.floor(x[1] / 4))
        grouped[radius, cell].append(Point(x) if x == y else LineString([x, y]))
    # Inflate each circle by the chord error of the polygonal buffer.
    sweep = unary_union([unary_union(lines).buffer(radius / math.cos(math.pi / 64), quad_segs=16)
                         for (radius, _cell), lines in grouped.items()])
    target = unary_union([Polygon(item["outer"], item["holes"]) for item in stage["regions"]])
    if not target.is_valid:
        raise ValueError(f"Invalid target region in {stage['name']}")
    evidence = {
        "sweep_outside_stock_mm2": sweep.difference(box(0, 0, *stock[:2])).area,
        "sweep_area_mm2": sweep.area,
        "footprint_note": "Conservative projected sweep. Variable depth and surface finish are not modeled.",
    }
    checks = []
    if evidence["sweep_outside_stock_mm2"] > .001:
        checks.append("Cutter sweep leaves the declared stock frame")
    if stage["mode"] == "profile":
        excess = sweep.intersection(target.buffer(-.04)).area
        evidence["retained_part_overlap_beyond_0_04mm_mm2"] = excess
    else:
        excess = sweep.difference(target.buffer(.04)).area
        evidence["target_overcut_beyond_0_04mm_mm2"] = excess
        evidence["unreached_target_mm2_upper_sweep"] = target.difference(sweep).area
    if excess > .02:
        checks.append("Cutter sweep overlaps protected geometry")
    return evidence, checks


def _validate_plan(plan):
    if not isinstance(plan, dict) or plan.get("schema_version") != 1 or not plan.get("stages"):
        raise ValueError("Expected a v1 FreeCAD plan with one or more stages")
    def positive(value):
        return type(value) in (int, float) and math.isfinite(value) and value > 0

    stock = plan.get("stock_mm")
    if not isinstance(stock, list) or len(stock) != 3 or not all(map(positive, stock)):
        raise ValueError("stock_mm must contain positive width, height, and thickness")
    if not positive(plan.get("preview_clearance_mm")):
        raise ValueError("Declare a positive preview_clearance_mm")
    validate_low_link(plan)
    for stage in plan["stages"]:
        if stage.get("mode") not in ("pocket", "v-pocket", "vcarve", "profile"):
            raise ValueError("Unsupported FreeCAD operation")
        if not stage.get("name") or not stage.get("regions"):
            raise ValueError("Every stage needs a name and geometry")
        for key in ("depth_mm", "stepdown_mm", "diameter_mm", "feed_mm_min", "plunge_mm_min"):
            if not positive(stage.get(key)):
                raise ValueError(f"{stage['name']} needs a positive {key}")
        if "pocket" in stage:
            settings = stage["pocket"]
            if (stage["mode"] not in ("pocket", "v-pocket") or not isinstance(settings, dict)
                    or settings.keys() - {"pattern", "angle_deg", "stepover_percent", "min_travel", "keep_tool_down"}):
                raise ValueError("Pocket settings require a pocket stage and supported keys")
            if settings.get("pattern", "ZigZag") not in ("ZigZag", "Offset", "ZigZagOffset"):
                raise ValueError("Unsupported pocket pattern")
            angle = settings.get("angle_deg", 45)
            stepover = settings.get("stepover_percent", 50)
            if type(angle) not in (int, float) or not math.isfinite(angle) or not -180 <= angle <= 180:
                raise ValueError("Pocket angle must be between -180 and 180 degrees")
            if type(stepover) is not int or not 1 <= stepover <= 100:
                raise ValueError("Pocket stepover must be an integer percent from 1 to 100")
            if any(type(settings[key]) is not bool for key in ("min_travel", "keep_tool_down") if key in settings):
                raise ValueError("Pocket linking settings must be Boolean")
        if stage["mode"] in ("v-pocket", "vcarve"):
            tip, angle = stage.get("tip_mm"), stage.get("angle_deg")
            if type(tip) not in (int, float) or not math.isfinite(tip) or tip < 0 or not positive(angle) or angle >= 180:
                raise ValueError("V-bit operation needs valid tip diameter and included angle")
            width = tip + 2 * stage["depth_mm"] * math.tan(math.radians(angle / 2))
            if stage["mode"] == "v-pocket" and not width <= stage.get("planning_diameter_mm", 0) <= stage["diameter_mm"]:
                raise ValueError("V-pocket planning diameter must contain the full-depth cutter width")


def preview(plan_path: Path, output: Path, freecad_python: Path) -> dict:
    executable = freecad_python.resolve(strict=True)
    plan_bytes = plan_path.read_bytes()
    plan = json.loads(plan_bytes)
    _validate_plan(plan)
    output.mkdir(parents=True, exist_ok=False)
    (output / "plan.json").write_bytes(plan_bytes)
    worker = Path(__file__).with_name("freecad_runner.py")
    result = subprocess.run(
        [str(executable), str(worker), str(output.resolve() / "plan.json"), str(output.resolve())],
        cwd=executable.parent, capture_output=True, text=True, timeout=600,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    )
    (output / "freecad.log").write_text(result.stdout + result.stderr, encoding="utf-8")
    if result.returncode:
        raise ValueError(f"FreeCAD path generation failed. See {output / 'freecad.log'}")
    optimize_preview_links(output)
    return inspect_preview(output)


def optimize_preview_links(output: Path) -> None:
    plan = json.loads((output / "plan.json").read_bytes())
    _validate_plan(plan)
    path = output / "freecad-paths.json"
    native = json.loads(path.read_bytes())
    for stage, record in zip(plan["stages"], native["stages"], strict=True):
        if "link_optimization" in record:
            raise ValueError("Start with native paths that have not already been optimized")
        commands = record["commands"]
        record["commands"], evidence = optimize_pocket_links(commands, stage, plan)
        evidence["original_motion"] = analyze_program(preview_program(commands))
        record["link_optimization"] = evidence
    path.write_text(json.dumps(native, allow_nan=False), encoding="utf-8")


def _validate_link_clearance(program, plan):
    low = plan.get("low_link")
    if low is None:
        validate_rapid_xy_clearance(program, plan["preview_clearance_mm"])
        return
    for segment in program.segments:
        a, b = segment.start, segment.end
        if not segment.rapid or (a.x, a.y) == (b.x, b.y):
            continue
        if min(a.z, b.z) >= plan["preview_clearance_mm"] - .001:
            continue
        if a.z != b.z or a.z < low["z_mm"] or not inside_link_bounds(low, (a.x, a.y), (b.x, b.y)):
            raise ValueError("Rapid XY move below full retract leaves the declared clear link plane")


def inspect_preview(output: Path) -> dict:
    plan_bytes = (output / "plan.json").read_bytes()
    plan = json.loads(plan_bytes)
    validate_low_link(plan)
    path_file = output / "freecad-paths.json"
    raw_paths = path_file.read_bytes()
    paths = json.loads(raw_paths)
    programs = []
    findings = []
    for stage, native in zip(plan["stages"], paths["stages"], strict=True):
        program = preview_program(native["commands"])
        programs.append(program)
        checks = []
        for validate in (
            validate_nonnegative_work_xy,
            lambda program: _validate_link_clearance(program, plan),
        ):
            try:
                validate(program)
            except ValueError as exc:
                checks.append(str(exc))
        if program.bounds.minimum.z < -stage["depth_mm"] - 0.001:
            checks.append("Native CAM cuts below the specified depth")
        if any(getattr(program.bounds.maximum, axis) > limit + .001
               for axis, limit in zip("xy", plan["stock_mm"])):
            checks.append("Native CAM centerline exceeds stock bounds")
        geometry, geometry_checks = _geometry_evidence(stage, program, plan["stock_mm"])
        checks.extend(geometry_checks)
        findings.append({"stage": stage["name"], "checks_failed": checks, "geometry": geometry,
                         "minimum_z_mm": program.bounds.minimum.z, "motion": analyze_program(program)})
        if "link_optimization" in native:
            findings[-1]["link_optimization"] = native["link_optimization"]
    preview_path = output / "cutter-sweep.svg"
    preview_path.write_text(_svg(plan, programs), encoding="utf-8")
    report = {
        "status": "preview-only",
        "freecad_version": paths["freecad_version"],
        "plan_sha256": sha256(plan_bytes).hexdigest(),
        "native_paths_sha256": sha256(raw_paths).hexdigest(),
        "preview_sha256": sha256(preview_path.read_bytes()).hexdigest(),
        "stock_mm": plan["stock_mm"],
        "stages": findings,
    }
    (output / "preview-report.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    return report


def _motion(program):
    return [(seg.start, seg.end, seg.rapid, None if seg.rapid else seg.feed)
            for seg in program.segments if seg.start != seg.end]


def export(preview_dir: Path, output: Path, freecad_python: Path, approval_sha256: str,
           *, review_only: bool = False) -> list[Path]:
    """Post validated native paths with explicit approval or review status."""
    from dataclasses import astuple
    import tempfile

    from ..application.job_service import JobService

    files = ["preview-report.json", "plan.json", "freecad-paths.json", "cutter-sweep.svg"]
    evidence, plan_bytes, path_bytes, sweep = [(preview_dir / name).read_bytes() for name in files]
    if sha256(evidence).hexdigest() != approval_sha256:
        raise ValueError("Approval must name the SHA-256 of the exact preview report")
    report, plan, native = map(json.loads, (evidence, plan_bytes, path_bytes))
    for key, data in (("plan_sha256", plan_bytes), ("native_paths_sha256", path_bytes), ("preview_sha256", sweep)):
        if report.get(key) != sha256(data).hexdigest():
            raise ValueError(f"Preview evidence changed: {key}")
    _validate_plan(plan)
    if any(item["checks_failed"] for item in report["stages"]):
        raise ValueError("Resolve failed preview checks before posting")
    if not review_only and plan.get("unconfirmed") != []:
        raise ValueError("Resolve the unconfirmed setup and failed checks, then create a new preview")
    for stage in plan["stages"]:
        rpm = stage.get("spindle_rpm")
        if type(rpm) is not int or rpm <= 0:
            raise ValueError(f"{stage['name']} needs an explicit confirmed spindle RPM")
    if output.exists():
        raise ValueError("Choose a new output directory")

    executable = freecad_python.resolve(strict=True)
    worker = Path(__file__).with_name("freecad_runner.py")
    result_files = []
    with tempfile.TemporaryDirectory(prefix="pine-freecad-post-") as name:
        work = Path(name)
        (work / "plan.json").write_bytes(plan_bytes)
        (work / "paths.json").write_bytes(path_bytes)
        subprocess.run([str(executable), str(worker), "post", str(work / "plan.json"),
                        str(work / "paths.json"), str(work)],
                       cwd=executable.parent, capture_output=True, text=True, timeout=600, check=True,
                       creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        clearance = plan["preview_clearance_mm"]
        for index, (stage, item) in enumerate(zip(plan["stages"], native["stages"], strict=True), 1):
            raw = _compact_posted_numbers((work / f"{index:02d}.nc").read_text(encoding="ascii")).encode("ascii")
            posted = parse_gcode(raw.decode("ascii"))
            if any(len("".join(line.split())) > 79 for line in posted.commands):
                raise ValueError("Posted line exceeds the GRBL line buffer")
            expected = preview_program([["G0", {"Z": clearance}], *item["commands"],
                                        ["G0", {"Z": clearance}]])
            validate_nonnegative_work_xy(posted)
            _validate_link_clearance(posted, plan)
            if posted.commands[-2:] != ("M5", "M2"):
                raise ValueError("Expected a terminal spindle stop and program end")
            JobService._motion_commands_without_terminal_stop(posted.commands)
            def motion_matches(left, right):
                a, b, rapid, feed = left
                c, d, other_rapid, other_feed = right
                return (rapid == other_rapid and (feed == other_feed or
                        (feed is not None and other_feed is not None and abs(feed - other_feed) <= .0001)) and
                        all(abs(x - y) <= .0001 for x, y in zip(astuple(a) + astuple(b), astuple(c) + astuple(d))))
            expected_moves, posted_moves = _motion(expected), _motion(posted)
            if (len(expected_moves) != len(posted_moves) or
                    not all(motion_matches(a, b) for a, b in zip(expected_moves, posted_moves))):
                raise ValueError(f"GRBL post changed the previewed motion for {stage['name']}")
            result_files.append((raw, {
                "programSha256": sha256(raw).hexdigest(),
                "releaseStatus": ("Review candidate. Machining approval pending."
                                  if review_only else "Approved design. Complete Pine physical preflight."),
                "pending_review": plan.get("unconfirmed", []) if review_only else [],
                "bundle": stage["name"],
                "preview_report_sha256": approval_sha256,
                "tool": {"type": "V-bit" if stage["mode"] in ("vcarve", "v-pocket") else "Flat endmill"},
                "workOrigin": plan.get("setup", {}).get("work_zero", "G54 lower-left stock, stock top Z0"),
                "freecad_version": native["freecad_version"],
                "motion": analyze_program(posted),
            }))
    output.mkdir(parents=True, exist_ok=False)
    paths = []
    for index, (raw, sidecar) in enumerate(result_files, 1):
        folder = output / f"pass-{index:02d}"
        folder.mkdir()
        path = folder / f"{index:02d}.nc"
        path.write_bytes(raw)
        (folder / "report.json").write_text(json.dumps(sidecar, indent=2), encoding="utf-8")
        paths.append(path)
    return paths


def compare_pocket(plan_path: Path, output: Path, freecad_python: Path, stage_number: int) -> dict:
    """Compare one operation without changing the source or releasing a job."""
    from copy import deepcopy
    from shapely.geometry import Polygon
    from shapely.ops import unary_union

    plan = json.loads(plan_path.read_bytes())
    _validate_plan(plan)
    if not 1 <= stage_number <= len(plan["stages"]):
        raise ValueError("Pocket stage number is outside the plan")
    stage = plan["stages"][stage_number - 1]
    if stage["mode"] not in ("pocket", "v-pocket"):
        raise ValueError("Choose a pocket or V-pocket stage")
    variants = {
        "baseline": {},
        "offset": {"pattern": "Offset"},
        **{f"zigzag-{angle}": {"pattern": "ZigZag", "angle_deg": angle} for angle in (0, 45, 90)},
        "min-travel": {"min_travel": True},
        "keep-tool-down": {"keep_tool_down": True},
        "stepover-65": {"stepover_percent": 65},
        "two-depth-passes": {},
        "simplify-0.05-mm": {},
    }
    original_geometry = unary_union([Polygon(r["outer"], r["holes"]) for r in stage["regions"]])
    output.mkdir(parents=True, exist_ok=False)
    results = []
    for name, settings in variants.items():
        candidate = deepcopy(plan)
        candidate["stages"] = [deepcopy(stage)]
        candidate["unconfirmed"] = ["Comparison only; approve the complete job plan before posting"]
        if settings:
            candidate["stages"][0].setdefault("pocket", {}).update(settings)
        trial = candidate["stages"][0]
        changes = {}
        if name == "two-depth-passes":
            trial["stepdown_mm"] = trial["depth_mm"] / 2
            changes["stepdown_mm"] = trial["stepdown_mm"]
        elif name == "simplify-0.05-mm":
            regions = []
            for region in trial["regions"]:
                shape = Polygon(region["outer"], region["holes"]).simplify(.05, preserve_topology=True)
                regions.append({"outer": list(shape.exterior.coords),
                                "holes": [list(ring.coords) for ring in shape.interiors]})
            trial["regions"] = regions
            geometry = unary_union([Polygon(r["outer"], r["holes"]) for r in regions])
            changes["geometry_difference_mm2"] = original_geometry.symmetric_difference(geometry).area
        spec = output / f"{name}.json"
        spec.write_text(json.dumps(candidate, allow_nan=False), encoding="utf-8")
        try:
            result = preview(spec, output / name, freecad_python)["stages"][0]
            results.append({"variant": name, "settings": settings, **changes, **result})
        except (ValueError, subprocess.SubprocessError) as exc:
            results.append({"variant": name, "settings": settings, "checks_failed": [str(exc)]})
    results.sort(key=lambda item: (bool(item["checks_failed"]), item.get("motion", {}).get("feed_based_seconds", math.inf)))
    report = {"stage": stage["name"], "status": "comparison-only", "variants": results}
    (output / "comparison.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    return report


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("plan", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--freecad-python", type=Path, required=True)
    parser.add_argument("--approved-preview-sha256", help="post an explicitly approved preview directory")
    parser.add_argument("--review-only", action="store_true",
                        help="post a validated review candidate without asserting machining approval")
    parser.add_argument("--compare-pocket-stage", type=int, metavar="STAGE",
                        help="compare pocket strategies offline for a one-based stage number")
    args = parser.parse_args(argv)
    if args.review_only and (args.approved_preview_sha256 or args.compare_pocket_stage is not None):
        parser.error("--review-only cannot be combined with approval or pocket comparison")
    try:
        if args.compare_pocket_stage is not None:
            if args.approved_preview_sha256:
                raise ValueError("Pocket comparison creates previews only")
            report = compare_pocket(args.plan, args.output, args.freecad_python, args.compare_pocket_stage)
        elif args.review_only:
            digest = sha256((args.plan / "preview-report.json").read_bytes()).hexdigest()
            report = {"programs": [str(path) for path in export(
                args.plan, args.output, args.freecad_python, digest, review_only=True)]}
        elif args.approved_preview_sha256:
            report = {"programs": [str(path) for path in export(args.plan, args.output, args.freecad_python, args.approved_preview_sha256)]}
        else:
            report = preview(args.plan, args.output, args.freecad_python)
    except (OSError, ValueError, subprocess.SubprocessError) as exc:
        parser.exit(2, f"FreeCAD preview rejected: {exc}\n")
    print(json.dumps(report, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
