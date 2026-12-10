# Phase 3A — Artsy compatibility and stationary validation

**Ready for inventory and offline rehearsal. Deployment and live experimental motion remain gated.** The reviewed integration base is `ac5ef75d361eb478a8dca47ec67e2039f9bd8d24`. The reviewed Klipper bases are legacy `697ebca3cff5ed104f080fc5e1f91da55655003b` and upstream `b9a2edca4f46980f1cd66217111b0b0c7765032b`. This phase only changes stop-response correlation and adds offline tools/tests and a runbook.

> The [Artsy deployment evidence reconciliation](PHASE_3A_ARTSY_DEPLOYMENT_EVIDENCE.md) supersedes the evidence availability and deployment assessment below. This runbook preserves the original collection procedure and offline rehearsal.

## Collect existing evidence locally without reconnecting

The owner runs these read-only commands in a local shell. Start by identifying the paths used by the currently running service. The command line and config may contain private values. Keep their output on the local machine and share only sanitized fingerprints and the protocol-check results.

```sh
UNIT=klipper.service
systemctl show "$UNIT" -p MainPID -p ExecStart -p FragmentPath -p DropInPaths
PID=$(systemctl show "$UNIT" -p MainPID --value)
test "$PID" -gt 0
readlink "/proc/$PID/exe"
tr '\000' '\n' < "/proc/$PID/cmdline"
# Fill these from the active command line and approved local paths.
ORIGINAL=/absolute/path/to/loaded/klipper
PY=/absolute/path/to/service/venv/bin/python
CONFIG=/absolute/path/to/primary/printer.cfg
LOG=/absolute/path/to/current/klippy.log
python3 scripts/artsy_inventory.py --klipper "$ORIGINAL" --python "$PY" \
  --config "$CONFIG" --service "$UNIT"
"$PY" -B --version
"$PY" -B -m pip --disable-pip-version-check freeze --all
grep -E '^(Loaded MCU |MCU .*config:|Configured MCU )' "$LOG"
find "$ORIGINAL" "$(dirname "$LOG")" -xdev -type f \
  \( -name '*.dict' -o -name '*identify*.json' -o -name 'klippy.log*' \) -print
```

Record the active boot's MCU names, versions, constants and message counts. The normal log gives those summaries and may show formats or fields from selected debug traffic. It does not contain a complete typed identify dictionary by default. A build artifact is useful only when associated with the flashed device and the active boot via deployment records or equivalent provenance. Identical source versions or message counts alone cannot make that association. No deployed dictionary tied to an active Artsy boot was supplied.

If a raw JSON or zlib-compressed identify dictionary is already available, compare it offline. The archived config puts the initial XY steppers, virtual-endstop DIAG and TMC2209 UART on the main MCU. Confirm this against the active files. For the other configured MCUs, assign roles only if the active topology uses them. Invoke the checker separately for each controller, using no role flags for a controller needing only the common connection messages.

```sh
python3 scripts/artsy_protocol.py /path/to/primary-identify.dict \
  --role sync --role endstop --role stepper --role enable --role uart
python3 scripts/artsy_protocol.py /path/to/auxiliary-identify.dict
```

The checker's exact command and response formats are in [artsy_protocol.py](../scripts/artsy_protocol.py). They include identify, clock/uptime, config and emergency stop, trsync arm/timeout/stop and `trsync_state`, endstop arm/disable and state, step queue/clock reset and position query, digital stepper enable, and `tmcuart_send`/`tmcuart_response`. Pin enum width can vary for the named pin fields in the config commands. Transport ACKs are serialqueue notifications keyed by host notification ID. IFCNT and GCONF live inside the UART payload, so matching the outer message formats cannot certify either behavior. Host generations also depend on startup/shutdown notifications, and cannot detect a silent reset in all cases.

**Expected outcome.** Exit 0 means the supplied artifact advertises the required typed formats for its roles. Exit 1 lists missing or incompatible formats, and exit 2 indicates unreadable or malformed evidence. The checker verifies the experimental homing transport envelope, not every heater, output, or add-on command in the effective configuration. Preserve the active BDsensor firmware contract separately. The archived host module needs `I2CBD oid=%c c=%c d=%c`, `I2CBDr oid=%c r=%c`, `config_I2C_BD`, the custom `BDendstop_home`, and the `BD_Update`/`X_probe_Update` subscriptions. Those schema and callback behaviors require a dictionary from the actual board hosting BDsensor, plus offline compatibility review.

**Stop if** the role mapping, matching formats or artifact provenance is missing. If passive artifacts cannot establish the deployed dictionary, request separate authorization for a stationary service interruption. The minimum follow-up is one owner-controlled connection with the original host stopped, capturing the identify payload before normal configuration and motion. Use an independently reviewed capture procedure for the specific transport, because opening a serial device can itself reset a controller. Restore the original service under the rollback plan. Do not start a second host against the physical MCUs or flash firmware to obtain this evidence. That procedure has not been executed or authorized here.

