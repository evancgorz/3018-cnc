"""Generate independent FreeCAD stages concurrently and bind their review evidence."""

import argparse
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path
import shutil

from ttc3018_control.cam.freecad import preview, preview_program, _svg


HERE = Path(__file__).resolve().parent


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("--freecad-python", type=Path, required=True)
    parser.add_argument("--reuse-flat", type=Path, help="reuse an identical, already checked flat-bit batch")
    args = parser.parse_args()
    plan_bytes = (HERE / "plan.json").read_bytes()
    plan = json.loads(plan_bytes)
    output = args.output.resolve()
    output.mkdir(exist_ok=False)
    groups = {"deep-vbit": [0, 1, 2], "shallow-vbit": [3], "flat-bit": [4, 5, 6, 7, 8]}

    def generate(item):
        name, indices = item
        batch = deepcopy(plan)
        batch["stages"] = [deepcopy(plan["stages"][i]) for i in indices]
        source = output / f"{name}.json"
        source.write_text(json.dumps(batch), encoding="utf-8")
        if name == "flat-bit" and args.reuse_flat is not None:
            previous = args.reuse_flat.resolve()
            checked = json.loads((previous / "plan.json").read_text())
            assert checked["stages"] == batch["stages"]
            assert checked["stock_mm"] == batch["stock_mm"]
            assert checked["preview_clearance_mm"] == batch["preview_clearance_mm"]
            shutil.copytree(previous, output / name)
            report = json.loads((output / name / "preview-report.json").read_text())
            assert not any(stage["checks_failed"] for stage in report["stages"])
            print("Reused checked flat-bit paths", flush=True)
            return name, report
        print(f"Generating {name}", flush=True)
        report = preview(source, output / name, args.freecad_python)
        print(f"Checked {name}", flush=True)
        return name, report

    with ThreadPoolExecutor(max_workers=3) as pool:
        reports = dict(pool.map(generate, groups.items()))
    paths = [None] * len(plan["stages"])
    findings = [None] * len(paths)
    version = None
    evidence = {}
    for name, indices in groups.items():
        folder = output / name
        raw = (folder / "freecad-paths.json").read_bytes()
        native = json.loads(raw)
        batch_plan = json.loads((folder / "plan.json").read_text())
        if version is None:
            version = native["freecad_version"]
        assert version == native["freecad_version"]
        assert reports[name]["native_paths_sha256"] == sha256(raw).hexdigest()
        assert reports[name]["plan_sha256"] == sha256((folder / "plan.json").read_bytes()).hexdigest()
        for local, index in enumerate(indices):
            assert batch_plan["stages"][local] == plan["stages"][index]
            assert native["stages"][local]["name"] == plan["stages"][index]["name"]
            paths[index] = native["stages"][local]
            findings[index] = reports[name]["stages"][local]
            shutil.copyfile(folder / f"{local+1:02d}-geometry.step", output / f"{index+1:02d}-geometry.step")
        evidence[name] = {"one_based_stages": [i + 1 for i in indices],
                          "native_sha256": sha256(raw).hexdigest(),
                          "report_sha256": sha256((folder / "preview-report.json").read_bytes()).hexdigest()}
    assert all(paths) and all(findings)
    native_bytes = json.dumps({"freecad_version": version, "stages": paths}).encode()
    sweep = _svg(plan, [preview_program(stage["commands"]) for stage in paths]).encode()
    (output / "plan.json").write_bytes(plan_bytes)
    (output / "freecad-paths.json").write_bytes(native_bytes)
    (output / "cutter-sweep.svg").write_bytes(sweep)
    report = {"status": "preview-only", "freecad_version": version,
              "plan_sha256": sha256(plan_bytes).hexdigest(),
              "native_paths_sha256": sha256(native_bytes).hexdigest(),
              "preview_sha256": sha256(sweep).hexdigest(),
              "stock_mm": plan["stock_mm"], "stages": findings}
    (output / "preview-report.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    (output / "assembly-evidence.json").write_text(json.dumps(evidence, indent=2), encoding="utf-8")
    for stage in findings:
        print(stage["stage"], stage["checks_failed"], flush=True)
    if any(stage["checks_failed"] for stage in findings):
        raise SystemExit("The preview has failed checks and cannot be released")


if __name__ == "__main__":
    main()
