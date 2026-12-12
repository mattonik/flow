#!/bin/sh
# ADR-0020's daily log on the installed system (tests/niri_trial_log_smoke.py), run from the host: a hand resize of a
# pinned window, a shell crash, an app crash and a log out with a place's app removed, each checked in
# `flow-trial-log today`; then everything put back.
#
#   FLOW_GUEST="ssh -i KEY -p 41222 floe@127.0.0.1" tests/run_trial_log_smoke.sh [OUT_DIR [NEUTRALISE]]
#
# FLOW_GUEST reaches the guest as the user of its Niri session. FLOW_GUEST_DIR is the guest folder the test files go
# to (default ~/flow-trial-log); its run folder is removed once put back. NEUTRALISE is one of rearrangements, flow-made,
# shell-crash, app-crash, back and lost (see the test): the run must then fail at that step. The exported log.md and the
# test's own trial log are copied to OUT_DIR when given. The guest's screen lock (/tmp/floe-screen.lock) is held for
# the whole run.
set -u
here=$(cd "$(dirname "$0")" && pwd)
: "${FLOW_GUEST:?Set FLOW_GUEST to the command that reaches the guest}"
dir=${FLOW_GUEST_DIR:-'~/flow-trial-log'}
guest() { $FLOW_GUEST -o ConnectTimeout=10 "$@"; }
run="$dir/run"

guest "mkdir -p $dir" || exit 1
for file in niri_trial_log_smoke.py niri_reboot_pins_smoke.py pointer.py uinput.py; do
    guest "cat > $dir/$file" < "$here/$file" || exit 1
done
guest "exec 9>/tmp/floe-screen.lock; flock -w 1800 9 || exit 9; echo \"system: \$(readlink /run/current-system)\"; \
    python3 $dir/niri_trial_log_smoke.py run $run ${2:+--neutralise $2}"
rc=$?
if [ -n "${1:-}" ]; then
    mkdir -p "$1" && guest "cd $run && tar -c log.md trial-*.jsonl 2>/dev/null" | tar -x -C "$1"
fi
guest "grep -q '\"phase\": \"put back\"' $run/record.json && rm -rf $run"
exit $rc
