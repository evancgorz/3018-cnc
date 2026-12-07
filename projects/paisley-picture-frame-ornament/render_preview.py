"""Render both cutter sweeps and verify the retained holding bridges."""

import argparse
import json
from pathlib import Path
import sys

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.colors import LightSource
import numpy as np
from shapely import contains_xy
from shapely.geometry import Polygon

from prepare_preview import HERE
from ttc3018_control.cam.freecad import preview_program

sys.path.insert(0, str(HERE.parent / "dog-head-ornament"))
from render_cam_preview import STEP, retained_tab_cores, surface


def load(folder):
    plan = json.loads((folder / "plan.json").read_text(encoding="utf-8"))
    native = json.loads((folder / "freecad-paths.json").read_text(encoding="utf-8"))
    width, height, thickness = plan["stock_mm"]
    x = np.arange(0, width + STEP/2, STEP)
    y = np.arange(0, height + STEP/2, STEP)
    removed = surface(plan, native, x, y)
    core_depths = [retained_tab_cores(stage, removed, thickness, 1.24)
                   for stage in plan["stages"] if stage["mode"] == "profile"]

    # Inspect the center of each window bridge across its kerf.
    bridge_stage = next(stage for stage in plan["stages"] if "above holding bridges" in stage["name"])
    bridge_cores = []
    for bridge in bridge_stage["regions"]:
        xmin, ymin, xmax, ymax = Polygon(bridge["outer"]).bounds
        limits = [(xmin, xmax), (ymin, ymax)]
        widths = [high - low for low, high in limits]
        long_axis = int(widths[1] > widths[0])
        masks = []
        for axis, (samples, (low, high)) in enumerate(zip((x, y), limits, strict=True)):
            mask = abs(samples - (low + high)/2) <= 1 if axis == long_axis else (
                (samples >= low + .2) & (samples <= high - .2))
            masks.append(mask)
        bridge_depths = removed[np.ix_(masks[1], masks[0])]
        assert abs(bridge_depths.min() - 2) < .01
        bridge_cores.append(round(float(thickness - bridge_depths.max()), 3))
    assert min(bridge_cores) >= 1.24

    floor_evidence = {}
    for stage in plan["stages"]:
        if stage["mode"] == "profile" or stage is bridge_stage:
            continue
        floor = thickness if stage["depth_mm"] > thickness else stage["depth_mm"] - .05
        percentages = []
        peaks = []
        for region in stage["regions"]:
            shape = Polygon(region["outer"], region["holes"])
            xmin, ymin, xmax, ymax = shape.bounds
            ix = (x >= xmin) & (x <= xmax)
            iy = (y >= ymin) & (y <= ymax)
            xx, yy = np.meshgrid(x[ix], y[iy])
            inside = contains_xy(shape, xx, yy)
            values = removed[np.ix_(iy, ix)][inside]
            peaks.append(round(float(values.max()), 3))
            percentages.append(round(100 * float((values >= floor).mean()), 1))
        assert min(peaks) >= stage["depth_mm"] - .01, f"Missing cut depth in {stage['name']}"
        if stage["depth_mm"] > thickness:
            assert min(percentages) >= 98, f"Incomplete breakthrough in {stage['name']}"
        floor_evidence[stage["name"]] = {
            "minimum_peak_depth_mm": min(peaks),
            "minimum_sampled_region_at_floor_percent": min(percentages),
        }
    evidence = {"grid_pitch_mm": STEP, "outer_tab_core_minimum_mm": core_depths,
                "window_bridge_core_minimum_mm": bridge_cores, "floor_evidence": floor_evidence}
    if "machine_y_travel_mm" in plan["setup"]:
        ymax = max(preview_program(path["commands"]).bounds.maximum.y for path in native["stages"])
        limit = plan["setup"]["machine_y_travel_mm"]
        assert ymax < limit, f"Maximum Y {ymax:.3f} exceeds configured {limit:.3f} mm travel"
        evidence["maximum_programmed_y_mm"] = round(ymax, 3)
        evidence["remaining_y_from_datum_mm"] = round(limit - ymax, 3)
    (folder / "sampled-depth-checks.json").write_text(json.dumps(evidence, indent=2) + "\n",
                                                    encoding="utf-8")
    return width, height, thickness, removed, plan["setup"].get("work_zero_stock_y_mm", 0)


