#!/usr/bin/env bash
# JZ-Main only. Submit the one-time cutover to PID 1 and collect its private report.
set -euo pipefail
umask 077
mode=${1:-install}
worker_rev=${2:?Supply the reviewed installer commit}
worker_hash=${3:?Supply the reviewed worker SHA256}
target=${KVH_SSH_TARGET:?Set the Artsy SSH destination}
[[ $mode =~ ^(install|update|rollback|collect|collect-update)$ && $worker_rev =~ ^[0-9a-f]{40}$ &&
   $worker_hash =~ ^[0-9a-f]{64}$ && $target =~ ^[[:alnum:]_][[:alnum:]_.@-]*$ ]]
desktop=$(xdg-user-dir DESKTOP 2>/dev/null || true)
desktop=${desktop:-"$HOME/Desktop"}
test -d "$desktop"
report="$desktop/Artsy-Native-Installation.txt"
if [[ $mode == update || $mode == collect-update ]]; then report="$desktop/Artsy-Native-Update.txt"; fi
if [[ $mode == collect-update ]]; then mode=collect; fi
work=$(mktemp -d)
trap 'rm -rf -- "$work"' EXIT
cd "$work"
ssh_args=(-o StrictHostKeyChecking=yes -o ConnectTimeout=5 -o ServerAliveInterval=5
          -o ServerAliveCountMax=2 -o ControlMaster=auto -o ControlPersist=90
          -o "ControlPath=$work/ssh" -o PreferredAuthentications=password,keyboard-interactive
          -o PubkeyAuthentication=no)

if [[ $mode == collect ]]; then
    attempt=$(sed -n 's/^Attempt: //p' "$report" | head -n 1)
    [[ $attempt =~ ^[0-9a-f]{32}$ ]]
else
    attempt=$(od -An -N16 -tx1 /dev/urandom | tr -d ' \n')
    printf 'Artsy native %s\nAttempt: %s\n' "$mode" "$attempt" >"$report"
    chmod 600 "$report"
    upstream=https://raw.githubusercontent.com/PJawZK/Klipper-Verified-Homing
    reviewed="$upstream/$worker_rev"
    curl -fsSLo artsy_native_install.py "$upstream/$worker_rev/scripts/artsy_native_install.py"
    printf '%s  artsy_native_install.py\n' "$worker_hash" | sha256sum -c
    curl -fsSLo artsy_stationary_trial.py "$upstream/$worker_rev/scripts/artsy_stationary_trial.py"
    curl -fsSLo artsy-phase4a-legacy.patch "$reviewed/patches/artsy-phase4a-legacy.patch"
    curl -fsSLo native-verified-homing-legacy.patch "$upstream/$worker_rev/patches/native-verified-homing-legacy.patch"
    curl -fsSLo extra.py "$reviewed/extras/verified_homing.py"
    curl -fsSLo kvh_pair_engine.py "$reviewed/scripts/artsy_phase4a_observer.py"
    curl -fsSLo verified_homing.py "$reviewed/offline/verified_homing.py"
    sha256sum -c <<'HASHES'
f72c71834d64657583bf306717f0835c4d5b92947370dce8093a2e8d0ef95212  artsy_stationary_trial.py
171fba6a0e8e36065ab19e46006545c25087246815a5227081c2d0cbe9205fea  artsy-phase4a-legacy.patch
75c5d6f1efcf429ce9f6befa479c680628fefba5e3797092182b7430f23aa530  native-verified-homing-legacy.patch
060e4fd2b61dbb92e7897eed1c79f95380f7030d66bdbd2baf186b9e1a50d8be  extra.py
66f868b054ea15ca3cd0fda33431f0c850f49172839a70103236b19ce7b7bb3b  kvh_pair_engine.py
d23e00c09e3bb83505cddb80f786358b7e170942a3c3204de8433ff400583c3f  verified_homing.py
HASHES
    extension=()
    if [[ $mode == update ]]; then
        extension=(native-g28-legacy.patch native-motion-speeds-legacy.patch
                   artsy-verified-g28-legacy.patch verified_homing_reachability.py)
        for name in "${extension[@]}"; do
            directory=patches
            if [[ $name == *.py ]]; then directory=extras; fi
            curl -fsSLo "$name" "$reviewed/$directory/$name"
        done
        sha256sum -c <<'HASHES'
