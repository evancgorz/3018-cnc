"""Shorten FreeCAD pocket retracts while preserving the original cut strokes."""

import math


def validate_low_link(plan):
    link = plan.get("low_link")
    if link is None:
        return
    if not isinstance(link, dict):
        raise ValueError("low_link must declare a height and clear XY bounds")
    z = link.get("z_mm")
    bounds = link.get("bounds_xy_mm")
    if (type(z) not in (int, float) or not 0 < z < plan["preview_clearance_mm"]
            or not isinstance(bounds, list) or len(bounds) != 4
            or not all(type(v) in (int, float) and math.isfinite(v) for v in bounds)
            or not 0 <= bounds[0] < bounds[2] <= plan["stock_mm"][0]
            or not 0 <= bounds[1] < bounds[3] <= plan["stock_mm"][1]):
        raise ValueError("low_link needs a positive height below full retract and clear XY bounds inside stock")


def inside_link_bounds(link, *points):
    x0, y0, x1, y1 = link["bounds_xy_mm"]
    return all(x0 <= x <= x1 and y0 <= y <= y1 for x, y in points)


def optimize_pocket_links(commands, stage, plan):
    """Replace only complete retract/traverse/plunge sequences between cuts."""
    from shapely.geometry import LineString
    from shapely.ops import unary_union
    from shapely.strtree import STRtree

    counts = {"stay_down": 0, "short_lift": 0}
    if stage["mode"] not in ("pocket", "v-pocket"):
        return commands, counts

    positions = [(0.0, 0.0, 0.0)]
    cleared = {}
    for index, (command, words) in enumerate(commands):
        start = positions[-1]
        end = tuple(round(words.get(axis, start[k]), 8) for k, axis in enumerate("XYZ"))
        positions.append(end)
        # Straight, level cutting strokes give a conservative clearance proof.
        if command == "G1" and start[2] == end[2] < 0 and start[:2] != end[:2]:
            cleared.setdefault(end[2], []).append((index, LineString([start[:2], end[:2]])))
    trees = {depth: (items, STRtree([line for _, line in items])) for depth, items in cleared.items()}

    def already_cleared(index, start, end):
        if start[2] != end[2] or start[2] not in trees:
            return False
        if start[:2] == end[:2]:
            return True
        items, tree = trees[start[2]]
        line = LineString([start[:2], end[:2]])
        radius = stage["diameter_mm"] / 2
        if stage["mode"] == "v-pocket":
            # Prove clearance at the tip. Higher cross-sections add the same
            # radial expansion to both the cleared sweep and the link.
            radius = stage["tip_mm"] / 2
        swept = line.buffer((radius + 0.0001) / math.cos(math.pi / 32), quad_segs=8)
        earlier = [items[k][1] for k in tree.query(swept.buffer(radius)) if items[k][0] < index]
        return bool(earlier) and (
            any(path.covers(line) for path in earlier)
            or unary_union([path.buffer(radius, quad_segs=8) for path in earlier]).covers(swept)
        )

    output = []
    index = 0
    low_link = plan.get("low_link")
    full_z = plan["preview_clearance_mm"]
    while index < len(commands):
        command, words = commands[index]
        start, raised = positions[index:index + 2]
        if (command == "G0" and start[2] < 0 and raised[2] >= full_z
                and start[:2] == raised[:2]):
            end_index = index + 1
            while end_index < len(commands) and commands[end_index][0] == "G0":
                end_index += 1
            if end_index < len(commands):
                plunge, plunge_words = commands[end_index]
                above, end = positions[end_index:end_index + 2]
                if (plunge == "G1" and "F" in plunge_words and above[2] > 0 > end[2]
                        and above[:2] == end[:2]):
                    if already_cleared(index, start, end):
                        output.append(["G1", {"X": end[0], "Y": end[1], "F": plunge_words["F"]}])
                        counts["stay_down"] += 1
                        index = end_index + 1
                        continue
                    if (low_link and low_link["z_mm"] <= above[2]
                            and inside_link_bounds(low_link, start[:2], end[:2])):
                        output.extend([
                            ["G0", {"Z": low_link["z_mm"]}],
                            ["G0", {"X": end[0], "Y": end[1]}],
                            commands[end_index],
                        ])
                        counts["short_lift"] += 1
                        index = end_index + 1
                        continue
        output.append([command, words])
        index += 1
    return output, counts
