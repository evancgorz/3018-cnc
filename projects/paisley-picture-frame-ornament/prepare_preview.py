"""Convert the approved SVG layouts into offline FreeCAD preview plans."""

import argparse
import hashlib
import json
from pathlib import Path
import re
from xml.etree import ElementTree as ET

from shapely import affinity, box
from shapely.geometry import LineString, Point, Polygon
from shapely.geometry.polygon import orient

HERE = Path(__file__).resolve().parent
STOCK = [203.2, 152.4, 3.25]
FLAT = 3.175
THROUGH = 3.60
TAB_FLOOR = 2.00
SVG = "{http://www.w3.org/2000/svg}"
POCKET = {"pattern": "Offset", "stepover_percent": 55,
          "min_travel": True, "keep_tool_down": True}


def path_points(data):
    commands = re.findall(r"([MCLZ])([^MCLZ]*)", data)
    if "".join(command + args for command, args in commands) != data:
        raise ValueError("Unexpected SVG path commands")
    points = []
    for command, args in commands:
        values = list(map(float, args.split()))
        match command, values:
            case ("M" | "L"), [x, y]:
                points.append((x, y))
            case "C", [ax, ay, bx, by, cx, cy]:
                x, y = points[-1]
                for index in range(1, 65):
                    t = index / 64
                    s = 1 - t
                    points.append((s**3*x + 3*s*s*t*ax + 3*s*t*t*bx + t**3*cx,
                                   s**3*y + 3*s*s*t*ay + 3*s*t*t*by + t**3*cy))
            case "Z", []:
                if points[-1] != points[0]:
                    points.append(points[0])
            case _:
                raise ValueError(f"Unexpected SVG path segment: {command} {args}")
    return points


def geometry(node):
    attrs = node.attrib
    tag = node.tag.removeprefix(SVG)
    if tag == "circle":
        return Point(float(attrs["cx"]), float(attrs["cy"])).buffer(
            float(attrs["r"]), quad_segs=24
        )
    if tag == "rect":
        x, y, width, height, r = (float(attrs[k]) for k in ("x", "y", "width", "height", "rx"))
        return box(x+r, y+r, x+width-r, y+height-r).buffer(r, quad_segs=24)
    if tag == "path":
        points = path_points(attrs["d"])
        if "stroke-width" in attrs:
            return LineString(points).buffer(float(attrs["stroke-width"])/2, quad_segs=24)
        return Polygon(points)
    raise ValueError(f"Unexpected SVG feature: {tag}")


def region(shape):
    shape = orient(shape.simplify(.008, preserve_topology=True), sign=1)
    if shape.is_empty or not shape.is_valid:
        raise ValueError("Invalid CAM region")

    def ring(loop):
        return [[round(x, 5), round(y, 5)] for x, y in loop.coords]

    return {"outer": ring(shape.exterior), "holes": [ring(hole) for hole in shape.interiors]}


def layer(root, name):
    group = root.find(f".//{SVG}g[@id='{name}']")
    if group is None:
        raise ValueError(f"Missing SVG layer {name}")
    return [geometry(node) for node in group.iter()
            if node.tag in {SVG + title for title in ("path", "circle", "rect")}]


def transform(shape, sheet_y):
    # Put the 8 in direction on the longer machine axis.
    return affinity.affine_transform(shape, [0, -1, 1, 0, STOCK[0]-sheet_y, STOCK[1]/2])


def pocket(name, shapes, depth, **settings):
    stage = {"name": name, "mode": "pocket", "depth_mm": depth,
             "stepdown_mm": .35, "diameter_mm": FLAT, "feed_mm_min": 90,
             "plunge_mm_min": 25, "spindle_rpm": 1000, "pocket": POCKET,
             "regions": [region(shape) for shape in shapes]}
    stage.update(settings)
    return stage


