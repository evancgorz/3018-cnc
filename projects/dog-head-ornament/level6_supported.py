"""Keep the level-6 drawing and shorten the relief around slender highlights."""

import argparse
from hashlib import sha256
from itertools import combinations
import json
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont
from shapely.affinity import affine_transform
from shapely.geometry import Polygon
from shapely.ops import polylabel, unary_union

from bold_durable_draft import polygons
from compare_profiles import shape_head
from prepare_cam_plan import region
from three_level_relief import mask_for, STEP, INSET
from trace_level_6 import HERE, path_data, trace


OUT = HERE / "level-6-supported"
PREVIOUS = HERE / "three-level-relief-detail/cam-preview-strong-tabs/plan.json"
MID, DARK = .10, .22
GLINTS = {8, 16}


def candidate(portrait, support_radius, highlight_growth=None):
    outline = Polygon(portrait.exterior)
    highlights = [Polygon(ring) for ring in portrait.interiors]
    assert len(highlights) == 20
    low = []
    high = []
    for i, highlight in enumerate(highlights):
        highlight = highlight.buffer((highlight_growth or {}).get(i, 0))
        if i in GLINTS:
            # Keep the catchlight where it was in the approved drawing.
            # Give its small platform extra width and lower the shoulder.
            highlight = highlight.buffer(.22)
        low.append(highlight)
        core = highlight.buffer(-support_radius).buffer(support_radius - .003).intersection(highlight)
        if i not in GLINTS:
            high.extend(part for part in polygons(core) if part.area >= 4)
    original_light = unary_union(highlights)
    light = unary_union(low)
    keep = unary_union(high)
    dark = outline.difference(light)
    # Overlap the adjacent deep field so two conservative V-bit sweeps
    # meet at the original boundary without leaving an uncut hairline.
    mid_cut = light.buffer(.38).difference(keep).intersection(outline)
    assert all(shape.is_valid for shape in (keep, dark, mid_cut))
    assert outline.covers(light)
    assert min(a.distance(b) for a, b in combinations(low, 2)) > .4
    assert mid_cut.intersection(keep).area < 1e-8
    assert dark.intersection(keep).area < 1e-8
    assert light.difference(keep.union(mid_cut)).area < 1e-7
    return keep, mid_cut, dark, {
        "support_radius_mm": support_radius,
        "full_height_cores": len(high),
        "lowered_highlight_area_mm2": round(light.difference(keep).area, 2),
        "changed_dark_shape_mm2": round(light.symmetric_difference(original_light).area, 3),
        "dark_shape_preserved_percent": round(100 * (1 - dark.symmetric_difference(portrait).area / portrait.area), 3),
    }


