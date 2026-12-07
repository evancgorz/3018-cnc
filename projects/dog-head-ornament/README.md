# Dog-head ornament

## Level 6 with supported highlights

[Original photo and artwork comparison](level-6-supported/photo-comparison.png) ·
[Top cutter preview](level-6-supported/cam-preview/top-preview.png) ·
[Angled cutter preview](level-6-supported/cam-preview/depth-preview.png) ·
[Editable relief geometry](level-6-supported/geometry.svg)

This revision returns to the approved level-6 drawing. It preserves the
outer profile and the existing dark design lines, with a small width increase
to both catchlights. Two support widths were compared. The selected version
keeps broad highlights at stock level and lowers thin eye crescents, catchlights,
nostrils, and slender ends to 0.10 mm around the 0.22 mm dark field. The
simulation verifies those depths and retains 1.25 mm in all four cutout tab cores.
The 30° V-bit engraves both levels. The same flat-bit hanger and outline paths
follow engraving. Provisional depths and feeds should be checked on an offcut
from the same sheet before a full rerun.

The approved shape has two verified review files. Use the
[V-bit program](level-6-supported/pine-job/01-dog-level6-v-bit.nc) first and
the [flat-bit program](level-6-supported/pine-job/02-dog-level6-flat-bit.nc)
second. Keep XY zero at the lower-left of the 107 × 116 mm clear cutting area
and re-zero Z at the top of the plywood after the bit swap. Support the
3.25 mm sheet against a flat spoilboard and check the top at several points
after clamping. An error of 0.05 mm is half the shallower engraving depth.
Use a sharp 30° V-bit with the specified 0.10 mm tip and test an eyelid and
adjacent field on an offcut. Brush the sample and sand lightly using the
planned finish before judging edge quality. The V-bit feed of 300 mm/min
and plunge of 60 mm/min are the baseline for that test.

## Detailed portrait revision after the plywood cut

[Top cutter preview](detailed-portrait/finish-preview/top-preview.png) ·
[Angled cutter preview](detailed-portrait/finish-preview/depth-preview.png) ·
[Editable relief geometry](detailed-portrait/geometry.svg) ·
[FreeCAD review](detailed-portrait/finish-preview/preview-report.json)

The photograph of the completed engraving shows lifted fibers near the
forehead and muzzle and ridges along several recess edges. The posted
V-bit program commands 300 mm/min in XY, 60 mm/min for the plunge, and
`M3 S1000`. The [previously verified controller setup](../dome-riders/README.md)
maps S1000 to full PWM. The run provides no measurement of actual spindle RPM
under load. The photograph alone cannot distinguish a worn edge, uneven depth,
veneer failure or cutting direction.

The revised portrait reshapes the eyelids, nostrils and lip around the dog's
expression. Fur strokes and whisker pores are deeper negative features cut
into the shallow areas. The V-bit cutters' theoretical widths at the plywood
surface are 0.207 mm at the proposed shallow depth of 0.20 mm and 0.314 mm at
the proposed detail depth of 0.40 mm. Both are modeled with the existing 30°
V-bit and 0.10 mm tip. The broad recessed area is smaller, with an offset
pocket pattern and about 0.095 mm nominal stepover at both depths. The 3.175 mm
flat bit remains assigned to the hanger hole and four-tab cutout.

Before another full portrait, test an eyelid, muzzle detail and a section of
shallow pocket on a clamped offcut from the same sheet. Start with a clean,
sharp V-bit and check top-surface Z at multiple points. Compare a pass along
the grain with one across it, then brush the cuts clean and sand them as the
ornament will be sanded. Change only one setting at a time. Select the final
depth and feed from the sample that retains clean edges and visible detail.
The preview carries the historical spindle command and feeds as placeholders.
Rebuild with `detailed_portrait.py`, the offline FreeCAD preview command, and
`render_cam_preview.py`. This revision remains at the approval checkpoint.

## Three-level relief draft

[Added-detail render](three-level-relief-detail/relief-preview.png) · [Editable depth geometry](three-level-relief-detail/geometry.svg) · [Spacing report](three-level-relief-detail/geometry-report.json)

