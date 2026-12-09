# Test plan

Phase 0: exact vendored file verification; bootstrap, guard and Node tests; review Codex workflow and license boundaries.

Phase 1: pinned legacy/current source interface map; identify safe state transitions and cleanup, bounded searches and failure paths; no motion implementation.

Future software gates: both directions; positive/negative configured direction; nonzero limits; trigger vs halt; coordinate resets; retract accounting; CoreXY motor conversion; correct/short/long travel and tolerance boundaries; no trigger; early trigger; stuck trigger; missed-step limitations; communication failure; retry exhaustion; unsafe recovery; disabled mode; incompatible API; driver restore on every exit. Mock tests plus integration against pinned Klipper versions. Record exact commands and outputs.

Hardware gates: owner approves each separately. Confirm mechanics, current/speed and emergency stop, safe starting pose; single endpoint, opposite endpoint, displacement reporting, rejection, bounded recovery, then G28 integration. Do not intentionally collide with vulnerable hardware. No claim of hardware validation from mocks.

Phase 2 offline: run `python3 -B -m unittest discover -s tests -v`. The standard suite covers the simulated sequence. Set `KVH_SOURCE_ROOTS` to trusted pinned Klipper `klippy` source directories for the isolated source-method checks described in [Artsy compatibility](ARTSY_COMPATIBILITY.md). Native event, cleanup, print interlock and hardware behavior still require their own gates.

Phase 2B: the CI matrix runs the offline and source-method suites on both public pins and boots native Klippy in MCU file-output mode. See [native host results](PHASE_2B_NATIVE_HOST.md) for reproduction and the scope of injected trigger and failure inputs. Private Artsy callbacks remain optional.

Phase 2C: on each pristine and patched pin, run the native CoreXY file-output fixture with normal G28 X/Y regression checks. On patched Klippy run both the recoverable fault and restoration-failure modes. See [Phase 2C findings](PHASE_2C_MINIMAL_SUPPORT.md) for reproduction and the remaining native isolation gate.

Phase 2D: the two private-reference matrix jobs each run fifteen native scenarios in fresh Klippy processes. Together they cover both configured axis directions, checked release and fault handling, provisional visibility, and print admission. See [Phase 2D evidence](PHASE_2D_PRIVATE_REFERENCE.md) for reproduction and limitations.
