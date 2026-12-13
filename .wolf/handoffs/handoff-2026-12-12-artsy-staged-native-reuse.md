# Reuse Artsy's staged tree for the native installation

- Done: Replaced host runtime reconstruction and SSH stdin transfer with checked in-place patching and the proven PTY command-argument transfer. Added a persistent supervisor mask, receipt-backed reverse patching and pre-cutover rollback without restarting original Klipper.
- Next: After CI, run the pinned owner launcher for the stationary normal-host acceptance. Review its private desktop report before authorizing calibration.
- Context: Off-device exact legacy stage and native file-output calibration passed, then reverse patching restored the pinned tracked source. Artsy has not been accessed or changed.
