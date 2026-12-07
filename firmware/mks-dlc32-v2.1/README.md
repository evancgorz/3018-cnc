# MKS DLC32 V2.1 firmware preparation

Prepared offline on 2026-11-08. No serial connection, reset, erase, firmware
write, application restart or machine motion was performed for this preparation.
The running CNC job was left alone.

## Staged locally

- Official FluidNC v4.1.1 Windows release, including Espressif esptool 5.1.0.
  Release download SHA-256 was checked against GitHub's asset digest.
- Official ESP32 no-radio ELF from that same release, also digest-verified.
  Converted offline to `noradio-candidate/firmware.bin`; esptool validated its
  image checksum and appended hash. This is an application candidate, **not a
  complete flash image or an approved installation**. Its DIO/80 MHz/4 MB image
  header follows the upstream ESP32 build target; actual board flash capacity
  and the complete bootloader/partition layout must be checked before use.
- Makerbase CNC/Normal candidates for TS24 and TS35 from the pinned vendor
  commit in `manifest.json`. These are dated May 2022; they might be older than
  the currently installed firmware. Do not assume reflashing them is an update.
- Twelve existing local Pine configuration files, copied and hash-recorded in
  `local-settings-backup/`. **This is not a controller settings dump or full
  chip backup.** Historical logs did not supply a usable firmware version or
  numeric GRBL settings dump.
- An explicitly non-installable board/configuration draft, sources, hash
  manifest, and the maintenance/rollback procedure below.

Downloads and private backups are ignored by Git. The manifest records their
local integrity; keep the backup files locally and copy verified chip backups
to a second disk before flashing.

## Recommended route and remaining decisions

FluidNC no-radio is the proposed USB-only migration candidate. It is not proven
to fix the observed disconnects, and Pine has not been commissioned against it
on this machine. A vendor reflash remains the lower-change alternative once
the installed version and correct hardware/display variant are known.

The upstream MKS example is for a K40 **laser**, not this 3018. It contains
inappropriate motor settings, laser outputs and startup macros. It is retained
as `sources/UPSTREAM-LASER-EXAMPLE-DO-NOT-INSTALL.yaml` only for pin reference.
Never upload that file to this CNC. The Makerbase touchscreen is not supported
by standard FluidNC; check whether one needs to be retained before choosing.

Still required during an authorized, stopped maintenance window:

1. Capture the installed startup/version response and `$I`, `$$`, `$#`, `$G`
   and `$N` through an exclusive controller connection. Preserve raw responses.
   Read steps/mm, direction masks, maximum rates, accelerations, limits,
   homing order/direction/feed/seek/pulloff, probe polarity, spindle scale and
   startup blocks. Do not substitute example/default values.
2. Confirm the exact PCB revision, driver modules and any display. Inspect
   existing spindle power wiring and physical emergency-stop behavior.
3. Make two independent full-chip reads, confirm equal size and SHA-256,
   and verify a backup against the chip. Record chip/flash/security information.
   Those operations reset the board into its bootloader; they cannot be done
   while cutting. Flash encryption/secure boot findings require review; never
   override protection with `--force` or write eFuses.
4. Complete and review the machine-specific FluidNC configuration and flash
   layout. Keep USB only, preserve the established S1000 full-power command
   scale, use CNC spindle control rather than laser mode, and enable no startup
   motion/spindle macros. No flash-ready configuration is claimed yet.

## Maintenance window: backup first

This preparation does not authorize these physical operations. Once explicitly
authorized, first finish/stop the job, verify stopped motion and spindle, prevent
queued/automatic continuation, and disconnect Pine's serial session. Keep the
frontend available. Confirm recovery is idle/recovered/cancelled, with no other
sender owning the COM port. Isolate spindle power so a reset/output transient
cannot start it. The Windows USB recovery task is on-demand only; the backend
must not trigger it during maintenance.

Use the current discovered CNC COM port (COM6 was last known), not a wildcard.
From this folder in PowerShell, **only after those conditions and authorization**:

```powershell
$tool = Join-Path $PWD 'fluidnc-v4.1.1/fluidnc-v4.1.1-win64/win64/esptool.exe'
$cncPort = 'COM6' # rediscover and verify before use
$backupDir = Join-Path $PWD ('chip-backups/' + (Get-Date -Format 'yyyyMMdd-HHmmss'))
New-Item -ItemType Directory -Path $backupDir -ErrorAction Stop | Out-Null
& $tool --chip esp32 --port $cncPort --baud 115200 --after no-reset flash-id
# Record output, check actual detected capacity and security information.
# Stop on any nonzero exit code; never proceed on a partial/failed read.
& $tool --chip esp32 --port $cncPort --baud 115200 --after no-reset read-flash 0 ALL "$backupDir/read1.bin"
if ($LASTEXITCODE -ne 0) { throw 'First backup failed' }
& $tool --chip esp32 --port $cncPort --baud 115200 --after no-reset read-flash 0 ALL "$backupDir/read2.bin"
if ($LASTEXITCODE -ne 0) { throw 'Second backup failed' }
$first = Get-FileHash -Algorithm SHA256 -LiteralPath "$backupDir/read1.bin"
$second = Get-FileHash -Algorithm SHA256 -LiteralPath "$backupDir/read2.bin"
if ($first.Hash -ne $second.Hash) { throw 'Chip backups disagree; do not flash' }
& $tool --chip esp32 --port $cncPort --baud 115200 --after no-reset verify-flash 0 "$backupDir/read1.bin"
if ($LASTEXITCODE -ne 0) { throw 'Backup does not verify against controller' }
```

Check both file sizes against the detected full-chip capacity. Use 115200 baud
initially because this USB path has been unreliable. No erase/write command is
provided as an execution script: final image choice, settings and flash layout
are intentionally pending the evidence above. Do not run bundled `install-*`,
`erase.bat`, `checksecurity.bat` or `fluidterm.bat` during the current job.

## Rollback and commissioning

The rollback source is the verified **full-chip backup from this exact board**,
not the 2022 vendor download. On later explicit rollback authorization, restore
the full dump at address 0 using the detected chip parameters and `keep` flash
header settings, then verify it and reboot. This restores flash contents, not
eFuses, physical machine position or assurance of the old work zero.

Before any cut on replacement firmware: confirm Pine status parsing and
acknowledgements, stationary spindle-off behavior, emergency stop and all input
polarities; check small single-axis moves and measured distances; home Z away
from stock first and verify XY directions/travel; test probing and plain-English
work-zero setup; check M3/S scaling and M5 separately; run a spindle-off air job,
then a spindle-on comparison and intentional disconnect recovery. Confirm return
to home after completion. Restore the saved default recovery preference only
after these checks. Do not resume an interrupted physical job across a firmware
change using old position trust.

## Official references

- [FluidNC v4.1.1 release](https://github.com/bdring/FluidNC/releases/tag/v4.1.1)
- [FluidNC MKS DLC32 hardware documentation](https://github.com/bdring/fluidnc-wiki-content/blob/main/hardware/3rd-party/MKS_DLC32.md)
- [FluidNC release build configuration](https://github.com/bdring/FluidNC/blob/v4.1.1/platformio.ini)
- [Makerbase firmware variants and installation](https://github.com/makerbase-mks/MKS-DLC32/wiki/Firmware)
- [Espressif backup, image conversion and flashing commands](https://docs.espressif.com/projects/esptool/en/latest/esp32/esptool/basic-commands.html)
