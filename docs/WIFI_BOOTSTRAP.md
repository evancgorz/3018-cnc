# Retired Wi-Fi bootstrap workflow

Pine now uses USB serial for physical operation. Wi-Fi setup, connection choices,
automatic discovery and USB-to-Wi-Fi handoff are removed from the operator flow.
Saved Wi-Fi transport preferences migrate to USB. The digital twin still uses
its isolated loopback transport.

Use the [USB connection and recovery guide](../README.md#usb-connection-and-recovery)
and [agent workflow](AGENT_CNC_JOB_WORKFLOW.md). USB supports normal jobs and
retrying, guarded recovery; there is no setup-only USB mode in production.

Legacy Wi-Fi protocol helpers/tests remain for compatibility with historical
artifacts and injected development compositions. They are not production machine
connection entry points.
