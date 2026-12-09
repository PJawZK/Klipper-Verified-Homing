# Safety requirements

Open-loop commanded displacement is not an independent measurement. StallGuard cannot distinguish an obstruction from a valid endpoint; matching travel can still be misleading. Both physical contacts must be safe and correspond to the expected range. No blind overtravel, unlimited searches or retries. Reject unsupported configuration and communication errors; invalidate affected coordinates and prevent normal movement/printing after failure. Provisional state must not escape to ordinary motion. Restore temporary driver settings even on failure. Do not bypass normal emergency stop.

## Artsy test fixture (owner-reported)
CoreXY, TMC2209, customized legacy Klipper base 87ac69363. X mechanical minimum -34 mm; X >= -14 mm is the reported unrestricted region. Left bearing housings obstruct X < -14 outside Y59–176. Corridor midpoint Y117.5; right side reportedly unobstructed. Actual max contacts, clearance, direction and config still require verification. An initial rightward search can itself falsely trigger; never treat it as proof of safe X. A midpoint of failed travel is not a guaranteed safe recovery position. Do not deliberately test housing impacts.

Generic core must not embed these dimensions. Hardware test only under owner supervision with emergency stop available and confirmed Z clearance, staged from safe positions. No agent may actuate the printer. Existing homing remains untouched until explicit acceptance.

Phase 2B confirms that stock position events expose a provisional homed frame and that partial driver setup can skip the end event. A bounded inward release after expected stopping overrun needs a private checked frame and an independently justified allowance. Keep live execution gated until the transaction, failure interlock and physical envelope are approved. See [native host results](PHASE_2B_NATIVE_HOST.md).

Phase 2C narrows the experimental fork patches to targeted endstop and driver cleanup. Host restoration under file-output testing leaves hardware confirmation outstanding. Native checked private coordinates and guards for conflicting motion remain required. See [Phase 2C findings](PHASE_2C_MINIMAL_SUPPORT.md).

Phase 2D permits a private reference only in a native MCU file-output process without an API socket. It does not derive physical motion bounds from a configured span. Physical validation and any change to the admission restriction require separate owner approval. See [the Phase 2D gate](PHASE_2D_PRIVATE_REFERENCE.md#next-acceptance-gate).
