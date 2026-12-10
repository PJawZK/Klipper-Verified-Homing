#!/usr/bin/env bash
# Run only from JZ-Main using the reviewed single pasteable command.
set -euo pipefail
umask 077
target=${KVH_SSH_TARGET:?Set the Artsy SSH destination}
[[ $target =~ ^[[:alnum:]_][[:alnum:]_.@-]*$ ]]
worker=${1:?Supply the verified trial worker}
desktop=$(xdg-user-dir DESKTOP 2>/dev/null || true)
desktop=${desktop:-"$HOME/Desktop"}
test -d "$desktop"
phase4a=false
label='Phase 3C stationary Artsy trial'
report="$desktop/Artsy-Phase-3C-Stationary.txt"
if (( $# == 4 )); then
    phase4a=true
    label='Phase 4A Artsy Y+ endpoint observation'
    report="$desktop/Artsy-Phase-4A-Y-Endpoint.txt"
elif (( $# != 1 )); then
    exit 2
fi
work=$(mktemp -d)
trap 'rm -rf -- "$work"' EXIT
ssh_args=(-o StrictHostKeyChecking=yes -o ConnectTimeout=5 -o ServerAliveInterval=5
          -o ServerAliveCountMax=2 -o ControlMaster=auto -o ControlPersist=90
          -o "ControlPath=$work/ssh")
if $phase4a; then
    read -r -p 'Type START Y ENDPOINT to proceed, or COLLECT for the prior result: ' action
    [[ $action == 'START Y ENDPOINT' || $action == COLLECT ]] || exit 1
else
    read -r -p 'Type OBSERVE for read-only checks, START STATIONARY TRIAL to authorize, or COLLECT for a prior result: ' action
fi
case "$action" in
  OBSERVE)
    printf 'Phase 3C read-only Artsy observation\nUTC: %s\n' "$(date -u +%FT%TZ)" >"$report"
    printf -v remote 'exec /usr/bin/python3 -I -B - observe'
    rc=0
    ssh "${ssh_args[@]}" -T -- "$target" "$remote" <"$worker" 2>&1 | tee -a "$report" || rc=$?
    printf 'Observation status: %s\nUpload this private report: %s\n' "$rc" "$report"
    printf 'Observation status: %s\n' "$rc" >>"$report"
    exit "$rc"
    ;;

  'START STATIONARY TRIAL'|'START Y ENDPOINT')
    printf '%s\n' 'Confirm Artsy is idle with heaters off, no controller buttons held, and the independent emergency stop attended.'
    printf '%s\n' 'Confirm the reviewed BIGTREETECH HBB wiring is unchanged and no one will touch its keys.'
    printf '%s\n' 'The original service will be interrupted. Normal candidate startup can configure MCUs and write driver registers.'
    if $phase4a; then
      printf '%s\n' 'Confirm the reviewed Y+ swept path and no-trigger containment for up to 119.25 mm of commanded travel.'
      printf '%s\n' 'One Y+ seek may begin automatically on readiness. Keep the power switch attended.'
      read -r -p 'Type I AM AT ARTSY AND APPROVE ONE Y PLUS SEEK to authorize motion: ' approval
      [[ $approval == 'I AM AT ARTSY AND APPROVE ONE Y PLUS SEEK' ]] || exit 1
    else
      read -r -p 'Type I AM AT ARTSY AND APPROVE STARTUP to confirm: ' approval
      [[ $approval == 'I AM AT ARTSY AND APPROVE STARTUP' ]] || exit 1
    fi
    printf '%s\nSubmitted UTC: %s\n' "$label" "$(date -u +%FT%TZ)" >"$report"
    chmod 600 "$report"
    attempt=$(od -An -N16 -tx1 /dev/urandom | tr -d " \n")
    [[ $attempt =~ ^[0-9a-f]{32}$ ]]
    mode=submit
    if $phase4a; then
      mode=submit-phase4a
      python3 -I - "$worker" "$2" "$3" "$4" >"$work/worker.py" <<'PYTHON'
import base64
from pathlib import Path
import sys
worker, *files = map(Path, sys.argv[1:])
payload = {name: base64.b64encode(path.read_bytes()).decode("ascii")
           for name, path in zip(("observer.py", "verified_homing.py", "legacy.patch"), files)}
source = worker.read_text()
assert source.count("PHASE4A_PAYLOAD = None") == 1
print(source.replace("PHASE4A_PAYLOAD = None", "PHASE4A_PAYLOAD = " + repr(payload), 1))
PYTHON
      worker="$work/worker.py"
    fi
    payload=$(base64 -w0 -- "$worker")
    # Module contents are also passed as argv for the supervisor to persist.
    bootstrap='import base64,sys; p,attempt,mode=sys.argv[1:]; sys.argv=["worker",mode,p,attempt]; exec(compile(base64.b64decode(p,validate=True),"worker","exec"))'
    printf -v remote 'sudo /usr/bin/python3 -I -B -c %q %q %q %q' "$bootstrap" "$payload" "$attempt" "$mode"
    if ssh "${ssh_args[@]}" -tt -- "$target" "$remote" 2>&1 | tee -a "$report"; then
      printf '%s\n' 'Supervisor submitted. Stay beside Artsy and observe it until rollback completes.'
    else
      printf '%s\n' 'SSH submission unconfirmed. Checking for the server-side result without resubmitting.'
      printf '%s\n' 'SSH submission unconfirmed.' >>"$report"
    fi
    ;;
  COLLECT)
    if [[ ! -e $report ]]; then
      printf '%s (retrieved result)\n' "$label" >"$report"
    fi
    chmod 600 "$report"
    ;;
  *) exit 1 ;;
