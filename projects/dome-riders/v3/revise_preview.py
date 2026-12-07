"""Regenerate changed native stages; reuse hash-verified identical stages."""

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
    parser.add_argument("previous", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--freecad-python", type=Path, required=True)
    args = parser.parse_args()
    old = args.previous.resolve()
    output = args.output.resolve()
    plan_bytes = (HERE / "plan.json").read_bytes()
    plan = json.loads(plan_bytes)
    prior = json.loads((old / "plan.json").read_bytes())
    native = json.loads((old / "freecad-paths.json").read_bytes())
    report = json.loads((old / "preview-report.json").read_bytes())
    for key, name in [("plan_sha256", "plan.json"), ("native_paths_sha256", "freecad-paths.json"),
                      ("preview_sha256", "cutter-sweep.svg")]:
        assert report[key] == sha256((old / name).read_bytes()).hexdigest()
    assert not any(stage["checks_failed"] for stage in report["stages"])
    assert plan["stock_mm"] == prior["stock_mm"]
    assert plan["preview_clearance_mm"] == prior["preview_clearance_mm"]
    assert plan.get("low_link") == prior.get("low_link")
    assert len(plan["stages"]) == len(prior["stages"])
    output.mkdir(exist_ok=False)

    def generate(index):
        stage = plan["stages"][index]
        if stage == prior["stages"][index]:
            print(f"Reused identical checked stage {index+1}: {stage['name']}", flush=True)
            return native["stages"][index], report["stages"][index], old / f"{index+1:02d}-geometry.step", {"reused": True}
        batch = deepcopy(plan)
        batch["stages"] = [stage]
        source = output / f"stage-{index+1:02d}.json"
        source.write_text(json.dumps(batch), encoding="utf-8")
        folder = output / f"stage-{index+1:02d}"
        print(f"Generating changed stage {index+1}: {stage['name']}", flush=True)
        checked = preview(source, folder, args.freecad_python)
        data = json.loads((folder / "freecad-paths.json").read_bytes())
        assert data["freecad_version"] == native["freecad_version"]
        assert not checked["stages"][0]["checks_failed"]
        print(f"Checked changed stage {index+1}", flush=True)
        return data["stages"][0], checked["stages"][0], folder / "01-geometry.step", {
            "reused": False, "report_sha256": sha256((folder / "preview-report.json").read_bytes()).hexdigest()}

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(generate, range(len(plan["stages"]))))
    records = [result[0] for result in results]
    findings = [result[1] for result in results]
    for index, result in enumerate(results, 1):
        shutil.copyfile(result[2], output / f"{index:02d}-geometry.step")
    raw = json.dumps({"freecad_version": native["freecad_version"], "stages": records}).encode()
    svg = _svg(plan, [preview_program(record["commands"]) for record in records]).encode()
    (output / "plan.json").write_bytes(plan_bytes)
    (output / "freecad-paths.json").write_bytes(raw)
    (output / "cutter-sweep.svg").write_bytes(svg)
    checked = {"status": "preview-only", "freecad_version": native["freecad_version"],
               "plan_sha256": sha256(plan_bytes).hexdigest(), "native_paths_sha256": sha256(raw).hexdigest(),
               "preview_sha256": sha256(svg).hexdigest(), "stock_mm": plan["stock_mm"], "stages": findings}
    (output / "preview-report.json").write_text(json.dumps(checked, indent=2), encoding="utf-8")
    (output / "assembly-evidence.json").write_text(json.dumps({
        "previous_report_sha256": sha256((old / "preview-report.json").read_bytes()).hexdigest(),
        "stages": [result[3] for result in results]}, indent=2), encoding="utf-8")
    print("Revised native preview assembled; all stage checks pass.", flush=True)


if __name__ == "__main__":
    main()
