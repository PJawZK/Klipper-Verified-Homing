# Artsy normal-host installer prepared

- Done: Added a standalone stationary cutover/rollback launcher pinned to the reviewed calibration payload. It retains the live config path, native service, Moonraker socket and G-code root.
- Next: Owner runs the reviewed stationary install path, reviews the private report and observes the normal frontend before authorizing calibration.
- Context: Off-device tests exercised config preservation, fail-closed rollback and the retained include graph. No Artsy service was changed.
