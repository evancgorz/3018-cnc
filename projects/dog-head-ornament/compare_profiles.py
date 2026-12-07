"""Compare the round and head-shaped layouts at the same finished width."""

import os
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont
from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QImage, QPainter
from PySide6.QtSvg import QSvgRenderer
from shapely.affinity import scale, translate
from shapely.geometry import LineString, Point, Polygon

from trace_level_6 import DIAMETER, HERE, HOLE_DIAMETER, HOLE_Y, path_data, trace


BORDER = 4.0
EYE_RADIUS = 6.5
PROFILE_BIT_RADIUS = 3.175 / 2


def shape_head(portrait):
    width = portrait.bounds[2] - portrait.bounds[0]
    factor = (DIAMETER - 2 * BORDER) / width
    portrait = scale(portrait, xfact=factor, yfact=factor, origin=(0, 0))
    # Use the outside of the traced face, preserving uncut features in the engraving.
    border = Polygon(portrait.exterior).buffer(BORDER, quad_segs=32)
    # Use the blank's planar centroid to place the hanger near its balance axis.
    # The real hanging angle will depend on the mass of the finished piece.
    x = border.centroid.x
    forehead = border.intersection(LineString([(x, -200), (x, 200)])).bounds[1]
    hole_y = forehead - 5.0
    tab = LineString([(x, hole_y), (x, forehead + EYE_RADIUS)]).buffer(EYE_RADIUS, quad_segs=32)
    trim = border.union(tab)
    profile = trim.buffer(2.0, quad_segs=24).buffer(-2.0, quad_segs=24).union(trim).simplify(0.015)

    left, top, *_ = profile.bounds
    profile = translate(profile, -left, -top)
    portrait = translate(portrait, -left, -top)
    hole = Point(x - left, hole_y - top).buffer(HOLE_DIAMETER / 2, quad_segs=64)
    assert profile.is_valid and profile.geom_type == "Polygon"
    assert profile.contains(portrait) and profile.contains(hole) and hole.disjoint(portrait)
    return profile, hole, portrait


def art(profile, hole, portrait, attribute="id"):
    return (
        f'<path {attribute}="profile" d="{path_data(profile.difference(hole))}" fill="#f3dbad" fill-rule="evenodd"/>'
        f'<path {attribute}="engraving" d="{path_data(portrait)}" fill="#663918" fill-rule="evenodd"/>'
    )


def render(svg: Path, labels):
    renderer = QSvgRenderer(str(svg))
    assert renderer.isValid()
    preview = QImage(1560, 840, QImage.Format.Format_ARGB32_Premultiplied)
    preview.fill(Qt.GlobalColor.white)
    painter = QPainter(preview)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    renderer.render(painter, QRectF(0, 0, preview.width(), preview.height()))
    painter.end()
    rgba = preview.convertToFormat(QImage.Format.Format_RGBA8888)
    canvas = Image.frombytes("RGBA", (rgba.width(), rgba.height()), bytes(rgba.constBits()))
    caption = ImageDraw.Draw(canvas)
    font = ImageFont.truetype(str(Path(os.environ["WINDIR"]) / "Fonts" / "segoeui.ttf"), 30)
    for center_x, label in zip((390, 1170), labels, strict=True):
        caption.text((center_x, 748), label, anchor="mm", font=font, fill="#33271d")
    canvas.save(svg.with_suffix(".png"))


def main():
    portrait = trace()
    profile, hole, shaped_portrait = shape_head(portrait)
    width, height = profile.bounds[2:]
    outline_clearance = profile.boundary.distance(shaped_portrait)
    hole_web = profile.boundary.distance(hole)
    engraving_gap = hole.distance(shaped_portrait)
    center = hole.centroid
    assert abs(width - DIAMETER) < 0.02
    assert outline_clearance >= BORDER - 0.025 and hole_web >= 4.0 and engraving_gap >= 4.0
    print(f"Head profile {width:.2f} × {height:.2f} mm")
    print(f"Minimum wood border {outline_clearance:.2f} mm, hanger web {hole_web:.2f} mm, "
          f"hole-to-engraving gap {engraving_gap:.2f} mm")
    print(f"Hole center ({center.x:.2f}, {center.y:.2f}) mm from top left")
    print(f"Outside profile cutter sweep envelope (before workholding): "
          f"{width + 4 * PROFILE_BIT_RADIUS:.2f} × {height + 4 * PROFILE_BIT_RADIUS:.2f} mm")

    (HERE / "level-6-head-profile.svg").write_text(
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width:.3f}mm" height="{height:.3f}mm" '
        f'viewBox="0 0 {width:.3f} {height:.3f}">\n'
        f'<title>Dog-head ornament, level 6 silhouette draft</title>\n'
        f'{art(profile, hole, shaped_portrait)}\n</svg>\n', encoding="utf-8")

    round_profile = Point(50, 50).buffer(DIAMETER / 2, quad_segs=128)
    round_hole = Point(50, HOLE_Y).buffer(HOLE_DIAMETER / 2, quad_segs=64)
    shaped_top = 13 + (DIAMETER - height) / 2
    comparison = HERE / "level-6-profile-comparison.svg"
    comparison.write_text(
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 260 140">\n'
        '<rect width="260" height="140" fill="#f5f1ea"/>\n'
        f'<g transform="translate(15 13)">{art(round_profile, round_hole, portrait, "data-part")}</g>\n'
        f'<g transform="translate(145 {shaped_top:.3f})">{art(profile, hole, shaped_portrait, "data-part")}</g>\n'
        '</svg>\n', encoding="utf-8")
    render(comparison, ("Round · Ø 100 mm", f"Head-shaped · {width:.0f} × {height:.1f} mm"))


if __name__ == "__main__":
    main()
