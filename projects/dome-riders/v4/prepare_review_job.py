"""Post the checked V4 candidate and group operations by installed cutter."""

import argparse
from dataclasses import astuple
from hashlib import sha256
import json
from pathlib import Path

from ttc3018_control.application.job_service import JobService
from ttc3018_control.cam.freecad import export, preview_program, _motion, _validate_link_clearance
from ttc3018_control.gcode import parse_gcode, validate_nonnegative_work_xy, validate_rapid_xy_clearance
from ttc3018_control.job_analysis import analyze_program


HERE = Path(__file__).resolve().parent
PREVIEW = HERE / "preview-c"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--freecad-python", type=Path, required=True)
    args = parser.parse_args()
    report = (PREVIEW / "preview-report.json").read_bytes()
    plan = json.loads((PREVIEW / "plan.json").read_text())
    native = json.loads((PREVIEW / "freecad-paths.json").read_text())
    posted = export(PREVIEW, HERE / "posted-review", args.freecad_python,
                    sha256(report).hexdigest(), review_only=True)
    result = HERE / "pine-job"
    result.mkdir(exist_ok=False)
    outputs = []
    for name, indices, tool in (
        ("dome-riders-v4-vbit.nc", range(4), "30-degree V-bit, 0.1 mm tip, 3.175 mm shank"),
        ("dome-riders-v4-flat-bit.nc", range(4, 6), "3.175 mm flat bit"),
    ):
        lines = ["(V4 REVIEW CANDIDATE - MACHINING APPROVAL PENDING)"]
        expected_commands = []
        for number, index in enumerate(indices):
            program = parse_gcode(posted[index].read_text())
            assert program.commands[-2:] == ("M5", "M2")
            commands = list(program.commands[:-2])
            if number:
                commands = [line for line in commands if not line.startswith("M3")]
            lines.extend(commands)
            expected_commands.extend([["G0", {"Z": 3}], *native["stages"][index]["commands"],
                                      ["G0", {"Z": 3}]])
        lines.extend(["M5", "M2"])
        source = "\n".join(lines) + "\n"
        actual = parse_gcode(source)
        expected = preview_program(expected_commands)
        validate_nonnegative_work_xy(actual)
        _validate_link_clearance(actual, plan)
        JobService._motion_commands_without_terminal_stop(actual.commands)
        left, right = _motion(actual), _motion(expected)
        assert len(left) == len(right)
        for a, b in zip(left, right):
            assert a[2] == b[2]
            assert a[3] == b[3] or (a[3] is not None and b[3] is not None and abs(a[3] - b[3]) < .0001)
            assert all(abs(x - y) < .0001 for x, y in zip(astuple(a[0]) + astuple(a[1]),
                                                        astuple(b[0]) + astuple(b[1])))
        path = result / name
        path.write_bytes(source.encode("ascii"))
        summary = {"filename": name, "programSha256": sha256(source.encode("ascii")).hexdigest(),
                   "releaseStatus": "Review candidate. Machining approval pending.",
                   "tool": {"type": tool},
                   "geometry": {"stock": {"width": 152.4, "height": 203.2, "thickness": 3.25},
                                "origin": plan["setup"]["work_zero"]},
                   "pending_review": plan["unconfirmed"],
                   "preview_report_sha256": sha256(report).hexdigest(),
                   "operations": [plan["stages"][i]["name"] for i in indices],
                   "motion": analyze_program(actual), "preview_motion_match": True}
        summary["motion"]["spindleCommand"] = 1000
        path.with_suffix(".report.json").write_text(json.dumps(summary, indent=2))
        outputs.append(summary)
        print(name, len(actual.commands), "commands", actual.bounds, flush=True)
    (result / "job-summary.json").write_text(json.dumps(outputs, indent=2))


if __name__ == "__main__":
    main()
