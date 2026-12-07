"""Post the approved FreeCAD preview and verify one file per installed bit."""

import argparse
from dataclasses import astuple
from hashlib import sha256
import json
from pathlib import Path
from shutil import copyfile
from tempfile import TemporaryDirectory

from ttc3018_control.application.job_service import JobService
from ttc3018_control.cam.freecad import _motion, _validate_link_clearance, export, preview_program
from ttc3018_control.gcode import parse_gcode, validate_nonnegative_work_xy
from ttc3018_control.job_analysis import analyze_program


HERE = Path(__file__).resolve().parent
PREVIEW = HERE / "cam-preview-b"
APPROVAL = "59b732540db658437130f9cfb0aa0b27eba7b6ca179e195e727e8940f0735fbe"
RELIEF_PREVIEW = HERE / "three-level-relief-detail/cam-preview-strong-tabs"
RELIEF_APPROVAL = "fa0d5dacaecbeaa42fbca60c00113492613cc9de08d0ab5c73eba430f9159a20"
SUPPORTED_PREVIEW = HERE / "level-6-supported/cam-preview"
SUPPORTED_APPROVAL = "00c3a2e9462298c3718fb7507dfd919cabadb0239ce255cb46a34ec7faf622d5"
REFINED_PREVIEW = HERE / "level-6-final-refinement/cam-preview"
REFINED_APPROVAL = "4ec7b1c3b0e556675681791da60def11be58e9aa0a63c755fd1b2c15dd0d01d5"


def digest(data):
    return sha256(data).hexdigest()


def validate(actual, expected, plan):
    validate_nonnegative_work_xy(actual)
    _validate_link_clearance(actual, plan)
    JobService._motion_commands_without_terminal_stop(actual.commands)
    assert actual.commands[-2:] == ("M5", "M2")
    assert sum(line.startswith("M3") for line in actual.commands) == 1
    assert all(len("".join(line.split())) <= 79 for line in actual.commands)
    left, right = _motion(actual), _motion(expected)
    assert len(left) == len(right)
    for (a, b, rapid, feed), (c, d, other_rapid, other_feed) in zip(left, right, strict=True):
        assert rapid == other_rapid
        assert feed == other_feed or (feed is not None and other_feed is not None
                                      and abs(feed - other_feed) <= 0.0001)
        assert all(abs(x - y) <= 0.0001 for x, y in zip(astuple(a) + astuple(b), astuple(c) + astuple(d)))


