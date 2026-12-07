"""Create the operator review from checked native-path evidence."""

import argparse
import html
import json
from pathlib import Path


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("preview", type=Path)
    folder = parser.parse_args().preview.resolve()
    report = json.loads((folder / "preview-report.json").read_text(encoding="utf-8"))
    plan = json.loads((folder / "plan.json").read_text(encoding="utf-8"))
    boundary = json.loads((folder / "boundary-evidence.json").read_text(encoding="utf-8"))
    assert not any(stage["checks_failed"] for stage in report["stages"])
    assert boundary["flat_sweep_outside_approved_setback_mm2"] <= .001
    assert boundary["flat_sweep_airplane_overlap_mm2"] <= .001
    assert boundary["minimum_full_height_rim_width_mm_conservative"] >= 1.5
    rows = []
    for index, stage in enumerate(report["stages"], 1):
        rows.append(f'<tr><td>{index}</td><td>{html.escape(stage["stage"])}</td>'
                    f'<td>{-stage["minimum_z_mm"]:.2f}</td>'
                    f'<td>{stage["motion"]["feed_based_seconds"]/60:.1f}</td></tr>')
    minutes = boundary["motion_only_seconds"] / 60
    omitted = plan["v3_geometry"]["unreachable_at_both_depths_mm2"]
    page = f'''<!doctype html><meta charset="utf-8"><title>Dome Riders V3 machining review</title>
<style>body{{font:17px system-ui;max-width:1150px;margin:32px auto;padding:0 24px;color:#25343a}}
img{{width:100%;height:auto}}table{{border-collapse:collapse;width:100%}}td,th{{padding:9px;text-align:left;border-bottom:1px solid #ddd}}</style>
<h1>Dome Riders V3 — Step 6 of 8</h1>
<p>Native FreeCAD cutter-removal preview for approval. No posted job files and no machine operations.</p>
<p>100 mm body, 152.4 × 203.2 × 3.25 mm plywood. Original V2 artwork retained.
Main engraving 0.60 mm; shallow detail 0.30 mm. External groove 2.4 mm wide;
outer rim 1.5 mm wide at original stock height. Cut-through 3.60 mm; four tabs retain 1.00 mm.</p>
<img src="top-preview.png" alt="Actual cutter removal, full ornament and airplane detail">
<img src="depth-preview.png" alt="Oblique depth view of native cutter removal">
<p>30° V-bit, 0.1 mm tip first: entire airplane, visible engraving boundaries and external ring;
300 mm/min cutting, 60 mm/min plunging, maximum 0.25 mm stepdown.
Then one change to the 3.175 mm flat bit: bulk roughing/finishing at 150/45 mm/min,
hole and tabbed profile at 120/35 mm/min. Re-establish tool Z after changing bits; retain XY work zero.</p>
<p>Full spindle command S1000 uses the previously verified controller scale; it is not a measured spindle RPM.
Full retract is 3 mm above work zero. Physical stock, flatness and current tool Z require verification at setup.</p>
<p>With the updated Pine backend, each completed tool job parks at machine home after confirmed spindle off:
Z rises first, then X/Y return. Work zero is retained. A manual relaunch is required to activate this source change.
Parking travel is not included in the offline motion estimate.</p>
<table><tr><th>Order</th><th>Operation</th><th>Depth (mm)</th><th>Motion estimate (min)</th></tr>{''.join(rows)}</table>
<p>Total nominal motion estimate: {minutes:.1f} minutes. Acceleration, corner slowing, tool changes and setup add time.</p>
<p>Actual flat-bit sweeps passed the 0.35 mm boundary setback and airplane exclusion checks.
Conservative remaining full-height rim: {boundary["minimum_full_height_rim_width_mm_conservative"]:.3f} mm.
Tiny source slivers totaling {omitted:.1f} mm² are outside the planned reachable main/shallow targets;
the views show the resulting paths rather than ideal artwork. Surface finish and plywood fibers are not simulated.</p>
<p>Approve this exact machining preview before posting files. See <a href="preview-report.json">native path checks</a>
and <a href="boundary-evidence.json">boundary evidence</a>.</p>'''
    (folder / "machining-review.html").write_text(page, encoding="utf-8")
    print(f"Nominal motion: {minutes:.1f} min; geometric omission: {omitted:.1f} mm²")


if __name__ == "__main__":
    main()