The added-detail draft cuts nine new marks into the existing shallow face, with at least 1.63 mm between each added groove and its neighbors. The depths and silhouette are unchanged. Rebuild this variant with `./.venv/Scripts/python.exe projects/dog-head-ornament/three_level_relief.py --added-detail`.

The approved artwork has an offline [top cutter preview](three-level-relief-detail/cam-preview/top-preview.png), [angled depth preview](three-level-relief-detail/cam-preview/depth-preview.png) and [FreeCAD report](three-level-relief-detail/cam-preview/preview-report.json). All four operations passed. The 30° V-bit reaches 0.55 mm in all nine added grooves and the four tab centers retain 1.0 mm. From the same 3.25 mm plywood and 107 × 116 mm clear area, the estimate is 2 hours 47 minutes of engraving and 43 minutes for the unchanged flat-bit cuts. These are feed-based estimates. The exact preview still requires approval before posting.

The [approved stronger-tab preview](three-level-relief-detail/cam-preview-strong-tabs/preview-report.json) supersedes that cutout after the operator reported broken tabs. The programmed width changes from 7.175 mm to 8.0 mm and sampled retained stock increases from 1.0 mm to 1.25 mm across all four tab cores. The engraving and ribbon-hole paths are identical to the prior preview.

1. [Engrave both depths with the 30° V-bit](three-level-relief-detail/pine-job/01-dog-relief-v-bit.nc).
2. [Cut the ribbon hole and outline with the 3.175 mm flat bit](three-level-relief-detail/pine-job/02-dog-relief-flat-bit.nc).

Use a fresh 3.25 mm plywood blank and spoilboard. Keep XY zero at the lower-left corner of the 107 × 116 mm clear cutting area and re-zero Z after each tool installation. Check the 3 mm retract height against workholding and run Pine's physical preflight for each job. Both files match the approved motions and the [verification summary](three-level-relief-detail/pine-job/job-summary.json). An interruption in the flat job may replay the cutout from its initial entry because the outline is one continuous operation.

Reproduce the posted jobs with `post_approved.py --relief --freecad-python <path-to-FreeCAD-python> --output <fresh-directory>`.

[Single-material relief render](three-level-relief/relief-preview.png) · [Editable depth geometry](three-level-relief/geometry.svg) · [Geometry checks](three-level-relief/geometry-report.json)

The artwork defines three separate surfaces: original stock height, a proposed 0.25 mm face recess, and proposed 0.55 mm recesses for the fine details. The deep eyes, nostrils and mouth are cut into the larger recess. All engraving uses the V-bit. The original outline and hanger are preserved, and the flat bit is assigned to the through cuts only. The wood render depicts the design geometry. FreeCAD cutter sweep, runtime, and a finish test are later checks.

Rebuild with `./.venv/Scripts/python.exe projects/dog-head-ornament/three_level_relief.py`.

## Bold portrait durability revision

[Artwork draft](bold-durable-open-eyes/artwork.svg) · [Original and revised side by side](bold-durable-open-eyes/comparison.png) · [Draft geometry](bold-durable-open-eyes/geometry-report.json)

This draft keeps the bold engraved face and restores the original lid shapes as shallow recesses. The pupils, nostrils, and mouth use darker recesses. The nose highlight is recessed, and the retained forehead, ear and cheek accents have rounded ends. The cutout and hanger are unchanged. Use the 30° V-bit for all engraving. The flat bit is only for the hanger and profile. Depths, feeds and actual remaining widths will be checked in CAM after artwork approval.

Rebuild with `./.venv/Scripts/python.exe projects/dog-head-ornament/bold_durable_draft.py`.

## Earlier recessed line-art study

The first engraving left narrow raised details that chipped during sanding. The [earlier line-art study](recessed-detail/artwork.svg) replaced much of the original broad shading with open linework. The operator rejected the sparse appearance.

[Compare the original and revision](recessed-detail/comparison.png) · [Draft geometry checks](recessed-detail/geometry-report.json)

The draft leaves at least 2.15 mm of wood between cuts and has no isolated raised detail islands. The total V-bit target area is 935.94 mm², down 76% from the original. That measures artwork area. Actual cutter reach, pass order, depth, and runtime are next for the native CAM preview after artwork approval. A same-stock test coupon can check the finishing result.

