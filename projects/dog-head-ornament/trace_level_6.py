"""Trace the approved two-tone portrait into dimensioned, editable artwork."""

import hashlib
import json
from pathlib import Path
from xml.etree import ElementTree as ET

import numpy as np
from PIL import Image
from PySide6.QtCore import Qt
from PySide6.QtGui import QImage, QPainter
from PySide6.QtSvg import QSvgRenderer
from shapely.affinity import affine_transform
from shapely.geometry import Point, box
from shapely.ops import unary_union


HERE = Path(__file__).resolve().parent
SOURCE = HERE / "level-6-approved.png"
DIAMETER = 100.0
HOLE_DIAMETER = 4.6
HOLE_Y = 6.9
# Measure the mockup's circular boundary and ignore the surrounding shadow.
MOCKUP_CENTER = (621, 626)
MOCKUP_DIAMETER = 1154


def trace():
    rgb = np.asarray(Image.open(SOURCE).convert("RGB"), dtype=np.int16)
    y, x = np.ogrid[:rgb.shape[0], :rgb.shape[1]]
    center_x, center_y = MOCKUP_CENTER
    inside = (x - center_x)**2 + (y - center_y)**2 < (0.48 * MOCKUP_DIAMETER)**2
    red, _, blue = np.moveaxis(rgb, 2, 0)
    # The mockup's hanger hole has a brown wall. Only trace below it.
    mask = (red < 165) & (red - blue > 38) & inside & (y > 180)
    scale = DIAMETER / MOCKUP_DIAMETER
    rows = []
    for row_y, row in enumerate(mask):
        edges = np.flatnonzero(np.diff(np.pad(row.astype(np.int8), 1)))
        for left, right in zip(edges[::2], edges[1::2], strict=True):
            rows.append(box(left, row_y, right, row_y + 1))
    # Union on the integer pixel grid so adjacent rows share exact edges.
    traced = affine_transform(unary_union(rows),
                              [scale, 0, 0, scale, 50 - center_x * scale, 50 - center_y * scale])
    traced = traced.simplify(0.10, preserve_topology=True)
    if traced.geom_type == "MultiPolygon":
        # Ignore threshold noise under roughly four source pixels.
        traced = unary_union([part for part in traced.geoms if part.area > 0.03])
    return traced


def path_data(polygon):
    rings = (polygon.exterior, *polygon.interiors)
    return " ".join("M " + " L ".join(f"{x:.3f} {y:.3f}" for x, y in ring.coords[:-1]) + " Z"
                    for ring in rings)


def main():
    geometry = trace()
    assert geometry.is_valid and geometry.geom_type == "Polygon"
    hole = Point(50, HOLE_Y).buffer(HOLE_DIAMETER / 2, quad_segs=64)
    disc = Point(50, 50).buffer(DIAMETER / 2, quad_segs=256)
    assert disc.contains(geometry) and not geometry.intersects(hole)

    svg = ET.Element("svg", xmlns="http://www.w3.org/2000/svg", width="100mm",
                     height="100mm", viewBox="0 0 100 100")
    ET.SubElement(svg, "title").text = "Dog-head ornament, approved refined level 6"
    ET.SubElement(svg, "path", id="blank", d=path_data(disc.difference(hole)),
                  fill="#f3dbad", **{"fill-rule": "evenodd"})
    ET.SubElement(svg, "path", id="engraving", d=path_data(geometry),
                  fill="#663918", **{"fill-rule": "evenodd"})
    svg_path = HERE / "level-6-artwork.svg"
    ET.indent(svg)
    ET.ElementTree(svg).write(svg_path, encoding="utf-8", xml_declaration=True)

    renderer = QSvgRenderer(str(svg_path))
    assert renderer.isValid()
    preview = QImage(900, 900, QImage.Format.Format_ARGB32_Premultiplied)
    preview.fill(Qt.GlobalColor.transparent)
    painter = QPainter(preview)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    renderer.render(painter)
    painter.end()
    assert preview.save(str(HERE / "level-6-artwork.png"))

    sensitivity = []
    for diameter in (0.2, 0.5, 1.0, 3.175):
        radius = diameter / 2
        reachable = geometry.buffer(-radius).buffer(radius).intersection(geometry)
        sensitivity.append({
            "idealized_footprint_mm": diameter,
            "area_unreached_mm2": round(geometry.difference(reachable).area, 3),
            "percent_unreached": round(100 * (1 - reachable.area / geometry.area), 3),
        })
    report = {
        "source_sha256": hashlib.sha256(SOURCE.read_bytes()).hexdigest(),
        "diameter_mm": DIAMETER,
        "hanger_hole_mm": HOLE_DIAMETER,
        "hanger_center_from_top_mm": HOLE_Y,
        "engraving_area_mm2": round(geometry.area, 3),
        "engraving_bounds_mm_from_top_left": [round(v, 3) for v in geometry.bounds],
        "minimum_disc_margin_mm": round(disc.boundary.distance(geometry), 3),
        "minimum_hanger_to_engraving_gap_mm": round(hole.distance(geometry), 3),
        "footprint_sensitivity": sensitivity,
        "note": "Idealized 2D reach only. Actual cutting paths, depth and finish depend on the confirmed setup.",
    }
    (HERE / "level-6-geometry.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
