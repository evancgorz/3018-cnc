"""Prepare a finer, photo-guided relief and an offline FreeCAD preview plan."""

from hashlib import sha256
from itertools import combinations
import json

from shapely.affinity import affine_transform
from shapely.geometry import LineString, Polygon
from shapely.ops import nearest_points, unary_union

from bold_durable_draft import polygons
from compare_profiles import shape_head
from prepare_cam_plan import region
from recessed_detail_draft import groove, iris, pocket
from trace_level_6 import HERE, path_data, trace


OUT = HERE / "detailed-portrait"
PREVIOUS = HERE / "three-level-relief-detail/cam-preview-strong-tabs/plan.json"
SHALLOW = .20
DEEP = .40


def face():
    # Coordinates in millimeters from the upper-left of the existing silhouette.
    # The eye on the left sits further into shadow. The nearer eye shows its
    # lower lid and the muzzle turns toward the left in the reference.
    marks = {
        "far upper lid and iris": groove(1.20, (20.3, 42.4),
            ((23.4, 39.2), (27.5, 39.4), (31.0, 43.0))).union(iris(25.3, 41.7, 2.35, 1.70)),
        "far lower lid": groove(.72, (21.5, 44.6),
            ((23.1, 46.4), (27.0, 46.8), (29.7, 45.2))),
        "near upper lid and iris": groove(1.16, (48.0, 44.2),
            ((52.0, 40.0), (59.1, 39.4), (63.9, 43.6))).union(iris(56.8, 43.2, 2.55, 2.12)),
        "near lower lid": groove(.83, (49.0, 46.4),
            ((53.3, 49.9), (60.6, 49.5), (63.7, 45.5))),
        "far brow edge": groove(.95, (20.2, 37.2), ((22.1, 34.9), (27.6, 35.1), (32.7, 38.5))),
        "near brow edge": groove(1.00, (47.5, 38.6), ((50.5, 35.6), (57.3, 34.4), (61.1, 37.0))),
        "left nostril": pocket((20.0, 73.4), ((21.0, 71.0), (24.3, 71.2), (26.2, 73.3)),
            ((24.1, 73.2), (22.7, 75.0), (21.4, 75.6)), ((20.2, 75.2), (19.9, 74.4), (20.0, 73.4))),
        "right nostril": pocket((28.4, 73.6), ((30.5, 72.0), (33.3, 72.4), (34.5, 73.8)),
            ((34.1, 75.3), (32.8, 75.9), (31.6, 75.1)), ((30.8, 74.8), (29.4, 74.0), (28.4, 73.6))),
        "nose bridge edge": groove(.83, (19.9, 70.5), ((24.9, 66.2), (31.3, 67.5), (35.7, 71.3))),
        "nose base": groove(.86, (21.3, 77.7), ((23.7, 80.3), (29.8, 81.4), (34.2, 77.5))),
        "upper lip and philtrum": groove(1.02, (26.7, 81.4),
            ((26.8, 82.5), (27.3, 83.7), (28.3, 84.4))).union(groove(1.10, (20.0, 83.9),
            ((23.4, 85.6), (26.0, 84.5), (28.3, 84.4)), ((34.3, 84.0), (38.6, 88.0), (47.1, 81.5)))),
        "lower lip": groove(.80, (24.1, 88.0), ((30.3, 90.2), (37.7, 89.0), (42.6, 87.0))),
        "left ear crease": groove(1.10, (10.2, 25.0),
            ((11.8, 21.1), (17.3, 18.8), (22.5, 17.6)), ((19.4, 21.0), (16.9, 25.7), (16.7, 29.4))),
        "right ear crease": groove(1.12, (70.0, 22.0),
            ((73.2, 24.2), (74.7, 28.8), (76.3, 34.9))),
        "right ear tip fold": groove(.92, (77.0, 24.1), ((81.7, 26.2), (86.3, 25.2), (90.3, 28.2))),
        "left bridge": groove(.85, (24.0, 51.1), ((25.2, 55.1), (23.2, 59.9), (21.7, 62.9))),
        "right bridge": groove(.95, (54.4, 52.7), ((52.3, 56.6), (47.4, 58.3), (44.8, 61.1))),
        "right jowl": groove(1.15, (70.1, 51.0), ((69.0, 61.4), (63.5, 70.1), (54.5, 76.2)),
            ((53.6, 77.1), (52.5, 78.5), (51.1, 79.1))),
        "jowl turn": groove(.85, (66.7, 68.4), ((65.2, 73.2), (59.7, 79.7), (51.5, 84.1))),
    }
    # Short, nonuniform brindle strokes follow the forehead and cheek planes.
    coat = (
        ((29, 19), (31.8, 21), (30.3, 25), (33.2, 28)),
        ((34.7, 19.1), (33.9, 22.4), (36.1, 25.5), (37.4, 29.4)),
        ((40.1, 20), (38.4, 23), (41.4, 26.3), (41.1, 32.9)),
        ((45.1, 21.5), (47.3, 24), (44.6, 25.6), (46.1, 29.7)),
        ((50.9, 23), (49.5, 26.2), (53.0, 27.6), (51.9, 31.4)),
        ((56.2, 23.3), (58.2, 25.6), (54.7, 28.5), (56.5, 32.1)),
        ((60.9, 23.4), (61.5, 25.2), (59.6, 28.9), (61.8, 31.7)),
        ((65.2, 24.4), (63.9, 28.4), (65.1, 32.2), (66.3, 35.2)),
        ((69.8, 32.5), (68.4, 35.4), (69.6, 38.9), (70.1, 40.3)),
        ((66.8, 39.7), (65.7, 41.4), (67.4, 44.0), (66.3, 46.6)),
        ((32.3, 46.2), (35.5, 49.4), (31.8, 53.0), (33.1, 57.9)),
        ((39.1, 49.6), (37.1, 52.5), (39.3, 55.1), (37.5, 60.3)),
        ((45.1, 49.1), (44.4, 52.6), (41.3, 54.2), (42.0, 57.1)),
        ((59.5, 52.8), (58.4, 56), (56.8, 59.2), (54.2, 60.9)),
        ((64.4, 51.2), (63.7, 54), (62.1, 57.5), (60.3, 59.1)),
        ((64.5, 59.9), (62.5, 63), (60.8, 65.3), (58.4, 66.6)),
        ((56.4, 65.3), (54.8, 66.9), (52.4, 69.0), (50.8, 69.5)),
        ((58.9, 69.6), (56.6, 70.8), (55.7, 72.9), (53.8, 73.8)),
        ((29.3, 58.9), (28.7, 61), (27.2, 63.6), (25.9, 64.5)),
        ((40.3, 62.5), (38.8, 63.9), (40.6, 65.5), (41.4, 66.9)),
    )
    marks.update({f"coat stroke {i}": groove(.76 + .06 * (i % 3), start, (a, b, end))
                  for i, (start, a, b, end) in enumerate(coat, 1)})
    whiskers = ((37.8, 73.8), (40.7, 74.7), (43.9, 75.2), (47.1, 74.9),
                (36.9, 77.0), (39.8, 78.1), (43.1, 78.9), (46.1, 78.1))
    marks.update({f"whisker pore {i}": iris(x, y, .53 + .06 * (i % 2), .43)
                  for i, (x, y) in enumerate(whiskers, 1)})
    return marks


