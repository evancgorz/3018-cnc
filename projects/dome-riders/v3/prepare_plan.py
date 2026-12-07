"""Convert approved V3 artwork into an offline, boundary-controlled CAM plan."""

import base64
from copy import deepcopy
from hashlib import sha256
import importlib.util
from io import BytesIO
import json
import math
from pathlib import Path
import re
import subprocess
import tempfile

import numpy as np
from PIL import Image
from shapely.geometry import Point, Polygon, box
from shapely.ops import unary_union


HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
spec = importlib.util.spec_from_file_location("dome_geometry", HERE.parent / "prepare-freecad-plan.py")
geometry = importlib.util.module_from_spec(spec)
spec.loader.exec_module(geometry)


def shape(regions):
    return unary_union([Polygon(item["outer"], item["holes"]) for item in regions])


def raster():
    page = '''<!doctype html><meta charset="utf-8"><pre id="art"></pre><pre id="plane"></pre>
<script>async function render(){
const canvas=document.createElement('canvas');canvas.width=canvas.height=1200;
const ctx=canvas.getContext('2d');
for(const [id,src,inset,size] of [['art','v3.svg',0,1200],['plane','layers/04-aircraft-refined.svg',100,1000]]){
const image=new Image();image.src=src;await image.decode();ctx.clearRect(0,0,1200,1200);
ctx.drawImage(image,inset,inset,size,size);document.getElementById(id).textContent=canvas.toDataURL('image/png');}
}render().catch(error=>document.body.dataset.error=String(error));</script>'''
    path = HERE / "raster.html"
    path.write_text(page, encoding="utf-8")
    with tempfile.TemporaryDirectory(prefix="dome-v3-browser-") as profile:
        result = subprocess.run([
            "C:/Program Files/Google/Chrome/Application/chrome.exe", "--headless", "--disable-gpu",
            "--no-sandbox", "--allow-file-access-from-files", f"--user-data-dir={profile}",
            "--virtual-time-budget=5000", "--dump-dom", path.as_uri(),
        ], capture_output=True, text=True, check=True, timeout=90,
            creationflags=subprocess.CREATE_NO_WINDOW)
    masks = []
    for name in ("art", "plane"):
        match = re.search(rf'<pre id="{name}">data:image/png;base64,([^<]+)</pre>', result.stdout)
        if match is None:
            raise ValueError(f"Missing {name} raster")
        image = np.array(Image.open(BytesIO(base64.b64decode(match[1]))).convert("RGBA"))
        image = np.pad(image, ((50, 50), (50, 50), (0, 0)))
        masks.append(geometry.geometry((image[:, :, 3] > 127) & (image[:, :, :3].max(axis=2) < 128)))
    return masks


def reachable(region, radius, tolerance):
    return region.buffer(-radius).buffer(radius).intersection(region).simplify(tolerance, preserve_topology=True)


def vbit_regions(target):
    """Split complex faces without changing their union or the visible boundaries."""
    pieces = []
    polygons = [target] if target.geom_type == "Polygon" else list(target.geoms)
    for polygon in polygons:
        vertices = len(polygon.exterior.coords) + sum(len(ring.coords) for ring in polygon.interiors)
        if vertices <= 900:
            pieces.append(polygon)
            continue
        x0, y0, x1, y1 = polygon.bounds
        for x in np.arange(math.floor(x0 / 12) * 12, x1, 12):
            for y in np.arange(math.floor(y0 / 12) * 12, y1, 12):
                clipped = polygon.intersection(box(x-.3, y-.3, x+12.3, y+12.3))
                if clipped.area > .003:
                    pieces.extend([clipped] if clipped.geom_type == "Polygon" else
                                  [part for part in clipped.geoms if part.geom_type == "Polygon"])
    combined = unary_union(pieces)
    assert target.symmetric_difference(combined).area < .0001
    return [item for piece in pieces for item in geometry.rings(piece)]