## Host and add-on reconciliation

| Item | Evidence and gate |
| --- | --- |
| Legacy host | The supplied inventory reports HEAD `87ac69363aecd51c282999f8bf0f5c3513f58ed2` and an empty tracked diff. Eleven archived motion/driver files matched that base. Confirm the live service starts the inventoried tree and review any untracked or external host sources. |
| BDsensor | Archived callbacks match the earlier source review and passed the optional native callback fixture. The inventory supplied for the Phase 2G assessment did not fingerprint its deployed source. Hash the active source and reconcile it byte for byte with the archived module before reusing it. The fixture did not execute live probe or MCU I/O. |
| ShakeTune and broken link | The owner reported a valid linked ShakeTune directory and a broken `gcode_shell_command.py` link. No corrected linked-source manifest was available in this checkout. Collect the new manifest and venv dependency versions, then load the exact reviewed ShakeTune sources offline with the candidate. Confirm the missing shell module is unused across effective includes and macros. The previously supplied printer/macros archive gave no shell-command reference. Mainsail's current contents were unavailable for that check. |
| Config and macros | The supplied `printer.cfg` and `macros_artsy.cfg` hashes matched the archived files. Mainsail has a recorded fingerprint but its archived link target was unavailable. Collect the effective include tree, preserve all macro definitions and verify the actual service paths. |
| Python | Rehearsed the legacy requirement file under CPython 3.9.25 on Linux x86_64 in a new venv. This is a compatibility test of the reviewed host stack. It does not identify Artsy's interpreter patch level, architecture, transitive packages or ShakeTune imports. |

## Prepare a separate candidate and rehearse rollback

These are preparation commands for an offline workstation using the proposed follow-up pin. Supply exact, privately reviewed Artsy files and a Python 3.9 interpreter. None of the following commands starts Klippy or changes a system service.

```sh
set -eu
LEGACY=ae67559aa4f24dc2049fb4df97b55817b29e87cd
CANDIDATE=$(mktemp -d "${TMPDIR:-/tmp}/artsy-candidate.XXXXXX")
git clone --no-checkout https://github.com/PJawZK/klipper_jz.git "$CANDIDATE/klipper"
git -C "$CANDIDATE/klipper" checkout --detach "$LEGACY"
test "$(git -C "$CANDIDATE/klipper" rev-parse HEAD)" = "$LEGACY"
PY39=/absolute/path/to/reviewed/python3.9
"$PY39" -B -c 'import sys; assert sys.version_info[:2] == (3, 9)'
"$PY39" -m venv "$CANDIDATE/venv"
# Build or obtain an approved Python 3.9 wheelhouse and full hash lock for the
# exact target OS/architecture, stock Klipper requirements and reviewed add-ons.
WHEELS=/absolute/path/to/reviewed/wheelhouse
LOCK=/absolute/path/to/reviewed/requirements-with-hashes.txt
"$CANDIDATE/venv/bin/python" -m pip install --no-index --find-links "$WHEELS" \
  --require-hashes -r "$LOCK"
"$CANDIDATE/venv/bin/python" -m pip check
```

For the stock-only rehearsal, the reviewed branch's `scripts/klippy-requirements.txt` was installed in a fresh Python 3.9 venv. For a deployable build the lock must also cover transitive dependencies, Artsy's add-ons and platform-specific wheels. Compare the lock to the collected environment before approval. Do not silently substitute the host CI dependency versions.

Stage the privately reviewed snapshots as sibling trees named `source`, `config`, `venv`, `addons`, and `units`. Keep the original snapshot immutable after collection. Copy the candidate's config separately and recreate only reviewed links to separately staged add-on copies. Verify their resolves with `readlink -f` and refuse any candidate reference to the original source/config or a missing target. Preserve external include/add-on target contents as well as symlink metadata. A copied venv is a backup for its original absolute path. Create the candidate venv fresh.

Prepare an inactive review copy of the proposed systemd override, with explicit candidate interpreter, Klippy, config, log and socket paths. Preserve existing unit/drop-ins, arguments and service user in the rollback bundle. Do not install or enable this copy. In the exercise below, all paths are local snapshot data. It copies and compares files and links without calling systemd. The optional unit syntax check was blocked by the cloud filesystem's read-only systemd runtime directory, so no service-launch validation is claimed.

```sh
ORIGINAL_SNAPSHOT=/absolute/path/to/private/original-snapshot
REHEARSAL=$(mktemp -d "${TMPDIR:-/tmp}/artsy-rollback.XXXXXX")
mkdir "$REHEARSAL/backup" "$REHEARSAL/restored"
cp -a "$ORIGINAL_SNAPSHOT/." "$REHEARSAL/backup/"
cp -a "$REHEARSAL/backup/." "$REHEARSAL/restored/"
diff -r --no-dereference "$ORIGINAL_SNAPSHOT" "$REHEARSAL/restored"
```

