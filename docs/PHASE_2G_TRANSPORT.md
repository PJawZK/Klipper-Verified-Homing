# Phase 2G — Bounded homing transport

This change builds on the Phase 2F legacy and upstream transport drafts. Native tests still use MCU file output. The inventory update remains a separate input to deployment assessment.

## Transport contracts

| Path | Behavior |
| --- | --- |
| TMC2209 preparation | Snapshot readable GCONF before mutating the driver. Use a single preparation deadline across the homing move's TMC2209 participants. The UART mutex must be available immediately. Each write uses one bounded transaction with a fresh IFCNT before and after the write. A timeout, malformed reply or missing increment leaves that shared UART channel unconfirmed for further homing transactions. Ordinary non-homing TMC APIs keep their existing timing. |
| TMC2209 restoration | After the move, attempt every previously attempted register restore within the shared cleanup window. Verify affected GCONF bits against readback after preparation and restoration. Readback mismatch means the target value was not confirmed, even if IFCNT advanced. The write-only threshold registers can only report write acknowledgement. File output records simulated host transactions separately. Unknown UART state fails closed. Other driver families retain their existing handling and are outside the TMC2209 assurance claim. |
| MCU stop | Attempt stop for each armed participant and require an inactive response with a recognized stop reason before querying recovered stepper position. Record individual results and continue after a stop failure. The common deadline is divided among remaining synchronizers so an earlier silent participant does not consume all their time. Host endstop-disable acknowledgements are bounded. |
| Aggregate cleanup | One five-second host communication budget begins when native trigger waiting finishes, or when unwind starts if preparation fails. The first half is reserved for native endstop cleanup and the remaining time is available for restoration. Deadline expiry prevents further wire submissions. This bounds the new native MCU and TMC2209 paths. Third-party wrappers with their own waits are outside this bound. This is a communication timeout, not a physical stopping allowance. |
| Capture provenance | Existing connection generations now advance synchronously on native startup/shutdown notifications, as well as serial disconnect. A bounded acknowledgement or query cannot complete across a generation change. Old or late timestamps are rejected. The isolated observer and native bidirectional fixture recheck motor provenance at capture and acceptance boundaries. The protocol does not carry an independent firmware boot identity in every packet. An undetected MCU reset remains outside the proof. |

Transport tests inject failures at the native serial and UART method boundaries. They cover acknowledged writes, masked mismatch, write-only status, lost response and bus quarantine, delayed/stale replies and restart notification, composite stop deadlines and refusal of invalid participant stop responses. Native file-output tests run standard G28 X/Y/Z and PROBE in addition to the verified and observation scenarios. The optional Artsy BDsensor fixture runs separately against the legacy pin.

## Remaining hardware acceptance

- Verify the deployed service, actual MCU protocol dictionary and BDsensor/ShakeTune compatibility against the reviewed candidate. The separate inventory assists that review.
- Exercise the transport contract with the deployed interfaces under supervised fault injection. Confirm actual acknowledgements, TMC2209 GCONF readback, inactive states across all participating MCUs and reset handling. Independently validate the start pose, search bounds, stopping allowance and recovery plan.
- Obtain owner approval before any hardware test or live admission. A future test should begin with one approved single-endpoint observation and leave the axis unhomed. No firmware, printer or G28 activation changes are made in this phase.

## Stacked review heads

| Target | Phase 2F base | Phase 2G head | Diff |
| --- | --- | --- | --- |
| [Legacy fork #12](https://github.com/PJawZK/klipper_jz/pull/12) | `440b7b100e0d21c4e30df7fa03ec35bbae7e2683` | `697ebca3cff5ed104f080fc5e1f91da55655003b` | 6 files, +164/−32 |
| [Upstream fork #11](https://github.com/PJawZK/klipper_jz/pull/11) | `afd8a405b5ae5fe7fdf2708ab25f8151cd774ddc` | `b9a2edca4f46980f1cd66217111b0b0c7765032b` | 6 files, +164/−32 |

Core changes are limited to `homing.py`, `tmc.py`, `tmc2209.py`, `tmc_uart.py`, `mcu.py`, and `serialhdl.py`. The [existing native CI matrix](../.github/workflows/epicwolf.yml) retains earlier pins and adds the new legacy and upstream variants.
