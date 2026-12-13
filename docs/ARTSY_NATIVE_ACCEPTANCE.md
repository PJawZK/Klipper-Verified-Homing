# Artsy native acceptance, 2026-12-12

Owner console evidence and observations on the persistent normal host. The original stationary install (6347f548) reused Phase 3B.2. The first UART update rolled back on a startup log check. The corrected updater (6d49eb1) passed stationary checks with the bounded native UART change and verified rollback hashes. No second installation.

| Axis | Native samples (mm) | Saved median | Spread | Earlier trial reference | First verified span |
|---|---|---:|---:|---:|---:|
| Y | 240.825, 240.625, 240.8125 | 240.8125 | 0.200 | 240.81875 | 240.8125 |
| X | 273.425, 273.425, 273.425 | 273.425 | 0 | 273.425 | 273.4125 |

These are commanded trigger-to-trigger distances. They cannot establish absolute physical accuracy. Each axis was staged and saved separately. After restart both references and sample sets were present and compatible. Y verified from the X release pose. That success does not characterize the restricted region. With Y parked at 118.5, X verified and published 234.425. After inboard positioning, native BDsensor G28 Z left XY counters unchanged at −2198 and −2152. Toolhead XYZ was 91.240, 118.500, 0.270 mm.

Cold START_PRINT preserved all four counters. The owner confirmed no motion, zero heater targets, default mesh active and XYZ still homed. Cube_PLA_5m5s.gcode started via Mainsail at 10:15:25 with XYZ already homed. Pressure advance appeared at 10:17:09, END_PRINT at 10:22:06 and completion at 10:22:07 (6 min 42 s). No UART or motion errors or shutdown during the print. Owner accepted the print with no visible or audible motion degradation. No quantitative runtime comparison. Owner disabled object exclusion in OrcaSlicer after unrelated warnings.

Later console evidence implies X −34 to 238.425 (272.425 mm) and Y −1.15 to 238.5 (239.65 mm). With unchanged references, X measured 273.4375 (+0.0125), published 234.4375, Y measured 240.8000 (−0.0125), published 2.6875. Range change notices appeared and ordinary Y118 then X118 positioning followed. Preserve these owner limits. No automatic homing from unhomed virtual SD, restricted recovery or timing-fault resolution is established by these passes.

## Rollback and stationary gate audit

Read-only review of the failed reliability update confirmed 6d49eb1 restored, with matching files, receipt and reverse-patch hashes. One normal Klippy process owned the service. Moonraker was Ready and all seven HBB keys matched the idle profile across three samples.

- Native installation and recovery derive separate run and hold targets per driver from effective parsed settings using the active source's TMC2209 current helper. Runtime values must still match. The historical experimental workflow retains its fixed profile.
- Fresh native startup, update, and recovery use the existing bounded wait for an all-RELEASED HBB default. Mixed keys and concurrent safety failures still fail immediately. A settled preflight must already have idle-high keys.
- Fresh native startup and original-host rollback retain the existing idle initialization allowance only when the print state and virtual SD are inactive. Heater and controller checks remain in force.
- The native startup traceback exception applies to installation and update launches and the installation API restart. It matches only the audited legacy pre-ready button stack after four configured MCUs. Other errors and live API shutdown remain fatal.
- Installation checks the parsed candidate configuration and MCU identity. Update checks the unchanged effective config, main config hash, saved references, repeatability and limits. Startup macro review and the HBB profile check remain.
- Update rollback reports receipt-backed file restoration, stationary Klippy readiness and Moonraker acceptance separately. Original installation rollback also distinguishes service/config restoration, Klippy readiness and Moonraker reconnection.

## Physical XY after the stationary reliability update

On 2026-12-12, stationary update attempt 71f8e0d2baddf8ff37bb033acb425c15 passed at 575f17b6a0e2773e59606a66f7a8607a4926d2ba.

