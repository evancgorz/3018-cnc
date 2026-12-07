# FreeCAD CAM for Pine

Use FreeCAD for new offline machining plans. Its Pocket, V-Carve, Profile,
and holding-tag operations produce the native paths. Pine supplies the
preview and checks the posted output with its G-code parser before publishing
a file. Historical custom CAM commands remain available for reproducing
older bundles.

Use the official FreeCAD 1.1.4 Windows portable package and point the command
at the Python in its `bin` directory. The worker runs in a separate process
and writes its log into the preview directory.

Offline native generation and GRBL posting each allow up to ten minutes for
large detailed jobs. The posting timeout does not change any cutter paths or
relax geometry, hash, parser or preview-motion checks.
The exporter removes redundant decimal trailing zeros from GRBL words without
rounding their values. It still rejects any command over the GRBL line limit
and compares every posted motion against the approved native paths.

```powershell
.\.venv\Scripts\python.exe -m ttc3018_control.cam.freecad plan.json artifacts\freecad-preview --freecad-python 'C:\Tools\FreeCAD\bin\python.exe'
```

The v1 plan describes stock XYZ dimensions, clearance, and an ordered list
of stages. Each stage declares its cutter, depth and stepdown, feeds, and
dimensioned XY regions with closed outer rings and optional holes. Coordinates
are metric, lower-left stock XY, with Z0 at stock top. The worker emits STEP
geometry, native path data, a projected cutter sweep, and a hash-bound report.
Use `unconfirmed` for unresolved setup facts. Preview settings are provisional
until the operator approves the exact plan and preview.

New pocket and V-pocket previews automatically link consecutive strokes at
cutting depth when earlier level cuts prove clearance for the whole cutter.
Links without that proof keep the original retract. The review report shows
the original motion metrics and counts the links it replaced.

For shorter lifts within a verified clear area, declare
`"low_link": {"z_mm": 0.5, "bounds_xy_mm": [0, 0, 107, 116]}` in the plan,
using the measured clearance and the allowed cutter-center rectangle for
that setup. Account for the cutter and holder when setting those bounds.
Confirm that the stock surface and fixtures clear the low traverse before
approval. Pine checks low lateral moves in both the preview and posted job.
Entry, exit, and moves outside the rectangle retain full retract height.

Use the pocket stage's optional `pocket` settings to select a FreeCAD
pattern (`ZigZag`, `Offset`, or `ZigZagOffset`), raster `angle_deg`,
`stepover_percent`, `min_travel`, and `keep_tool_down`. To compare
these on the same geometry, feeds, and depths, run:

```powershell
.\.venv\Scripts\python.exe -m ttc3018_control.cam.freecad plan.json artifacts\pocket-comparison --freecad-python 'C:\Tools\FreeCAD\bin\python.exe' --compare-pocket-stage 1
```

Review `comparison.json` for lift counts, vertical travel, short segments,
and unreached area. Apply the chosen settings to the full plan and generate
a new preview. The comparison also includes a two-pass trial and a
0.05 mm polygon simplification trial. The report records the changed
artwork area for the latter. Verify deeper cuts on scrap before release.
Use the existing `vcarve` stage for variable-width features and pocketing
for filled areas. Preserve source curves where the geometry pipeline supports
them and review any simplification against the original artwork.

After approval, pass the SHA-256 of the approved `preview-report.json` and a
fresh output directory. The exporter checks every bound preview asset, rejects
unresolved setup and failed checks, and uses the same FreeCAD version and the
GRBL postprocessor. Load each pass's NC file individually in Pine. Its adjacent
report records the posted file hash and preview approval reference.

```powershell
.\.venv\Scripts\python.exe -m ttc3018_control.cam.freecad artifacts\freecad-preview artifacts\freecad-approved --freecad-python 'C:\Tools\FreeCAD\bin\python.exe' --approved-preview-sha256 <approved-report-digest>
```

For the layered Copilot ornament, see [Dome Riders](../projects/dome-riders/README.md).
When the operator requests a review candidate loaded before machining approval,
use the same export command with `--review-only` instead of
`--approved-preview-sha256`. Hash, geometry, depth, posting and parser checks
still apply. Sidecars retain pending review items and identify the files as
review candidates. Loading a candidate does not authorize starting a cut.

For old fixtures, keep using `python -m ttc3018_control.agent_cam` and the
existing legacy worker commands.