def main(freecad_python, output, *, relief=False, supported=False, refined=False):
    if output.exists():
        raise FileExistsError(output)
    preview = RELIEF_PREVIEW if relief else PREVIEW
    approval = RELIEF_APPROVAL if relief else APPROVAL
    if supported:
        preview, approval = SUPPORTED_PREVIEW, SUPPORTED_APPROVAL
    if refined:
        preview, approval = REFINED_PREVIEW, REFINED_APPROVAL
    approved = (preview / "preview-report.json").read_bytes()
    assert digest(approved) == approval
    original_plan = (preview / "plan.json").read_bytes()
    report, plan = map(json.loads, (approved, original_plan))
    assert digest(original_plan) == report["plan_sha256"]
    if supported:
        approval_item, finish_item = plan["unconfirmed"]
        assert approval_item == "Approve the exact likeness and tool-aware preview."
        pending = [finish_item]
    else:
        assert plan["unconfirmed"] == ["Approve this exact native-path preview and retained setup before posting"]
        pending = []
    source_hashes = {}
    for file, key in (("freecad-paths.json", "native_paths_sha256"), ("cutter-sweep.svg", "preview_sha256")):
        source_hashes[file] = digest((preview / file).read_bytes())
        assert source_hashes[file] == report[key]
    native = json.loads((preview / "freecad-paths.json").read_bytes())
    modes = [stage["mode"] for stage in plan["stages"]]
    assert modes == ["v-pocket"] * (2 if relief or supported or refined else 1) + ["pocket", "profile"]
    engraving = range(len(modes) - 2)
    cutout = range(len(modes) - 2, len(modes))
    slug = "dog-level6" if supported else "dog-relief" if relief else "dog-ornament"
    if refined:
        slug = "dog-refined"

    # Clear the approved artwork item in a temporary copy. Keep any remaining
    # process check and preserve the original plan and report.
    plan["unconfirmed"] = pending
    cleared_plan = json.dumps(plan, indent=2).encode("utf-8")
    report["plan_sha256"] = digest(cleared_plan)
    export_report = json.dumps(report, indent=2).encode("utf-8")
    jobs = []
    with TemporaryDirectory(prefix="dog-ornament-post-") as folder:
        stage = Path(folder) / "preview"
        stage.mkdir()
        for file in source_hashes:
            copyfile(preview / file, stage / file)
        (stage / "plan.json").write_bytes(cleared_plan)
        (stage / "preview-report.json").write_bytes(export_report)
        posted = export(stage, Path(folder) / "posted", freecad_python,
                        digest(export_report), review_only=bool(pending))
        for name, tool, indices in (
            (f"01-{slug}-v-bit.nc", "30-degree V-bit, 0.1 mm tip", engraving),
            (f"02-{slug}-flat-bit.nc", "3.175 mm flat endmill", cutout),
        ):
            lines, expected_commands = [], []
            for order, index in enumerate(indices):
                operation = parse_gcode(posted[index].read_text(encoding="ascii"))
                section = list(operation.commands[:-2])
                if order:
                    section = [line for line in section if not line.startswith("M3")]
                lines.extend(section)
                safe = ["G0", {"Z": plan["preview_clearance_mm"]}]
                expected_commands.extend([safe, *native["stages"][index]["commands"], safe])
            body = ("\n".join([*lines, "M5", "M2"]) + "\n").encode("ascii")
            actual = parse_gcode(body.decode("ascii"))
            validate(actual, preview_program(expected_commands), plan)
            summary = {
                "filename": name,
                "programSha256": digest(body),
                "releaseStatus": ("Approved design. Review candidate pending same-stock finish check."
                                  if pending else "Approved design. Complete Pine physical preflight."),
                "pending_review": pending,
                "tool": {"type": tool},
                "workOrigin": plan["setup"]["work_zero"],
                "stock_mm": plan["stock_mm"],
                "required_clear_area_xy_mm": plan["setup"]["required_clear_area_xy_mm"],
                "operations": [plan["stages"][i]["name"] for i in indices],
                "preview_report_sha256": approval,
                "posting_report_sha256": digest(export_report),
                "preview_motion_match": True,
                "motion": analyze_program(actual),
            }
            jobs.append((name, body, summary))
    output.mkdir()
    for name, body, summary in jobs:
        path = output / name
        path.write_bytes(body)
        assert digest(path.read_bytes()) == summary["programSha256"]
        path.with_suffix(".report.json").write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
        print(f"Verified {path}: {summary['programSha256']}")
    (output / "job-summary.json").write_text(json.dumps([job[2] for job in jobs], indent=2) + "\n",
                                             encoding="utf-8")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--freecad-python", type=Path, required=True)
    revision = parser.add_mutually_exclusive_group()
    revision.add_argument("--relief", action="store_true", help="post the approved three-level relief with stronger tabs")
    revision.add_argument("--supported", action="store_true", help="post the level-6 portrait with supported highlights")
    revision.add_argument("--refined", action="store_true", help="post the approved deeper field and wider left eye")
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    project = SUPPORTED_PREVIEW.parent if args.supported else RELIEF_PREVIEW.parent if args.relief else HERE
    if args.refined:
        project = REFINED_PREVIEW.parent
    main(args.freecad_python, args.output or project / "pine-job",
         relief=args.relief, supported=args.supported, refined=args.refined)