def render(folders, output):
    count = len(folders)
    titles = ["V-bit engraving and flat-bit cuts", "Flat bit only"][:count]
    figure_width = 7.5 if count == 1 else 11
    top, columns = plt.subplots(1, count, figsize=(figure_width, 7.4),
                               layout="constrained", squeeze=False)
    top.suptitle("Paisley ornament · top cutter sweep", fontsize=18)
    depth = plt.figure(figsize=(figure_width, 7.1), layout="constrained")
    depth.suptitle("Paisley ornament · stock removal", fontsize=18)
    for index, (folder, title, ax) in enumerate(zip(folders, titles, columns[0], strict=True)):
        width, height, thickness, removed, stock_offset = load(folder)
        fraction = np.clip(removed / 1.8, 0, 1)[..., None]
        rgb = np.array([.96, .82, .61]) * (1 - .65*fraction)
        rgb[removed >= thickness] = [.19, .21, .22]
        ax.imshow(rgb, origin="lower", extent=(0, width, 0, height), interpolation="none")
        ax.set(title=title, xlabel="Work X (mm)", ylabel="Work Y (mm)")
        if stock_offset:
            ax.axhspan(-stock_offset, 0, color=rgb[0, 0])
            ax.axhline(0, color="#5e4833", lw=.65, ls="--")
            ax.set_ylim(-stock_offset, height)
            if count == 1:
                arrow = {"arrowstyle": "-", "color": "#493525", "linewidth": .8}
                ax.annotate("Engraved front", (66, 153), (96, 168), color="#493525",
                            arrowprops=arrow, fontsize=11)
                ax.annotate("Solid backing", (88, 49), (23, 33), color="#493525",
                            arrowprops=arrow, fontsize=11)
                ax.text(42.3, 117, "Window waste\nRemove after cut",
                        color="#493525", ha="center", va="center", fontsize=8.5)
        elif count == 1:
            for x, piece in ((51.825, "Engraved front"), (151.375, "Solid backing")):
                ax.text(x, 138, piece, ha="center", va="center", color="#412e21", fontsize=10)
            ax.text(51.825, 73, "Window waste\nRemove after cut",
                    color="#493525", ha="center", va="center", fontsize=8.5)
        else:
            for x, piece in ((52, "Backing"), (151, "Front frame")):
                ax.text(x, 132, piece, ha="center", va="center", color="#412e21", fontsize=10)

        stride = 4
        if stock_offset:
            rows = round(stock_offset / STEP)
            removed = np.pad(removed, ((rows, 0), (0, 0)))
            rgb = np.concatenate((np.broadcast_to(rgb[0, 0], (rows, rgb.shape[1], 3)), rgb))
        zz = -np.minimum(removed[::stride, ::stride], thickness)
        colors = rgb[::stride, ::stride]
        xx, yy = np.meshgrid(np.linspace(0, width, zz.shape[1]), np.linspace(-stock_offset, height, zz.shape[0]))
        light = LightSource(azdeg=285, altdeg=47).hillshade(zz, vert_exag=1.5, dx=STEP*stride, dy=STEP*stride)
        ax3 = depth.add_subplot(1, count, index + 1, projection="3d", proj_type="ortho")
        ax3.plot_surface(xx, yy, zz, facecolors=colors*(.77+.23*light[..., None]),
                         rstride=1, cstride=1, linewidth=0, shade=False, antialiased=False)
        ax3.set(title=title, zlim=(-3.5, .1), zticks=[-3.25, 0])
        ax3.set_box_aspect((width, height + stock_offset, 17))
        ax3.view_init(elev=60, azim=-72)
        ax3.set_axis_off()
    top.supxlabel("Dark gray marks breakthrough. Light spans mark holding tabs.\nDashed line marks the inboard Y datum."
                  if stock_offset else
                  "Dark gray marks breakthrough. Light spans mark holding tabs.")
    depth.supxlabel("Vertical scale exaggerated. Through-cuts are shown down to the stock underside.")
    top.savefig(output / "machine-layout-top.png", dpi=155, facecolor="white")
    depth.savefig(output / "machine-layout-depth.png", dpi=155, facecolor="white")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("v_bit", type=Path)
    parser.add_argument("flat_bit", type=Path, nargs="?")
    parser.add_argument("--output", type=Path, default=HERE)
    args = parser.parse_args()
    render([folder for folder in (args.v_bit, args.flat_bit) if folder is not None], args.output)
