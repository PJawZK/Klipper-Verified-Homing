# Phase 1B — Artsy compatibility

## Archive scope and provenance

The supplied source archive reports legacy commit `87ac69363aecd51c282999f8bf0f5c3513f58ed2`. Eleven supplied Python files match that Git tree byte for byte: `stepper.py`, `toolhead.py`, `mcu.py`, `gcode.py`, `kinematics/corexy.py` and extras `homing.py`, `homing_override.py`, `stepper_enable.py`, `force_move.py`, `tmc.py` and `tmc2209.py`. `extras/BDsensor.py` is absent from the upstream tree and present in the archive. The archived local patch and supplementary homing configuration export are empty. This establishes the supplied files' provenance and leaves other installed code and the deployed build unverified.

The separate configuration archive includes `printer.cfg` and the Artsy macros. The Mainsail include is an absolute symlink whose target is absent from the archive. The review used the supplied regular files only. Source references below name paths and line numbers within the private archive. The archived files remain outside Git.

## Independently verified settings

| Setting | X | Y | Archive reference |
| --- | ---: | ---: | --- |
| Kinematics and drivers | CoreXY, TMC2209 virtual endstop | CoreXY, TMC2209 virtual endstop | `printer.cfg:174–175, 250, 285, 361, 373` |
| Configured minimum / maximum | −34.0 / 249.5 mm | 0.0 / 238.5 mm | `printer.cfg:254–260, 364–366` |
| Configured span | 283.5 mm | 238.5 mm | Difference of limits above |
| Endstop coordinate and direction | −34.0 mm, negative | 238.5 mm, positive | `printer.cfg:257, 278, 365, 371` |
| Homing speed and retract | 75 mm/s, 0 mm | 75 mm/s, 0 mm | `printer.cfg:264–267, 367–368` |
| StallGuard threshold | 130 | 130 | `printer.cfg:333, 396` |
| Run / macro homing current | 1.3 / 0.7 A | 1.3 / 0.7 A | `printer.cfg:301, 378`; `Macros/macros_artsy.cfg:196–244` |

These are configured travel ranges. Physical contact-to-contact lengths remain unconfirmed. Artsy's X < −14 mm restricted area is permitted only inside the owner-reported Y59–176 corridor. Keep that rule in fixture policy and establish physical clearance before either X search. A successful Y stall or nominal park position cannot independently establish clearance.

## Macros and BDsensor

- `printer.cfg:102–149` forces Z to zero through the stock override, clears the mesh, requests a Z lift and sequences combined XY and full homing Y before X. The Y macro moves to Y118.5 after its home. The X-only override branch calls X directly, so Y-first is specific to the combined paths. The verified sequence cannot assume the same starting pose or inherit the forced Z reference.
- `Macros/macros_artsy.cfg:196–244` sets both CoreXY motors to 0.7 A before each ordinary home, moves off the contact, waits one second and restores the configured run currents. An error before restoration aborts the remaining macro commands. The macro restores configured values even if the driver entered at a different runtime current. Legacy `extras/tmc.py:293–312, 410–418` is the current-management reference. A future adapter must preserve the real pre-operation state and prove restoration whenever communication permits. The offline model does not set currents, choose a settle interval or reuse the macro.
- `extras/BDsensor.py:107–115, 203–247` filters move begin/end by Z-probe identity. The rail-begin handler sets the probe's `homing` flag even for other rails before checking identity. Rail events also manage multi-probing and can change homing speed for Z collision homing, which is disabled in this configuration (`printer.cfg:890`). Avoid synthetic rail broadcasts or injecting the Z probe into XY endstop lists. G-code error handling can end pending multi-probing. The global motor-off event can affect BDsensor real-time adjustment (`extras/BDsensor.py:605–606, 811–813`), and the asynchronous updater reads G-code Z state (`824–837`). Preflight an idle probe and validate that Z/G-code coordinates and mesh state remain stable in a native adapter test. The attachment is insufficient to enumerate all runtime observers.

## Invalidation and isolation

| Target | Candidate and limits |
| --- | --- |
| Current upstream | CoreXY `clear_homing_state("x"/"y")` can clear a selected axis while retaining Z. It does not interlock other movement or printing. Require operation-wide isolation and explicit failure latching before use. |
| Artsy and legacy | The matching CoreXY `_motor_off` clears every axis on `stepper_enable:motor_off` and `note_z_not_homed` clears only Z (`kinematics/corexy.py:41–74`). Stock `stepper_enable.motor_off()` disables all motors before the event (`extras/stepper_enable.py:91–98`). A pinned host-only, hold-preserving candidate is a guarded call to the existing CoreXY invalidation callback itself. It changes all homing limits without broadcasting a false motor-off event or disabling steppers. Its demonstrated contract is limited to the exact reviewed class and all-axis loss of trust. It needs a separately validated failure interlock and operator recovery. No supported per-axis XY API exists on the supplied build. |

Stock `HomingMove` uses checked toolhead motion. The synthetic-coordinate approach provisionally marks an axis homed and emits a position event that consumers can observe. Holding the G-code mutex cannot isolate asynchronous callbacks, status, active print work or lower-level entry points. Artsy's enabled `force_move` provides alternate motion and kinematic relabeling (`printer.cfg:98–99`; `extras/force_move.py:117–137`). Direct setters, array edits and bypassing normal move checks cannot establish an isolation boundary. A viable design must keep trial coordinates private in a checked, bounded homing operation, or provide an independently verified interlock covering those consumers and entry points. Confirm cleanup after partially successful arming or driver writes. Neither version's stock move method guarantees it, and communication loss may prevent confirmation.

## Offline proof and remaining gate

The proof of concept in `offline/verified_homing.py` accepts simulated dependencies only by design. It invalidates the simulated coordinate, runs two bounded searches in opposite directions, attempts both endstop cancellation and driver restoration per leg, verifies signed CoreXY trigger-to-trigger travel using independent motor step sizes, and publishes the simulated final halt coordinate only after acceptance. Phase 2B extends the model with a bounded release when a validated halt is outside the configured range. See [native host results](PHASE_2B_NATIVE_HOST.md). The simulator owns release/settle, independent budgets, counter-epoch evidence and failure interlocking. No concrete printer adapter, G-code registration or installation path is provided.

Run `python3 -B -m unittest discover -s tests -v` for the standard-library suite. For the isolated host check, set `KVH_SOURCE_ROOTS` to a colon-separated list of trusted directories rooted at `klippy`, one per pin or supplied tree. The check compiles selected source methods and exercises them with simulated counters and status. It does not import printer modules or validate Klipper's real toolhead queue, UART, BDsensor, or configured callbacks. The private Artsy tree is optional and is never needed by CI.

Before approving hardware work, confirm actual contacts and the safe start and stop envelope, including Z clearance, corridor margins, independently justified search caps, release/settle and final endpoint policy. First prove a native isolation/invalidation strategy and fault cleanup without hardware, then obtain owner approval for each staged single-endpoint test with emergency stop available. Existing G28 and macros stay outside this experiment.
