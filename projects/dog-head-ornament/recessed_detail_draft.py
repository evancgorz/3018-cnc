"""Build the recessed-detail artwork and compare it with the original cut plan."""

import json
from itertools import combinations
from math import radians, tan

from shapely.affinity import scale
from shapely.geometry import LineString, Point, Polygon
from shapely.ops import unary_union

from compare_profiles import art, render, shape_head
from trace_level_6 import HERE, path_data, trace


OUT = HERE / "recessed-detail"
BROAD_CORNER_RADIUS = 1.5875  # Preserve the rounded shapes from the comparison draft.
WEB_TARGET = 2.0  # Draft layout target for this plywood, pending a finishing test.


def curve(start, *segments):
    points = [start]
    for a, b, end in segments:
        x, y = points[-1]
        for i in range(1, 21):
            t = i / 20
            u = 1 - t
            points.append((u**3*x + 3*u*u*t*a[0] + 3*u*t*t*b[0] + t**3*end[0],
                           u**3*y + 3*u*u*t*a[1] + 3*u*t*t*b[1] + t**3*end[1]))
    return points


def pocket(start, *segments):
    return Polygon(curve(start, *segments))


def groove(width, start, *segments):
    return LineString(curve(start, *segments)).buffer(width / 2, quad_segs=12)


def iris(x, y, rx, ry):
    return scale(Point(x, y).buffer(1, quad_segs=24), xfact=rx, yfact=ry)


def artwork():
    broad = {
        "left-ear-shadow": pocket((9, 24), ((10, 19), (16, 17), (22, 15)),
            ((23, 14.5), (24, 16), (23, 17.5)), ((19, 22), (15, 27), (13, 31)),
            ((11, 33), (8, 27), (9, 24))),
        "right-ear-shadow": pocket((74, 19), ((81, 21), (89, 22), (93, 25)),
            ((95, 27), (88, 31), (83, 35)), ((80, 39), (77, 40), (76, 36)),
            ((76, 29), (73, 24), (72, 22)), ((71, 20), (72, 18.5), (74, 19))),
        "nose": pocket((18.5, 73), ((19, 69), (25, 67), (31, 69)),
            ((37, 71), (38, 74), (33, 78)), ((29, 82), (25, 82), (21, 78.5)),
            ((19, 77), (18, 75), (18.5, 73))),
    }
    fine = {
        "left-ear-fold": groove(1.10, (29.5, 12), ((26.5, 18), (22, 24), (18.5, 33))),
        "right-ear-fold": groove(1.10, (67, 17), ((71, 25), (70, 38), (76, 44))),
        "brow-left": groove(1.15, (22, 37), ((25, 34.5), (29, 34), (32, 36))),
        "brow-right": groove(1.15, (49, 37), ((55, 34), (60, 34.7), (64, 39))),
        "left-eye": groove(1.35, (20.8, 43), ((23, 40.5), (27.4, 40.6), (30, 44.1)))
            .union(iris(25.2, 43, 2.0, 2.6)),
        "right-eye": groove(1.5, (49.5, 44), ((54.8, 39.7), (61.5, 40.4), (65, 45.2)))
            .union(iris(57.2, 43.3, 2.65, 3)),
        "left-lower-lid": groove(.95, (21.7, 47.8), ((23.2, 49.4), (26.4, 49.9), (28.8, 48.7))),
        "right-lower-lid": groove(1, (52.1, 48.9), ((55, 52), (60.5, 52.2), (63.4, 49.5))),
        "forehead-high": groove(1.35, (30, 22), ((34, 20), (39, 19), (44, 19.5))),
        "forehead-low": groove(1.25, (28, 29.5), ((32, 27), (36, 26), (40, 26))),
        "forehead-right": groove(1.35, (48, 24), ((53, 22.4), (58, 24), (61.8, 27.5))),
        "left-muzzle": groove(1.2, (23, 54.4), ((24.4, 57), (22.5, 60), (20.3, 64))),
        "bridge": groove(1.25, (37.5, 45.5), ((39.5, 52), (34.5, 59), (32, 64))),
        "cheek": groove(1.45, (67, 51.7), ((64, 59), (58.5, 60), (54, 65)),
            ((51, 69), (51.5, 75), (47, 79))),
        "jaw": groove(1.40, (70.5, 60.4), ((66, 74), (58, 79.5), (50, 82.5))),
        "mouth": groove(1.5, (22, 83), ((25, 85.5), (27, 84), (30, 83.5)),
            ((33, 83), (36.5, 87), (43, 86))),
    }
    broad = {name: shape.buffer(-BROAD_CORNER_RADIUS).buffer(BROAD_CORNER_RADIUS).intersection(shape)
             for name, shape in broad.items()}
    return broad, fine