Expected result is a silent diff and identical link targets and saved unit contents. A difference or unresolved include fails rehearsal. A later owner-authorized rollback must stop the candidate, restore the original unit/drop-ins and explicit paths, start only the original host, then verify its identity, effective config, MCU status and normal readiness before any movement. If service interruption is later approved, never run the original and candidate at the same time.

## Owner-controlled stationary checks

Use a safely stationary, idle printer and the currently installed host. No axis movement, homing, enable change, current write or experimental command is part of this phase.

| Check | Existing facility and expected result | Stop criterion |
| --- | --- | --- |
| Passive connection and timing | Read current boot logs, `mcu`/named MCU status and `last_stats` through the existing read-only object query. Compare versions and configuration fingerprints, and sample RTT/retransmit/error counters during an idle period. | Unexpected MCU, changing state, disconnect, increasing error counters or incomplete dictionary provenance. Idle stats do not bound later homing latency. |
| Passive host current | Query `tmc2209 stepper_x` and `tmc2209 stepper_y` status and record `run_current`/`hold_current`. | Missing driver or values outside the owner's approved current settings. These are host values, not a physical current measurement. |
| Stationary read query | If an owner permits the added bus traffic, use existing `DUMP_TMC STEPPER=stepper_x REGISTER=GCONF` and the equivalent Y read. Read `IFCNT` the same way. These commands do not write driver registers. A stable IFCNT over reads only supplies a baseline. | Read timeout, checksum/read error, unexpected GCONF fields or changing IFCNT without an explained writer. Do not retry commands on a quarantined channel. |
| Diagnostics | Existing `STATUS` and `M115` can confirm command access without motion. Confirm access to the emergency control without triggering it. | Unexpected output or unavailable emergency access. |
| Fault or state change | A driver register write to verify IFCNT increment/restoration, M112 activation, communication interruption, reset, forced restart, or a reconnect requires separate approval and a safe stationary setup. Observe notification, epoch invalidation and recovery with a pre-agreed rollback. | Any unconfirmed register or stop, lost provenance, late execution, or reset without a visible host event. Remain stopped under owner supervision. |

For local read-only status polling through an existing Moonraker instance, use an owner-supplied local endpoint and do not send a G-code request through it:

```sh
MOONRAKER=http://127.0.0.1:7125  # Substitute the existing local listener if different.
curl -fsS --get "$MOONRAKER/printer/objects/query" \
  --data-urlencode 'mcu=last_stats,mcu_version' \
  --data-urlencode 'tmc2209 stepper_x=run_current,hold_current' \
  --data-urlencode 'tmc2209 stepper_y=run_current,hold_current'
```

## Focused review

- A host deadline retires the waiter and preserves uncertainty. It does not retract commands already queued or transmitted by serialqueue, or undo a write that ran before its acknowledgement was lost. After quarantine there is no timer-based clearing or automatic retry. Keep native shutdown and require separately approved operator recovery and state revalidation before another homing operation.
- Firmware sends periodic `trsync_state` reports with the sampled clock and direct `trsync_trigger` replies with `clock=0`. Phase 2G could consume the periodic inactive report as the bounded query result. The follow-up filters for the direct reply marker while retaining generation, timestamp and inactive/recognized-reason checks. The protocol has no unique command token in this response, and an asynchronous timer value can wrap. Deployed behavior still requires validation.
- The shared deadline applies to native participants, with stop time reserved separately from restoration. Expiry preserves failure even if another MCU confirms stop. Third-party wrappers can still implement waits or cleanup outside that deadline, including the archived BDsensor custom endstop. Do not apply the native guarantee to them. Ordinary G28 and PROBE remain covered by native regression fixtures, without installing a new command.

## Review and rehearsal evidence

- [Legacy fork draft #13](https://github.com/PJawZK/klipper_jz/pull/13) at `ae67559aa4f24dc2049fb4df97b55817b29e87cd`.
- [Upstream fork draft #14](https://github.com/PJawZK/klipper_jz/pull/14) at `ed194cce88eb92cc1141b2765c9106768921c190`.
- Each fork changes `klippy/mcu.py` and `klippy/serialhdl.py` only. The new response-injection test rejects an otherwise valid unsolicited inactive report, then accepts the zero-clock direct reply.
- The synthetic legacy Linux dictionary passed all checker roles. CPython 3.9.25 passed the 18 focused transport tests, ordinary G28/PROBE with the optional BDsensor callback fixture, and an isolated X observation. The rollback rehearsal reproduced file contents, a relative add-on link and the saved unit bytes in a clean destination.
