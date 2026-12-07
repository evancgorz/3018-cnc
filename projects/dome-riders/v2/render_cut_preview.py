"""Render material removal from the actual reviewed native FreeCAD paths."""

import json
import math
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.colors import LightSource
import numpy as np

from ttc3018_control.cam.freecad import preview_program


HERE = Path(__file__).resolve().parent
PREVIEW = HERE / "final-preview"
RESOLUTION = .1
DESIGN_LABEL = "Dome Riders V2"


def main():
    plan = json.loads((PREVIEW / "plan.json").read_text())
    deepest_cut = max(stage["depth_mm"] for stage in plan["stages"])
    engraving_depth = max(stage["depth_mm"] for stage in plan["stages"]
                          if stage["mode"] in ("v-pocket", "vcarve"))
    paths = json.loads((PREVIEW / "freecad-paths.json").read_text())
    x = np.arange(0, 107 + RESOLUTION, RESOLUTION)
    y = np.arange(0, 116 + RESOLUTION, RESOLUTION)
    removed = np.zeros((len(y), len(x)), dtype=np.float32)
    for stage, native in zip(plan["stages"], paths["stages"], strict=True):
        program = preview_program(native["commands"])
        vbit = stage["mode"] in ("v-pocket", "vcarve")
        tangent = math.tan(math.radians(stage.get("angle_deg", 30) / 2))
        for segment in program.segments:
            a, b = segment.start, segment.end
            depth = -min(a.z, b.z)
            if segment.rapid or depth <= 0:
                continue
            radius = stage["tip_mm"] / 2 + depth * tangent if vbit else stage["diameter_mm"] / 2
            ix0 = max(0, math.floor((min(a.x, b.x) - radius) / RESOLUTION))
            iy0 = max(0, math.floor((min(a.y, b.y) - radius) / RESOLUTION))
            ix1 = min(len(x), math.ceil((max(a.x, b.x) + radius) / RESOLUTION) + 1)
            iy1 = min(len(y), math.ceil((max(a.y, b.y) + radius) / RESOLUTION) + 1)
            if ix0 >= ix1 or iy0 >= iy1:
                continue
            xx, yy = np.meshgrid(x[ix0:ix1], y[iy0:iy1])
            dx, dy = b.x - a.x, b.y - a.y
            length_squared = dx * dx + dy * dy
            u = np.clip(((xx - a.x) * dx + (yy - a.y) * dy) / length_squared, 0, 1) if length_squared else np.ones_like(xx)
            distance = np.hypot(xx - a.x - u * dx, yy - a.y - u * dy)
            cut_depth = -(a.z + u * (b.z - a.z))
            if vbit:
                cut_depth -= np.maximum(0, distance - stage["tip_mm"] / 2) / tangent
            else:
                cut_depth = np.where(distance <= radius, cut_depth, 0)
            window = removed[iy0:iy1, ix0:ix1]
            np.maximum(window, np.maximum(0, cut_depth), out=window)
        print(f"Rendered {stage['name']}", flush=True)
    np.save(PREVIEW / "removed-depth-mm.npy", removed)
    figure, axes = plt.subplots(1, 2, figsize=(14, 8), gridspec_kw={"width_ratios": [1, 1.1]})
    image = axes[0].imshow(-removed, origin="lower", extent=(0, 107.1, 0, 116.1),
                           cmap="YlOrBr_r", vmin=-engraving_depth-.05, vmax=.05)
    axes[0].contour(x, y, removed, levels=[plan["stock_mm"][2]], colors=["#273b45"], linewidths=.7)
    axes[0].set(title="Actual cutter sweep · top view", xlabel="Work X (mm)", ylabel="Work Y (mm)")
    axes[0].set_aspect("equal")
    figure.colorbar(image, ax=axes[0], shrink=.6, label="Surface Z (mm), through cuts outlined")
    axes[1].imshow(-removed, origin="lower", extent=(0, 107.1, 0, 116.1),
                   cmap="YlOrBr_r", vmin=-engraving_depth-.05, vmax=.05)
    axes[1].set(xlim=(8, 98), ylim=(40, 83), title="Airplane detail · existing 30° V-bit", xlabel="Work X (mm)")
    axes[1].set_aspect("equal")
    figure.suptitle(f"{DESIGN_LABEL} · geometric removal preview", fontsize=17)
    figure.text(.5, .035, f"100 mm body · {plan['stock_mm'][2]:.2f} mm plywood · engraving ≤{engraving_depth:.2f} mm · cutout {deepest_cut:.2f} mm · four tabs\n"
                "Calculated from native toolpaths at 0.1 mm sampling. Grain, fraying and tool deflection are not predicted.", ha="center", fontsize=10)
    figure.subplots_adjust(bottom=.15, top=.89, wspace=.24)
    figure.savefig(PREVIEW / "top-preview.png", dpi=150)
    plt.close(figure)
    figure = plt.figure(figsize=(10, 9))
    ax = figure.add_subplot(projection="3d")
    xx, yy = np.meshgrid(x[::3], y[::3])
    zz = -np.minimum(removed[::3, ::3], deepest_cut)
    rgb = LightSource(azdeg=290, altdeg=40).shade(zz, cmap=plt.get_cmap("copper"),
                                               vert_exag=3, dx=.3, dy=.3)
    ax.plot_surface(xx, yy, zz, facecolors=rgb, rstride=1, cstride=1, linewidth=0,
                    antialiased=False, shade=False)
    ax.set(xlabel="Work X (mm)", ylabel="Work Y (mm)", zlabel="Surface Z (mm)",
           zlim=(-deepest_cut - .15, .2), title="Native-path depth preview · vertical scale exaggerated")
    ax.set_box_aspect((107, 116, 20))
    ax.view_init(elev=50, azim=-65)
    figure.savefig(PREVIEW / "depth-preview.png", dpi=150, bbox_inches="tight")
    plt.close(figure)


if __name__ == "__main__":
    main()