def paths(features, color):
    return "\n".join(f'<path id="{name}" fill="{color}" d="{path_data(shape)}"/>'
                     for name, shape in features.items())


def main():
    profile, hole, original = shape_head(trace())
    wood = profile.difference(hole)
    broad, fine = artwork()
    features = broad | fine
    assert all(shape.geom_type == "Polygon" and shape.is_valid and not shape.is_empty
               and not shape.interiors for shape in features.values())
    cuts = unary_union(list(features.values()))
    retained = wood.difference(cuts)
    assert retained.is_valid and retained.geom_type == "Polygon", "An engraving isolated a sliver of wood"
    web, pair = min((a.distance(b), (name, other))
                    for (name, a), (other, b) in combinations(features.items(), 2))
    edge, edge_feature = min((wood.boundary.distance(shape), name) for name, shape in features.items())
    assert wood.covers(cuts) and min(web, edge) >= WEB_TARGET, (web, pair, edge, edge_feature)

    broad_area = sum(shape.area for shape in broad.values())
    fine_area = sum(shape.area for shape in fine.values())
    v_area = broad_area + fine_area
    revised = (f'<path id="profile" fill="#f3dbad" fill-rule="evenodd" d="{path_data(wood)}"/>\n'
               f'<g id="v-broad-recesses">{paths(broad, "#754722")}</g>\n'
               f'<g id="v-detail">{paths(fine, "#5f3618")}</g>')
    OUT.mkdir(exist_ok=True)
    width, height = profile.bounds[2:]
    (OUT / "artwork.svg").write_text(
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width:.3f}mm" height="{height:.3f}mm" '
        f'viewBox="0 0 {width:.3f} {height:.3f}">\n{revised}\n</svg>\n', encoding="utf-8")
    comparison = OUT / "comparison.svg"
    comparison.write_text(
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 260 140">\n'
        '<rect width="260" height="140" fill="#f5f1ea"/>\n'
        f'<g transform="translate(15 13)">{art(profile, hole, original, "data-part")}</g>\n'
        f'<g transform="translate(145 13)">{revised}</g>\n</svg>\n', encoding="utf-8")
    render(comparison, ("Original level 6", "V-bit-only engraving revision"))

    report = {
        "draft_web_target_mm": WEB_TARGET,
        "minimum_inter_feature_web_mm": round(web, 3),
        "closest_features": pair,
        "minimum_to_profile_or_hanger_mm": round(edge, 3),
        "closest_to_profile_or_hanger": edge_feature,
        "detached_retained_detail_islands": 0,
        "original_all_v_bit_area_mm2": round(original.area, 2),
        "flat_bit_operations": ["ribbon hole", "outer profile"],
        "revised_v_bit_broad_area_mm2": round(broad_area, 2),
        "revised_v_bit_fine_area_mm2": round(fine_area, 2),
        "revised_v_bit_total_area_mm2": round(v_area, 2),
        "v_bit_area_reduction_percent": round(100*(1 - v_area/original.area), 1),
        "v_bit_full_depth_width_mm_at_0_45_depth": round(.1 + 2*.45*tan(radians(15)), 3),
    }
    (OUT / "geometry-report.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
