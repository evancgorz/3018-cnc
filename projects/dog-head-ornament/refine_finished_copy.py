"""Review localized eye widening and a small increase in portrait field depth."""

import argparse
from hashlib import sha256
import json

import numpy as np
from PIL import Image
from shapely import contains_xy
from shapely.affinity import affine_transform
from shapely.geometry import Polygon
from shapely.ops import polylabel, unary_union

from bold_durable_draft import polygons
from compare_profiles import render, shape_head
from level6_supported import candidate
from prepare_cam_plan import region
import three_level_relief as relief
from trace_level_6 import HERE, path_data, trace


OUT = HERE / "level-6-final-refinement"
SHALLOW, DEEP = .10, .30
GROWTH = {7: .25, 10: .25, 16: .18}


def artwork(profile, hole, mid, dark):
    return (
        f'<path d="{path_data(profile.difference(hole))}" fill="#f2d5aa" fill-rule="evenodd"/>'
        + "".join(f'<path d="{path_data(p)}" fill="#d0a36f" fill-rule="evenodd"/>'
                  for p in polygons(mid.difference(dark)))
        + "".join(f'<path d="{path_data(p)}" fill="#6a3e21" fill-rule="evenodd"/>'
                  for p in polygons(dark))
    )


def main():
    profile, hole, original = shape_head(trace())
    prior_keep, prior_mid, prior_dark, _ = candidate(original, .92)
    growth = GROWTH
    keep, mid, dark, _ = candidate(original, .92, growth)
    assert dark.symmetric_difference(prior_dark).area < 12
    highlights = [Polygon(r) for r in original.interiors]
    changed = unary_union([highlights[i].buffer(.6) for i in growth])
    assert dark.symmetric_difference(prior_dark).difference(changed).area < 1e-7
    assert keep.symmetric_difference(prior_keep).difference(changed).area < 1e-7
    assert keep.intersection(dark).area < 1e-8
    assert profile.difference(hole).covers(mid.union(dark))
    OUT.mkdir(exist_ok=True)
    width, height = profile.bounds[2:]
    wood = profile.difference(hole)
    surfaces = [wood.difference(mid.union(dark)), mid.difference(dark), dark]
    assert abs(unary_union(surfaces).area - wood.area) < 1e-6
    groups = []
    for name, depth, shape in zip(("surface", "supported-highlights", "main-field"),
                                  (0, SHALLOW, DEEP), surfaces, strict=True):
        paths = "".join(f'<path d="{path_data(p)}"/>' for p in polygons(shape))
        groups.append(f'<g id="{name}" data-depth-mm="{depth}">{paths}</g>')
    (OUT / "geometry.svg").write_text(
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width:.3f}mm" height="{height:.3f}mm" '
        f'viewBox="0 0 {width:.3f} {height:.3f}" fill="#d9b385" fill-rule="evenodd">\n'
        + "\n".join(groups) + "\n</svg>\n", encoding="utf-8")
    svg = OUT / "comparison.svg"
    svg.write_text('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 260 140">'
                   '<rect width="260" height="140" fill="#f5f1ea"/>'
                   f'<g transform="translate(15 13)">{artwork(profile,hole,prior_mid,prior_dark)}</g>'
                   f'<g transform="translate(145 13)">{artwork(profile,hole,mid,dark)}</g></svg>',
                   encoding="utf-8")
    render(svg, ("Previous copy", "Wider left eye · deeper field"))
    relief.SHALLOW, relief.DEEP = SHALLOW, DEEP
    relief.render(width, height, surfaces, OUT, added_detail=False)
    # Detail view is rendered from the revised geometry for a legible review.
    sheet = Image.open(OUT / "comparison.png")
    eye = sheet.crop((int(1560 * 164 / 260), int(840 * 49 / 140),
                      int(1560 * 178 / 260), int(840 * 62 / 140)))
    eye.resize((560, 520), Image.Resampling.LANCZOS).save(OUT / "left-eye-detail.png")
    evidence = {
        "artwork_only": True,
        "overall_mm": [round(width, 3), round(height, 3)],
        "eye_side": "Viewer-left, the smaller eye on the left side of the supplied photograph",
        "eyelid_growth_per_side_mm": .25,
        "catchlight_additional_radius_mm": .18,
        "depths_mm": [0, SHALLOW, DEEP],
        "previous_main_depth_mm": .22,
        "additional_depth_mm": .08,
        "minimum_remaining_plywood_mm": 3.25 - DEEP,
        "changed_xy_area_mm2": round(dark.symmetric_difference(prior_dark).area, 3),
        "color_change_depends_on_actual_veneer_thickness_and_flatness": True,
        "native_cam_review_pending": True,
    }
    (OUT / "design-review.json").write_text(json.dumps(evidence, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(evidence))


def prepare_cam():
    profile, _, original = shape_head(trace())
    _, mid, dark, _ = candidate(original, .92, GROWTH)
    source = HERE / "level-6-supported/cam-preview"
    plan = json.loads((source / "plan.json").read_bytes())
    width, height = profile.bounds[2:]
    clear_x, clear_y = plan["setup"]["required_clear_area_xy_mm"]
    x0, y0 = (clear_x - width) / 2, (clear_y + height) / 2
    for stage, name, shape, depth, stepdown, diameter, stepover in zip(
        plan["stages"][:2],
        ("Supported highlights with wider left eyelids", "Deeper portrait field"),
        (mid, dark), (SHALLOW, DEEP), (.10, .15), (.155, .262), (55, 35),
        strict=True,
    ):
        transformed = affine_transform(shape, [1, 0, 0, -1, x0, y0]).simplify(.018, preserve_topology=True)
        stage.update(name=name, depth_mm=depth, stepdown_mm=stepdown,
                     planning_diameter_mm=diameter,
                     regions=[region(p) for p in polygons(transformed) if p.area > .035])
        stage["pocket"].update(pattern="Offset", stepover_percent=stepover)
    plan["source_sha256"] = sha256((OUT / "geometry.svg").read_bytes()).hexdigest()
    plan["unconfirmed"] = ["Approve this exact native-path preview and retained setup before posting"]
    (OUT / "cam-plan.json").write_text(json.dumps(plan, indent=2) + "\n", encoding="utf-8")


def check_cam():
    from render_cam_preview import STEP, retained_tab_cores, surface
    from ttc3018_control.cam.freecad import preview_program

    folder = OUT / "cam-preview"
    plan_bytes = (folder / "plan.json").read_bytes()
    motion_bytes = (folder / "freecad-paths.json").read_bytes()
    report = json.loads((folder / "preview-report.json").read_bytes())
    assert sha256(plan_bytes).hexdigest() == report["plan_sha256"]
    assert sha256(motion_bytes).hexdigest() == report["native_paths_sha256"]
    assert not any(s["checks_failed"] for s in report["stages"])
    plan, native = json.loads(plan_bytes), json.loads(motion_bytes)
    previous = json.loads((HERE / "level-6-supported/cam-preview/freecad-paths.json").read_bytes())
    assert [s["commands"] for s in native["stages"][2:]] == [s["commands"] for s in previous["stages"][2:]]
    width, height = plan["setup"]["required_clear_area_xy_mm"]
    x = np.arange(0, width + STEP / 2, STEP)
    y = np.arange(0, height + STEP / 2, STEP)
    removed = surface(plan, native, x, y)
    tabs = retained_tab_cores(plan["stages"][-1], removed, plan["stock_mm"][2], 1.20)
    profile, _, original = shape_head(trace())
    keep, mid, dark, _ = candidate(original, .92, GROWTH)
    part_x, part_y = profile.bounds[2:]
    x0, y0 = (width - part_x) / 2, (height + part_y) / 2

    def cut_at(point):
        return float(removed[round((y0 - point.y) / STEP), round((point.x + x0) / STEP)])

    samples = {}
    for index, name in ((7, "left lower lid"), (10, "left upper lid"), (16, "left catchlight")):
        light = Polygon(original.interiors[index]).buffer(GROWTH[index] + (.22 if index == 16 else 0))
        supported = light.difference(keep)
        work = affine_transform(supported, [1, 0, 0, -1, x0, y0])
        left, bottom, right, top = work.bounds
        xi = slice(max(0, int(left / STEP)), int(np.ceil(right / STEP)) + 1)
        yi = slice(max(0, int(bottom / STEP)), int(np.ceil(top / STEP)) + 1)
        xx, yy = np.meshgrid(x[xi], y[yi])
        depths = removed[yi, xi][contains_xy(work, xx, yy)]
        # A highlight includes tapered walls beside its full-height core.
        # Confirm that its lowered portion reaches the intended floor and
        # that the deeper portrait stage does not cut into the highlight.
        assert depths.size and abs(float(depths.max()) - SHALLOW) < .015, (name, depths.max())
        samples[name] = {
            "deepest_sample_mm": round(float(depths.max()), 3),
            "median_depth_mm": round(float(np.median(depths)), 3),
        }
    main_depth = cut_at(polylabel(dark, tolerance=.03))
    assert abs(main_depth - DEEP) < .015
    cuts = preview_program(native["stages"][1]["commands"])
    assert any(abs(segment.end.z + .15) < .001 for segment in cuts.segments)
    evidence = {
        "sampling_mm": STEP, "left_eye_support_depths_mm": samples,
        "main_depth_mm": round(main_depth, 3), "tab_core_retention_mm": tabs,
        "same_flat_bit_paths_as_previous_copy": True,
        "estimated_engraving_minutes": sum(s["motion"]["feed_based_seconds"] for s in report["stages"][:2]) / 60,
        "estimated_flat_bit_minutes": sum(s["motion"]["feed_based_seconds"] for s in report["stages"][2:]) / 60,
        "preview_report_sha256": sha256((folder / "preview-report.json").read_bytes()).hexdigest(),
    }
    (folder / "refinement-checks.json").write_text(json.dumps(evidence, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(evidence))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--prepare-cam", action="store_true")
    mode.add_argument("--check-cam", action="store_true")
    args = parser.parse_args()
    if args.prepare_cam:
        prepare_cam()
    elif args.check_cam:
        check_cam()
    else:
        main()
