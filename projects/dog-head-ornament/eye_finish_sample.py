"""Preview an offcut sample using the approved near eye at full scale."""

import argparse
import json
from hashlib import sha256

import matplotlib
matplotlib.use("Agg")
import numpy as np
from matplotlib import pyplot as plt
from matplotlib.colors import LightSource
from shapely.affinity import translate
from shapely.geometry import Polygon, box
from shapely.ops import polylabel, unary_union

from bold_durable_draft import polygons
from compare_profiles import shape_head
from prepare_cam_plan import region
from render_cam_preview import STEP, surface
from trace_level_6 import HERE, trace


SOURCE = HERE / "level-6-supported/cam-preview"
OUT = HERE / "level-6-supported/eye-finish-sample"
STOCK_X, STOCK_Y = 36, 32
SOURCE_WINDOW = (50, 55, 70, 71)
X_SHIFT, Y_SHIFT = -42, -47


def prepare():
    original = (SOURCE / "plan.json").read_bytes()
    report = json.loads((SOURCE / "preview-report.json").read_bytes())
    assert sha256(original).hexdigest() == report["plan_sha256"]
    plan = json.loads(original)
    thickness = plan["stock_mm"][2]
    plan["stock_mm"] = [STOCK_X, STOCK_Y, thickness]
    plan["stages"] = plan["stages"][:2]
    for stage in plan["stages"]:
        original_area = unary_union([Polygon(item["outer"], item["holes"]) for item in stage["regions"]])
        cropped = translate(original_area.intersection(box(*SOURCE_WINDOW)), X_SHIFT, Y_SHIFT)
        assert cropped.is_valid and not cropped.is_empty
        stage["regions"] = [region(part) for part in polygons(cropped) if part.area > .035]
    plan.pop("artwork_checks", None)
    plan["setup"] = {
        "work_zero": "XY lower-left of the offcut. Z0 at top of the plywood.",
        "required_clear_area_xy_mm": [STOCK_X, STOCK_Y],
        "stock_material": "Offcut from the same 3.25 mm plywood sheet",
        "evaluation": "Brush clean, then sand as planned and inspect the catchlight, lid and field.",
    }
    plan["unconfirmed"] = ["Approve the full-scale eye sample preview before posting."]
    OUT.mkdir(exist_ok=True)
    (OUT / "plan.json").write_text(json.dumps(plan, indent=2) + "\n", encoding="utf-8")


def render():
    preview = OUT / "cam-preview"
    plan = json.loads((preview / "plan.json").read_bytes())
    native = json.loads((preview / "freecad-paths.json").read_bytes())
    x = np.arange(0, STOCK_X + STEP / 2, STEP)
    y = np.arange(0, STOCK_Y + STEP / 2, STEP)
    removed = surface(plan, native, x, y)
    dark = plan["stages"][-1]["depth_mm"]
    assert np.isclose(removed.max(), dark, atol=.005)
    profile, _, portrait = shape_head(trace())
    width, height = profile.bounds[2:]
    for index in (4, 8):
        point = polylabel(Polygon(portrait.interiors[index]), tolerance=.02)
        px = round(((107 - width) / 2 + point.x + X_SHIFT) / STEP)
        py = round(((116 + height) / 2 - point.y + Y_SHIFT) / STEP)
        assert np.isclose(removed[py, px], .10, atol=.02), (index, removed[py, px])
    colors = np.array([.94, .84, .66]) * (1 - .38 * removed[..., None] / dark)
    fig, top = plt.subplots(figsize=(6.5, 5.5))
    top.imshow(colors, origin="lower", extent=(0, STOCK_X, 0, STOCK_Y))
    top.set(xlabel="X (mm)", ylabel="Y (mm)", title="Full-scale eye finish sample")
    fig.savefig(preview / "top-preview.png", dpi=150, bbox_inches="tight")
    plt.close(fig)
    stride = 2
    xx, yy = np.meshgrid(x[::stride], y[::stride])
    zz = -removed[::stride, ::stride]
    light = LightSource(azdeg=290, altdeg=45).hillshade(zz, vert_exag=.6, dx=STEP*stride, dy=STEP*stride)
    shaded = np.clip(colors[::stride, ::stride] * (.7 + .3 * light[..., None]), 0, 1)
    fig = plt.figure(figsize=(7, 5.5))
    ax = fig.add_subplot(projection="3d", proj_type="ortho")
    ax.plot_surface(xx, yy, zz, facecolors=shaded, shade=False, linewidth=0, rstride=1, cstride=1)
    ax.set(title="Finish sample · depth exaggerated", zlim=(-.25, .02))
    ax.set_box_aspect((STOCK_X, STOCK_Y, 3.5))
    ax.set_axis_off()
    ax.view_init(elev=53, azim=-75)
    fig.savefig(preview / "depth-preview.png", dpi=150, bbox_inches="tight")
    plt.close(fig)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--render", action="store_true")
    args = parser.parse_args()
    (render if args.render else prepare)()
