#!/bin/sh
# ADR-0020's three places with the trial's apps (tests/niri_trial_apps_smoke.py), on the installed system, run from the
# host: prepare, lock and unlock, (with FLOW_SUSPEND) close the lid and open it, restart through Search, check, log
# out through Search and back in, check, log out by Niri's Super+Shift+E and back in, check, put everything back.
#
#   FLOW_GUEST="ssh -i KEY -p 41222 floe@127.0.0.1" tests/run_trial_apps_smoke.sh [SCREENSHOTS_DIR [NEUTRALISE]]
#
# FLOW_GUEST reaches the guest as the user of its Niri session. FLOW_GUEST_DIR is the guest folder the test files go
# to (default ~/flow-trial-apps); its run folder is removed once put back. NEUTRALISE is one of web, figma-name,
# figma-page1, logout, logout-shell, logout-browsers, logout-chromium, logout-nowait, restart-browsers,
# browser-page1, stack-heights and own-resize (see the test). The screenshots are copied to SCREENSHOTS_DIR when given.
# FLOW_GROUP_LAYOUT=stack makes the Group stacked with unequal heights (default side-by-side, unequal widths).
# FLOW_SUSPEND=rtc adds a lid-close suspend and resume after the lock (a real suspend, woken by an RTC alarm);
# FLOW_SUSPEND=pm-test runs it through the kernel's freezer test instead, for a machine that can't wake itself (the
# test guest). NEUTRALISE lid-ignore, before-sleep and trial-log-off are for it.
# FLOW_GUEST_SETUP is a guest command run first in the first hold of the lock, before prepare: for installing the build
# under test in the same hold as the test, where several sessions share the guest.
#
# The guest's screen lock (/tmp/floe-screen.lock) is held from prepare through the reboot, and from the first ssh after
# it to the end. Exit 2 means the guest did not come back after the reboot: nothing was put back, and the run folder
# holds the backup.
set -u
here=$(cd "$(dirname "$0")" && pwd)
: "${FLOW_GUEST:?Set FLOW_GUEST to the command that reaches the guest}"
dir=${FLOW_GUEST_DIR:-'~/flow-trial-apps'}
guest() { $FLOW_GUEST -o ConnectTimeout=10 "$@"; }
smoke="python3 $dir/niri_trial_apps_smoke.py"
run="$dir/run"
locked() { guest "exec 9>/tmp/floe-screen.lock; flock -w 1800 9 || exit 9; echo \"system: \$(readlink /run/current-system)\"; $1"; }
boot() { guest cat /proc/sys/kernel/random/boot_id 2>/dev/null; }

guest "mkdir -p $dir" || exit 1
for file in niri_trial_apps_smoke.py niri_reboot_pins_smoke.py niri_flow_lock_smoke.py flow_lock_escape.qml uinput.py; do
    guest "cat > $dir/$file" < "$here/$file" || exit 1
done
neutralise=${2:+--neutralise $2}
layout="--layout ${FLOW_GROUP_LAYOUT:-side-by-side}"

before=$(boot)
# Prepare, the lock, then the reboot, in one hold of the lock. ssh's own 255, or 0, means the guest went down under it;
# anything else (the test's 1, the lock's 9, a crash) that the reboot was not reached, so everything is put back: in the
# same hold when prepare, the lock or the suspend failed (3), so no other session's build or test comes in between.
suspend=${FLOW_SUSPEND:+&& $smoke suspend $run --how $FLOW_SUSPEND}
setup=${FLOW_GUEST_SETUP:+$FLOW_GUEST_SETUP &&}
locked "$setup $smoke prepare $run $layout $neutralise && $smoke lock $run $suspend || { $smoke put-back $run; exit 3; }
    $smoke reboot $run"
first=$? put=
case $first in
    0|255) rc=0 ;;
    3) rc=1; put=1 ;;
    *) rc=1 ;;
esac
if [ $rc = 0 ]; then
    came_back=
    for _ in $(seq 60); do
        sleep 5
        now=$(boot) && [ -n "$now" ] && [ "$now" != "$before" ] && { came_back=1; break; }
    done
    if [ -z "$came_back" ]; then
        echo "The guest did not come back within 5 minutes of the reboot; nothing was put back" >&2
        exit 2
    fi
    locked "$smoke check $run --after reboot && $smoke logout $run && $smoke check $run --after relogin \
        && $smoke logout $run --by chord && $smoke check $run --after relogin; r=\$?; $smoke put-back $run || r=1; exit \$r"
    rc=$?
elif [ -z "$put" ]; then
    locked "$smoke put-back $run"
fi
if [ -n "${1:-}" ]; then
    mkdir -p "$1" && guest "cd $run && tar -c *.png" | tar -x -C "$1"
fi
guest "grep -q '\"phase\": \"put back\"' $run/record.json && rm -rf $run"
exit $rc
