# Persistent attended Artsy development session

- Implemented an opt-in attended menu over the existing SSH launcher and PID 1 rollback. The candidate is verified and started once per session, survives healthy trigger and clean no-trigger observations, and is stopped before original-host restoration.
- Initial scope remains positive Y with 75 mm/s, 0.7 A, SGTHRS 130 and an adjustable command ceiling capped at 119.25 mm. XY release uses dedicated enables, preserves Z and resets cached XY phases before a later seek.
- Verified native file-output repeated observations and paired release, ordinary G28, emergency stop, transport fault fixtures, real launcher bundling against simulated SSH, and simulated one-switch lifecycle and ambiguous reply rollback. Live SSH/systemd and physical results remain pending.
- Next: independent review and CI, then provide one pinned Fedora input for separately authorized physical execution. No changes were made to Artsy.
