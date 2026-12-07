# Dome Riders V3 — approved tool-job order

The corrected `preview-c/` machining plan was explicitly approved. These files
preserve its native motion and use the same work XY origin. The prepared files
do not verify the physical blank, tool or work zero.

1. Manually relaunch Pine and its backend to activate the new end-of-job return
   home behavior. No running instance was restarted during preparation.
2. Use the 152.4 × 203.2 × 3.25 mm plywood setup. Confirm the whole design fits
   the clear clamped area at the chosen XY zero. Z zero is the stock top.
3. Install the 30° V-bit with 0.1 mm tip. Load
   `pine-job/01-dome-riders-v3-vbit.nc`, review it in Pine, confirm work zero and
   complete physical preflight. This cuts the external groove, entire airplane,
   visible boundaries and shallow details at 300/60 mm/min. Maximum engraving
   depth is 0.60 mm; shallow detail is 0.30 mm; maximum stepdown is 0.25 mm.
4. At completion, updated Pine confirms the controller is Idle with spindle off,
   then parks at configured machine home, raising Z before X/Y. It retains work
   zero and does not run a new homing cycle.
5. Change to the 3.175 mm flat bit. Keep XY zero; set Z zero for the new bit.
   Load `pine-job/02-dome-riders-v3-flat-bit.nc` and complete its Pine preflight.
   Bulk rough/finish uses 150/45 mm/min, and hole/profile uses 120/35 mm/min.
6. The final cutout reaches Z -3.60 mm, 0.35 mm through the nominal stock bottom.
   Four tabs retain 1.00 mm of wood, with their tops at Z -2.25 mm. The 1.5 mm
   outside rim stays at full stock height. The hole and outside cutout are last.
7. Wait for spindle-off completion and parking before removing the blank and tabs.

There is one tool change. Nominal cutting motion is about 4 hr 33 min, including
about 4 hr 9 min with the V-bit and 25 min with the flat bit. Acceleration, corner
slowing, setup, tool changing and home parking add time. S1000 is the verified
full-power controller command, not a measured spindle RPM.

Both files have adjacent hash-matched setup/validation reports. Detailed nine-stage
posts are retained in `posted-stages/`; use the two grouped `pine-job/` files for
normal operation. Top and oblique depth views are in `preview-c/`. All preparation
and validation were offline; no files were loaded into a live Pine instance and no
machine motion was started.