Run `./.venv/Scripts/python.exe projects/dog-head-ornament/recessed_detail_draft.py` from the repository root to rebuild the draft and comparison.

## Original level 6

The operator approved the refined level 6 artwork after comparing it against the photo. [Editable 100 mm SVG](level-6-artwork.svg) · [Artwork preview](level-6-artwork.png) · [Approved mockup](level-6-approved.png) · [Geometry report](level-6-geometry.json)

Rebuild the vector with `./.venv/Scripts/python.exe projects/dog-head-ornament/trace_level_6.py` from the repo root. The trace retains the approved dark engraving shapes. The disc and hole use the nominal dimensions below. A circular footprint test indicates that a 3.175 mm flat bit alone cannot reach about 12.6% of the engraving area, compared with 0.02% for a 0.5 mm footprint. This is an idealized geometry comparison. It does not model cutting depth, finish, or path order.

The [initial editable sketch](draft-v1.svg) and its [render](draft-v1.png) are retained as early design references.

[Compare the round and head-shaped designs](level-6-profile-comparison.png). The [head-shaped draft](level-6-head-profile.svg) is 100 × 96.8 mm. The portrait is scaled uniformly to use the available width. The proposed profile leaves a 4 mm wood border and the 4.6 mm hanger hole has at least 4.19 mm of surrounding wood. The outside cutter sweep occupies approximately 106.4 × 103.2 mm before workholding clearance. Rebuild the two profiles with `./.venv/Scripts/python.exe projects/dog-head-ornament/compare_profiles.py`.

The portrait is traced from the supplied `Photo 1.jpg` (SHA-256 `a9214504f815cffa5253b49b5f76dc8792ebc5690457506fc54fadf9921de1d3`). It keeps the head, both folded ears, the angle of the muzzle, and the lighter chin. The collar, sweater, and background are omitted. Color and shading communicate the shapes in the drawing; they do not predict the finished cut or wood color.

| Draft dimension | Nominal value |
| --- | ---: |
| Round blank | 100 mm diameter |
| Hanger hole | 4.6 mm diameter |
| Hole center from top edge | 6.9 mm |
| Material between hole and top edge | 4.6 mm |

The operator approved the head-shaped profile and confirmed the Dome Riders stock and tools. The offline [native-path report](cam-preview-b/preview-report.json) uses the prior 152.4 × 203.2 × 3.25 mm plywood blank and a 107 × 116 mm window with XY zero at its lower-left corner and Z zero at the stock top. Check actual clamp and spoilboard clearance at setup.

[Top view](cam-preview-b/top-preview.png) · [Oblique depth view](cam-preview-b/depth-preview.png)

The V-bit engraves the portrait to 0.60 mm in steps of at most 0.25 mm, leaving 2.65 mm of plywood below the deepest engraving. The 3.175 mm flat bit cuts the hanger hole and then the outline to 3.60 mm in steps of at most 0.35 mm. Four tabs retain approximately 1 mm of stock. The estimated time is 4 hours 4 minutes based on feed rates and excludes acceleration and junction slowing. The 3 mm preview clearance and workholding must be verified at setup.

The operator approved the exact preview. FreeCAD posted the jobs and both files passed Pine's offline parser, clearance and provenance checks. The posted motion matches the reviewed paths.

1. [Engrave with the 30° V-bit](pine-job/01-dog-ornament-v-bit.nc).
2. Keep the same XY zero, install the 3.175 mm flat bit and re-zero Z to the plywood surface. [Cut the ribbon hole and tabbed outline](pine-job/02-dog-ornament-flat-bit.nc).

Use a spoilboard under the blank, keep the 107 × 116 mm cutting area clear and check the 3 mm retract height against the installed workholding. Complete Pine's physical preflight for each file. Keep the adjacent reports with their NC files. [Verification summary](pine-job/job-summary.json)

Rebuild the preview with `prepare_cam_plan.py`, the repository FreeCAD preview command, and `render_cam_preview.py`. Run `post_approved.py` with the FreeCAD Python executable and a fresh output folder to reproduce the two approved jobs.
