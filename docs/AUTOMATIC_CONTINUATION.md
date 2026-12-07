# Automatic job continuation

Pine enables automatic continuation by default when a reviewed, eligible job
starts. The **Re-home and resume after connection loss** setting in the Run
view persists across launches. It can also be set from the CLI:

```powershell
.\.venv\Scripts\pine-cli.exe --root . automatic-continuation --enabled true --confirm
```

This binds permission to that exact program, machine configuration and confirmed
saved XYZ work zero. The backend exposes `automatic_continuation` in status with
its state, reason and attempt count. The policy and original-source mapping are
recorded in `config/automatic-continuation.json`. The default is stored
separately in `config/automatic-continuation-preference.json`. After a backend
restart the preference still applies to new starts. A previous run's permission
does not carry over.

Following a connection-loss job failure, the existing watchdog reconnects,
acknowledges spindle stop, obtains fresh Idle/0-RPM status and homes. Automatic
continuation then returns through the existing safe saved-zero motion workflow.
It waits for a new fresh Idle/0-RPM report, trusted reference, completed motion,
confirmed work offset matching the saved offset and XYZ work position within
0.01 mm of zero. Existing application authorization, preflight and independent
safety-input checks apply before restarting.

Replay begins at the previous complete retract/XY-rapid/approach/plunge boundary
at least 32 accepted commands before the loss. Accepted commands are not physical
positions. Overlap recuts the uncertain planner tail. Generated suffixes preserve
the exact remaining executable path, including FreeCAD's explicit XY arcs, use
fresh absolute metric G54 setup and the original spindle setting, and end with
M5/M2. Programs with other modal operations, tool changes, intermediate spindle
changes, low lateral rapids or no recognizable safe entry are rejected with a
reason.

USB recovery retries the saved serial device until it reconnects or recovery is
canceled. Each cutting continuation must independently pass the same replay and
machine checks. Several reconnect attempts can belong to one interruption.

After a USB fault, `logs/controller-recovery.jsonl` records the last received
line and controller status, the loaded job identity and acknowledged count,
the Windows device status reported during recovery, and state changes through
re-home and continuation. Records share an incident ID and use UTC timestamps.
Pine retains the current log and one rotated copy, capped at 256 KiB each.

The Run view preserves active elapsed time, original nominal duration and the
learned cutting pace across an automatic continuation. Active time excludes
pauses and the wait for USB recovery. Remaining time uses the estimated duration
of the moves left to stream, adjusted by measured pace. Replaying an overlap
adds work, and the estimate adjusts to it without restarting calibration. Pine
waits for controller Idle to confirm motion has finished after the final ACK.

Work-zero return
times out after 120 seconds. Explicit pause, abort, stop, manual motion, work-zero
or relevant machine/tool configuration changes cancel permission. Independent
safety-input trips cancel it. Non-connection job failures do not auto-restart.

This feature is source-only until the normal backend restart activates it.
Enabling it does not require restarting or interrupting a running job once that
backend version is active. The unchanged physical cutter/fixture is an operator
assumption; the software cannot detect an unreported cutter swap or moved stock.
