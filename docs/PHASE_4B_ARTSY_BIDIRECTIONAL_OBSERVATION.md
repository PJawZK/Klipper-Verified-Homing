# Phase 4B — Artsy directional and paired observation

**Development branch only; not a hardware execution approval.** The physically demonstrated Phase 4A baseline stays at `9a457a727177acd93200fa25bd02833928cefee2` on draft PR #13.

## Carry-forward physical evidence

The owner ran the unchanged persistent session from several manually chosen starting poses on 2026-12-10. An earlier limit-coincident trigger at 119.25 mm was followed by a confirmed trigger at 101.45 mm, with zero commanded trigger-to-halt overrun and successful automated rollback. A later single candidate session returned three confirmed Y+ triggers at 116.40, 36.40 and 81.20 mm, with halt distances 116.40, 36.40 and 81.2125 mm. The independent search ceiling was 119.25 mm, speed 75 mm/s, requested current 0.7 A per XY motor and configured SGTHRS 130. Both motor counters, native stop and current restoration were confirmed; Y stayed untrusted. Native XY release/re-enable between independent seeks worked. The final session's original-host idle verification reported rollback-unconfirmed; the appended read-only check confirmed original Klippy ready alone, Moonraker connected and both runtime fences absent. Do not repeat completed stationary and Y+ validation just to prepare the next feature.

The counters establish commanded travel, not measured physical contact or actual mechanical overrun. Owner observation of contact remains relevant. No raw private logs or local addresses are committed.

## Directional observer

Retain the existing one-shot Y+ path. Only the dedicated attended development candidate admits a standalone Y- reference or a two-leg observation. The menu adds option 7 for Y- with the same selectable independent ceiling (maximum 119.25 mm). Signed displacement tests validate the direction, orthogonal motion, and finite halt; missing triggers at the limit remain clean no-trigger results. The native Y virtual endstop and existing driver lifecycle are reused; the reverse direction has not yet been physically demonstrated.

## Combined observation

Menu option 8 becomes available after a confirmed independent Y- trigger in the same session. The operator must independently verify actual contact and clear swept paths. The combined RPC does not disable XY or permit manual repositioning between legs:

1. One Y+ seek within the selected independent ceiling.
2. If and only if a native trigger and cleanup are confirmed, check both motor counters/provenance and perform a bounded inward release.
3. Settle, verify release counters and motor enable state, then seek Y- within a separately selected opposite-leg ceiling. Recheck exact counters, provenance and enable state immediately before arming the opposite seek; never re-enable a disabled motor between the paired legs.
4. Compare the direct trigger-to-trigger counter delta with the sum of first overrun, release and opposite approach. Record commanded span and difference from the configured 238.5 mm range.
5. Close the private reference without publishing a homed coordinate. A pair is an observation, not verified homing acceptance.

The proposed release is 5 mm at 20 mm/s (the existing park-move speed) with 1 s settle (the existing macro dwell). The first-leg overrun must be smaller than the release allowance; the release must move away past the first trigger in commanded coordinates. Each seek restores driver current/mode with the existing lifecycle; the release therefore uses the restored driver settings. The proposed opposite-leg maximum is 238.5 mm, with no automatic extension or retry. A numerical budget is not proof of safe mechanical containment. These new release and opposite-leg bounds require review and owner hardware authorization before any execution.

A missing first trigger must not release or start a second seek. A clean no-trigger on either leg ends the combined experiment without acceptance. A failed release, counter discontinuity, uncertain stop or driver restoration must not permit another seek. A lost combined RPC reply keeps the original host fenced and is never replayed. Keep the existing G-code interlock, native emergency stop and independent service rollback.

## Verification and limitations

Add hardware-free admission, span, release, interruption and supervisor receipt tests, plus a native legacy file-output scenario that runs Y-, a complete pair, a missing-first-trigger pair and an injected release-counter discontinuity that must prevent the second native endstop arm. Synthetic native motion and simulated UART responses are not physical proof. The separate branch CI also verifies the exact patched core hashes and retains the Phase 4A regressions. Local repository clone and full local EpicWolf execution are unavailable in the ChatGPT execution environment; the branch CI must run bootstrap, guard and the tests before a review PR or hardware launcher is issued.

The next acceptance gate is review of the exact branch and CI evidence, independent physical Y- contact/clearance and then a separately authorized combined observation. The intermittent original-host idle verification remains known and is not changed by this motion-focused branch. No firmware, original Klipper, live configuration or physical printer operation is part of this implementation.