def compare(photo, profile, hole, portrait, mid, dark):
    font_path = Path(r"C:\Windows\Fonts\segoeui.ttf")
    label = ImageFont.truetype(str(font_path), 22)
    info = ImageFont.truetype(str(font_path), 16)
    sheet = Image.new("RGB", (1392, 550), "#f5f1ea")
    draw = ImageDraw.Draw(sheet)
    reference = Image.open(photo).convert("RGB").crop((213, 483, 403, 685))
    reference.thumbnail((415, 424), Image.Resampling.LANCZOS)
    # Enlarge the actual reference crop so the likeness can be inspected
    # beside equally scaled vector silhouettes.
    reference = reference.resize((390, 414), Image.Resampling.LANCZOS)
    sheet.paste(reference, (37, 29))
    wood = profile.difference(hole)
    width, height = profile.bounds[2:]
    size = (round((width + 2 * INSET) / STEP), round((height + 2 * INSET) / STEP))
    for x, layers in ((464, [(portrait, (106, 62, 33))]),
                      (928, [(mid, (208, 163, 111)), (dark, (106, 62, 33))])):
        panel = Image.new("RGB", size, "#f5f1ea")
        panel.paste((242, 213, 170), (0, 0, *size), Image.fromarray(mask_for(wood, size)))
        for shape, color in layers:
            panel.paste(color, (0, 0, *size), Image.fromarray(mask_for(shape, size)))
        panel.thumbnail((432, 430), Image.Resampling.LANCZOS)
        sheet.paste(panel, (x + (464 - panel.width)//2, 17))
    for x, title, note in (
        (232, "Your dog", "Original photo"),
        (696, "Approved level 6", "Original artwork on the head-shaped outline"),
        (1160, "Revised level 6", "Same drawing with lower, supported highlights"),
    ):
        draw.text((x, 474), title, font=label, anchor="mm", fill="#34291f")
        draw.text((x, 508), note, font=info, anchor="mm", fill="#605246")
    sheet.save(OUT / "photo-comparison.png")


def main(photo):
    profile, hole, portrait = shape_head(trace())
    width, height = profile.bounds[2:]
    first = candidate(portrait, .72)
    keep, mid, dark, chosen = candidate(portrait, .92)
    # The two trials use the same original dark silhouette. The wider trial
    # shifts more slender tips to the lower surface while keeping broad cores.
    assert chosen["dark_shape_preserved_percent"] > 99.8
    assert chosen["lowered_highlight_area_mm2"] > first[-1]["lowered_highlight_area_mm2"]
    assert chosen["full_height_cores"] >= 10
    OUT.mkdir(exist_ok=True)
    art = OUT / "geometry.svg"
    surfaces = [profile.difference(hole).difference(mid.union(dark)), mid.difference(dark), dark]
    groups = []
    for name, depth, geometry in zip(("surface", "supported-highlights", "main-field"),
                                     (0, MID, DARK), surfaces, strict=True):
        paths = "".join(f'<path d="{path_data(p)}"/>' for p in polygons(geometry))
        groups.append(f'<g id="{name}" data-depth-mm="{depth}">{paths}</g>')
    art.write_text(f'<svg xmlns="http://www.w3.org/2000/svg" width="{width:.3f}mm" height="{height:.3f}mm" '
                   f'viewBox="0 0 {width:.3f} {height:.3f}" fill="#dfb786" fill-rule="evenodd">\n'
                   + "\n".join(groups) + "\n</svg>\n", encoding="utf-8")
    compare(photo, profile, hole, portrait, mid, dark)

    plan = json.loads(PREVIOUS.read_bytes())
    clear_x, clear_y = plan["setup"]["required_clear_area_xy_mm"]
    x0, y0 = (clear_x - width) / 2, (clear_y + height) / 2

    def to_work(shape):
        return affine_transform(shape, [1, 0, 0, -1, x0, y0])

    for stage, name, depth, size, step, shape in zip(
        plan["stages"][:2], ("Lower fragile highlights", "Original level-6 face"),
        (MID, DARK), (.155, .219), (55, 43), (mid, dark), strict=True,
    ):
        # Simplify the traced outlines conservatively. Retain fit at the
        # smallest original lid and nostril shapes.
        regions = polygons(to_work(shape).simplify(.018, preserve_topology=True))
        stage.update(name=name, depth_mm=depth, stepdown_mm=depth,
                     planning_diameter_mm=size, regions=[region(p) for p in regions if p.area > .035])
        stage["pocket"].update(pattern="Offset", stepover_percent=step)
    plan["source_sha256"] = sha256(art.read_bytes()).hexdigest()
    plan.pop("previous_preview_report_sha256", None)
    plan["artwork_checks"] = {"minimum_tab_core_mm": 1.20, "added_grooves": {}}
    plan["unconfirmed"] = [
        "Approve the exact likeness and tool-aware preview.",
        "Depth and feed remain provisional until the same-stock finish test.",
    ]
    (OUT / "cam-plan.json").write_text(json.dumps(plan, indent=2) + "\n", encoding="utf-8")
    (OUT / "design-review.json").write_text(json.dumps({"trials": [first[-1], chosen]}, indent=2) + "\n",
                                          encoding="utf-8")
    print(json.dumps(chosen))


def check_preview(folder):
    from render_cam_preview import STEP as GRID, retained_tab_cores, surface

    plan = json.loads((folder / "plan.json").read_bytes())
    native = json.loads((folder / "freecad-paths.json").read_bytes())
    previous = json.loads(PREVIOUS.with_name("freecad-paths.json").read_bytes())
    assert [s["commands"] for s in native["stages"][2:]] == [s["commands"] for s in previous["stages"][2:]]
    width, height = plan["setup"]["required_clear_area_xy_mm"]
    x = np.arange(0, width + GRID / 2, GRID)
    y = np.arange(0, height + GRID / 2, GRID)
    removed = surface(plan, native, x, y)
    thickness = plan["stock_mm"][2]
    tab_cores = retained_tab_cores(plan["stages"][-1], removed, thickness, 1.20)
    profile, _, portrait = shape_head(trace())
    part_x, part_y = profile.bounds[2:]
    x0, y0 = (width - part_x) / 2, (height + part_y) / 2

    def cut_at(point):
        return float(removed[round((y0 - point.y) / GRID), round((point.x + x0) / GRID)])

    highlights = {
        1: "right nostril", 4: "near lower lid", 7: "far lower lid",
        8: "near catchlight", 10: "far upper lid", 16: "far catchlight", 17: "left nostril",
    }
    measured = {}
    for index, name in highlights.items():
        point = polylabel(Polygon(portrait.interiors[index]), tolerance=.02)
        depth = cut_at(point)
        assert MID - .02 <= depth <= MID + .005, (name, depth)
        measured[name] = round(depth, 3)
    field_depth = cut_at(polylabel(portrait, tolerance=.05))
    assert abs(field_depth - DARK) <= .015, field_depth
    record = {"sample_spacing_mm": GRID, "highlight_depths_mm": measured,
              "main_field_sample_mm": round(field_depth, 3), "minimum_tab_cores_mm": tab_cores}
    (folder / "support-checks.json").write_text(json.dumps(record, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(record))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--photo", type=Path)
    mode.add_argument("--check-preview", type=Path)
    args = parser.parse_args()
    if args.photo:
        main(args.photo)
    else:
        check_preview(args.check_preview)
