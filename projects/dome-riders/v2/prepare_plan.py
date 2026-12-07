"""Build the approved V2 artwork's offline FreeCAD review plans."""

import base64
from copy import deepcopy
from hashlib import sha256
import importlib.util
from io import BytesIO
import json
from pathlib import Path
import re
import subprocess
import tempfile

import numpy as np
from PIL import Image
from shapely.geometry import Polygon
from shapely.ops import unary_union


HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
BROWSER = Path("C:/Program Files/Google/Chrome/Application/chrome.exe")
spec = importlib.util.spec_from_file_location("dome_geometry", HERE.parent / "prepare-freecad-plan.py")
geometry = importlib.util.module_from_spec(spec)
spec.loader.exec_module(geometry)


def shape(regions):
    return unary_union([Polygon(r["outer"], r["holes"]) for r in regions])


def render_masks():
    page = (ROOT / "artifacts/tool-aware-raster.html").read_text()
    page = page.replace(
        "document.body.dataset.ready = 'true';",
        "ctx.clearRect(0,0,1200,1200); ctx.drawImage(layers[3],100,100,1000,1000);"
        "document.getElementById('aircraft').textContent=canvas.toDataURL('image/png');"
        "document.body.dataset.ready = 'true';")
    page = page.replace('<pre id="tab"></pre>', '<pre id="tab"></pre><pre id="aircraft"></pre>')
    raster = HERE / "raster.html"
    raster.write_text(page, encoding="utf-8")
    with tempfile.TemporaryDirectory(prefix="dome-v2-browser-") as profile:
        result = subprocess.run([
            str(BROWSER), "--headless", "--disable-gpu", "--no-sandbox",
            "--allow-file-access-from-files", f"--user-data-dir={profile}",
            "--virtual-time-budget=5000", "--dump-dom", raster.as_uri(),
        ], check=True, capture_output=True, text=True, timeout=90,
            creationflags=subprocess.CREATE_NO_WINDOW)
    masks = []
    for name in ("engraving", "aircraft"):
        match = re.search(rf'<pre id="{name}">data:image/png;base64,([^<]+)</pre>', result.stdout)
        if match is None:
            raise ValueError(f"Missing rendered {name}")
        rgba = np.array(Image.open(BytesIO(base64.b64decode(match[1]))).convert("RGBA"))
        rgba = np.pad(rgba, ((50, 50), (50, 50), (0, 0)))
        masks.append(geometry.geometry((rgba[:, :, 3] > 127) & (rgba[:, :, :3].max(axis=2) < 128)))
    return masks


def main():
    previous = json.loads((ROOT / "artifacts/dome-riders/freecad-work-zero-300-60/plan.json").read_text())
    geometry.X += previous["setup"]["layout_offset_xy_mm"][0]
    geometry.Y += previous["setup"]["layout_offset_xy_mm"][1]
    artwork, aircraft = map(geometry.work, render_masks())
    outline = shape(previous["stages"][-1]["regions"])
    artwork = artwork.intersection(outline)
    aircraft = aircraft.intersection(artwork)
    flat = artwork.buffer(-geometry.FLAT / 2 - .04).buffer(geometry.FLAT / 2 + .02)
    flat = flat.intersection(artwork).difference(aircraft.buffer(.25)).simplify(.045)
    detail = artwork.difference(flat.buffer(-.16)).difference(aircraft)
    reachable_detail = detail.buffer(-.19).buffer(.19).intersection(detail).simplify(.06)
    reachable_plane = aircraft.buffer(-.19).buffer(.19).intersection(aircraft).simplify(.04)

    def stage(template, name, region, **changes):
        value = deepcopy(template)
        value.update(name=name, regions=geometry.rings(region), **changes)
        return value

    vbit, endmill, hole, profile = previous["stages"]
    through_depth = previous["stock_mm"][2] + geometry.THROUGH_CUT_EXTRA_MM
    hole["depth_mm"] = through_depth
    profile["depth_mm"] = through_depth
    profile["tabs"]["height_above_final_mm"] = geometry.THROUGH_CUT_EXTRA_MM + geometry.TAB_REMAINING_MM
    vbit["stepdown_mm"] = .25
    vbit["pocket"] = {"pattern": "Offset", "stepover_percent": 50,
                      "min_travel": True, "keep_tool_down": True}
    plane_pass = stage(vbit, "Entire airplane V-bit clearing", reachable_plane)
    fine_plane = aircraft.buffer(-.11).buffer(.11).intersection(aircraft)
    fine_plane = fine_plane.difference(reachable_plane.buffer(-.24))
    fine_plane = fine_plane.buffer(-.106).buffer(.106).intersection(fine_plane).simplify(.02)
    plane_edges = stage(vbit, "Shallow V-bit airplane fine detail", fine_plane,
                        depth_mm=.20, stepdown_mm=.20, planning_diameter_mm=.21)
    # Use an oversized planning diameter to keep the physical score inside its band.
    score = outline.buffer(.30).difference(outline.buffer(-.10))
    score = score.union(shape(hole["regions"]).buffer(.10).difference(shape(hole["regions"]).buffer(-.30)))
    score = score.simplify(.01)
    scoring_pass = stage(vbit, "Experimental V-bit perimeter scoring", score,
                         depth_mm=.20, stepdown_mm=.20, planning_diameter_mm=.30)
    fine_pass = stage(vbit, "Existing fine details with V-bit", reachable_detail)
    rough_fill = stage(endmill, "Flat-bit fill with 0.10 mm wall allowance", flat.buffer(-.10))
    finish_fill = stage(endmill, "Flat-bit fill finish", flat, stepdown_mm=.50)
    rough_profile = deepcopy(profile)
    rough_profile.update(name="Tabbed profile roughing, 0.06 mm allowance", profile_allowance_mm=.06)
    finish_profile = deepcopy(profile)
    finish_profile.update(name="Tabbed profile finishing, 0.02 mm allowance", profile_allowance_mm=.02, stepdown_mm=through_depth)
    plan = deepcopy(previous)
    plan["stages"] = [scoring_pass, plane_pass, plane_edges, fine_pass, rough_fill, finish_fill,
                      deepcopy(hole), rough_profile, finish_profile]
    for operation in plan["stages"]:
        operation["spindle_rpm"] = 1000
    plan["source_sha256"] = {p.name: sha256(p.read_bytes()).hexdigest() for p in sorted((HERE / "layers").glob("*.svg"))}
    plan["unconfirmed"] = ["V2 scoring and wall finishing require scrap validation",
                           "Approve exact cutter-sweep preview before cutting"]
    plan["artwork_geometry"] = {
        "sample_mm": .1, "airplane_area_mm2": aircraft.area,
        "airplane_full_depth_unreachable_mm2": aircraft.difference(reachable_plane).area,
        "other_detail_full_depth_unreachable_mm2": detail.difference(reachable_detail).area,
        "flat_target_airplane_overlap_mm2": flat.intersection(aircraft).area,
    }
    (HERE / "plan.json").write_text(json.dumps(plan, indent=2), encoding="utf-8")
    for name, pattern in (("A-offset", "Offset"), ("B-zigzag", "ZigZagOffset")):
        trial = deepcopy(plan)
        trial["stages"] = [deepcopy(plane_pass)]
        trial["stages"][0]["pocket"].update(pattern=pattern, angle_deg=45)
        (HERE / f"{name}.json").write_text(json.dumps(trial, indent=2), encoding="utf-8")
    print(json.dumps(plan["artwork_geometry"], indent=2))


if __name__ == "__main__":
    main()
