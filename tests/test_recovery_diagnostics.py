import json

from ttc3018_control.backend.recovery_diagnostics import RecoveryDiagnostics
from ttc3018_control.usb_device_recovery import inspect_windows_port


def test_fault_evidence_survives_reopen_and_deduplicates_polling(tmp_path):
    now = [14.0]
    log = RecoveryDiagnostics(tmp_path, lambda: now[0], lambda port: [{"port": port, "Status": "OK"}])
    try:
        log.observe_reply("<Run|FS:300,1000>")
        now[0] += 10
        log.begin(port="COM6", reason="No controller responses", context={"job_sha256": "source"})
        log._probe[2].result(timeout=2)
        recovery = {"state": "reconnecting", "message": "Retrying", "reconnect_attempts": 1, "windows_usb_restart": ""}
        continuation = {"state": "armed", "message": "Enabled"}
        log.poll(recovery, continuation)
        log.poll(recovery, continuation)
        recovery.update(state="recovered", message="Home complete", reconnect_attempts=3, windows_usb_restart="Restarted COM6")
        continuation.update(message="Automatically continued from conservative overlap boundary")
        log.poll(recovery, continuation)
        assert not log.pending
    finally:
        log.close()

    records = [json.loads(line) for line in log.path.read_text().splitlines()]
    assert [r["event"] for r in records] == ["fault", "windows_usb_status", "recovery_step", "recovery_step"]
    assert len({r["incident"] for r in records}) == 1
    assert records[0]["last_reply"] == {"text": "<Run|FS:300,1000>", "age_seconds": 10.0}
    assert records[1]["devices"] == [{"port": "COM6", "Status": "OK"}]
    assert records[-1]["reconnect_attempts"] == 3

    reopened = RecoveryDiagnostics(tmp_path, lambda: now[0])
    reopened.begin(port="COM6", reason="Another fault", context={})
    after_reopen = [json.loads(line) for line in reopened.path.read_text().splitlines()]
    assert len(after_reopen) == 5 and after_reopen[:4] == records
    assert after_reopen[-1]["incident"] != records[0]["incident"]


def test_rollover_keeps_one_bounded_history_file(tmp_path):
    log = RecoveryDiagnostics(tmp_path, lambda: 0)
    log.MAX_BYTES = 512
    for number in range(8):
        log.begin(port="COM6", reason=f"Fault {number}", context={})
    files = sorted(log.path.parent.iterdir())
    assert files == [log.path, log.path.with_suffix(".jsonl.1")]
    assert all(f.stat().st_size <= log.MAX_BYTES for f in files)


def test_windows_device_inspection_reads_only_matching_usb_port(monkeypatch):
    calls = []

    def powershell(script, *, timeout):
        calls.append((script, timeout))
        return '[{"Status":"OK"}]'

    monkeypatch.setattr("ttc3018_control.usb_device_recovery.powershell", powershell)
    assert inspect_windows_port("COM6") == [{"Status": "OK"}]
    script, timeout = calls[0]
    assert "Get-PnpDevice -PresentOnly -Class Ports" in script and r"\(COM6\)$" in script
    assert "restart-device" not in script and timeout == 8
