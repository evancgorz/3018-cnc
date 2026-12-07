# Dome Riders V2 review job

The airplane-separation artwork is approved. The prepared V-bit review file is loaded in Pine. Cutting approval remains pending. The workpiece was not cut during preparation.

After the completed cut, the operator reported a thin uncut skin. Future
generator runs use 0.35 mm breakthrough, giving Z -3.60 mm on 3.25 mm stock.
They retain the original tab tops. The NC files and preview recorded here
remain the completed V2 version at Z -3.35 mm. A regenerated plan requires
a fresh preview and machining approval.

## Files

- [Top cutter-sweep preview](final-preview/top-preview.png)
- [Depth preview](final-preview/depth-preview.png)
- [Editable approved artwork](v2.svg)
- [V-bit job loaded in Pine](pine-job/dome-riders-v2-vbit.nc)
- [Combined flat-bit job](pine-job/dome-riders-v2-flat-bit.nc)
- [Exact preview checks](final-preview/preview-report.json)
- [Air comparison evidence](air-comparison-results.json)
- [Completion audit](completion-audit.json)

The final-preview folder is authoritative. Intermediate trials remain for comparison and the record of rejected geometry. The assembly evidence records reuse of unchanged FreeCAD stages.

## Tools and order

Use the existing 30-degree V-bit with 0.1 mm tip and 3.175 mm shank for the entire airplane, shallow fine details, lettering and other narrow artwork, and the proposed perimeter scoring. V-bit cut/plunge feeds remain 300/60 mm/min. Full-depth engraving is 0.50 mm with maximum stepdown 0.25 mm. Shallow edge detail and scoring are 0.20 mm.

One tool change follows. The existing 3.175 mm flat bit clears the remaining broad artwork and finishes its walls, then cuts the hanger hole and tabbed profile. Fill remains 150/45 mm/min. Hole and profile remain 120/35 mm/min. Re-zero Z after the tool change and retain the same XY zero.

The scoring operation uses a conservative 0.30 mm planning diameter for the actual 0.207 mm wide V-bit at 0.20 mm depth. It is an experimental top-edge treatment. The flat fill roughing leaves 0.10 mm wall allowance before the finish operation. The outer profile roughs with 0.06 mm allowance and finishes with 0.02 mm allowance, leaving the body approximately 0.04 mm oversize in diameter. Four holding tabs remain. Their programmed height is 1.10 mm above the -3.35 mm final depth, leaving approximately 1.00 mm of the 3.25 mm stock under the tab tops.

The stock remains the previously confirmed 152.4 x 203.2 x 3.25 mm plywood. Placement preserves the existing work frame and approximately 107 x 116 mm clear-area requirement. Z0 is stock top. Rapids use Z+3 mm. S1000 requests full PWM on the previously verified GRBL $30=1000 setting, and is not a measurement of physical spindle speed.

## A/B results

Both variants used an 8 x 5 mm interior airplane section, the same depth/pass/feed settings, and the same start/end points. Every test cutting move was at least 30.915 mm above work zero. There were no spindle-start commands. Fresh status confirmed zero spindle output throughout. Saved XYZ zero remained unchanged.

| Variant | Measured air test | Whole-airplane nominal motion |
| --- | ---: | ---: |
| A, Offset | 161.84 seconds | 1664.45 seconds |
| B, ZigZagOffset at 45 degrees | 150.95 seconds | 1747.15 seconds |

B was 6.73 percent faster on the rectangular sample. A remains selected for the complete airplane because it has less total planned travel and fewer sharp turns on the full geometry. The sample result cannot establish complete-job runtime. Native arcs are retained, maximum V-bit stepdown is 0.25 mm, and FreeCAD minimum-travel/keep-tool-down plus proven-clearance link optimization are enabled.

The combined V-bit motion-only estimate is approximately 104 minutes and the combined flat-bit estimate is approximately 30 minutes. These exclude controller acceleration, corner slowing, setup and tool changes. The air tests demonstrate substantial additional time on this machine.

## Review limits

All nine operations pass the stock, protected-geometry, depth and motion checks. Posted and grouped commands were compared against the exact native preview motion. File-byte hashes match the loaded source and sidecars. The flat-bit target has zero overlap with the airplane. The shallow V-bit cleanup recovers reachable fine features around the deeper airplane pocket. Details narrower than the physical cutter can reach remain limited by its geometry.

Source hashes prove that the six non-airplane SVG layers remain byte-identical to V1. The approved airplane shape and position are retained, with wider separating boundaries and propeller clearance.

The preview uses actual native toolpaths and a 0.1 mm sampled removal model. It does not predict grain, fraying, deflection or workholding performance. Scoring and wall finishing still need a material test before their effect on fraying is established. The loaded file is clearly marked as a review candidate.

## Reproduction

Run prepare_plan.py to build the plan from the seven SVG layers. Generate a new offline FreeCAD preview with the plan and the repository CAM command, then run render_cut_preview.py against that preview. The current assemble_preview.py reuses unchanged validated operations from recorded intermediate trials and checks the final assembly again. Use prepare_review_job.py with --freecad-python to post a fresh review directory and group the operations by cutter. Output directories must be new.

The separate manual Zero X/Y/Z navigation repair passed the full 66-test Qt shell suite. A manual Pine relaunch is required to activate that source change. The running instance was left intact.
