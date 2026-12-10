# Phase 3A Artsy evidence handoff

## Done

- Reconciled retained firmware, primary MCU metadata, current and communication snapshots, BDsensor, ShakeTune and the archived config against reviewed Phase 3A pins.
- Published a documentation-only deployment assessment and stationary GCONF/IFCNT gate. Local tests passed (22 Python and 31 Node).

## Next quest

- Owner-controlled UART read baseline on the original host. Before a separately approved stationary service switch, resolve the exact Mainsail/ShakeTune bytes and rehearse candidate loading and rollback with the hash-locked ARM64 Python 3.9.2 environment.

## Context

- File-output restriction stays in place. No Artsy access, motion, deployment, firmware flashing, or direct deployed dictionary capture. Private artifacts are outside Git.
