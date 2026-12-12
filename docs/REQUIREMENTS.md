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

## Native integration acceptance

- Extend Klipper's native homing, movement authorization, status and configuration interfaces. Preserve native G28, individual axis requests, homing direction and sequencing, homing_override, safe_z_home and macro composition. Ordinary homing remains available when verification is disabled, and unmanaged axes retain their normal behavior.
- Use native parsed rail limits, speeds, driver settings and step geometry with their existing semantics. Add settings only for new verification behavior. Separate printer-specific reachability, positioning and recovery from the generic engine. The generic engine must support either sequencing order.
- A supported installation should retain the existing Klipper host, Moonraker connection, Mainsail and KlipperScreen, configuration and normal print workflow. Use native G-code and status objects for opt-in verification and errors. Keep emergency stop and ordinary recovery available.

## Native homing configuration and machine policy

- Preserve user control over homing current, speed, direction and axis sequence. Use native parsed values where their semantics fit the verified move.
- Keep ordinary Klipper homing when Verified Homing is disabled or stock G28 is selected. Preserve native functions and existing macro composition unless replaced with equivalent or extended behavior.
- Keep Artsy geometry, sequencing, and special reachability and recovery separate from generic G28. Conventional unrestricted printers may explicitly opt in without a machine provider.
- Keep verified-specific settings configurable where needed. Avoid duplicating native values. Reject an undefined release rather than silently selecting a fixed movement.
