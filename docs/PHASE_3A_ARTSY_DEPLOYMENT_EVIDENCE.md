# Phase 3A — Artsy deployment evidence and stationary gate

**The retained primary MCU firmware is protocol-compatible with the reviewed candidate. The evidence supports planning a stationary trial with the existing firmware.** Artsy's running metadata closely corroborates the retained image. A captured active identify dictionary or flashed-image readback was unavailable. Candidate startup, exact add-on loading and physical validation remain unverified. Keep the file-output restriction in force.

Reviewed bases are legacy Klipper `ae67559aa4f24dc2049fb4df97b55817b29e87cd`, upstream Klipper `ed194cce88eb92cc1141b2765c9106768921c190`, and Verified Homing `356a7d21c965fc640896b0e1730d675101ff7d68`. This review changes documentation only.

## Primary MCU and BDsensor

- All four supplied SHA-256 manifest entries verified. Independently decompressing the identify stream in the retained BIN at `0x7964` and ELF at `0x9964` reproduced the standalone dictionary byte for byte. Its version, build identification and entire constants map each matched the primary MCU snapshot. These three live fields corroborate the artifact's provenance and leave the active wire dictionary inferred. Keep the originals and verification output private.
- The [protocol checker](../scripts/artsy_protocol.py) passed common connection and emergency operations plus the five primary XY roles (`sync`, `endstop`, `stepper`, `enable`, `uart`) with no missing or mismatched formats. Reproduce with `python3 -B scripts/artsy_protocol.py "$DICT" --role sync --role endstop --role stepper --role enable --role uart`. The tested UART envelope does not establish GCONF or IFCNT behavior, transport stop timing, or notification delivery on hardware.
- The active BDsensor source fingerprint matched the archived `klippy/extras/BDsensor.py` exactly. Its config and lookup format strings (around lines 661–666 and 714–738) match the retained primary dictionary:

| Direction | Exact format |
| --- | --- |
| Host → MCU | `config_I2C_BD oid=%c sda_pin=%u scl_pin=%u delay=%u h_pos=%u z_adjust=%u` |
| Host → MCU | `I2CBD oid=%c c=%c d=%c` |
| MCU → Host | `I2CBDr oid=%c r=%c` |
| Host → MCU | `BDendstop_home oid=%c clock=%u sample_ticks=%u sample_count=%c rest_ticks=%u pin_value=%c trsync_oid=%c trigger_reason=%c endstop_pin=%c sw=%c sw_val=%c` |

`BD_Update` and `X_probe_Update` are absent from the retained dictionary. The legacy `MCU.register_response` delegates to `SerialReader.register_response`, which stores the name/OID handler without a dictionary lookup. This allows startup even without those message names. In the archived module, `_handle_BD_Update` updates cached distance/display and `handle_probe_Update` updates the result list and count (lines 748–767). The synchronous sensor query has the typed `I2CBD/I2CBDr` pair. Archived collision-homing and collision-calibration flags are both off. The evidence supports the configured typed sensor path and leaves auxiliary callback delivery and live Z probing unverified. Preserve the exact module and firmware and defer any probe exercise to a separately approved motion gate. The host fixtures exercise callback paths without testing physical Z probing.

## Controller roles and collection decision

| Controller | Relevant role | Supplied stationary counters (retransmit / invalid bytes) |
| --- | --- | --- |
| Primary | Primary XY motor and enable lines, TMC2209 UART and DIAG/endstops, BDsensor | 0 / 0 |
| CB1 | Configured Linux MCU and CB1 host-temperature monitoring in the installation. Archived alternative CB1 motion-adjacent pin assignments are commented out. | 0 / 0 |
| EBB36 | Toolhead extruder/TMC, hotend, toolhead peripherals and accelerometer | 0 / 0 |
| HBB | Buttons and LEDs, including the configured emergency-stop and home buttons | 9 / 0 |

All four are operational on the existing host. HBB's retransmit count is a cumulative snapshot with no time series. Monitor its change against baseline and investigate a sustained increase. Avoid button presses in stationary validation.

Additional auxiliary dictionaries are unnecessary for the proposed primary-only read queries on the existing host. The archived assignments place every experimental XY role on the primary controller. The legacy candidate keeps ordinary controller wire formats and normal nonexperimental paths. Any later candidate startup still needs all four controllers to identify, configure and remain ready with their existing firmware. Collect a specific auxiliary dictionary if a relevant function migrates to that controller, or if candidate startup exposes a schema/configuration mismatch. Do not reconnect or reflash any controller just to collect redundant evidence.

## Host reconciliation and remaining prerequisites

