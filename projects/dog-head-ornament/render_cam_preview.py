"""Render the stock surface from the native paths for the head ornament."""

import argparse
import json
import math
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
from matplotlib import pyplot as plt
from matplotlib.colors import LightSource
import numpy as np
from shapely import contains_xy
from shapely.geometry import Point, Polygon

from ttc3018_control.cam.freecad import preview_program
from trace_level_6 import HERE


STEP = 0.1


def retained_tab_cores(profile, removed, thickness, minimum):
    """Sample across the kerf at three places along each tab's core."""
    region = profile["regions"][0]
    part = Polygon(region["outer"], region["holes"])
    radius = profile["diameter_mm"] / 2
    kerf = part.buffer(radius + profile.get("profile_allowance_mm", 0)).exterior
    cores = []
    for tx, ty in profile["tabs"]["points"]:
        center = kerf.project(Point(tx, ty))
        samples = []
        for offset in (-1.0, 0.0, 1.0):
            location = (center + offset) % kerf.length
            point = kerf.interpolate(location)
            before, after = (kerf.interpolate((location + delta) % kerf.length) for delta in (-.1, .1))
            dx, dy = after.x - before.x, after.y - before.y
            length = math.hypot(dx, dy)
            for distance in np.linspace(-radius + .1, radius - .1, 17):
                x, y = point.x - dy * distance / length, point.y + dx * distance / length
                samples.append(float(thickness - removed[round(y / STEP), round(x / STEP)]))
        cores.append(round(min(samples), 3))
    assert min(cores) >= minimum, f"Insufficient wood across tab cores: {cores}"
    return cores


def surface(plan, native, x, y):
    removed = np.zeros((len(y), len(x)), dtype=np.float32)
    for stage, path in zip(plan["stages"], native["stages"], strict=True):
        cone = stage["mode"] == "v-pocket"
        tip_radius = stage.get("tip_mm", 0) / 2
        slope = math.tan(math.radians(stage.get("angle_deg", 30) / 2))
        for move in preview_program(path["commands"]).segments:
            start, end = move.start, move.end
            depth = -min(start.z, end.z)
            if move.rapid or depth <= 0:
                continue
            radius = tip_radius + depth * slope if cone else stage["diameter_mm"] / 2
            xi = slice(max(0, math.floor((min(start.x, end.x) - radius) / STEP)),
                       math.ceil((max(start.x, end.x) + radius) / STEP) + 1)
            yi = slice(max(0, math.floor((min(start.y, end.y) - radius) / STEP)),
                       math.ceil((max(start.y, end.y) + radius) / STEP) + 1)
            xx, yy = np.meshgrid(x[xi], y[yi])
            dx, dy = end.x - start.x, end.y - start.y
            span = dx*dx + dy*dy
            t = np.clip(((xx - start.x)*dx + (yy - start.y)*dy) / span, 0, 1) if span else 1
            distance = np.hypot(xx - start.x - t*dx, yy - start.y - t*dy)
            cut = -(start.z + t*(end.z - start.z))
            cut = (cut - np.maximum(0, distance - tip_radius) / slope if cone
                   else np.where(distance <= radius, cut, 0))
            np.maximum(removed[yi, xi], cut, out=removed[yi, xi])
    return removed


def main(folder):
    plan = json.loads((folder / "plan.json").read_text())
    native = json.loads((folder / "freecad-paths.json").read_text())
    width, height = plan["setup"]["required_clear_area_xy_mm"]
    x = np.arange(0, width + STEP/2, STEP)
    y = np.arange(0, height + STEP/2, STEP)
    removed = surface(plan, native, x, y)
    thickness = plan["stock_mm"][2]
    deepest_engraving = max(stage["depth_mm"] for stage in plan["stages"] if stage["mode"] == "v-pocket")
    fraction = np.clip(removed / deepest_engraving, 0, 1)[..., None]
    rgb = np.array([.94, .84, .66]) * (1 - .38 * fraction)
    through = removed >= thickness
    rgb[through] = [.23, .25, .27]

    fig, ax = plt.subplots(figsize=(8, 8))
    ax.imshow(rgb, origin="lower", extent=(0, width, 0, height))
    tabs = []
    for number, (tx, ty) in enumerate(plan["stages"][-1]["tabs"]["points"], 1):
        retained = thickness - removed[round(ty / STEP), round(tx / STEP)]
        assert retained >= 0.95, f"Tab {number} was cut away"
        tabs.append(round(float(retained), 3))
        ax.scatter(tx, ty, s=46, facecolor="none", edgecolor="#157878", linewidth=1.4)
    ax.set(title="Head-shaped ornament · cutter sweep", xlabel="Work X (mm)", ylabel="Work Y (mm)")
    fig.text(.5, .025, "Engraving in brown · through cuts in gray · four tabs circled in blue", ha="center")
    fig.savefig(folder / "top-preview.png", dpi=150, bbox_inches="tight")
    plt.close(fig)

    stride = 3
    xx, yy = np.meshgrid(x[::stride], y[::stride])
    zz = -np.minimum(removed[::stride, ::stride], thickness)
    light = LightSource(azdeg=290, altdeg=45).hillshade(zz, vert_exag=.6, dx=STEP*stride, dy=STEP*stride)
    colors = np.clip(rgb[::stride, ::stride] * (.76 + .24*light[..., None]), 0, 1)
    fig = plt.figure(figsize=(9, 8))
    ax = fig.add_subplot(projection="3d", proj_type="ortho")
    ax.plot_surface(xx, yy, zz, facecolors=colors, rstride=1, cstride=1, linewidth=0,
                    shade=False, antialiased=False)
    ax.set(title="Material removed · vertical scale exaggerated", xlabel="X (mm)", ylabel="Y (mm)",
           zlabel="Z (mm)", zlim=(-thickness-.2, .15))
    ax.set_box_aspect((width, height, 22))
    ax.set_zticks([-3.25, 0])
    ax.view_init(elev=56, azim=-75)
    fig.savefig(folder / "depth-preview.png", dpi=150, bbox_inches="tight")
    plt.close(fig)

    if "artwork_checks" in plan:
        results = {}
        near_floor = deepest_engraving - .05
        coverage_key = f"percent_at_least_{near_floor:.2f}_mm_deep"
        for name, region in plan["artwork_checks"]["added_grooves"].items():
            shape = Polygon(region["outer"], region["holes"])
            x0, y0, x1, y1 = shape.bounds
            xi = slice(int(x0 / STEP), math.ceil(x1 / STEP) + 1)
            yi = slice(int(y0 / STEP), math.ceil(y1 / STEP) + 1)
            xx, yy = np.meshgrid(x[xi], y[yi])
            inside = contains_xy(shape, xx, yy)
            depths = removed[yi, xi][inside]
            assert depths.size and depths.max() >= deepest_engraving - .01, f"Missing deeper cut in {name}"
            results[name] = {"deepest_sample_mm": round(float(depths.max()), 3),
                             coverage_key: round(100 * float((depths >= near_floor).mean()), 1)}
        evidence = {"sampling_mm": STEP, "tab_centers_retained_mm": tabs, "added_grooves": results,
                    "caveat": "Sampled cutter geometry only. Finish durability requires a same-stock sanding test."}
        minimum = plan["artwork_checks"].get("minimum_tab_core_mm")
        if minimum is not None:
            evidence["tab_core_minimum_retained_mm"] = retained_tab_cores(plan["stages"][-1], removed, thickness, minimum)
        (folder / "relief-checks.json").write_text(json.dumps(evidence, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path, default=HERE / "cam-preview-b", nargs="?")
    main(parser.parse_args().folder)
