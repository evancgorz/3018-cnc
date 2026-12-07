# Dome Riders ornament

## Future through-cut depth

After the completed V2 cut left a thin skin on one side, future plans use
stock thickness plus 0.35 mm for the hole and outside profile. For the
3.25 mm plywood this gives Z -3.60 mm, 0.25 mm deeper than the delivered
V2 job. This is a provisional process allowance chosen from the operator's
report of uneven support and ample clearance underneath. The deeper cut
still needs verification in material.

Tab height above final depth increases with this allowance so tab tops remain
at Z -2.25 mm, retaining 1.00 mm of stock at the tabs. Delivered V2 files
remain the record of the completed cut at Z -3.35 mm. Regenerated plans use
the new depth and need a fresh tool-aware preview and machining approval.

The design comes from the seven Copilot SVG layers under
[artifacts/layers](../../artifacts/layers/). The
[combined artwork preview](../../artifacts/dome-riders-preview.html) shows
all seven. The geometry converter renders the layers in the original stack
and maps their masks into a common lower-left stock frame. It records all
seven source hashes. SVG geometry is sampled at 0.1 mm and simplified before
FreeCAD constructs the STEP faces.

From the repository root, generate an offline plan with Chrome and use
[the FreeCAD workflow](../../docs/FREECAD_CAM.md) to inspect its toolpaths.

```powershell
.\.venv\Scripts\python.exe projects\dome-riders\prepare-freecad-plan.py 'C:\Program Files\Google\Chrome\Application\chrome.exe' artifacts\dome-riders-plan.json --reachable-detail
```

The reachable-detail variant drops contours the full-depth cutter cannot fit.
Its V-bit pocketing uses the projected full-depth diameter for path planning.
New Dome Riders plans use a maximum V-bit stepdown of 0.25 mm on this
plywood setup. FreeCAD determines the number of passes from the final depth.
For the 0.50 mm engraving, the preview cuts at 0.25 mm and 0.50 mm.
Verify the 0.25 mm stepdown on scrap before releasing a new job.
The outer profile has a provisional 0.06 mm radial allowance.

The proposed order is broad flat-bit fill, fine V-bit engraving, hanger hole,
and outer profile with four holding tabs. The SVG artwork and proposed
machining settings require exact preview review before posting jobs.

## Workholding and spindle

Set G54 XY zero at the exact lower-left corner of the stock, with positive X
and Y pointing into the blank. Set Z zero at the stock top for each tool.
Keep clamps within the outer 10 mm of the stock. Use that strip as an XY
keep-out for the tool and holder, including rapid moves. Begin and end with
the tool inside the clear area so a rapid from the stock corner cannot cross
a clamp. The checked staging point is X76.2 Y101.6 in G54. After setting
zero, position there before starting each stage. The preview uses a 3 mm
retract above the stock. The closest modeled rapid or cutting centerline is
14.55 mm from the keep-out, leaving 12.96 mm after accounting for the largest
cutter radius. The holder must fit within the available lateral clearance.

TwoTrees describes the 775 spindle supplied in many TTC3018 Pro bundles as
running at 7,000–9,000 RPM. A read-only query on this controller returned
`$30=1000`, `$31=0`, and `$32=0`. Use `M3 S1000` to request full PWM in
spindle mode. Actual spindle speed requires a tachometer measurement.
[TwoTrees spindle guidance](https://twotrees3d.com/blogs/knowledge/how-do-you-dial-in-a-ttc3018-pro-for-precise-pcb-routing)
[GRBL spindle settings](https://github.com/gnea/grbl/blob/master/doc/markdown/settings.md#30---max-spindle-speed-rpm)

## Pine job

The posted files are under `artifacts/dome-riders/pine-job`. Load one stage at
a time and run them in this order. Cut and plunge feeds are in mm/min.

| File | Cutter and operation | Depth (mm) | Cut / plunge |
| --- | --- | ---: | ---: |
| `pass-01/01.nc` | 3.175 mm flat bit, broad fill | 0.50 | 150 / 45 |
| `pass-02/02.nc` | 30° V-bit with 0.1 mm tip, fine detail | 0.50 | 50 / 15 |
| `pass-03/03.nc` | 3.175 mm flat bit, hanger hole | 3.35 | 120 / 35 |
| `pass-04/04.nc` | 3.175 mm flat bit, outer profile with four tabs | 3.35 | 120 / 35 |

The V-bit rapids vertically to 0.5 mm above the nominal stock top and then
descends at the plunge feed. Keep the clamped surface below that plane.
Lateral rapids use the 3 mm retract height. Keep the G54 XY datum between
stages, reset Z after tool changes, and complete Pine's physical preflight
before starting each stage. The through cuts extend 0.10 mm into the spoilboard.

For the current clear-area layout, use the combined flat-bit file at
`artifacts/dome-riders/pine-job-work-zero-300-60/flat-bit/dome-riders-flat-bit.nc`.
It runs fill, hanger hole and tabbed outer profile in that order, with a
3 mm retract between operations. After installing the flat bit, use
**Go to work XY zero at home height** under **Movable Z touch plate**, then
**Probe work Z** with the plate in place. Confirm plate and clip removal
before starting.

The separate flat-bit files are also available. To queue them individually
from the repository root, keep Pine open and use:

```powershell
$job = 'artifacts/dome-riders/pine-job-work-zero-300-60'
.\.venv\Scripts\pine-cli.exe start-job-queue --same-tool-confirmed --confirm "$job/pass-02/02.nc" "$job/pass-03/03.nc" "$job/pass-04/04.nc"
```

Pine re-homes between stages and verifies the same work zero before starting
the next stage. **Cancel next jobs** disarms the queue. Use the existing
Pause or Abort control to interrupt the current cut.