- Active Klipper HEAD is `87ac69363aecd51c282999f8bf0f5c3513f58ed2` with an empty tracked-diff fingerprint. The earlier archive matched eleven relevant tracked motion/driver files at that base. The running process confirms Debian 11 ARM64 and Python 3.9.2, launched via the original venv interpreter into the inventoried Klippy tree. Preserve the service account, working directory, environment file, restart policy and launch argument roles. The active arguments are config followed by `-I` (input PTY), `-l` (log), and `-a` (API socket). The collected unit shows no drop-ins.
- Active `printer.cfg` and Artsy macro hashes match the earlier archive. Mainsail's include has a current fingerprint, but the earlier archive lacks the resolved target bytes. Privately stage that target and verify its fingerprint plus transitive includes/options before candidate import. The unresolved `gcode_shell_command.py` symlink remains on the original. The archived printer and macro files reference no shell-command module. Check the resolved full include graph and saved macros for `gcode_shell_command` and `RUN_SHELL_COMMAND` before omitting the broken link from the candidate. A reachable dependency is a blocker.
- The ShakeTune link resolved to a fingerprinted tree with eight direct inventory entries and nested hashes. Use those hashes on the privately collected source copy. A linked-tree fingerprint alone cannot identify an immutable upstream release or test the exact source. The installed environment contains NumPy 1.26.2, SciPy 1.11.4, Matplotlib 3.8.2, PyWavelets 1.6.0, Pillow 10.1.0, contourpy 1.2.0, GitPython 3.1.41, and supporting packages. Preserve the complete inventory, including stock Klipper dependencies such as cffi 1.14.6, greenlet 2.0.2, Jinja2 2.11.3, pyserial 3.4 and python-can 3.3.4. Dist-info hashes fingerprint installed metadata. Prepare independently hashed wheel artifacts and verify an exact offline resolve and ShakeTune load on ARM64 Python 3.9.2. Earlier x86_64/Python 3.9.25 tests are separate evidence.
- Specific pre-start gates are the complete private include and add-on source copies, exact ARM64 dependency rehearsal, candidate argument/unit review, and owner approval for one stationary service switch with recovery available. The read-only UART baseline on the original host can proceed independently under owner control. No evidence currently warrants changes to firmware or Verified Homing code.

Derive the exact dependency pin input privately from the 31 fingerprinted package entries. Preserve the Debian shim entry in the environment audit and exclude it from the wheel lock. This input supplies versions only.

```sh
jq -r '.package_metadata | keys[] | select(. != "pkg_resources-0.0.0.dist-info")
  | sub("\\.dist-info$"; "")
  | capture("^(?<name>.+)-(?<version>[^-]+)$")
  | "\(.name)==\(.version)"' "$PRIVATE_INVENTORY" > "$PRIVATE_PINS"
```

## Separate candidate preparation and rollback

Use a Debian 11 ARM64 offline rehearsal machine or isolated equivalent. Privately capture the original service definition, environment file, process arguments, original path map, config tree and resolved include/add-on targets. Preserve symlink metadata alongside targets. The stock `klippy` tree for the candidate comes from the reviewed fork commit. Work against a staging directory accessible to the service account. None of the preparation steps opens a controller or activates a service.

```sh
set -eu
LEGACY=ae67559aa4f24dc2049fb4df97b55817b29e87cd
VH=356a7d21c965fc640896b0e1730d675101ff7d68
CANDIDATE=$(mktemp -d "$STAGING_PARENT/kvh-3a.XXXXXX")
. /etc/os-release
test "$ID:$VERSION_ID:$(uname -m)" = debian:11:aarch64
PY39=/usr/bin/python3.9
"$PY39" -B -c 'import sys; assert sys.version_info[:3] == (3, 9, 2)'
# Prepare these local mirrors ahead of time, including the reviewed PR refs.
git clone --no-checkout "$LEGACY_MIRROR" "$CANDIDATE/klipper"
git -C "$CANDIDATE/klipper" checkout --detach "$LEGACY"
git clone --no-checkout "$VH_MIRROR" "$CANDIDATE/verified-homing"
git -C "$CANDIDATE/verified-homing" checkout --detach "$VH"
"$PY39" -m venv "$CANDIDATE/venv"
"$CANDIDATE/venv/bin/python" -m pip install --no-index --only-binary=:all: \
  --find-links "$WHEELS" --require-hashes -r "$LOCK"
"$CANDIDATE/venv/bin/python" -m pip check
"$CANDIDATE/venv/bin/python" -m pip freeze --all > "$CANDIDATE/packages.txt"
mkdir "$CANDIDATE/config" "$CANDIDATE/addons" \
      "$CANDIDATE/comms" "$CANDIDATE/logs"
cp -a "$PRIVATE_EFFECTIVE_CONFIG/." "$CANDIDATE/config/"
cp -a "$PRIVATE_BDSENSOR" "$CANDIDATE/klipper/klippy/extras/BDsensor.py"
cp -a "$PRIVATE_SHAKETUNE" "$CANDIDATE/addons/shaketune"
ln -s ../../../addons/shaketune "$CANDIDATE/klipper/klippy/extras/shaketune"
test -f "$CANDIDATE/config/printer.cfg"
test -f "$CANDIDATE/klipper/klippy/extras/BDsensor.py"
test -d "$CANDIDATE/klipper/klippy/extras/shaketune"
test -z "$(find -L "$CANDIDATE/config" "$CANDIDATE/addons" -type l -print)"
```

