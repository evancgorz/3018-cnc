"""Convert the seven Copilot SVG layers to dimensioned FreeCAD CAM geometry."""

import argparse
import base64
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
import re
import subprocess
import tempfile

import numpy as np
from PIL import Image
from shapely import affinity
from shapely.geometry import Point, box
from shapely.ops import unary_union


ROOT = Path(__file__).resolve().parents[2]
ART = ROOT / "artifacts"
STOCK = [152.4, 203.2, 3.25]
X, Y = (STOCK[0] - 130) / 2, (STOCK[1] - 130) / 2
FLAT = 3.175
V_BIT_MAX_STEPDOWN_MM = 0.25
THROUGH_CUT_EXTRA_MM = 0.35
TAB_REMAINING_MM = 1.0


def raster(browser):
    with tempfile.TemporaryDirectory(prefix="dome-riders-browser-") as profile:
        result = subprocess.run([
            str(browser), "--headless=new", "--disable-gpu", "--disable-background-networking",
            "--allow-file-access-from-files", f"--user-data-dir={profile}",
            "--virtual-time-budget=5000", "--dump-dom", (ART / "tool-aware-raster.html").as_uri(),
        ], capture_output=True, text=True, timeout=90, check=True,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    masks = []
    for name in ("engraving", "tab"):
        match = re.search(rf'<pre id="{name}">data:image/png;base64,([^<]+)</pre>', result.stdout)
        if match is None:
            raise ValueError(f"Could not rasterize Copilot's {name} SVG layers")
        image = np.array(Image.open(BytesIO(base64.b64decode(match.group(1)))).convert("RGBA"))
        if image.shape != (1200, 1200, 4):
            raise ValueError("Unexpected SVG render dimensions")
        masks.append(np.pad(image, ((50, 50), (50, 50), (0, 0))))
    return masks


def geometry(mask):
    rows = []
    for y, row in enumerate(mask):
        cuts = np.flatnonzero(np.diff(np.pad(row.astype(np.int8), (1, 1))))
        rows.extend(box(a / 10, y / 10, b / 10, (y + 1) / 10)
                    for a, b in zip(cuts[::2], cuts[1::2], strict=True))
    return unary_union(rows).simplify(.055, preserve_topology=True)


def work(geom):
    return affinity.translate(affinity.scale(geom, yfact=-1, origin=(0, 0)), xoff=X, yoff=Y + 130)


def polygons(geom):
    return [geom] if geom.geom_type == "Polygon" else list(geom.geoms)


def rings(geom):
    def points(ring):
        return [[round(x, 5), round(y, 5)] for x, y in ring.coords]
    return [{"outer": points(poly.exterior), "holes": [points(ring) for ring in poly.interiors]}
            for poly in polygons(geom) if poly.geom_type == "Polygon" and poly.area > .003]


def build(browser, output, reachable_detail=False):
    engraving, tab = raster(browser)
    art = geometry((engraving[:, :, 3] > 127) & (engraving[:, :, :3].max(axis=2) < 128))
    disc = Point(65, 65).buffer(50, quad_segs=96)
    silhouette = disc.union(geometry(tab[:, :, 3] > 127)).simplify(.06)
    if silhouette.geom_type != "Polygon":
        raise ValueError("The hanging tab is disconnected from the disc")
    art = art.intersection(silhouette)
    fill = art.buffer(-FLAT / 2 - .04).buffer(FLAT / 2 + .02).intersection(art).simplify(.045)
    # Leave a slight overlap so a CAM stepover does not leave a seam.
    detail = art.difference(fill.buffer(-.16)).simplify(.045)
    detail_area = detail.area
    if reachable_detail:
        # Remove corridors narrower than the full-depth cutter before FreeCAD pocketing.
        detail = detail.buffer(-.19, quad_segs=4).buffer(.19, quad_segs=4).intersection(detail)
        detail = detail.simplify(.08, preserve_topology=True)
    circle = Point(65, 11.5).buffer(2, quad_segs=40)

    def stage(name, mode, shape, depth, step, feed, plunge):
        return {"name": name, "mode": mode, "regions": rings(work(shape)), "depth_mm": depth,
                "stepdown_mm": step, "diameter_mm": FLAT, "feed_mm_min": feed, "plunge_mm_min": plunge}

    through_depth = STOCK[2] + THROUGH_CUT_EXTRA_MM
    stages = [stage("Broad flat-bit fill", "pocket", fill, .5, .25, 300, 100),
              stage("Fine V-bit engraving", "v-pocket", detail, .5, V_BIT_MAX_STEPDOWN_MM, 50, 30) |
              {"angle_deg": 30, "tip_mm": .1, "planning_diameter_mm": .37},
              stage("Hanger hole", "pocket", circle, through_depth, .75, 180, 65),
              stage("Tabbed outside profile", "profile", silhouette, through_depth, .75, 180, 65)]
    stages[-1]["profile_allowance_mm"] = .06
    tab_points = [work(Point(65 + (50 + FLAT / 2 + .06) * np.cos(a), 65 + (50 + FLAT / 2) * np.sin(a)))
                  for a in np.radians([45, 135, 225, 315])]
    stages[-1]["tabs"] = {"width_mm": 4 + FLAT,
                          "height_above_final_mm": THROUGH_CUT_EXTRA_MM + TAB_REMAINING_MM,
                          "points": [[point.x, point.y] for point in tab_points]}
    report = {
        "schema_version": 1,
        "stock_mm": STOCK,
        "preview_clearance_mm": 3,
        "artwork_geometry": {"sample_mm": .1, "artwork_mm2": art.area,
                             "detail_excluded_mm2": max(0, detail_area - detail.area)},
        "source_sha256": {f.name: sha256(f.read_bytes()).hexdigest() for f in sorted((ART / "layers").glob("*.svg"))},
        "unconfirmed": ["stock placement and flatness", "feeds and spindle RPM", "safe Z and clamp clearance",
                        "depth schedule, breakthrough and holding tabs"],
        "stages": stages,
    }
    with output.open("x", encoding="utf-8") as handle:
        json.dump(report, handle, allow_nan=False)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("browser", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--reachable-detail", action="store_true")
    args = parser.parse_args()
    build(args.browser, args.output, args.reachable_detail)