| Axis | Start | Accepted | Reference | Commanded span | Deviation | Published position | Follow-up |
|---|---|---|---:|---:|---:|---:|---|
| Y | 17:29:34 | 17:29:45 | 240.8125 mm | 241.4125 mm | +0.600 mm | 2.0875 mm | G1 Y118 F6000 passed |
| X | 17:30:01 | 17:30:11 | 273.425 mm | 273.825 mm | +0.400 mm | 234.825 mm | G1 X118 F6000 passed |

Both passed the existing ±1 mm comparison. The deviations were more positive than on earlier runs. Their cause is unknown. The saved references were retained. Both XY drivers reported 1.31 A run and hold before and after the sequence, with no reported shutdown, UART error or restoration discrepancy. At 17:30:35 both saved references, repeatability records and expanded limits were present. Both measurement compatibility flags were false, both working-range change flags were true and the latest X verification was accepted.

Physical full-span configuration and live failure diagnostics remain untested. The intermittent MCU scheduling issue remains open. Do not reproduce it deliberately or tune scheduling from the GC hypothesis alone.

## Physical G28 and rejected-reference idle defect

On the generic reachability source revision 4e102f3, the owner confirmed individual and combined G28 XYZ homing, automatic parks and restored motor current. A Y measurement of 104.4125 mm was rejected against the saved unrestricted reference. This observation does not characterize the restricted endpoints or establish a safe autonomous recovery path.

The owner reported 345 idle-timeout execution failures with "Private homing reference blocks motion", as well as an OTPW warning and t120=1 on stepper_x while stationary. Treat the observed thermal warning as its own evidence. The reported timing does not establish a single thermal cause.

In the pinned Klipper implementation, idle_timeout renders its configured template and dispatches it line by line. The default template contains blank lines, TURN_OFF_HEATERS and M84. All were previously fenced after native rejection. Exceptions return the idle state to Ready and schedule a retry. The native heater handler sets targets to zero. The native M18/M84 handler schedules deactivation and emits stepper_enable:motor_off, which clears CoreXY homed axes. Neither requires bypassing the lower toolhead movement check. The new admission is limited to a closed native rejection and explicitly admits no-op lines, native shutdown and fan commands and read-only diagnostics. Motion, heating, motor enable and print submission remain fenced. An explicit verified retry still follows the normal admission path.

## Rejected-idle source update and physical acceptance

The receipt-backed idle migration expects the accepted 4e102f3 source. It changes only toolhead.py, the installed reverse patch and its receipt. It verifies the other module hashes against the reviewed payload. The worker rehearses the incremental patch in both directions and checks replay and reversal of the resulting combined native patch before arming. On success and rollback it compares the configuration file hash, effective configuration and settings, MCU identity, saved references, repeatability, limits and G28 mode and axes. The configuration, saved calibration and policy are kept in place.

After the owner-run update reports updated-stationary, confirm the normal Mainsail connection and saved status. With the machine attended and cleared for motion, do a normal verified Y then X sequence from the reviewed clear start. Leave the machine idle, with zero heater targets and no queued job, for its configured idle interval. Confirm the transition to Idle and the loss of all homed axes after the stock motor-off event. Use M18 or M84 separately to check manual deactivation if needed.

A post-rejection test requires a safely completed comparison rejection. During an otherwise approved clear-path verification, if a comparison is rejected and cleanup is confirmed with Klipper still Ready, leave the rejection latched. Check VERIFIED_HOMING_STATUS and allow the native idle interval to expire. Confirm Idle, zero heater targets, deactivated motors and all axes unhomed. Preserve the log for review. Then re-establish physical clearance, including Artsy's corridor for X, and use an explicit VERIFIED_HOME AXES=Y CLEARANCE=1 or the analogous X command for the failed axis. Confirm only that axis is republished. A shutdown or failed cleanup goes through normal emergency recovery. Do not deliberately use the restricted Y pose or force a stall for this check.

The idle-fix retry also stopped before arming on the HBB profile check. The uploaded effective configuration matched the archived audited pins, emergency, restart, motion, motor-off and heating callbacks. Only the RGB values of the existing HBB LED commands on keys 2 through 5 differed. The native validator accepts changes to those color values in the audited command shape while pin, action, target, index and remaining template text still affect the fingerprint. The live profile is preserved across update and rollback.
