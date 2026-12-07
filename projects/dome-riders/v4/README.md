# Dome Riders V4 — approved

Step 8 of 8: exact preview-c approved by the operator on2026-11-08. Approval receipt binds the report, both rendered views and unchanged NC hashes. Operator confirmed new blank, work zero and V-bit installed, then explicitly authorized start. Pine preflight passed; V4 V-bit is running over USB COM6 with automatic continuation armed. Flat job waits for a tool change, new tool Z and explicit start. See approval.json and pine-job/start-evidence.json.


User requested all engraving with the existing30-degree V-bit, flat cutter only for hole/cutout, stronger prop outlines and gentler flat passes. Source is V3; lettering, rays, water, palm, boat and hanger layers are unchanged byte-for-byte. Far prop occlusion remains. Far/near white outline strokes change4->7 and3->5.5 source units; both expand raised wood margins by roughly0.23–0.27mm per side after artwork transforms.

The old2.4 mm wide ring pocket is replaced by a0.32 mm nominal shallow V-engraving band, radius47.14–47.46mm, depth0.30 mm. Outer edge stays at radius50mm, leaving at least2.54 mm nominal full-height wood outside the engraving rather than1.5 mm. Main engraving remains0.60 mm, fine0.30 mm, V-bit maximum stepdown0.25 mm, feeds300/60 mm/min. S1000 is the established full-power command scale, not measured motor RPM.

Flat cutter:3.175 mm, only hanging hole and final outside profile. Proposed0.35 mm stepdown (was0.75),90 mm/min cut (was120),25 mm/min plunge (was35). No full-depth finishing lap. Through depth3.60 mm retains0.35 mm breakthrough for3.25 mm stock. Four existing holding tabs retain1 mm wood. Keep shared XY origin; set tool Z when changing cutters.

Review-only files retain exact preview approval and physical setup as pending. No V4 job start is authorized. Geometric previews do not predict wood strength, grain, tear-out or deflection.


Reproduction: run `prepare_draft.py`, then `prepare_plan.py`. Generate native paths with `generate_preview.py <fresh-output> --freecad-python <FreeCAD bin/python.exe>`. It batches independent V-pocket faces in groups of24 to bound FreeCAD document size, preserves all input regions in original order, combines native paths and runs the standard optimizer and geometric checks. `preview/` is the incomplete monolithic timeout; `preview-b/` is the superseded zero-allowance candidate; `preview-c/` is the final checked review target. The cutout retains V3’s0.02mm outward allowance to avoid fitted-corner overcut. Run `check_boundaries.py preview-c`, `render_preview.py preview-c`, then `prepare_review_job.py --freecad-python ...` for clearly marked review-only files. No source V3 job is overwritten.


Current review files: `pine-job/dome-riders-v4-vbit.nc` (81,754 commands, Z−0.60mm) and `pine-job/dome-riders-v4-flat-bit.nc` (853commands, Z−3.60mm). Six native checks pass; each posted move matches its native preview, sidecars match hashes, maximum GRBL line length is within79characters. V-bit file loaded in Pine with job state idle and job_active false. Exact preview approval and physical setup remain pending; no V4 start was issued. Nominal motion207.3minutes V-bit and42.8minutes flat, excluding acceleration/corners/setup.
