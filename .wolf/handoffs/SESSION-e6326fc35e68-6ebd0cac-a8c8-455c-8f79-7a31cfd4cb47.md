# Isolated Y coordinate acceptance

## Done

- Added fixture-only KVH_VERIFY_Y for one or two complete verified runs, with the original Y+ endstop as the frame anchor and measured final release compensation.
- Native verified success in both modes, rejection on a second-run mismatch, failed publication shutdown and ordinary Y G-code after a successful commit. Python 3.9 and 3.12 each passed 117 tests.

## Next

- Review native results and separately authorize a live command before testing on Artsy. Confirm the calculated released position against the physical reference before an explicitly selected short move.

## Context

- The attended observation-only mode retry passed both modes and restored original Klippy and Moonraker. Live observation admission and the staged candidate patch remain as before. No hardware was accessed for the coordinate acceptance implementation.
