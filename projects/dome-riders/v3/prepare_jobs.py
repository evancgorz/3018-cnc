"""Post the approved V3 paths and verify the two grouped tool jobs offline."""

import argparse
from copy import deepcopy
from dataclasses import astuple
from hashlib import sha256
import json
from pathlib import Path
import shutil

from ttc3018_control.application.controller import ApplicationController
from ttc3018_control.application.job_service import JobService
from ttc3018_control.cam.freecad import export, preview_program, _motion, _validate_link_clearance
from ttc3018_control.gcode import parse_gcode, validate_nonnegative_work_xy
from ttc3018_control.job_analysis import analyze_program
import tempfile


HERE = Path(__file__).resolve().parent


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--freecad-python", type=Path, required=True)
    parser.add_argument("--approved-preview-sha256", required=True)
    args = parser.parse_args()
    preview = HERE / "preview-c"
    original_report = (preview / "preview-report.json").read_bytes()
    assert sha256(original_report).hexdigest() == args.approved_preview_sha256
    plan = json.loads((preview / "plan.json").read_bytes())
    report = json.loads(original_report)
    native = json.loads((preview / "freecad-paths.json").read_bytes())
    for key, name in [("plan_sha256", "plan.json"), ("native_paths_sha256", "freecad-paths.json"),
                      ("preview_sha256", "cutter-sweep.svg")]:
        assert report[key] == sha256((preview / name).read_bytes()).hexdigest()
    assert not any(item["checks_failed"] for item in report["stages"])
    assert plan["unconfirmed"] == ["Approve exact V3 native-path preview before posting",
                                   "Verify current stock, flatness and tool Z at setup"]
    preflight = ["Verify current stock, flatness and tool Z at setup",
                 "Confirm the complete design fits the clamped clear area",
                 "Complete Pine physical preflight before starting each tool job"]
    # Only approval bookkeeping changes. Physical setup is retained as a start
    # prerequisite, not represented as a measurement performed during posting.
    approved = deepcopy(plan)
    approved["unconfirmed"] = []
    restored = deepcopy(approved)
    restored["unconfirmed"] = plan["unconfirmed"]
    assert restored == plan
    snapshot = HERE / "approved-preview"
    snapshot.mkdir(exist_ok=True)
    for name in ["freecad-paths.json", "cutter-sweep.svg"]:
        if (snapshot / name).exists():
            assert sha256((preview / name).read_bytes()).hexdigest() == sha256((snapshot / name).read_bytes()).hexdigest()
        else:
            shutil.copyfile(preview / name, snapshot / name)
    approved_bytes = json.dumps(approved, indent=2).encode()
    if (snapshot / "plan.json").exists():
        assert (snapshot / "plan.json").read_bytes() == approved_bytes
    else:
        (snapshot / "plan.json").write_bytes(approved_bytes)
    receipt = {"approved_preview_report_sha256": args.approved_preview_sha256,
               "approval": "Operator explicitly approved corrected preview-c in this chat on 2026-11-07",
               "metadata_only_change": "Resolve preview approval; move physical setup checks to mandatory preflight",
               "physical_setup_verified": False, "physical_preflight_required": preflight}
    checked = deepcopy(report)
    checked["plan_sha256"] = sha256(approved_bytes).hexdigest()
    checked["approval_record"] = receipt
    (snapshot / "preview-report.json").write_text(json.dumps(checked, indent=2), encoding="utf-8")
    (snapshot / "approval.json").write_text(json.dumps(receipt, indent=2), encoding="utf-8")
    posted = export(snapshot, HERE / "posted-stages", args.freecad_python,
                    sha256((snapshot / "preview-report.json").read_bytes()).hexdigest())
    output = HERE / "pine-job"
    output.mkdir(exist_ok=False)
    summaries = []
    for name, indices, tool in [
        ("01-dome-riders-v3-vbit.nc", range(4), "30-degree V-bit, 0.1 mm tip, 3.175 mm shank"),
        ("02-dome-riders-v3-flat-bit.nc", range(4, 9), "3.175 mm flat bit"),
    ]:
        lines = ["(DOME RIDERS V3 - APPROVED DESIGN - COMPLETE PINE PHYSICAL PREFLIGHT)"]
        expected_commands = []
        for number, index in enumerate(indices):
            program = parse_gcode(posted[index].read_text(encoding="ascii"))
            assert program.commands[-2:] == ("M5", "M2")
            commands = list(program.commands[:-2])
            if number:
                commands = [command for command in commands if not command.startswith("M3")]
            lines.extend(commands)
            expected_commands.extend([["G0", {"Z": plan["preview_clearance_mm"]}],
                                      *native["stages"][index]["commands"],
                                      ["G0", {"Z": plan["preview_clearance_mm"]}]])
        lines.extend(["M5", "M2"])
        raw = ("\n".join(lines) + "\n").encode("ascii")
        actual = parse_gcode(raw.decode("ascii"))
        expected = preview_program(expected_commands)
        validate_nonnegative_work_xy(actual)
        _validate_link_clearance(actual, plan)
        JobService._motion_commands_without_terminal_stop(actual.commands)
        assert all(len("".join(command.split())) <= 79 for command in actual.commands)
        left, right = _motion(actual), _motion(expected)
        assert len(left) == len(right)
        for a, b in zip(left, right, strict=True):
            assert a[2] == b[2]
            assert a[3] == b[3] or (a[3] is not None and b[3] is not None and abs(a[3]-b[3]) <= .0001)
            assert all(abs(x-y) <= .0001 for x, y in zip(astuple(a[0])+astuple(a[1]), astuple(b[0])+astuple(b[1])))
        assert sum(command.startswith("M3") for command in actual.commands) == 1
        path = output / name
        path.write_bytes(raw)
        summary = {"filename": name, "programSha256": sha256(raw).hexdigest(),
                   "releaseStatus": "Approved design. Complete Pine physical preflight.",
                   "tool": {"type": tool}, "geometry": {"stock": dict(zip(["width", "height", "thickness"], plan["stock_mm"])),
                                                          "origin": plan["setup"]["work_zero"]},
                   "preview_report_sha256": args.approved_preview_sha256,
                   "physical_preflight_required": preflight, "pending_review": [],
                   "operations": [plan["stages"][i]["name"] for i in indices],
                   "motion": analyze_program(actual), "preview_motion_match": True,
                   "bounds": {"minimum": astuple(actual.bounds.minimum), "maximum": astuple(actual.bounds.maximum)},
                   "completion_parking": "Updated Pine backend parks Z first then XY at configured machine home; manual relaunch required"}
        path.with_suffix(".report.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
        with tempfile.TemporaryDirectory(prefix="pine-v3-offline-check-") as isolated:
            app = ApplicationController(Path(isolated))
            app.load_program(path)
            assert app.program.source_sha256 == summary["programSha256"]
            assert app.program_provenance["report_state"] == "matched"
        summaries.append(summary)
        print(f"Validated {name}: {len(actual.commands)} commands; minimum Z {actual.bounds.minimum.z}", flush=True)
    (output / "job-summary.json").write_text(json.dumps(summaries, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()
