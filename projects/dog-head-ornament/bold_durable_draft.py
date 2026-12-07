"""Preserve the original portrait and move fragile details into the recess."""

import json

from shapely.geometry import Polygon, box
from shapely.ops import unary_union

from compare_profiles import art, render, shape_head
from recessed_detail_draft import artwork, groove, iris, paths
from trace_level_6 import HERE, path_data, trace


OUT = HERE / "bold-durable-open-eyes"
WEB_RADIUS = 1.10


def polygons(shape):
    if shape.geom_type == "Polygon":
        return [] if shape.is_empty else [shape]
    return [part for part in shape.geoms if part.geom_type == "Polygon" and not part.is_empty]


def main():
    profile, hole, original = shape_head(trace())
    wood = profile.difference(hole)
    broad_artwork, _ = artwork()
    detail = {
        "nose": broad_artwork["nose"],
        "mouth": groove(1.18, (23.2, 83.2), ((26.5, 84.1), (28, 82.7), (30, 83.7)),
                        ((33, 84.5), (36.8, 87), (41.3, 86.6))),
    }
    accents = [Polygon(ring) for ring in original.interiors]
    eyes = {
        "left-upper-lid-recess": accents[10],
        "left-lower-lid-recess": accents[7],
        "right-upper-lid-recess": accents[9].intersection(box(48, 39.5, 67, 47)),
        "right-lower-lid-recess": accents[4],
    }
    eyes = {name: max(polygons(shape.buffer(-.42).buffer(.42)), key=lambda part: part.area)
            for name, shape in eyes.items()}
    pupils = {
        "left-pupil-recess": iris(25.15, 43.65, 2.25, 2.75),
        "right-pupil-recess": iris(57.0, 45.5, 3.2, 3.25),
    }
    nostrils = {
        "left-nostril-recess": iris(22.3, 75.25, 1.5, .95),
        "right-nostril-recess": iris(31.25, 75.8, 1.65, 1.0),
    }
    assert all(detail["nose"].covers(shape) for shape in nostrils.values())
    # Follow the original lid shapes as shallow cuts and truncate fragile tips.
    # The pupils cut deeper, with no raised pinpoint glints.
    shallow = {**eyes, "nose-sheen-recess": accents[2].buffer(-.95).buffer(.95),
               "left-muzzle-recess": accents[3].buffer(-.8).buffer(.8)}
    relief_details = unary_union([*detail.values(), *shallow.values(), *pupils.values()])
    retained_accents = []
    for index in (0, 9, 11, 12, 13, 14, 18, 19):
        shape = accents[index].difference(relief_details.buffer(1.25))
        rounded = shape.buffer(-WEB_RADIUS).buffer(WEB_RADIUS).intersection(shape)
        retained_accents.extend(part for part in polygons(rounded) if part.area >= 12)
    base_recess = Polygon(original.exterior).difference(unary_union(retained_accents))
    assert base_recess.is_valid and base_recess.geom_type == "Polygon"
    assert all(base_recess.covers(shape) and shape.is_valid and not shape.is_empty
               for shape in (detail | shallow | pupils).values())
    assert all(base_recess.boundary.distance(shape) >= .60 for shape in detail.values())
    assert wood.covers(base_recess)

    # The artwork shades show depth hierarchy only. Native cutter sweeps have
    # their own review gate, including the widths of remaining wood at depth.
    revised = (f'<path id="profile" fill="#f3dbad" fill-rule="evenodd" d="{path_data(wood)}"/>\n'
               f'<g id="v-bit-main-field" fill-rule="evenodd">'
               f'{paths({"base-recess": base_recess}, "#764925")}</g>\n'
               f'<g id="v-bit-deeper-marks">{paths(detail, "#543219")}</g>\n'
               f'<g id="v-bit-deeper-pupils-and-nostrils">{paths(pupils | nostrils, "#38200f")}</g>\n'
               f'<g id="v-bit-shallow-marks">{paths(shallow, "#dbb27e")}</g>')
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
    render(comparison, ("Original engraving", "Revision · open eyes and defined muzzle"))

    report = {
        "artwork_only": True,
        "engraving_tool": "30-degree V-bit with 0.1 mm tip",
        "flat_bit_operations": ["ribbon hole", "outer profile"],
        "base_recess_mm2": round(base_recess.area, 2),
        "nested_detail_mm2": round(relief_details.area, 2),
        "no_raised_eye_glints": True,
        "eye_recess_size_mm": {name: [round(x1 - x0, 2), round(y1 - y0, 2)]
                               for name, shape in eyes.items() for x0, y0, x1, y1 in [shape.bounds]},
        "original_retained_accents": len(original.interiors),
        "revised_retained_accents": len(retained_accents),
        "retained_accents_area_mm2_min": round(min(part.area for part in retained_accents), 2),
        "retained_accent_rounding_radius_mm": WEB_RADIUS,
        "nested_detail_edge_gap_mm_min": round(min(base_recess.boundary.distance(shape) for shape in detail.values()), 3),
    }
    (OUT / "geometry-report.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
