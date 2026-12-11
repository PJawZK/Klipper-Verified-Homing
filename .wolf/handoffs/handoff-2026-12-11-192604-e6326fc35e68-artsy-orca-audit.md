# Orca cube audit

- Done: Audited the inherited Artsy 0.6 machine preset, emitted executable cube including swept arcs, and expanded END_PRINT park against X237.
- Next: Establish a nozzle wait before purge, explicit startup modes, actual nozzle configuration and clearance for the off-bed negative-Z purge. Review the regenerated job.
- Context: XY fits. M104 sets 215 C without waiting, M190 waits only for the bed, and retained min_extrude_temp is 1 C. No execution or raw artifact publication.
