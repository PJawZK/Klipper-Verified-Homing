# Phase 2E — Readiness and owner-controlled test proposal

**Hardware testing remains gated.** Both reviewed host lines now attempt every participating synchronizer stop even when one fails. The private reference remains restricted to MCU file output without an API socket. No diagnostic motion command is installed or registered.

## Communications

| Concern | Evidence and remaining work |
| --- | --- |
| Partial arming and failed stops | `klippy/mcu.py` records synchronizers before invoking their start and drains only that attempted set. A stop exception no longer short-circuits later attempts; the first failure propagates. Endstop cancel attempts dispatch stop even after an uncertain dispatch start or missing disable acknowledgement. A partial dispatch remains uncertain and the homing caller shuts down. There is no automatic retry. |
| Serial acknowledgement | Both `SerialReader.raw_send_wait_ack` methods wait on serialqueue notification, and report a lost connection when its completion yields no response. This confirms transport delivery, with no independent proof of an endstop's state. The waiter itself passes no deadline to completion. The fixture injects a lost disable acknowledgement and disconnect notification. It does not show bounded behavior for a silent live link, or remote stop acknowledgement on multiple physical MCUs. |
| TMC restoration | Native file output tests cover restore attempts and shutdown after an injected restore failure. The separate native-method fixture exercises IFCNT wraparound and missing increments. IFCNT acknowledges a write; it does not read back the value of the target register. Confirm masked readback only for registers that support it. Record unavailable or mismatched readback separately from IFCNT confirmation. |
| Counter continuity | Raw counter continuity remains valid only within one established MCU connection and position-history generation. Under reset, reconnect, failed recovery query, disconnect or unexpected kinematic relabel, invalidate the capture and require supervised recovery. Matching raw counts across a reset do not prove continuity. The offline validator rejects different or missing epochs, and the isolated native fixture uses one uninterrupted epoch. Live epoch propagation is still unimplemented. |

Before live admission, bound the cancellation wait at the transport boundary and prove that its timeout retires the pending notification without accepting a late acknowledgement. Validate remote stop responses from all participating synchronizers and preserve uncertainty on loss. Connect reset, reconnect and history discontinuity to the capture epoch before any live search. Reuse the existing serial notification and UART read APIs. Full transport loss must retain the native shutdown path; unconfirmed driver state requires operator recovery.

## Private-reference contract and diagnostics

Core now requires a first completed seek in the configured direction, one opposing release before the second seek, and a second completed seek in the opposite direction before a positional commit. Zero-length or extra seeks, repeated or wrong-way releases, and early or reused commit are rejected. A seek is counted only after the native homing call and its cleanup return. The scope still relies on the trusted extension for per-leg seek budgets within the independently authorized envelope, physical corridor policy, counter provenance and travel validation. The bounds check precedes release queue submission. Existing tests also cover failed publication callbacks, rollback, preservation of unrelated trust, native M112, direct ForceMove and virtual SD admission.

Native `STATUS` and `M115` remain available alongside M112 while the scope is active. Raw position and register diagnostics such as `GET_POSITION` and TMC query commands remain outside the allowlist. Motion-report status marks the position as held under `private_reference` and emits unavailable velocity values during masking, avoiding a claim of zero motion. A future live interface needs a review of API streams and asynchronous entry points as well as a client contract for these fields. The guarded feature still accepts only isolated file-output hosts without an API socket.

## Proposed observational command

A future opt-in `KVH_OBSERVE_ENDPOINT AXIS=X` would perform one search in the configured direction only, under a separately reviewed single-endpoint fixture policy. The command would use the existing rail, speed and endstop, with the physical budget supplied by reviewed fixture policy, never inferred from the configured span. It should report axis, direction, effective runtime current for both motors, authorized budget, per-motor trigger/halt counts, commanded trigger-to-halt overrun, per-participant cancellation outcome, restoration and readback outcome, capture epoch and communication status. Report no valid observation on timeout, early trigger, lost epoch, excessive overrun or uncertain cleanup. A successful trigger is diagnostic only and never grants a homed reference. Close with selected-axis invalidation; the current rejection latch requires supervised recovery before ordinary movement. No automatic release, retry, opposite search or G28 replacement is part of this proposal. Current code has no such command and live admission remains disabled.

## Artsy installation and rollback proposal

Artsy's reviewed host source is the modified legacy Klipper family based on `87ac69363aecd51c282999f8bf0f5c3513f58ed2`, with its separate BDsensor module and working macros. Exact deployed working-tree identity remains unproven from the archive. Before installation approval, the owner should export the full installed commit and local diff, hash the working tree and the effective configuration includes, record the service invocation, interpreter and environment, and reconcile those against the legacy build and BDsensor interfaces. Preserve the existing host tree, configuration, virtual environment and service definition as an atomic rollback target. Use an independently built alternate host directory and separate disabled service definition for the candidate, leaving the known-good host tree untouched. The candidate must use the existing MCU firmware and configuration. If any gate fails, stop the candidate, restore the original service definition and verified paths, restart the original host under owner control, and confirm its version, configuration, communications and normal readiness before any owner-directed movement. This proposal contains no installation or activation step executed on Artsy.

## Hardware acceptance checklist

- [ ] Owner approves the exact legacy candidate and staged observation procedure after replaying isolated regressions.
- [ ] Establish bounded transport failure handling, per-MCU stop confirmation, reset/reconnect provenance and applicable TMC readback.
- [ ] Confirm deployed host identity, BDsensor and effective macro/config compatibility, and verify offline rollback.
- [ ] Independently verify the selected endpoint, safe start pose, Z and corridor clearance, allowable stopping overrun, and an authorized one-direction distance budget. Validate current and speed under the owner procedure.
- [ ] Confirm M112 and a physical emergency stop are immediately available, select one endpoint, and agree on supervised recovery after an observation or fault.

No physical distance, allowance or safe budget is established by these tests. The evidence supports continued software preparation rather than activation.

## Stacked review heads

| Target | Generic lifecycle | Admission and diagnostics |
| --- | --- | --- |
| Upstream | `db067b51b5ddcbe716528415f914815b87966a9a`, +21/−5 in mcu.py, [draft](https://github.com/PJawZK/klipper_jz/pull/5) | `a7bc670b9cd4c7321158597fcc7a5f0533b7fbce`, +27/−4 across toolhead, homing and motion report, [draft](https://github.com/PJawZK/klipper_jz/pull/7) |
| Legacy | `d74ca3165f0e2092b386155050a5fef301dcb3b1`, +18/−3 in mcu.py, [draft](https://github.com/PJawZK/klipper_jz/pull/6) | `e0bbcea2be892a01444e13eb8f78133248994072`, +27/−4 across toolhead, homing and motion report, [draft](https://github.com/PJawZK/klipper_jz/pull/8) |

Run `python -B tests/native/test_transport.py <pinned-klipper-tree> -v` for six native-method tests per pin with mock transport. The full [pinned CI matrix](../.github/workflows/epicwolf.yml) also runs the private-reference scenarios and ordinary homing regressions.