Set `PRIVATE_EFFECTIVE_CONFIG` to a reviewed, self-contained config copy with the Mainsail target staged at its expected relative path. Supply resolved regular-file/directory copies for the two add-ons. Review all absolute paths in configuration and add-on references, including the virtual SD path. Use candidate-local writable storage and keep the original G-code directory untouched. Generate the complete wheel lock from the private inventory and requirements using actual ARM64/Python 3.9 wheel hashes. Account for bootstrapped packaging tools and Debian's `pkg_resources` shim separately where appropriate. Audit the package freeze and native extension imports against the active environment. Keep the extension checkout for attribution/tests and omit any experimental command from the stationary config.

Prepare an **inactive** unit copy, retaining the original properties and substituting the candidate working directory and absolute arguments. Its staged launch is `$CANDIDATE/venv/bin/python $CANDIDATE/klipper/klippy/klippy.py $CANDIDATE/config/printer.cfg -I $CANDIDATE/comms/klippy.serial -l $CANDIDATE/logs/klippy.log -a $CANDIDATE/comms/klippy.sock`. Expand variables when rendering the unit. Moonraker stays untouched. A candidate with the separate socket cannot serve Moonraker's existing socket route, so plan a maintenance window and an owner-reviewed local diagnostic route if a later service switch is approved. Verify activation and rollback instructions against the saved path map, permissions and config off-printer.

Rehearse file/link rollback using the [offline copy-and-compare procedure](PHASE_3A_ARTSY_STATIONARY.md#prepare-a-separate-candidate-and-rehearse-rollback), including the environment file and service state in the private snapshot. For a subsequently authorized switch, stop the original service and confirm its PID/process and MCU connections are gone before starting any candidate. On rollback, stop the candidate and verify it has exited. Remove only the candidate override or unit entry introduced by that switch, restore the saved original service definition/environment if changed, run `systemctl daemon-reload` for a changed unit, then start the original unit alone. Confirm the original interpreter, Klippy, config and socket from its process invocation and verify original MCU identities, Klippy ready state and Moonraker reconnection before any further operation. The offline rollback copy-and-compare was repeated with synthetic unit content, a valid relative include link and an unresolved add-on link. Artsy and the exact ARM64 candidate were unavailable for service rehearsal.

## Owner-controlled stationary gate

The [Phase 3B.2 acceptance record and staging guide](PHASE_3B2_ARTSY_CANDIDATE.md) records the owner-reported completion of this read gate and describes inactive candidate preparation.

1. Keep the original host running. Confirm the printer is idle and safely stationary, with no scheduled macros or print. Capture direct status for all four MCU objects and both XY driver objects. Both driver objects supplied here reported run and hold current of **1.3054279037290106 A**. This is host-reported state. Record initial temperature, ready/shutdown state, retransmit and invalid-byte counters and pause if communication is already unstable.
2. With the owner's approval for read-only UART traffic, issue these commands individually through the existing console. Wait for each to return before the next. The existing `DUMP_TMC` handler calls `get_register` for these readable registers.

   ```text
   DUMP_TMC STEPPER=stepper_x REGISTER=IFCNT
   DUMP_TMC STEPPER=stepper_x REGISTER=GCONF
   DUMP_TMC STEPPER=stepper_x REGISTER=IFCNT
   DUMP_TMC STEPPER=stepper_y REGISTER=IFCNT
   DUMP_TMC STEPPER=stepper_y REGISTER=GCONF
   DUMP_TMC STEPPER=stepper_y REGISTER=IFCNT
   ```

3. Save values and timestamps privately. Expect valid GCONF field decoding consistent with stock settings and unchanged per-driver IFCNT across the bracket if there were no concurrent writes. IFCNT is an 8-bit write count. Reads establish baseline and return timing only. Compare MCU and driver status before/after. Stop on timeout, UART read/checksum error, unexplained IFCNT change, unexpected GCONF fields/current, controller loss/reset/shutdown, new invalid bytes or unexplained retransmit growth. Keep the machine stationary and investigate without automated retries.
4. Emergency access can be checked by reviewing registration and the operator's access path. Invoking M112, exercising reset/generation changes, forcing a disconnect, or validating IFCNT increment/restoration with a write each requires separate authorization and a safe stationary setup. Candidate stop acknowledgement and loss handling have hardware-free evidence only. A successful read baseline and candidate startup rehearsal are prerequisites for any later approved stationary service switch. The next movement gate also requires owner-approved physical search and stopping bounds. Commanded steps do not independently measure physical displacement.
