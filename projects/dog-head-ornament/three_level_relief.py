"""Build and render three disjoint wood surfaces before native CAM preview."""

import argparse
import json
from itertools import combinations

import matplotlib
matplotlib.use("Agg")
from matplotlib import pyplot as plt
import numpy as np
from PIL import Image, ImageDraw, ImageFilter
from shapely.affinity import translate
from shapely.geometry import Polygon
from shapely.ops import unary_union

from bold_durable_draft import polygons
from compare_profiles import shape_head
from recessed_detail_draft import groove, iris
from trace_level_6 import HERE, path_data, trace


OUT = HERE / "three-level-relief"
STOCK_DEPTH = 3.25
SHALLOW = .25
DEEP = .55
STEP = .10
INSET = 4
TINT = np.array([.85, .70, .52])


def extra_grooves():
    """Spaced folds and coat marks on the recessed face, in artwork coordinates."""
    return {
        "left ear fold": groove(1.10, (7.4, 21.8), ((10, 18.5), (13.5, 17.6), (17.1, 16.8))),
        "right ear fold": groove(1.15, (76.2, 22.5), ((81, 24), (84.5, 24), (89.3, 26.4))),
        "left brow": groove(.95, (29.5, 38.9), ((33, 36.1), (36.2, 36), (39.3, 37.5))),
        "right brow": groove(1.05, (46.3, 37.8), ((49.3, 36.5), (51.7, 36.6), (53.9, 37.5))),
        "forehead brindle": groove(1.05, (41, 24), ((42.5, 28.7), (43.4, 31.2), (44, 34))),
        "right temple": groove(1.10, (66.8, 32.2), ((66.3, 34.8), (66.8, 37.2), (68, 39.5))),
        "right cheek": groove(1.05, (61.5, 52.7), ((60.5, 55.6), (57.6, 56.4), (54.8, 58.3))),
        "upper muzzle mark": groove(.90, (39.9, 72.4), ((41, 73.4), (42.1, 73.6), (43.7, 73.5))),
        "lower muzzle mark": groove(.90, (39.4, 76.2), ((40.2, 76.7), (41.4, 77), (42.5, 77.2))),
    }


def build_surfaces(*, added_detail=False):
    profile, hole, original = shape_head(trace())
    wood = profile.difference(hole)
    accent = [Polygon(ring) for ring in original.interiors]
    left_upper = groove(1.45, (21.7, 41.6), ((24, 39.4), (27, 39.5), (29.4, 43)))
    right_upper = groove(1.65, (50.0, 43.7), ((55.1, 38.9), (60.7, 39.4), (64.6, 44.2)))
    marks = [left_upper.union(iris(25.4, 42.3, 2.4, 2.8)),
             right_upper.union(iris(56.9, 44.2, 3.2, 3.35)),
             translate(accent[4], yoff=.9), translate(accent[7], yoff=1.5),
             iris(24.0, 74.7, 1.55, .95), iris(31.5, 75.3, 1.65, 1.0),
             groove(1.35, (19.6, 73.7), ((20, 68), (31, 66.2), (36.9, 72.8))),
             groove(1.3, (21.2, 76.8), ((23.6, 81.1), (29, 83), (34.4, 78.3))),
             groove(1.25, (22.5, 84.3), ((26, 85.1), (28, 82.3), (31.2, 84.2)),
                    ((34.1, 85.5), (39, 87), (43.2, 85.9))),
             groove(1.05, (23.2, 52), ((24.5, 55), (23.5, 59), (21.2, 63))),
             groove(1.15, (68.4, 55), ((64.9, 60.3), (59.2, 62.5), (57.2, 66.9)))]
    # Combine nearly touching marks, then remove enclosed raised islands.
    deep = unary_union(marks).buffer(.62).buffer(-.62).union(unary_union(marks))
    deep = unary_union([Polygon(part.exterior).buffer(-.25).buffer(.25) for part in polygons(deep)])

    # Keep broad markings at stock height, soften their corners, and reserve
    # a continuous shallow floor around the deeper marks.
    protected = deep.buffer(1.45)
    accents = []
    for index in (0, 9, 11, 12, 13, 14, 18, 19):
        shaped = accent[index].difference(protected).buffer(-1.25).buffer(1.25)
        accents.extend(part for part in polygons(shaped) if part.area >= 18)
    engraving = Polygon(original.exterior).difference(unary_union(accents))
    # A detail may approach the portrait outline where the muzzle narrows.
    # Contain all deep geometry within the recessed floor.
    deep = deep.intersection(engraving.buffer(-1.20))
    deep = unary_union([part for part in polygons(deep) if part.area >= .30])
    if added_detail:
        extras = list(extra_grooves().values())
        assert all(engraving.covers(shape) and engraving.boundary.distance(shape) >= 1.25 for shape in extras)
        assert all(deep.distance(shape) >= 1.55 for shape in extras)
        assert all(a.distance(b) >= 1.55 for a, b in combinations(extras, 2))
        deep = unary_union([deep, *extras])
    surfaces = [wood.difference(engraving), engraving.difference(deep), deep]
    assert all(surface.is_valid and not surface.is_empty for surface in surfaces)
    assert all(a.intersection(b).area < 1e-7 for a, b in combinations(surfaces, 2))
    assert unary_union(surfaces).symmetric_difference(wood).area < 1e-6
    assert engraving.boundary.distance(deep) >= 1.19
    assert all(not part.interiors for part in polygons(deep))
    return profile.bounds[2:], surfaces


def mask_for(shape, size):
    mask = Image.new("L", size)
    draw = ImageDraw.Draw(mask)

    def pixels(ring):
        return [((x + INSET) / STEP, (y + INSET) / STEP) for x, y in ring.coords]

    for polygon in polygons(shape):
        draw.polygon(pixels(polygon.exterior), fill=255)
        for hole in polygon.interiors:
            draw.polygon(pixels(hole), fill=0)
    return np.asarray(mask) > 0


