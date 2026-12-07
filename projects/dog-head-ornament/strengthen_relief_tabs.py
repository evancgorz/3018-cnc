"""Rebuild the cutout only, preserving the approved engraving and hole paths."""

import argparse
from hashlib import sha256
import json
from pathlib import Path
from shutil import copyfile
from tempfile import TemporaryDirectory

from ttc3018_control.cam.freecad import inspect_preview, preview
from trace_level_6 import HERE


SOURCE = HERE / "three-level-relief-detail/cam-preview"
SOURCE_REPORT = "f44efe1a527e2450d6efb85757f79b60c19be215c215d8e4862c4e782ba9fe8e"
OUTPUT = SOURCE.with_name("cam-preview-strong-tabs")


def main(freecad_python):
    if OUTPUT.exists():
        raise FileExistsError(OUTPUT)
    report_bytes = (SOURCE / "preview-report.json").read_bytes()
    plan_bytes = (SOURCE / "plan.json").read_bytes()
    motion_bytes = (SOURCE / "freecad-paths.json").read_bytes()
    assert sha256(report_bytes).hexdigest() == SOURCE_REPORT
    report, plan, native = map(json.loads, (report_bytes, plan_bytes, motion_bytes))
    assert sha256(plan_bytes).hexdigest() == report["plan_sha256"]
    assert sha256(motion_bytes).hexdigest() == report["native_paths_sha256"]
    assert not any(stage["checks_failed"] for stage in report["stages"])

    stock = plan["stock_mm"][2]
    cutout = plan["stages"][-1]
    assert cutout["mode"] == "profile" and len(cutout["tabs"]["points"]) == 4
    cutout["tabs"].update(width_mm=8.0, height_above_final_mm=round(cutout["depth_mm"] - stock + 1.25, 3))
    plan["setup"]["tabs"] = "Four 8.0 mm programmed tabs, 1.25 mm retained stock at the center."
    plan["artwork_checks"]["minimum_tab_core_mm"] = 1.20
    plan["previous_preview_report_sha256"] = SOURCE_REPORT

    with TemporaryDirectory(prefix="pine-relief-tabs-") as temporary:
        temporary = Path(temporary)
        profile_plan = temporary / "profile.json"
        profile_plan.write_text(json.dumps({**plan, "stages": [cutout]}, indent=2), encoding="utf-8")
        generated = temporary / "cutout"
        profile_report = preview(profile_plan, generated, freecad_python)
        assert not profile_report["stages"][0]["checks_failed"], profile_report["stages"][0]["checks_failed"]
        replacement = json.loads((generated / "freecad-paths.json").read_bytes())
        assert replacement["freecad_version"] == native["freecad_version"]
        native["stages"][-1] = replacement["stages"][0]
        OUTPUT.mkdir()
        for index in range(1, 4):
            filename = f"{index:02d}-geometry.step"
            copyfile(SOURCE / filename, OUTPUT / filename)
        copyfile(generated / "01-geometry.step", OUTPUT / "04-geometry.step")
        copyfile(generated / "freecad.log", OUTPUT / "freecad.log")
    (OUTPUT / "plan.json").write_text(json.dumps(plan, indent=2) + "\n", encoding="utf-8")
    (OUTPUT / "freecad-paths.json").write_text(json.dumps(native, allow_nan=False), encoding="utf-8")
    updated = inspect_preview(OUTPUT)
    assert updated["stages"][:3] == report["stages"][:3]
    assert not any(stage["checks_failed"] for stage in updated["stages"])
    print(OUTPUT / "preview-report.json")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--freecad-python", required=True, type=Path)
    main(parser.parse_args().freecad_python)
