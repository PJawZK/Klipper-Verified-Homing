# Architecture — proposal

Sequence controller -> existing Klipper homing/endstop primitives -> trigger capture -> kinematic displacement -> validator -> coordinate commit/invalidation. Driver setup/cleanup and exceptions must be handled on every path.

Investigate HomingMove, StepperPosition, Homing, MCU step tracking, CoreXY calc_position, TMC virtual endstop lifecycle, toolhead/kinematics homed-state APIs, coordinate resets, movement bounds and homing_override interactions. Do not presume private APIs are stable. Distinguish trigger vs halt positions and include retract movements. A second ordinary G28 may reset coordinates, so it alone is insufficient.

Keep validation pure where practical; isolate version-specific adapters. Prefer smallest integration; if standalone cannot preserve safety invariants, stop and document alternatives instead of patching upstream silently.

Reference forks: https://github.com/PJawZK/klipper_jz and https://github.com/PJawZK/moonraker_jz (read-only initially).
