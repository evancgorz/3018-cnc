# Pine CNC agent entry points

Read [AGENTS.md](../AGENTS.md) first.

- Use USB serial for the physical controller. Wi-Fi/bootstrap is retired from
  the operator workflow; legacy transport helpers are compatibility code only.

- For “design”, “slice”, “CAM”, or “prepare a CNC job”, follow the
  [design-to-CNC skill](skills/design-to-cnc/SKILL.md) and the
  [offline workflow](../docs/AGENT_CNC_JOB_WORKFLOW.md#run-the-workflow).
  Use [FreeCAD CAM](../docs/FREECAD_CAM.md) for new jobs. Use supplied machining
  facts or a [saved setup](../docs/HARDWARE_SETUP_RECORDS.md). Review the
  tool-aware preview before posting. The original Pine CAM commands remain
  available for historical replay.
  Display both the top view and the oblique 3D/depth render directly in every
  machining-preview response, not only in tool output or linked review files.
- Use [Pine's CLI or Python backend client](../docs/AGENT_CNC_JOB_WORKFLOW.md#backend-api-and-cli)
  for authorized backend interactions. Discover commands offline with
  `.\.venv\Scripts\python.exe -m ttc3018_control.backend.cli --help`.
  Use `--root` to select a specific backend or resolve ambiguity.
  The CLI attaches to the existing backend.
- Keep the Pine frontend open on that same backend during live interaction
  so the operator can intervene. Use plain language when asking the operator
  to confirm setup.
- Loading changes the backend's current job. Treat it separately from offline
  CAM, and keep start and machine motion within the user's explicit scope.
