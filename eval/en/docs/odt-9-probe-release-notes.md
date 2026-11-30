# ODT-9 Wireless Temperature Probe Release Notes

Firmware updates for the ODT-9 probe and its gateway. Newest version first.

## Version 3.2.0 (October 2026)

### New

- Adjustable reporting interval: 15 seconds, 1 minute, 5 minutes or 15 minutes. It was previously fixed at 1 minute. The default for new and updated probes is 5 minutes.
- Alarm hold: an alarm now stays active on the gateway dashboard until someone acknowledges it, even if the temperature returns to normal.

### Battery life

- At the default 5-minute interval, expected battery life is now about 3 years. At the old fixed 1-minute interval it was about 18 months.
- At the 15-second interval, expect about 4 months.
- The low battery warning now appears at 15% instead of 5%, which gives about 6 weeks of notice before the probe stops reporting.

### Fixes

- Fixed readings freezing after a gateway restart (issue ODT-1182).
- Fixed wrong timestamps after daylight saving time changes.

### Known issues

- Probes paired before version 2.8 must be paired again after updating. Hold the pair button for 6 seconds until the LED blinks amber, then add the probe from the gateway dashboard.

## Version 3.1.4 (July 2026)

- Radio range in metal cold rooms improved from about 25 m to about 40 m when the external antenna kit ODT-ANT2 is fitted.
- Fixed a gateway crash when more than 64 probes were connected at once.

## How to update

Updates install over the air from the gateway. Each probe takes about 8 minutes. The probe keeps logging during the update but only sends data once it has finished. Do not remove the battery during an update, or the probe may need to be returned for service.