esac
collect='r=/run/kvh-artsy-phase3c; '
if $phase4a; then
    collect+='test -f "$r/phase4a" || exit 3; '
else
    collect+='test ! -f "$r/phase4a" || exit 3; '
fi
if [[ $action == 'START STATIONARY TRIAL' || $action == 'START Y ENDPOINT' ]]; then
    collect+="test \"\$(cat \"\$r/attempt\" 2>/dev/null)\" = '$attempt' || exit 3; "
fi
collect+='test -r "$r/result" || exit 3; cat "$r/report"; printf "\nSupervisor result: "; cat "$r/result"'
for ((poll=0; poll<38; poll++)); do
    options=(-o BatchMode=yes)
    if [[ $action == COLLECT && $poll -eq 0 ]]; then
        options=()
    fi
    if ssh "${ssh_args[@]}" "${options[@]}" -T -- "$target" "$collect" >"$work/result" 2>/dev/null; then
        # The supervisor result replaces any earlier pending copy.
        { printf '%s private report\nRetrieved UTC: %s\n' "$label" "$(date -u +%FT%TZ)"; cat "$work/result"; } >"$report"
        if [[ $(tail -n 1 -- "$work/result") == 'Supervisor result: pass' ]]; then
            if $phase4a; then
                read -r -p 'Did you observe the intended Y+ contact and stop, with no unexpected motion, heating or actuation? Type OBSERVED, or enter anything else: ' observed
            else
                read -r -p 'Was Artsy observed throughout, with no unexpected motion, heating, or actuation? Type OBSERVED, or enter anything else: ' observed
            fi
            if [[ $observed == OBSERVED ]]; then
                printf '%s\n' "Owner observation confirmed for $label." >>"$report"
            else
                printf '%s\n' 'Owner observation: unconfirmed. Do not accept the trial.' >>"$report"
            fi
        fi
        if [[ $(tail -n 1 -- "$work/result") == 'Supervisor result: rollback-unconfirmed' ]]; then
            printf '%s\n' 'Checking current recovery status without changing services.'
            if ! ssh "${ssh_args[@]}" -T -- "$target" 'python3 -I -B - inspect' \
                    <"$worker" >>"$report" 2>&1; then
                printf '%s\n' 'Read-only recovery check did not confirm recovery.' >>"$report"
            fi
        fi
        printf 'Upload this private report: %s\n' "$report"
        exit 0
    fi
    if (( poll % 4 == 0 )); then
        printf 'Waiting for Artsy supervisor result (%s). No trial is resubmitted.\n' "$(date -u +%T)"
    fi
    sleep 5
done
printf '%s\n' 'No final supervisor result retrieved. Do not resubmit. Run the same block in COLLECT mode after SSH returns.' | tee -a "$report"
printf 'Private report: %s\n' "$report"
exit 2