def render(width, height, surfaces, out, *, added_detail):
    size = (int((width + 2 * INSET) / STEP), int((height + 2 * INSET) / STEP))
    figure, (top, angled) = plt.subplots(1, 2, figsize=(13, 7),
                                       subplot_kw={"facecolor": "#f7f4ee"})
    position = angled.get_position()
    angled.remove()
    angled = figure.add_axes(position, projection="3d", proj_type="ortho", facecolor="#f7f4ee")
    figure.patch.set_facecolor("#f7f4ee")
    mask = mask_for(unary_union(surfaces), size)
    height_map = np.full(mask.shape, -STOCK_DEPTH)
    for surface, depth in zip(surfaces, (0, SHALLOW, DEEP), strict=True):
        height_map[mask_for(surface, size)] = -depth
    assert np.all(height_map[mask] >= -DEEP) and np.all(height_map[~mask] == -STOCK_DEPTH)

    # Tone changes come from recessed shading and directional light on the
    # same wood. Smoothing here represents the edge lighting, not CAM bevels.
    depth_map = np.clip(-height_map, 0, DEEP)
    softened = Image.fromarray(np.uint8(depth_map / DEEP * 255)).filter(ImageFilter.GaussianBlur(1.7))
    dy, dx = np.gradient(np.asarray(softened) / 255 * DEEP, STEP)
    slope = np.clip(.25 * dx - .32 * dy, -.25, .20)
    occlusion = 1 - .36 * (depth_map / DEEP)**.75
    xx, yy = np.meshgrid(np.arange(size[0])*STEP, np.arange(size[1])*STEP)
    grain = .014*np.sin(.59*yy + .12*np.sin(xx*.42)) + .008*np.sin(3.5*yy + xx*.1)
    colors = np.clip((occlusion + slope + grain)[..., None] * TINT, 0, 1)
    rgba = np.dstack([colors, mask.astype(float)])
    top.imshow(rgba, interpolation="antialiased")
    top.set_axis_off()
    top.set_title("Straight on", fontsize=13, pad=12, color="#3b3023")

    # Keep the fixed part silhouette and use actual floor elevations. The
    # oblique view scales height for legibility on a 100 mm ornament.
    stride = 3
    sl = (slice(None, None, stride),) * 2
    angled.plot_surface(xx[sl], -yy[sl], height_map[sl], facecolors=rgba[sl],
                        rstride=1, cstride=1, shade=False, linewidth=0, antialiased=False)
    angled.set_axis_off()
    angled.view_init(elev=48, azim=-70)
    angled.set_xlim(0, size[0]*STEP)
    angled.set_ylim(-size[1]*STEP, 0)
    angled.set_zlim(-STOCK_DEPTH, .1)
    angled.set_box_aspect((width, height, 9), zoom=1.22)
    angled.set_title("Angled · depth exaggerated", fontsize=13, pad=12, color="#3b3023")
    title = "Dog ornament · more detail in the recess" if added_detail else "Dog ornament · three levels in the same wood"
    figure.suptitle(title, y=.96, fontsize=18, color="#33271d")
    figure.subplots_adjust(left=.03, right=.97, top=.86, bottom=.07, wspace=.06)
    figure.savefig(out / "relief-preview.png", dpi=145, facecolor=figure.get_facecolor())
    plt.close(figure)


def main(*, added_detail=False):
    out = OUT.with_name("three-level-relief-detail") if added_detail else OUT
    (width, height), surfaces = build_surfaces(added_detail=added_detail)
    out.mkdir(exist_ok=True)
    # Each SVG path belongs to exactly one level. The identical fill color
    # keeps the editable plan neutral; group attributes carry the depths.
    groups = []
    for name, depth, surface in zip(("surface", "main-recess", "deep-detail"), (0, SHALLOW, DEEP), surfaces, strict=True):
        paths = "".join(f'<path d="{path_data(polygon)}"/>' for polygon in polygons(surface))
        groups.append(f'<g id="{name}" data-depth-mm="{depth}">{paths}</g>')
    (out / "geometry.svg").write_text(
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width:.3f}mm" height="{height:.3f}mm" '
        f'viewBox="0 0 {width:.3f} {height:.3f}" fill="#d9b385" fill-rule="evenodd">\n'
        + "\n".join(groups) + "\n</svg>\n", encoding="utf-8")
    evidence = {"design_preview": True, "overall_mm": [round(width, 3), round(height, 3)],
                "depths_mm_below_surface": [0, SHALLOW, DEEP],
                "areas_mm2": [round(surface.area, 2) for surface in surfaces],
                "minimum_remaining_stock_mm": round(STOCK_DEPTH - DEEP, 2),
                "minimum_shallow_margin_to_deep_detail_mm": round(unary_union(surfaces[1:]).boundary.distance(surfaces[2]), 3),
                "depths_are_provisional": True}
    if added_detail:
        _, baseline = build_surfaces()
        added = extra_grooves()
        evidence.update({"added_grooves": list(added),
                         "added_deep_area_mm2": round(surfaces[2].area - baseline[2].area, 2),
                         "minimum_spacing_around_added_grooves_mm": round(min(
                             min(shape.distance(baseline[2]) for shape in added.values()),
                             min(a.distance(b) for a, b in combinations(added.values(), 2))), 3)})
    (out / "geometry-report.json").write_text(json.dumps(evidence, indent=2) + "\n", encoding="utf-8")
    render(width, height, surfaces, out, added_detail=added_detail)
    print(json.dumps(evidence, indent=2))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--added-detail", action="store_true")
    main(added_detail=parser.parse_args().added_detail)
