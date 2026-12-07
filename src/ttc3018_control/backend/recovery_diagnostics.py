"""Keep a bounded local record of controller faults without logging the stream."""

from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
import json
from pathlib import Path
from uuid import uuid4


class RecoveryDiagnostics:
    MAX_BYTES = 256 * 1024

    def __init__(self, root, clock, inspect_usb=None):
        self.path = Path(root) / "logs" / "controller-recovery.jsonl"
        self.clock = clock
        self.inspect_usb = inspect_usb
        self._worker = ThreadPoolExecutor(max_workers=1, thread_name_prefix="usb-diagnostic") if inspect_usb else None
        self._probe = None
        self._incident = None
        self._last_reply = None
        self._last_step = None

    @property
    def pending(self):
        return self._incident is not None or self._probe is not None

    def observe_reply(self, text):
        self._last_reply = (self.clock(), text[:512])

    def begin(self, *, port, reason, context):
        self._incident = uuid4().hex
        self._last_step = None
        now = self.clock()
        reply = None if self._last_reply is None else {
            "text": self._last_reply[1], "age_seconds": round(max(0, now - self._last_reply[0]), 3),
        }
        self._append(self._incident, "fault", port=port, reason=reason[:1024], last_reply=reply, **context)
        if self._worker is not None and port and self._probe is None:
            self._probe = (self._incident, port, self._worker.submit(self.inspect_usb, port))

    def poll(self, watchdog, continuation):
        if self._probe is not None and self._probe[2].done():
            incident, port, probe = self._probe
            self._probe = None
            try:
                self._append(incident, "windows_usb_status", port=port, devices=probe.result())
            except Exception as exc:
                self._append(incident, "windows_usb_status", port=port, error=str(exc)[:512])
        if self._incident is None:
            return
        step = {
            "state": watchdog["state"], "message": watchdog["message"][:1024],
            "reconnect_attempts": watchdog["reconnect_attempts"],
            "windows_usb_restart": watchdog["windows_usb_restart"][:512],
            "continuation_state": continuation["state"],
            "continuation_message": continuation["message"][:1024],
        }
        if step != self._last_step:
            self._append(self._incident, "recovery_step", **step)
            self._last_step = step
        if step["state"] in {"cancelled", "failed"} or (
            step["state"] == "recovered" and step["continuation_state"] != "returning"
            and (step["continuation_state"] != "armed" or "Automatically continued" in step["continuation_message"])
        ):
            self._incident = None

    def _append(self, incident, event, **payload):
        record = {"timestamp_utc": datetime.now(timezone.utc).isoformat(timespec="milliseconds"),
                  "incident": incident, "event": event, **payload}
        data = (json.dumps(record, ensure_ascii=True) + "\n").encode("ascii")
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            if self.path.exists() and self.path.stat().st_size + len(data) > self.MAX_BYTES:
                self.path.replace(self.path.with_suffix(".jsonl.1"))
            with self.path.open("ab") as stream:
                stream.write(data)
        except OSError:
            # A diagnostics failure must never interfere with transport recovery.
            pass

    def close(self):
        if self._worker is not None:
            self._worker.shutdown(wait=False, cancel_futures=True)
