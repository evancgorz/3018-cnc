"""Run the authorized spindle-off comparison through Pine's guarded API."""

import argparse
from hashlib import sha256
import json
from pathlib import Path
import time

from ttc3018_control.backend.client import BackendClient
from ttc3018_control.cam.freecad import preview_program


HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]


def accepted(client, action, **arguments):
    result = client.invoke(action, **arguments)
    if not result.get("accepted"):
        raise RuntimeError(f"{action}: {result}")
    return result


def ready(snapshot):
    status = snapshot.get("status") or {}
    return (snapshot.get("connected") and snapshot.get("status_fresh")
            and snapshot.get("reference_trusted") and snapshot.get("work_zero_confirmed")
            and not snapshot.get("job_active") and not snapshot.get("motion_busy")
            and status.get("state") == "Idle" and status.get("spindle") == 0
            and "P" not in status.get("pins", "").upper())


def air_program(name, base_z):
    folder = HERE / name
    report = json.loads((folder / "preview-report.json").read_text())
    assert not report["stages"][0]["checks_failed"]
    native = json.loads((folder / "freecad-paths.json").read_text())["stages"][0]
    commands = []
    for command, original in native["commands"]:
        parameters = dict(original)
        if "Z" in parameters:
            parameters["Z"] += base_z
        commands.append([command, parameters])
    # Parse native commands through the same decoder used by the review workflow.
    program = preview_program(commands)
    lines = ["(SPINDLE OFF AIR TEST)", "G21 G90 G17 G94 G54", f"G0 Z{base_z + 3:.8f}"]
    lines.extend(command for command in program.commands if command != "G21 G90 G17 G94 G54")
    lines.extend([f"G0 Z{base_z + 3:.8f}", "G0 X0 Y0", "M5"])
    source = "\n".join(lines) + "\n"
    assert "M3" not in source and "M4" not in source
    assert all(min(s.start.z, s.end.z) >= base_z - .501 for s in program.segments if not s.rapid)
    return source, report["stages"][0]["motion"]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run", action="store_true", required=True)
    parser.parse_args()
    client = BackendClient(ROOT)
    client.attach()
    initial = client.snapshot()
    if not ready(initial):
        raise RuntimeError("Pine is not fresh, idle, spindle-off and referenced with confirmed work zero")
    zero = initial["work_offset"]
    home_z = initial["reference"]["z"] + initial["profile"]["travel_z"]
    base_z = home_z - zero["z"] - 3.5
    if base_z - .5 < max(5, initial["profile"]["safe_z"]):
        raise RuntimeError("Insufficient verified air space below Z home")
    results = {"work_offset": zero, "minimum_air_z_mm": base_z - .5,
               "maximum_air_z_mm": base_z + 3, "tests": []}
    output = HERE / "air-comparison-results.json"
    for name in ("air-A", "air-B"):
        snapshot = client.snapshot()
        if not ready(snapshot) or snapshot["work_offset"] != zero:
            raise RuntimeError("Machine or zero changed between tests")
        source, predicted = air_program(name, base_z)
        path = HERE / f"{name}-spindle-off.nc"
        path.write_bytes(source.encode("ascii"))
        accepted(client, "load-job", path=str(path))
        accepted(client, "review-job")
        accepted(client, "preflight")
        token = accepted(client, "authorize-job-start", review_acknowledged=True,
                         physical_preflight_confirmed=True)["token"]
        started = time.monotonic()
        accepted(client, "start-job", token=token)
        print(f"Started {name}, all cutting moves at least {base_z - .5:.3f} mm ABOVE work zero, spindle off", flush=True)
        observed_running = False
        last_report = started
        while time.monotonic() - started < 300:
            snapshot = client.snapshot()
            status = snapshot.get("status") or {}
            if not snapshot.get("status_fresh") or status.get("spindle") != 0:
                client.invoke("abort-job", reason="Air-test status or spindle check failed")
                raise RuntimeError("Air test interrupted because fresh spindle-off status was lost")
            if snapshot["work_offset"] != zero:
                client.invoke("abort-job", reason="Work zero changed during air test")
                raise RuntimeError("Work zero changed")
            state = snapshot.get("job_state")
            observed_running |= state in ("running", "draining")
            if state in ("error", "failed", "aborted", "paused"):
                raise RuntimeError(f"Air test stopped in {state}")
            if observed_running and state == "complete" and ready(snapshot):
                elapsed = time.monotonic() - started
                result = {"test": name, "elapsed_seconds": elapsed,
                          "nominal_motion": predicted, "source_sha256": sha256(source.encode()).hexdigest(),
                          "final_machine_position": status.get("machine_position"),
                          "spindle_off_verified": True, "work_zero_unchanged": True}
                results["tests"].append(result)
                output.write_text(json.dumps(results, indent=2))
                print(json.dumps(result), flush=True)
                break
            if time.monotonic() - last_report > 20:
                print(json.dumps({"test": name, "state": state, "elapsed_seconds": time.monotonic()-started,
                                  "controller": status.get("state"), "spindle": status.get("spindle")}), flush=True)
                last_report = time.monotonic()
            time.sleep(.4)
        else:
            client.invoke("abort-job", reason="Air comparison exceeded its expected duration")
            raise RuntimeError("Air-test timeout")
        time.sleep(1)


if __name__ == "__main__":
    main()
