# Modern Klipper compatibility baseline

Target: official Klipper v0.14.0, c9559fa04ec6b11fb1a9a1610903546319fcf310 (2026-11-20).
Verified Homing baseline: 193888bf119d5ccfadc5442c49d1f856ab5c92ff.
The legacy physical acceptance and installation remain independent.

## Reviewed interfaces

| Path | Modern interface observed | Port requirement |
| --- | --- | --- |
| klippy/toolhead.py | LookAheadQueue; set_position(newpos, homing_axes=""); move(newpos, speed); drip_move(newpos, speed, drip_completion) | Rework private reference isolation and queue synchronization against modern motion lifecycle. |
| klippy/extras/homing.py | HomingMove.homing_move; Homing.home_rails; PrinterHoming.cmd_G28 | Preserve native dispatch and wrappers; port bounded stop and reference hooks. |
| klippy/kinematics/corexy.py | calc_position; clear_homing_state(clear_axes) | Reuse native invalidation; verify reporting and position publication. |
| klippy/stepper.py | get_mcu_position(cmd_pos=None); get_past_mcu_position(print_time) | Qualify counter epochs and continuity; do not infer physical feedback. |
| klippy/extras/tmc.py | TMCCommandHelper; TMCVirtualPinHelper | Review enable/disable, temporary current and endstop restoration. |
| klippy/extras/tmc_uart.py | reg_read; reg_write | Port bounded transport and cleanup without weakening native error handling. |
| klippy/extras/virtual_sdcard.py | is_active; work_handler | Preserve exclusive print dispatch ownership. |
| klippy/gcode.py | _process_commands; get_mutex | Port failure-state admission and native lifecycle exceptions. |

These are source-interface observations, not proof of motion compatibility.

## Release gates

1. Unmodified modern host: disabled/read-only extra and ordinary G28 fixture.
2. Port bounded transport and private reference isolation; prove cleanup and counter continuity.
3. Port native verified G28 and failure lifecycle; run the full native regression suite.
4. Integrate restricted calibration and recovery through a shared engine.
5. Establish generic reversible installation and owner-attended modern hardware acceptance.

No automatic patch application, service change or live motion is authorized by the initial compatibility checker. A recognized source revision is not yet a supported installation target.
