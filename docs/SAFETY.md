# Safety requirements

Open-loop commanded displacement is not an independent measurement. StallGuard cannot distinguish an obstruction from a valid endpoint; matching travel can still be misleading. Both physical contacts must be safe and correspond to the expected range. No blind overtravel, unlimited searches or retries. Reject unsupported configuration and communication errors; invalidate affected coordinates and prevent normal movement/printing after failure. Provisional state must not escape to ordinary motion. Restore temporary driver settings even on failure. Do not bypass normal emergency stop.

## Artsy test fixture (owner-reported)
CoreXY, TMC2209, customized legacy Klipper base 87ac69363. X mechanical minimum -34 mm; X >= -14 mm is the reported unrestricted region. Left bearing housings obstruct X < -14 outside Y59–176. Corridor midpoint Y117.5; right side reportedly unobstructed. Actual max contacts, clearance, direction and config still require verification. An initial rightward search can itself falsely trigger; never treat it as proof of safe X. A midpoint of failed travel is not a guaranteed safe recovery position. Do not deliberately test housing impacts.

Generic core must not embed these dimensions. Hardware test only under owner supervision with emergency stop available and confirmed Z clearance, staged from safe positions. No agent may actuate the printer. Existing homing remains untouched until explicit acceptance.
