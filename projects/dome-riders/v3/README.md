# Dome Riders V3 — corrected machining review

Step 8 of 8: corrected machining preview approved; two tool jobs posted and validated offline. The operator-requested far/left propeller correction is applied: its lower-right blade is hidden only where the airframe covers it. Exposed blade portions, all other aircraft geometry, lettering, palm, boat, water, rays and hanger are retained. Removing the added SVG mask and wrapper restores the V2 aircraft XML exactly. See [before/after](propeller-correction.png) and [structural evidence](propeller-correction-evidence.json).

## Approved files and review

1. [V-bit job](pine-job/01-dome-riders-v3-vbit.nc) — 79,217 commands, Z minimum -0.60 mm.
2. [Flat-bit job](pine-job/02-dome-riders-v3-flat-bit.nc) — 1,377 commands, Z minimum -3.60 mm.

[Operator setup and tool-change instructions](OPERATOR.md) · [Validation results](pine-job/validation.json)

Both jobs exactly match the approved native motion, pass Pine parsing/sidecar matching and GRBL line limits (maximum 65/67 characters). They have one spindle start each at S1000, terminal M5/M2, and a common XY origin. Physical setup remains a Pine preflight requirement. Nothing was loaded or started on a live machine.

The original preview remains immutable. `approved-preview/` records approval of its report hash and changes only approval bookkeeping: unresolved physical setup remains explicitly listed in the approval receipt and job sidecars as a mandatory preflight requirement, not a measurement performed during preparation. `prepare_jobs.py` posts through FreeCAD and compares all grouped motion to the original native paths.

## Approved machining preview

[Machining review](preview-c/machining-review.html) · [Actual cutter top view](preview-c/top-preview.png) · [Depth view](preview-c/depth-preview.png) · [Editable SVG](v3.svg)

- Body: 100 mm; stock: 152.4 × 203.2 × 3.25 mm plywood.
- Main engraving: 0.60 mm; shallow detail: 0.30 mm; maximum V-bit stepdown: 0.25 mm.
- Continuous external groove: radii 46.1–48.5 mm, width 2.4 mm.
- Full-height outer rim: radii 48.5–50 mm, width 1.5 mm, Z0. No outside scoring or bevel.
- Through cuts: 3.60 mm, including 0.35 mm breakthrough. Four tabs retain 1.00 mm of wood, top Z -2.25 mm.
- Same 30° V-bit with 0.1 mm tip first, at 300/60 mm/min: entire airplane, visible boundaries, external groove.
- One change to the 3.175 mm flat bit: bulk rough/finish at 150/45 mm/min, then hole and tabbed profile at 120/35 mm/min.
- Re-establish tool Z after changing cutters; retain work XY zero. Full retract 3 mm; existing low-link plan retained.
- S1000 uses the previously verified full-power controller scale, not measured spindle RPM.

All nine native FreeCAD 1.1.4 stages pass checks. Protected-boundary checks show zero flat sweep outside the 0.35 mm setback and zero airplane overlap. Conservative remaining full-height rim: 1.514 mm. The V-bit boundary band overlaps the bulk clearing area internally by 0.20 mm. See [boundary checks](preview-c/boundary-evidence.json) and [native report](preview-c/preview-report.json).

Nominal motion: 273.3 minutes (about 4 hr 33 min): V-bit 248.6 min, flat bit 24.7 min. Acceleration, corner slowing, setup, tool changes and final parking add time. Narrow source slivers totaling 38.3 mm² lie outside the planned reachable main/shallow targets; previews show actual paths. Surface finish, fibers and tool deflection are not simulated.

The updated Pine backend parks at configured machine home after each completed tool job, after confirmed Idle and spindle off, raising Z before XY. Work zero is retained. Manual application/backend relaunch is required to activate that source change; no running instance was accessed or restarted.

## Reproduction and evidence

`prepare_draft.py` builds V3 layers and applies the focused occlusion mask. `prepare_plan.py` constructs depth-aware targets and partitions complex V-bit faces with an exact union-preservation assertion. `revise_preview.py` reuses only hash-verified, identical prior stages and generates/checks changed stages. Current `preview-c/` reuses stages 1, 7, 8 and 9 from the historical `preview-b/`; stages 2–6 are newly generated. Plan, native paths, sweep and individual reports are bound by SHA-256 evidence.

`check_boundaries.py` checks physical cutter footprints; `render_preview.py` renders removal at 0.1 mm sampling; `write_machining_review.py` builds the operator review. Rendering ran alongside final checks using stable optimized paths, and its complete plan/native input hashes were verified identical to the final checked assembly before release. See `preview-c/render-evidence.json`.

Five unchanged layers match V2 byte-for-byte; lettering and inner-circle/text-arc subtrees are preserved. `preview-a/` is the incomplete initial calculation, and `preview-b/` is the superseded pre-correction candidate. Neither is the current approval target. The approved grouped NC files are in `pine-job/`, and individually verified stage posts are in `posted-stages/`. No live Pine interaction occurred.
