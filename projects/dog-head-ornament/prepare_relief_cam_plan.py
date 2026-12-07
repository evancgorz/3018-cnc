"""Map the approved relief to the same fixture and through cuts as level 6."""

from hashlib import sha256
import json

from shapely.affinity import affine_transform
from shapely.ops import unary_union

from bold_durable_draft import polygons
from prepare_cam_plan import region
from three_level_relief import DEEP, SHALLOW, build_surfaces, extra_grooves
from trace_level_6 import HERE


def main():
    plan = json.loads((HERE / "cam-preview-b/plan.json").read_bytes())
    art = HERE / "three-level-relief-detail/geometry.svg"
    (width, height), (_, shallow, detail) = build_surfaces(added_detail=True)
    broad = unary_union([shallow, detail])
    clear_x, clear_y = plan["setup"]["required_clear_area_xy_mm"]
    x0, y0 = (clear_x - width) / 2, (clear_y + height) / 2

    def work(shape):
        return affine_transform(shape, [1, 0, 0, -1, x0, y0])

    base_bit, hole, profile = plan["stages"]
    stages = []
    specifications = (
        ("Main portrait recess", broad, SHALLOW, .25, 42),
        ("Eyes, muzzle and finishing details", detail, DEEP, .41, 25),
    )
    for name, shape, depth, diameter, stepover in specifications:
        simplified = work(shape).simplify(.015, preserve_topology=True)
        assert simplified.is_valid and work(shape).symmetric_difference(simplified).area < 3.0
        stages.append({**base_bit, "name": name, "depth_mm": depth, "planning_diameter_mm": diameter,
                       "regions": [region(part) for part in polygons(simplified)],
                       "pocket": {"pattern": "ZigZag", "stepover_percent": stepover,
                                  "angle_deg": 0, "min_travel": True, "keep_tool_down": True}})

    plan["stages"] = [*stages, hole, profile]
    plan["source_sha256"] = sha256(art.read_bytes()).hexdigest()
    plan["artwork_checks"] = {
        "shallow_floor_region_count": len(polygons(broad)),
        "deep_detail_region_count": len(polygons(detail)),
        "added_grooves": {name: region(work(shape)) for name, shape in extra_grooves().items()},
    }
    (art.parent / "cam-plan.json").write_text(json.dumps(plan, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