c8dadd563719c06d0604cb17b1bce2df846962ac581beb30583bae262fafbc63  native-g28-legacy.patch
98d093ac165988fa0adf6ab61bef85a3f911786740a426bf0e95e015affba887  native-motion-speeds-legacy.patch
f9c6fdac9d7ce34c71a32f39d605d103660a077acd6ed5976ea97e1eb3f8dd16  artsy-verified-g28-legacy.patch
3d75e422209b735c26f3b35a0e139f2c43f99c87aef6f64b8faef51a7ddcddab  verified_homing_reachability.py
HASHES
    fi
    tar -czf payload.tar.gz artsy_native_install.py artsy_stationary_trial.py \
        artsy-phase4a-legacy.patch native-verified-homing-legacy.patch extra.py \
        kvh_pair_engine.py verified_homing.py "${extension[@]}"
    payload=$(base64 -w0 payload.tar.gz)
    bootstrap='import base64,io,runpy,sys,tarfile,tempfile
from pathlib import Path
payload=base64.b64decode(sys.argv[1],validate=True)
print("Submission: authenticated worker received",flush=True)
with tempfile.TemporaryDirectory() as directory:
    with tarfile.open(fileobj=io.BytesIO(payload),mode="r:gz") as archive:
        for name in ("artsy_native_install.py","artsy_stationary_trial.py"):
            member=archive.getmember(name)
            assert member.isfile() and 0<member.size<=1048576
            Path(directory,name).write_bytes(archive.extractfile(member).read())
    sys.path.insert(0,directory)
    runpy.run_path(str(Path(directory,"artsy_native_install.py")))["submit"](*sys.argv[2:],payload)'
    printf -v remote 'sudo -n /usr/bin/python3 -I -B -c %q %q %q %q' "$bootstrap" "$payload" "$mode" "$attempt"
    # Linux limits each execve argument to 32 pages including its NUL.
    # Use the 4 KiB page floor for both hosts and check the final SSH argument.
    bytes=$(LC_ALL=C printf '%s' "$remote" | wc -c)
    arg_max=$(getconf ARG_MAX)
    env_bytes=$(env -0 | wc -c)
    if (( bytes + 1 > 32 * 4096 || bytes + env_bytes + 8192 > arg_max )); then
        printf 'STOP: encoded SSH command exceeds argument budget (%s bytes).\n' "$bytes" | tee -a "$report"
        printf 'Private report: %s\n' "$report"
        exit 2
    fi
    printf 'Submission: %s-byte encoded SSH command within argument budget.\n' "$bytes" | tee -a "$report"
    printf '%s\n' 'Be beside Artsy with the power cutoff within reach. Keep heaters off, virtual SD idle and all HBB buttons untouched.' \
        'SSH password entry authorizes this stationary service change. Normal firmware initialization will occur.'
    if ! ssh "${ssh_args[@]}" -tt -- "$target" "$remote" </dev/null 2>&1 | tee -a "$report"; then
        printf '%s\n' 'Submission was not confirmed. Collecting by attempt ID without resubmitting.' | tee -a "$report"
    fi
fi

collect="d=/var/lib/kvh-artsy-native/$attempt; test -r \"\$d/result\" || exit 3; cat \"\$d/report\""
for ((poll=0; poll<100; poll++)); do
    batch=yes
    if (( poll == 0 )); then batch=no; fi
    if ssh "${ssh_args[@]}" -o "BatchMode=$batch" -T -- "$target" "$collect" >result.txt 2>/dev/null; then
        { printf '\nSystemd report for attempt %s\n' "$attempt"; cat result.txt; } >>"$report"
        cat result.txt
        printf '\nPrivate report: %s\n' "$report"
        grep -Eq '^FINAL: (installed-stationary|updated-stationary|rolled-back)$' result.txt
        exit
    fi
    sleep 4
done
printf 'No final report was retrieved for attempt %s. Use collect-update for updates or collect for installation to resume.\nPrivate report: %s\n' "$attempt" "$report" | tee -a "$report"
exit 3
