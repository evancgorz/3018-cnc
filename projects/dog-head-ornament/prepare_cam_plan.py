"""Build the offline FreeCAD review plan for the approved level 6 head shape."""

from copy import deepcopy
from hashlib import sha256
import json

from shapely.affinity import affine_transform
from shapely.geometry import Point, box

from compare_profiles import shape_head
from trace_level_6 import HERE, trace


def region(polygon):
    def ring(coords):
        return [[round(x, 5), round(y, 5)] for x, y in coords]

    return {"outer": ring(polygon.exterior.coords),
            "holes": [ring(interior.coords) for interior in polygon.interiors]}


def main():
    prior = json.loads((HERE.parent / "dome-riders/v4/plan.json").read_text(encoding="utf-8"))
    profile, hole, portrait = shape_head(trace())
    width, height = profile.bounds[2:]
    stock = prior["stock_mm"]
    clear_x, clear_y = prior["setup"]["required_clear_area_xy_mm"]
    x0, y0 = (clear_x - width) / 2, (clear_y - height) / 2

    def work(geometry):
        return affine_transform(geometry, [1, 0, 0, -1, x0, y0 + height])

    bit, hanger, outline = deepcopy([prior["stages"][2], *prior["stages"][-2:]])
    # Drop the prior job's low rapid approach. Use the 3 mm review clearance.
    bit.pop("rapid_approach_above_stock_mm", None)
    bit.update(name="Level 6 face engraving", regions=[region(work(portrait))])
    hanger.update(name="4.6 mm ribbon hole", regions=[region(work(hole))])
    outline.update(name="Head-shaped profile with four tabs", regions=[region(work(profile))])

    # Place tabs on broad ear/cheek/jaw edges, away from the hanger and tucked ear tip.
    anchors = [(13, 26), (88, 32), (77, 77), (29, 89)]
    cutter_center = profile.buffer(outline["diameter_mm"] / 2 + outline["profile_allowance_mm"]).exterior
    positions = [cutter_center.interpolate(cutter_center.project(Point(x, y))) for x, y in anchors]
    outline["tabs"]["points"] = [[round(p.x, 5), round(p.y, 5)] for p in map(work, positions)]
    reserve = outline["diameter_mm"] + outline["profile_allowance_mm"]
    assert box(0, 0, clear_x, clear_y).covers(work(profile).buffer(reserve))

    plan = {
        "schema_version": 1,
        "stock_mm": stock,
        "preview_clearance_mm": prior["preview_clearance_mm"],
        "source_sha256": sha256((HERE / "level-6-head-profile.svg").read_bytes()).hexdigest(),
        "setup": {
            "work_zero": "XY lower-left corner of the clear cutting area. Z0 at stock top for each tool.",
            "required_clear_area_xy_mm": [clear_x, clear_y],
            "stock_material": "Three-ply hobby plywood, same as Dome Riders V4",
            "profile_dimensions_mm": [round(width, 3), round(height, 3)],
            "tabs": "Four tabs, 1 mm remaining stock. Back the blank with a spoilboard.",
        },
        "unconfirmed": ["Approve this exact native-path preview and retained setup before posting"],
        "stages": [bit, hanger, outline],
    }
    (HERE / "level-6-cam-plan.json").write_text(json.dumps(plan, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
