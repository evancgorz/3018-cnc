"""Retry controller recovery with bounded stop/reset checks and guarded homing.

Serial-port availability alone never proves controller responsiveness. Recovery
requires acknowledged spindle stop and fresh Idle/zero-RPM before homing.
"""

from __future__ import annotations

from typing import Any, Callable

from ..application.machine_session import ActionOutcome
from ..usb_device_recovery import UsbDeviceRecovery


class JobWatchdogRecovery:
    """Own the non-resuming recovery sequence for a failed streamed job."""

    # Controller TCP bridges can take several seconds to become responsive
    # after GRBL resets or the motion planner is cleared. Keep retrying the
    # one saved endpoint long enough for that recovery to settle.
    RECONNECT_RETRY_DELAY = 10.0
    RECONNECT_ATTEMPT_TIMEOUT = 15.0
    SAFE_IDLE_TIMEOUT = 12.0

    def __init__(self, *, clock: Callable[[], float], on_start=None) -> None:
        self._clock = clock
        self._state = "idle"
        self._message = "No watchdog recovery is active."
        self._reason = ""
        self._host = ""
        self._port = 0
        self._usb = False
        self._serial_port = ""
        self._attempts = 0
        self._reset_attempted = False
        self._hardware_reset_attempted = False
        self._next_attempt_at: float | None = None
        self._attempt_deadline: float | None = None
        self._safe_idle_deadline: float | None = None
        self._status_before_stop: Any | None = None
        self._automatic_home = False
        self._status_before_home: Any | None = None
        self._windows_usb = UsbDeviceRecovery()
        self._windows_restart_after = 0.0
        self._windows_restart_message = ""
        self._on_start = on_start

    @property
    def active(self) -> bool:
        return self._state in {"reconnecting", "restarting-usb-device", "waiting-for-reset", "waiting-for-m5-ack", "waiting-for-idle", "ready", "home-requested"}

    def start(self, application: Any, reason: str, *, now: float | None = None,
              auto_home: bool = False) -> None:
        """Disconnect and begin exact-endpoint Wi-Fi retry.

        ``auto_home`` is enabled only by recovery paths that have explicitly
        chosen automatic guarded homing. Homing still requires a fresh
        post-M5 Idle report at zero RPM, and the failed job is never resumed.
        """
        current = self._clock() if now is None else float(now)
        self._state = "reconnecting"
        self._reason = str(reason)
        self._automatic_home = bool(auto_home)
        self._message = (
            "Controller reset detected; reconnecting to saved Wi-Fi before guarded homing."
            if self._automatic_home else
            "Controller stopped responding; reconnecting to saved Wi-Fi."
        )
        self._attempts = 0
        self._windows_restart_message = ""
        self._next_attempt_at = None
        self._attempt_deadline = None
        self._safe_idle_deadline = None
        self._status_before_stop = None
        self._host = ""
        self._port = 0
        if bool(getattr(application, "simulation_active", False)):
            self._fail("Digital-twin watchdog recovery does not reconnect to a physical controller.")
            return
        service = getattr(application, "connection_service", None)
        self._usb = bool(getattr(application, "_usb_only_operations", False)
                         or getattr(service, "usb_job_mode", False))
        settings = getattr(application, "settings", None)
        self._serial_port = str(getattr(settings, "usb_port", "") or getattr(service, "endpoint", "")).strip()
        self._host = str(getattr(settings, "wifi_host", "")).strip()
        try:
            self._port = int(getattr(settings, "wifi_port", 0) or 0)
        except (TypeError, ValueError):
            self._port = 0
        if self._usb and not self._serial_port:
            self._fail("No saved USB port is available. Connect the controller by USB first.")
            return
        if not self._usb and (not self._host or not 1 <= self._port <= 65535):
            self._fail("No valid saved Wi-Fi endpoint is available; reconnect the controller manually.")
            return
        if self._usb:
            self._message = "Controller connection lost; retrying USB before guarded recovery."
            if self._on_start is not None:
                try:
                    self._on_start(self._serial_port, self._reason)
                except Exception:
                    # Evidence collection is best effort and never gates recovery.
                    pass
        try:
            outcome = application.disconnect(
                "Controller reset detected; reconnecting before guarded homing"
                if self._automatic_home else
                "Controller stopped responding during the job"
            )
        except (RuntimeError, ValueError, TypeError, OSError) as exc:
            self._fail(f"Could not close the silent controller session: {exc}")
            return
        if outcome is not None and getattr(outcome, "accepted", True) is False:
            self._fail(f"Could not close the silent controller session: {getattr(outcome, 'message', 'disconnect rejected')}")
            return
        self._begin_attempt(application, current)

    def poll(self, application: Any, *, now: float | None = None,
             connection_outcome: Any | None = None) -> None:
        """Advance retries and the post-stop status gate without blocking."""
        current = self._clock() if now is None else float(now)
        if self._state == "restarting-usb-device":
            result = self._windows_usb.poll()
            if result is not None:
                accepted, message = result
                self._windows_restart_message = message
                self._state = "reconnecting"
                self._attempt_deadline = None
                self._next_attempt_at = current + self.RECONNECT_RETRY_DELAY
                self._message = message + "; waiting for USB rediscovery before reconnecting."
            return
        if self._state == "waiting-for-reset":
            if not bool(getattr(application, "connected", False)):
                self._restart_connection(application, current, "Disconnected after controller reset")
            elif self._safe_idle_deadline is not None and current >= self._safe_idle_deadline:
                self._on_reconnected(application, current)
            return

        if self._state == "home-requested":
            if not bool(getattr(application, "connected", False)):
                self._restart_connection(application, current, "Controller disconnected during recovery homing")
                return
            status = getattr(application, "status", None)
            if (bool(getattr(application, "status_fresh", False))
                    and status is not None and status is not self._status_before_home
                    and str(getattr(status, "state", "")) == "Idle"
                    and getattr(status, "spindle", None) == 0
                    and bool(getattr(application, "reference_trusted", False))):
                self._state = "recovered"
                self._message = "Recovery homing complete; controller is Idle with spindle stopped. Prepare the saved job continuation."
            return

        if self._state == "reconnecting":
            if bool(getattr(application, "connected", False)):
                self._on_reconnected(application, current)
                return
            if (connection_outcome is not None
                    and getattr(connection_outcome, "accepted", True) is False):
                self._retry_or_fail(application, current, str(getattr(connection_outcome, "message", "Controller reconnect failed")))
                return
            if self._attempt_deadline is not None and current >= self._attempt_deadline:
                try:
                    application.disconnect("Controller recovery attempt timed out")
                except (RuntimeError, ValueError, TypeError, OSError):
                    pass
                self._retry_or_fail(application, current, "Controller reconnect timed out")
                return
            if self._next_attempt_at is not None and current >= self._next_attempt_at:
                self._begin_attempt(application, current)
            return

        if self._state == "waiting-for-m5-ack":
            if not bool(getattr(application, "connected", False)):
                self._restart_connection(application, current,
                    "Controller disconnected while waiting for M5 acknowledgement")
                return
            pending_acks = getattr(application, "manual_pending_acks", None)
            if isinstance(pending_acks, int) and pending_acks == 0:
                self._state = "waiting-for-idle"
                self._status_before_stop = getattr(application, "status", None)
                try:
                    application.request_status()
                except (RuntimeError, ValueError, TypeError, OSError) as exc:
                    self._fail(f"Fresh status request after M5 acknowledgement failed: {exc}")
                    return
                self._message = "M5 acknowledged; waiting for a fresh GRBL Idle report at 0 RPM."
                return
            if self._safe_idle_deadline is not None and current >= self._safe_idle_deadline:
                reset = getattr(application, "soft_reset", None)
                if self._usb and not self._reset_attempted and callable(reset):
                    self._reset_attempted = True
                    try:
                        outcome = reset()
                        if not bool(getattr(outcome, "accepted", False)):
                            raise RuntimeError(getattr(outcome, "message", "Reset rejected"))
                        self._state = "waiting-for-reset"
                        self._safe_idle_deadline = current + 3.0
                        self._message = "USB is open but silent; resetting controller before checking spindle stop again."
                        return
                    except (RuntimeError, ValueError, TypeError, OSError):
                        pass
                reset = getattr(application, "reset_usb_controller", None)
                if self._usb and not self._hardware_reset_attempted and callable(reset):
                    self._hardware_reset_attempted = True
                    try:
                        outcome = reset()
                        if not bool(getattr(outcome, "accepted", False)):
                            raise RuntimeError(getattr(outcome, "message", "Reset rejected"))
                        self._state = "waiting-for-reset"
                        self._safe_idle_deadline = current + 3.0
                        self._message = "Controller ignored soft reset; USB hardware reset requested."
                        return
                    except (RuntimeError, ValueError, TypeError, OSError):
                        pass
                self._restart_connection(application, current,
                    "M5 was not acknowledged after reconnect/reset")
            return

        if self._state != "waiting-for-idle":
            return
        if not bool(getattr(application, "connected", False)):
            self._restart_connection(application, current,
                "Controller disconnected while confirming spindle stop")
            return
        status = getattr(application, "status", None)
        fresh = bool(getattr(application, "status_fresh", False))
        if (fresh and status is not None and status is not self._status_before_stop
                and str(getattr(status, "state", "")) == "Idle"
                and getattr(status, "spindle", None) == 0):
            self._state = "ready"
            self._safe_idle_deadline = None
            if self._automatic_home:
                self._message = "Fresh GRBL Idle and 0 RPM confirmed; starting guarded homing after controller reset."
                self._request_home(application, automatic=True)
            else:
                self._message = "Fresh GRBL Idle and 0 RPM confirmed. Continue to home or cancel recovery."
            return
        if self._safe_idle_deadline is not None and current >= self._safe_idle_deadline:
            self._restart_connection(application, current,
                "A fresh GRBL Idle report with 0 RPM was not received after M5")

    def observe_usb_reset(self, *, now: float | None = None) -> None:
        """Recheck stop on the same serial connection; reopening may reset again."""
        if self._usb and self.active and self._state != "restarting-usb-device":
            self._state = "reconnecting"
            self._safe_idle_deadline = None
            self._status_before_stop = None
            self._message = "Controller reset observed; rechecking spindle stop before recovery."

    def continue_to_home(self, application: Any) -> ActionOutcome:
        """Start guarded homing only after the operator explicitly requests it."""
        if self._state != "ready" or not self._fresh_idle_zero(application):
            return ActionOutcome(False, "Continue to home is available only after a fresh Idle/0-RPM report")
        return self._request_home(application, automatic=False)

    def _request_home(self, application: Any, *, automatic: bool) -> ActionOutcome:
        """Call the existing homing guards after this recovery's fresh Idle gate."""
        try:
            outcome = application.home_machine()
        except (RuntimeError, ValueError, TypeError, OSError) as exc:
            message = f"Automatic guarded homing failed — {exc}" if automatic else f"Homing request failed — {exc}"
            self._message = message
            return ActionOutcome(False, message)
        if bool(getattr(outcome, "accepted", False)):
            self._status_before_home = getattr(application, "status", None)
            self._state = "home-requested"
            default_message = (
                "Guarded homing started automatically after controller reset"
                if automatic else "Guarded homing started by operator"
            )
            self._message = str(getattr(outcome, "message", default_message))
        else:
            rejected = str(getattr(outcome, "message", "Homing was not accepted; review the machine state"))
            self._message = f"Automatic guarded homing was blocked — {rejected}" if automatic else rejected
        return outcome

    def cancel(self) -> ActionOutcome:
        """Stop connection retries or dismiss the ready-to-home step."""
        if self._state not in {"reconnecting", "ready"}:
            return ActionOutcome(False, "Recovery cannot be canceled at this step")
        self._state = "cancelled"
        self._message = "Recovery canceled; the job remains failed and homing was not started."
        return ActionOutcome(True, self._message)

    def snapshot(self, application: Any | None = None) -> dict[str, Any]:
        can_continue = self._state == "ready" and application is not None and self._fresh_idle_zero(application)
        can_cancel = self._state in {"reconnecting", "ready"}
        return {
            "state": self._state,
            "message": self._message,
            "reason": self._reason,
            "saved_wifi_host": self._host,
            "saved_wifi_port": self._port,
            "transport": "USB serial" if self._usb else "Wi-Fi TCP",
            "saved_usb_port": self._serial_port,
            "reconnect_attempts": self._attempts,
            "windows_usb_restart": self._windows_restart_message,
            "max_reconnect_attempts": None,
            "can_continue_to_home": bool(can_continue),
            "can_cancel": bool(can_cancel),
            "automatic_homing": self._automatic_home,
        }

    def _begin_attempt(self, application: Any, now: float) -> None:
        self._attempts += 1
        self._reset_attempted = False
        self._hardware_reset_attempted = False
        self._next_attempt_at = None
        self._attempt_deadline = now + self.RECONNECT_ATTEMPT_TIMEOUT
        try:
            if self._usb:
                discover = getattr(application, "usb_ports", None)
                ports = [item[0] for item in discover()] if callable(discover) else []
                if self._serial_port not in ports and len(ports) == 1:
                    self._serial_port = ports[0]
                outcome = application.connect_usb(self._serial_port, job_mode=True)
            else:
                outcome = application.reconnect_saved_wifi()
        except (RuntimeError, ValueError, TypeError, OSError) as exc:
            self._retry_or_fail(application, now, f"Controller reconnect could not start: {exc}")
            return
        if not bool(getattr(outcome, "accepted", False)):
            self._retry_or_fail(application, now, str(getattr(outcome, "message", "Controller reconnect was rejected")))

    def _retry_or_fail(self, application: Any, now: float, message: str) -> None:
        self._attempt_deadline = None
        # After normal reconnect/reset fails, restart only the CNC's Windows
        # USB device. Keep slow OS work off the backend's polling thread.
        if self._usb and self._attempts >= 2 and now >= self._windows_restart_after:
            self._windows_restart_after = now + 120.0
            try:
                application.disconnect("Restarting CNC USB device in Windows")
                if self._windows_usb.begin(self._serial_port):
                    self._state = "restarting-usb-device"
                    self._next_attempt_at = None
                    self._message = "Restarting the CNC USB device in Windows; no user acknowledgement needed."
                    return
            except (RuntimeError, ValueError, TypeError, OSError) as exc:
                self._windows_restart_message = str(exc)
        self._next_attempt_at = now + self.RECONNECT_RETRY_DELAY
        endpoint = f"USB {self._serial_port}" if self._usb else "saved Wi-Fi"
        self._message = f"{message}; retrying {endpoint} in {self.RECONNECT_RETRY_DELAY:g}s (attempt {self._attempts + 1})."

    def _restart_connection(self, application: Any, now: float, reason: str) -> None:
        """Retry Wi-Fi and M5 if the controller vanishes during stop verification."""
        try:
            application.disconnect(reason)
        except (RuntimeError, ValueError, TypeError, OSError):
            pass
        self._state = "reconnecting"
        self._safe_idle_deadline = None
        self._status_before_stop = None
        self._retry_or_fail(application, now, reason)

    def _on_reconnected(self, application: Any, now: float) -> None:
        service = getattr(application, "connection_service", None)
        mode = getattr(getattr(service, "mode", None), "value", getattr(service, "mode", ""))
        endpoint = str(getattr(service, "endpoint", ""))
        port = int(getattr(service, "port", 0) or 0)
        expected = (mode == "USB serial" and endpoint == self._serial_port) if self._usb else (
            mode == "Wi-Fi TCP" and endpoint == self._host and port == self._port)
        if not expected:
            self._fail("Recovery connected through an unexpected endpoint; inspect the connection before moving.")
            return
        self._attempt_deadline = None
        self._next_attempt_at = None
        self._status_before_stop = getattr(application, "status", None)
        try:
            outcome = application.stop_spindle()
            if not bool(getattr(outcome, "accepted", False)):
                self._fail(str(getattr(outcome, "message", "M5 was not accepted")))
                return
        except (RuntimeError, ValueError, TypeError, OSError) as exc:
            self._fail(f"M5 request failed after reconnect: {exc}")
            return
        self._state = "waiting-for-m5-ack"
        self._safe_idle_deadline = now + self.SAFE_IDLE_TIMEOUT
        self._message = "Checking that the controller has stopped the spindle; no user acknowledgement needed."

    def _fresh_idle_zero(self, application: Any) -> bool:
        status = getattr(application, "status", None)
        return bool(
            self._state == "ready"
            and bool(getattr(application, "connected", False))
            and bool(getattr(application, "status_fresh", False))
            and status is not None
            and status is not self._status_before_stop
            and str(getattr(status, "state", "")) == "Idle"
            and getattr(status, "spindle", None) == 0
        )

    def _fail(self, message: str) -> None:
        self._state = "failed"
        self._message = str(message)
        self._attempt_deadline = None
        self._next_attempt_at = None
        self._safe_idle_deadline = None
