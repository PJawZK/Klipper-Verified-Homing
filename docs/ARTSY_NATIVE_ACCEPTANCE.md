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