def main():
    settings = json.loads((HERE / "draft-settings.json").read_text(encoding="utf-8"))
    previous = json.loads((ROOT / "artifacts/dome-riders/freecad-work-zero-300-60/plan.json").read_text())
    geometry.X += previous["setup"]["layout_offset_xy_mm"][0]
    geometry.Y += previous["setup"]["layout_offset_xy_mm"][1]
    artwork, aircraft = map(geometry.work, raster())
    center = geometry.work(Point(65, 65))
    outline = shape(previous["stages"][-1]["regions"])
    inner = center.buffer(settings["outer_ring_inner_radius_mm"], quad_segs=256)
    outer = center.buffer(settings["outer_ring_outer_radius_mm"], quad_segs=256)
    ring = outer.difference(inner).simplify(.005)
    # Replace the sampled ring with its dimensioned circle and preserve the full-height rim.
    artwork = artwork.intersection(inner).union(ring).intersection(outline)
    aircraft = aircraft.intersection(artwork)
    interior = artwork.intersection(inner)
    allowed_bulk = interior.buffer(-settings["proposed_flat_bit_setback_mm"])
    # Leave 0.05 mm for CAM fitting tolerance while preserving the approved minimum setback.
    planned_bulk = interior.buffer(-settings["proposed_flat_bit_setback_mm"] - .05)
    flat = reachable(planned_bulk, geometry.FLAT / 2 + .03, .02).intersection(planned_bulk)
    flat = flat.difference(aircraft.buffer(.35)).intersection(allowed_bulk)
    detail = interior.difference(flat.buffer(-settings["proposed_internal_blend_overlap_mm"]))
    plane_main = reachable(aircraft, .225, .025)
    other_main = reachable(detail.difference(aircraft), .225, .025)
    main = plane_main.union(other_main)
    fine = reachable(detail, .15, .02).difference(main.buffer(-.32))
    fine = reachable(fine, .145, .015)
    vbit, endmill, hole, profile = deepcopy(previous["stages"])
    vbit.update(depth_mm=.60, stepdown_mm=.25, planning_diameter_mm=.44,
                pocket={"pattern": "Offset", "stepover_percent": 50,
                        "min_travel": True, "keep_tool_down": True})

    def stage(template, name, region, **changes):
        value = deepcopy(template)
        value.update(name=name, regions=geometry.rings(region), **changes)
        return value

    hole["depth_mm"] = settings["through_depth_mm"]
    profile["depth_mm"] = settings["through_depth_mm"]
    profile["tabs"]["height_above_final_mm"] = (settings["through_depth_mm"]
        - settings["stock_mm"][2] + settings["remaining_tab_thickness_mm"])
    rough_profile = deepcopy(profile)
    rough_profile.update(name="Tabbed cutout roughing", profile_allowance_mm=.06)
    finish_profile = deepcopy(profile)
    finish_profile.update(name="Tabbed cutout finishing", profile_allowance_mm=.02,
                          stepdown_mm=settings["through_depth_mm"])
    plan = deepcopy(previous)
    plan["stages"] = [
        stage(vbit, "Continuous external ring, retained full-height rim", ring, planning_diameter_mm=.46),
        stage(vbit, "V-bit airplane at 0.60 mm", plane_main),
        stage(vbit, "V-bit visible boundaries and fine artwork at 0.60 mm", other_main),
        stage(vbit, "V-bit shallow detail at 0.30 mm", fine, depth_mm=.30, planning_diameter_mm=.28),
        stage(endmill, "Bulk clearing with 0.10 mm finishing allowance", flat.buffer(-.10), depth_mm=.60),
        stage(endmill, "Bulk finishing inside protected boundaries", flat, depth_mm=.60, stepdown_mm=.60),
        hole, rough_profile, finish_profile,
    ]
    for item in plan["stages"]:
        item["spindle_rpm"] = 1000
        if item["mode"] == "v-pocket" and item["name"] != "Continuous external ring, retained full-height rim":
            item["regions"] = vbit_regions(shape(item["regions"]))
    plan["unconfirmed"] = ["Approve exact V3 native-path preview before posting",
                           "Verify current stock, flatness and tool Z at setup"]
    plan["source_sha256"] = {p.name: sha256(p.read_bytes()).hexdigest() for p in sorted((HERE / "layers").glob("*.svg"))}
    plan["approved_artwork_sha256"] = sha256((HERE / "v3.svg").read_bytes()).hexdigest()
    plan["v3_geometry"] = {
        "center_xy_mm": [center.x, center.y], "artwork_area_mm2": artwork.area,
        "full_height_rim_inner_radius_mm": 48.5, "nominal_outer_radius_mm": 50,
        "flat_bit_setback_target_mm": .35,
        "flat_target_outside_setback_mm2": flat.difference(interior.buffer(-.35)).area,
        "flat_target_airplane_overlap_mm2": flat.intersection(aircraft).area,
        "main_depth_unreachable_mm2": detail.difference(main).area,
        "unreachable_at_both_depths_mm2": detail.difference(main.union(fine)).area,
    }
    (HERE / "plan.json").write_text(json.dumps(plan, indent=2), encoding="utf-8")
    (HERE / "protected-geometry.json").write_text(json.dumps({
        "artwork": geometry.rings(artwork), "aircraft": geometry.rings(aircraft),
        "flat_allowed": geometry.rings(interior.buffer(-.35)),
        "protected_outer_rim": geometry.rings(outline.difference(outer)),
        "outer_ring": geometry.rings(ring),
    }), encoding="utf-8")
    print(json.dumps(plan["v3_geometry"], indent=2))


if __name__ == "__main__":
    main()
