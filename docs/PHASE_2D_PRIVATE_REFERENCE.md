# Phase 2D — Private reference and native verified travel

The isolated native fixture completed bidirectional X and Y verification on both Klipper pins. The implementation uses Klippy's existing toolhead queue and MCU host endstop path. It adds a scoped authorization for one CoreXY axis and keeps the last published reference visible until commit. The scope requires MCU file output and rejects a configured API socket. There is no G-code command or deployment path for this operation.

## Minimum core changes

| File | Changed behavior and functions |
| --- | --- |
| `klippy/toolhead.py` | `begin_homing_reference` owns admission, clears selected-axis trust and snapshots the published position. `move`, `drip_move` and `set_position` accept an explicit scope only for checked private movement and halt accounting. `release_homing_reference` checks the per-release budget before queue submission. `get_position`, `get_status` and `get_homing_report_position` expose the published reference. `finish_homing_reference` commits once after validation or restores the previous numeric reference, invalidates the selected axis and latches movement on rejection. Unconfirmed begin/close invokes native shutdown. |
| `klippy/kinematics/corexy.py` | `check_move` consumes the private envelope only for that authorized move. The selected axis stays unhomed to ordinary kinematics. Legacy adds `clear_homing_state` for selective invalidation without a motor-disable operation. |
| `klippy/extras/homing.py` | `HomingMove` limits private moves to triggered, trigger-checked probe-position capture using the exact selected rail endstop. It applies the captured halt privately and fences commit during callbacks and cleanup. Phase 2C `_finish_cleanup` still owns driver restoration and endstop cancellation. |
| `klippy/gcode.py`, `klippy/extras/force_move.py`, `klippy/extras/virtual_sdcard.py` | G-code dispatch gates conflicting command execution while retaining M112 and native shutdown handling. ForceMove checks direct stepper enable/move paths. Virtual SD checks file load and resume. Admission rejects selected, queued and active SD jobs. |
| `klippy/extras/motion_report.py` | `get_status` masks queue-derived provisional positions with the published reference during the scope or after rejection. It keeps masking queue history until the native clock has passed the final publication time. Normal callbacks, macro templates and toolhead status also see the published position. |

Klippy retains the same numerical motion frame during the operation, including when the prior reference is untrusted. The scoped bound constrains movement relative to that starting frame. CoreXY applies that bound only to the scoped move. The fixture supplies search and release budgets separately, and uses the configured rails for expected span, direction, endstop and speed. It registers no new setting. Available bounds for the synthetic fixture cannot establish an Artsy envelope.

The extension calls its existing offline validator with a native capture function. Each capture runs real Klippy homing and collects native `StepperPosition` start, trigger and halt counters after Phase 2C cleanup. After a private release, the validator cross-checks each captured segment and both motor counters before committing the signed trigger-to-trigger travel. The owner of the scope is trusted host code. Python extensions with access to private toolhead fields, raw stepper data or queues are outside the isolation claim. The fixture's capture provenance starts and ends in one uninterrupted file-output process. Live counter epochs and physical trigger evidence remain unverified.

## Evidence and limits

- Fifteen fresh-process private-reference scenarios per pin cover X and Y success, short travel rejection, simulated normal overrun and bounded release, excessive overrun, invalid release, interrupted arm, lost trigger response, callback exception, failed commit/abort, native M112 during verification and an active virtual SD job. The fixture also tests staged and queued virtual SD rejection and concurrent ordinary G-code, direct homing, ForceMove, relabeling and resume attempts from native observers. It compares toolhead status, motion-report status and a rendered macro to the original published reference before commit.
- Recoverable rejection preserves the other axis's trust and the host motor-enable flags. It leaves motion latched until restart. A failed commit callback can have seen the validated candidate before throwing. The host then revokes selected-axis trust, restores the published snapshot and invokes shutdown. Callback observations already delivered cannot be recalled.
- Ordinary G28 X/Y, runtime TMC current state, targeted cancellation and native shutdown remain regression-tested in separate processes. Native file output's default trigger occurs at the synthetic move end. Overrun scenarios inject historical counters while using the native queue and halt accounting. This does not measure real sensor latency, confirm UART readback, verify holding torque or provide independent physical feedback.

## Separate Phase 2C review

The native fixture now interrupts the second of two actual configured endstops on the same file-output MCU. Cleanup cancels both in reverse arm order. A successful cleanup leaves the original command error visible. If a distinct restore fault shuts the host down, the native test verifies that the preparation error survives in the exception context. End observers are not replayed after failed preparation. Existing begin/end ordering for ordinary successful homing is exercised. Optional Artsy BDsensor callbacks continue to run with a mock probe on the legacy lifecycle fixture.

Multiple physical MCUs remain untested. In the reviewed pins, `TriggerDispatch.start` iterates MCU synchronizers and `stop` uses a list comprehension. An exception in one synchronizer can prevent later synchronizers from being stopped in that call. Phase 2C marks interrupted dispatch uncertain and requests shutdown through the homing caller. It cannot confirm every remote cancellation. Real ack delivery or loss, transport disconnect mid-restore, register readback on non-UART drivers and other TMC variants remain outside the file-output evidence. Third-party wrappers without `home_cancel` retain the Phase 2C conservative failure path and need their own tests. The Phase 2D branches leave Phase 2C's MCU and TMC implementation untouched.

## Reviewed heads

| Target | Phase 2C base | Phase 2D head | Scope diff |
| --- | --- | --- | --- |
| [Upstream draft](https://github.com/PJawZK/klipper_jz/pull/4) | `871ebf09b61fae14adc045e29c926477c478de83` | `6caac24a469fea46ec64e0c9d19f1c0230c2e1df` | 7 files, +240/−23 |
| [Legacy draft](https://github.com/PJawZK/klipper_jz/pull/3) | `9d6a25dfa507d3d754e7f94734c9d0b084527ee6` | `d17466e28cde379d15bfe416623c79eb4292da1e` | 7 files, +237/−23 |

Run the pinned [CI matrix](../.github/workflows/epicwolf.yml) or invoke `tests/native/run_host.py <pin> <dictionary> --verify X success`. Keep the private Artsy probe source optional and outside Git.

## Next acceptance gate

Before lifting the file-output restriction, establish the exact production admission and diagnostic boundaries, test native communication/acknowledgement loss with the real transport contract, and independently confirm Artsy's contact geometry, travel budgets, stopping allowance, safe release path, corridor and Z clearance. Only then can the owner consider a staged single-endpoint hardware test. Existing G28 remains the installed path.
