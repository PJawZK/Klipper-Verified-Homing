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
development=false
label='Phase 3C stationary Artsy trial'
report="$desktop/Artsy-Phase-3C-Stationary.txt"
if (( $# == 4 )); then
    phase4a=true
    label='Phase 4A Artsy Y+ endpoint observation'
    report="$desktop/Artsy-Phase-4A-Y-Endpoint.txt"
elif (( $# != 1 )); then
    exit 2
fi
if [[ ${KVH_ARTSY_SESSION:-0} == 1 ]]; then
    $phase4a || exit 2
    development=true
    label='Artsy attended homing development session'
    report="$desktop/Artsy-Development-Session.txt"
fi
work=$(mktemp -d)
trap 'rm -rf -- "$work"' EXIT
ssh_args=(-o StrictHostKeyChecking=yes -o ConnectTimeout=5 -o ServerAliveInterval=5
          -o ServerAliveCountMax=2 -o ControlMaster=auto -o ControlPersist=90
          -o "ControlPath=$work/ssh")
if $development; then
    ssh_args+=(-o PreferredAuthentications=password,keyboard-interactive -o PubkeyAuthentication=no)
    action='DEVELOPMENT SESSION'
    if [[ ${KVH_ARTSY_COLLECT:-0} == 1 ]]; then
        action=COLLECT
    else
        printf '%s\n' \
          'Enter your SSH password only when beside Artsy with the power cutoff within reach.' \
          'Keep heaters off and the printer idle. Leave the controller buttons untouched.' \
          'Before each seek, confirm its directional swept path and missed-trigger containment for the displayed limit. For a combined sequence, confirm both directions and the release.'
    fi
elif $phase4a; then
    read -r -p 'Type START Y ENDPOINT to proceed, or COLLECT for the prior result: ' action
    [[ $action == 'START Y ENDPOINT' || $action == COLLECT ]] || exit 1
else
    read -r -p 'Type OBSERVE for read-only checks, START STATIONARY TRIAL to authorize, or COLLECT for a prior result: ' action
fi
attempt=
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

  'START STATIONARY TRIAL'|'START Y ENDPOINT'|'DEVELOPMENT SESSION')
    printf '%s\n' 'Confirm Artsy is idle with heaters off, no controller buttons held, and the independent emergency stop attended.'
    printf '%s\n' 'Confirm the reviewed BIGTREETECH HBB wiring is unchanged and no one will touch its keys.'
    printf '%s\n' 'The original service will be interrupted. Normal candidate startup can configure MCUs and write driver registers.'
    if $development; then
      : # Session SSH authentication is the readiness step.
    elif $phase4a; then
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
    printf 'Attempt: %s\n' "$attempt" >>"$report"
    mode=submit
    if $phase4a; then
      mode=submit-phase4a
      if $development; then mode=submit-session; fi
      python3 -I - "$worker" "$2" "$3" "$4" "${KVH_ARTSY_ACCEPT_Y:-0}" >"$work/worker.py" <<'PYTHON'
import base64
import json
import os
from pathlib import Path
import sys
worker, *files = map(Path, sys.argv[1:-1])
acceptance = sys.argv[-1]
assert acceptance in {"0", "1"}
payload = {name: base64.b64encode(path.read_bytes()).decode("ascii")
           for name, path in zip(("observer.py", "verified_homing.py", "legacy.patch"), files)}
source = worker.read_text()
assert source.count("PHASE4A_PAYLOAD = None") == 1
if acceptance == "1":
    assert source.count("LIVE_Y_ACCEPTANCE = False") == 1
    source = source.replace("LIVE_Y_ACCEPTANCE = False", "LIVE_Y_ACCEPTANCE = True", 1)
proposal_path = os.environ.get("KVH_ARTSY_X_PROPOSAL")
if proposal_path:
    assert acceptance == "1"
    proposal = json.loads(Path(proposal_path).read_text())
    assert source.count("LIVE_X_PROPOSAL = None") == 1
    source = source.replace("LIVE_X_PROPOSAL = None", "LIVE_X_PROPOSAL = " + repr(proposal), 1)
print(source.replace("PHASE4A_PAYLOAD = None", "PHASE4A_PAYLOAD = " + repr(payload), 1))
PYTHON
      worker="$work/worker.py"
    fi
    # Compress before passing the bundle as one argument to SSH. The
    # uncompressed development bundle can exceed Linux's per-argument limit.
    payload=$(gzip -c -- "$worker" | base64 -w0)
    bootstrap='import base64,gzip,sys; p,attempt,mode=sys.argv[1:]; worker=gzip.decompress(base64.b64decode(p,validate=True)); sys.argv=["worker",mode,base64.b64encode(worker).decode("ascii"),attempt]; exec(compile(worker,"worker","exec"))'
    printf -v remote 'sudo /usr/bin/python3 -I -B -c %q %q %q %q' "$bootstrap" "$payload" "$attempt" "$mode"
    if $development; then
      printf -v remote 'sudo -n /usr/bin/python3 -I -B -c %q %q %q %q' "$bootstrap" "$payload" "$attempt" "$mode"
    fi
    if ssh "${ssh_args[@]}" -tt -- "$target" "$remote" 2>&1 | tee -a "$report"; then
      if ! $development; then
        printf '%s\n' 'Supervisor submitted. Stay beside Artsy and observe it until rollback completes.'
      fi
    else
      printf '%s\n' 'SSH submission unconfirmed. Checking for the server-side result without resubmitting.' | tee -a "$report"
    fi
    ;;
  COLLECT)
    if [[ ! -e $report ]]; then
      printf '%s (retrieved result)\n' "$label" >"$report"
    fi
    chmod 600 "$report"
    attempt=$(sed -n 's/^Attempt: //p' "$report" | head -n 1)
    [[ -z $attempt || $attempt =~ ^[0-9a-f]{32}$ ]] || exit 2
    ;;
  *) exit 1 ;;
esac
collect='r=/run/kvh-artsy-phase3c; '
if $development; then
    collect+='test -f "$r/development-session" || exit 3; '
elif $phase4a; then
    collect+='test ! -f "$r/development-session" || exit 3; '
    collect+='test -f "$r/phase4a" || exit 3; '
else
    collect+='test ! -f "$r/phase4a" || exit 3; '
fi
if [[ -n $attempt ]]; then
    collect+="test \"\$(cat \"\$r/attempt\" 2>/dev/null)\" = '$attempt' || exit 3; "
fi
collect+='test -r "$r/result" || exit 3; cat "$r/report"; printf "\nSupervisor result: "; cat "$r/result"'
for ((poll=0; poll<38; poll++)); do
    options=(-o BatchMode=yes)
    # When the control socket was lost, allow password authentication on the
    # first read-only collection connection. Never send the submission again.
    if (( poll == 0 )) && { $development || [[ $action == COLLECT ]]; }; then
        options=(-o BatchMode=no)
    fi
    if ssh "${ssh_args[@]}" "${options[@]}" -T -- "$target" "$collect" >"$work/result" 2>/dev/null; then
        # The supervisor result replaces any earlier pending copy.
        {
            printf '%s private report\nRetrieved UTC: %s\n' "$label" "$(date -u +%FT%TZ)"
            if [[ -n $attempt ]]; then printf 'Attempt: %s\n' "$attempt"; fi
            cat "$work/result"
        } >"$report"
        if ! $development && [[ $(tail -n 1 -- "$work/result") == 'Supervisor result: pass' ]]; then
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