def main():
    profile, hole, original = shape_head(trace())
    width, height = profile.bounds[2:]
    allowable = Polygon(original.exterior).buffer(-.35)
    marks = {}
    deep = Polygon()
    for name, design in face().items():
        # Protect the shallow floor between distinct deep cuts.
        mark = design.intersection(allowable.buffer(-1.15)).difference(deep.buffer(.95))
        mark = mark.buffer(-.24).buffer(.24)
        mark = unary_union([p for p in polygons(mark) if p.area >= .30])
        assert not mark.is_empty, name
        marks[name] = mark
        deep = deep.union(mark)

    masses = [
        pocket((8.8, 24.2), ((10, 18), (19, 15), (25, 14.0)),
               ((21, 21), (18, 26), (17, 33.8)), ((12, 34), (9, 29), (8.8, 24.2))),
        pocket((70.5, 20.2), ((78, 20), (90, 23), (93, 27.4)),
               ((90, 31), (84, 34), (77, 37.5)), ((73.5, 34), (73, 26), (70.5, 20.2))),
        pocket((17.7, 73.5), ((17.9, 69.2), (24, 65.2), (31.7, 67)),
               ((35.7, 68), (39, 72.8), (36.2, 76.8)), ((31, 84), (23, 82), (19, 78)),
               ((18, 77), (17.5, 75), (17.7, 73.5))),
        pocket((68.6, 50.6), ((73, 53.4), (70.2, 64.5), (66.9, 69)),
               ((62, 77), (57.5, 80), (50.7, 83)), ((53.3, 76), (62.7, 71), (68.6, 50.6))),
    ]
    # Merge shallow patches that would leave thin raised strips. Remove enclosed
    # islands so the nose and eyes read through changes in depth.
    shallow = unary_union([deep.buffer(1.14), *masses]).intersection(allowable)
    shallow = shallow.buffer(.92).buffer(-.92).union(shallow).intersection(allowable)
    while close_pair := next(((a, b) for a, b in combinations(polygons(shallow), 2)
                              if a.distance(b) < 1.70), None):
        bridge = LineString(nearest_points(*close_pair)).buffer(1.05).intersection(allowable)
        joined = shallow.union(bridge).buffer(.50).buffer(-.50).union(shallow).intersection(allowable)
        assert len(polygons(joined)) < len(polygons(shallow))
        shallow = joined
    shallow = unary_union([Polygon(p.exterior) for p in polygons(shallow)])
    assert shallow.difference(allowable).area < .00001
    assert shallow.boundary.distance(deep) >= 1.12
    assert min(a.distance(b) for a, b in combinations(marks.values(), 2)) >= .94
    assert min(a.distance(b) for a, b in combinations(polygons(shallow), 2)) >= 1.70
    assert shallow.is_valid and deep.is_valid

    OUT.mkdir(exist_ok=True)
    art = OUT / "geometry.svg"
    wood = profile.difference(hole)
    surfaces = (wood.difference(shallow), shallow.difference(deep), deep)
    layer_tags = []
    for name, depth, geometry in zip(("surface", "shallow", "detail"), (0, SHALLOW, DEEP), surfaces, strict=True):
        paths = "".join(f'<path d="{path_data(p)}"/>' for p in polygons(geometry))
        layer_tags.append(f'<g id="{name}" data-depth-mm="{depth}">{paths}</g>')
    art.write_text(f'<svg xmlns="http://www.w3.org/2000/svg" width="{width:.3f}mm" height="{height:.3f}mm" '
                   f'viewBox="0 0 {width:.3f} {height:.3f}" fill="#d9b385" fill-rule="evenodd">\n'
                   + "\n".join(layer_tags) + "\n</svg>\n", encoding="utf-8")

    plan = json.loads(PREVIOUS.read_bytes())
    clear_x, clear_y = plan["setup"]["required_clear_area_xy_mm"]
    x0, y0 = (clear_x - width) / 2, (clear_y + height) / 2

    def work(shape):
        return affine_transform(shape, [1, 0, 0, -1, x0, y0])

    shallow_stage, deep_stage, hanger, cutout = plan["stages"]
    for stage, label, geometry, depth, diameter, stepover in (
        (shallow_stage, "Shallow facial and ear planes", shallow, SHALLOW, .208, 46),
        (deep_stage, "Lids, nose, muzzle and brindle detail", deep, DEEP, .315, 30),
    ):
        stage.update(name=label, depth_mm=depth, stepdown_mm=.20, planning_diameter_mm=diameter,
                     regions=[region(p) for p in polygons(work(geometry).simplify(.025))])
        # Both nominal XY steps are below the 0.10 mm flat tip width.
        stage["pocket"].update(pattern="Offset", stepover_percent=stepover)
    plan["stages"] = [shallow_stage, deep_stage, hanger, cutout]
    plan.pop("previous_preview_report_sha256", None)
    plan["source_sha256"] = sha256(art.read_bytes()).hexdigest()
    plan["unconfirmed"] = [
        "Confirm sharp V-bit and zero consistency. Validate speed, feed and face veneer on a same-stock test.",
        "Engraving feed, plunge and spindle command in this geometry preview are historical estimates only.",
        "Approve the exact portrait and subsequent machining settings before posting.",
    ]
    plan["artwork_checks"] = {
        "shallow_area_mm2": round(shallow.area, 2),
        "detail_area_mm2": round(deep.area, 2),
        "minimum_tab_core_mm": 1.20,
        "added_grooves": {name: region(work(max(polygons(shape), key=lambda p: p.area)))
                          for name, shape in marks.items()},
    }
    (OUT / "cam-plan.json").write_text(json.dumps(plan, indent=2) + "\n", encoding="utf-8")
    print(f"{len(marks)} features; shallow floor {shallow.area:.1f} mm²; deep detail {deep.area:.1f} mm²")


if __name__ == "__main__":
    main()

