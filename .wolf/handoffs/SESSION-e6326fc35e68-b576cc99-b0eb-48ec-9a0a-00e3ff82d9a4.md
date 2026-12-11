# Automated attended Y traverse

- Added opt-in option 15 to accept Y, execute one positive-Y move to an inboard coordinate, read back Y and restore original Klipper. The ordinary candidate motion fence stays active.
- Native simulation covered accepted traverse, boundary rejection and consumed authorization. Unit tests require final readback before receipt clearance. Python 3.9 and 3.12 each passed 119 tests.
- Next gate is the owner-attended traverse and visible clearance check. No Artsy access occurred during implementation.
