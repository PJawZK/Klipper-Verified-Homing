# Requirements

The primary product is autonomous bidirectional homing without manual printhead repositioning. Verification, diagnostics and deployment infrastructure support that outcome.

## Core scope
- Optional standalone Python extra, initially CoreXY and TMC2209 sensorless XY; normal Z and disabled-mode homing unchanged.
- Start in configured homing direction where safe; capture trigger reference; retract/settle; search opposite direction with existing homing primitives; compare commanded trigger-to-trigger travel against position_max minus position_min when these represent mechanical contacts.
- Read existing endstop direction, limits, speed, step distance and driver configuration. New tolerance/retry settings only if necessary. No duplicate axis geometry by default.
- Accept reference only after validation; on failure invalidate affected coordinates and block continuation. Preserve or restore driver state and currents.
- Later: bounded retries and adaptive ordering, only if recovery path is independently justified. Separate printer-specific collision rules from generic verification.
- Begin with an explicit experimental command; G28 integration only after approval and hardware validation.
- Host-side only; no official source changes for standalone release. Independent installer/update mechanism later. Eventual upstream integration is optional.

## Non-goals
Closed-loop control, replacement of StallGuard, arbitrary endstop support, automatic calibration of unknown mechanics, guaranteed collision prevention, autonomous hardware tests.

## Open decisions
Tolerance, retry defaults, exact command/API, final endpoint reference policy, supported versions and safe search bounds are not frozen. Determine in source analysis.