def prepare(source):
    svg = ET.parse(source).getroot()
    wallet = source.parent.name == "wallet-photo"
    final_layout = source.stem == "counterclockwise"
    stock_y_offset = 0 if final_layout else 16.5
    stock = [152.4, 203.2 - stock_y_offset, 3.25] if wallet and not final_layout else STOCK
    if wallet:
        positions = {}
        for name in ("front", "back"):
            node = svg.find(f".//{SVG}g[@id='{name}']")
            positions[name] = tuple(map(float, node.get("transform").removeprefix("translate(").removesuffix(")").split()))

        def place(shape, label):
            x, y = positions[label]
            if label == "back" and not final_layout:
                y -= 1.0
            return affinity.affine_transform(shape, [1, 0, 0, -1, x, stock[1] - y])
    else:
        def place(shape, label):
            return transform(shape, {"front": 4.2, "back": 103.75}[label])

    v_bit = source.stem == "v-bit-engraving" or final_layout
    detail = [place(shape, "front") for shape in layer(svg, "recessed-details")]
    if v_bit:
        stages = [pocket("Fine V-bit engraving", detail, .55, mode="v-pocket",
                         angle_deg=30, tip_mm=.1, planning_diameter_mm=.396,
                         stepdown_mm=.15, feed_mm_min=300, plunge_mm_min=60)]
    else:
        stages = [pocket("Flat-bit recessed curls and flourishes", detail, .80)]
    if v_bit and wallet:
        stages.append(pocket("Flat-bit recessed dots above the photo",
                             [place(shape, "front") for shape in layer(svg, "flat-recessed-details")], .80))
    relief = layer(svg, "through-details")
    stages.append(pocket("Decorative through-cuts and ribbon holes", [
        *(place(shape, "front") for shape in relief + layer(svg, "front-hanger")),
        *(place(shape, "back") for shape in layer(svg, "back-hanger")),
    ], THROUGH))

    window, = layer(svg, "photo-window")
    channel = window.difference(window.buffer(-4.5))
    # The two interrupted grooves leave 6 mm wide bridges at the long edges.
    split_channel = channel.difference(box(-26, 48.15, 26, 54.15))
    bridge_channels = channel.intersection(box(-26, 45.75, 26, 56.55))
    stages += [
        pocket("Photo window kerf above holding bridges",
               [place(shape, "front") for shape in bridge_channels.geoms], TAB_FLOOR),
        pocket("Photo window breakthrough around two bridges",
               [place(shape, "front") for shape in split_channel.geoms], THROUGH),
    ]

    for label in ("front", "back"):
        part, = layer(svg, f"{label}-profile")
        shape = place(part, label)
        kerf = part.simplify(.008, preserve_topology=True).buffer(FLAT/2 + .02).exterior
        locations = [kerf.interpolate(kerf.project(Point(x, y)))
                     for x in (-38, 38) for y in (25, 58)]
        stage = pocket(f"{label.title()} outer profile with four holding tabs", [shape], THROUGH,
                       mode="profile", profile_allowance_mm=.02,
                       tabs={"width_mm": 8.0, "height_above_final_mm": THROUGH-TAB_FLOOR,
                             "points": [[p.x, p.y] for p in
                                        (place(point, label) for point in locations)]})
        del stage["pocket"]
        stages.append(stage)
    return {
        "schema_version": 1,
        "source_sha256": hashlib.sha256(source.read_bytes()).hexdigest(),
        "stock_mm": stock,
        "preview_clearance_mm": 3,
        "setup": {
            "work_zero": ("X0 at the left stock edge. Y0 is a line 16.5 mm up from the 6 in edge "
                          "closest to the operator. Z0 at the stock top for each cutter."
                          if wallet and not final_layout else "XY lower-left stock corner. Z0 at stock top for each cutter."),
            "stock_material": "3.25 mm three-ply hobby plywood, same as previous ornaments.",
            "stock_orientation": ("6 in along X, 8 in along Y, front at upper left."
                                  if wallet and not final_layout else
                                  "8 in along X, 6 in along Y, front on the left and backing on the right."
                                  if final_layout else "8 in along X, 6 in along Y, front on the right and backing on the left."),
            "holding": "Four outer tags per piece and two 6 mm bridges in the photo window, each targeting 1.25 mm retained stock.",
            **({"physical_stock_mm": [152.4, 203.2, 3.25],
                "work_zero_stock_y_mm": stock_y_offset,
                "backing_shift_toward_front_mm": 1.0,
                "machine_y_travel_mm": 170.0} if wallet and not final_layout else
               {"machine_y_travel_mm": 170.0} if final_layout else {}),
        },
        "unconfirmed": [
            "Approve this exact native cutter-sweep preview before posting.",
            ("Confirm the portrait setup and prove the mounted Y placement and clamp clearance."
             if wallet and not final_layout else "Confirm the stock placement and measured clamp and holder clearance."),
            "Confirm backing board accommodates 0.35 mm breakthrough and the installed cutters have suitable reach.",
        ],
        "stages": stages,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    parser.add_argument("--wallet-photo", action="store_true")
    args = parser.parse_args()
    args.directory.mkdir(parents=True, exist_ok=True)
    for name in ("v-bit-engraving", "flat-bit-only"):
        directory = HERE / "wallet-photo" if args.wallet_photo else HERE
        plan = prepare(directory / f"{name}.svg")
        (args.directory / f"{name}.json").write_text(json.dumps(plan, indent=2) + "\n", encoding="utf-8")
