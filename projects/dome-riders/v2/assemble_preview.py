"""Reuse unchanged validated stages and assemble the final V2 review."""

from hashlib import sha256
import json
from pathlib import Path
import shutil

from ttc3018_control.cam.freecad import inspect_preview


HERE = Path(__file__).resolve().parent


def main():
    plan = json.loads((HERE / "plan.json").read_text())
    base = HERE / "machining-preview"
    refined = HERE / "refinement2-preview"
    scoring = HERE / "scoring-preview"
    base_plan = json.loads((base / "plan.json").read_text())
    refined_plan = json.loads((refined / "plan.json").read_text())
    original = json.loads((base / "freecad-paths.json").read_text())
    replacement = json.loads((refined / "freecad-paths.json").read_text())
    score_plan = json.loads((scoring / "plan.json").read_text())
    score_paths = json.loads((scoring / "freecad-paths.json").read_text())
    score_report = json.loads((scoring / "preview-report.json").read_text())
    original_report = json.loads((base / "preview-report.json").read_text())
    new_report = json.loads((refined / "preview-report.json").read_text())
    assert not any(s["checks_failed"] for s in new_report["stages"][1:])
    assert not score_report["stages"][0]["checks_failed"]
    assert original["freecad_version"] == replacement["freecad_version"]
    assert original["freecad_version"] == score_paths["freecad_version"]
    mapping = {2: 1, 7: 2, 8: 3}
    final = HERE / "final-preview"
    final.mkdir(exist_ok=False)
    for index, stage in enumerate(plan["stages"]):
        if index == 0:
            assert stage == score_plan["stages"][0]
            original["stages"][0] = score_paths["stages"][0]
            geometry = scoring / "01-geometry.step"
        elif index in mapping:
            source_index = mapping[index]
            assert stage == refined_plan["stages"][source_index]
            original["stages"][index] = replacement["stages"][source_index]
            geometry = refined / f"{source_index + 1:02d}-geometry.step"
        else:
            old_stage = dict(base_plan["stages"][index])
            old_stage["spindle_rpm"] = stage["spindle_rpm"]
            assert old_stage == stage
            assert not original_report["stages"][index]["checks_failed"]
            geometry = base / f"{index + 1:02d}-geometry.step"
        shutil.copyfile(geometry, final / f"{index + 1:02d}-geometry.step")
    (final / "plan.json").write_text(json.dumps(plan, indent=2))
    (final / "freecad-paths.json").write_text(json.dumps(original))
    report = inspect_preview(final)
    (final / "assembly-evidence.json").write_text(json.dumps({
        "base_native_sha256": sha256((base / "freecad-paths.json").read_bytes()).hexdigest(),
        "refined_native_sha256": sha256((refined / "freecad-paths.json").read_bytes()).hexdigest(),
        "scoring_native_sha256": sha256((scoring / "freecad-paths.json").read_bytes()).hexdigest(),
        "replaced_one_based_stages": [1, *[i + 1 for i in mapping]],
        "unchanged_stages_checked_against_original_plan": True,
    }, indent=2))
    for stage in report["stages"]:
        print(stage["stage"], stage["checks_failed"], flush=True)
    assert not any(stage["checks_failed"] for stage in report["stages"])


if __name__ == "__main__":
    main()
