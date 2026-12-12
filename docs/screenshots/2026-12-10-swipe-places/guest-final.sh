#!/usr/bin/env bash
# In the guest, under one hold of the screen lock: install the branch build and run the swipe smoke on it once.
# Usage: guest-final.sh <work folder> <commit>
set -u
W=$1; COMMIT=$2; MODE=${3:-install}
exec 9>/tmp/floe-screen.lock
flock -w 1800 9 || { echo "The screen lock is busy" >&2; exit 9; }
echo "held $(date -u +%FT%TZ); current $(readlink /run/current-system)"
branch=$(readlink "$W/result-branch")
if [ "$MODE" = install ] && [ "$(readlink /run/current-system)" != "$branch" ]; then
    sudo -n "$branch/bin/switch-to-configuration" test || exit 1
    sudo -n rm -rf /etc/floe-test/flow.next
    sudo -n cp -r "$W/guest/flow" /etc/floe-test/flow.next
    sudo -n rm -rf /etc/floe-test/flow && sudo -n mv /etc/floe-test/flow.next /etc/floe-test/flow
    echo "$(date -u +%FT%TZ) swipe places: claude/swipe-lands-on-place@$COMMIT installed $branch (switch-to-configuration test, no generation)" \
        | sudo -n tee -a /etc/floe-test/installs.log
    sleep 5
fi
echo "now $(readlink /run/current-system); the branch's build at $COMMIT is $branch"
cd "$W/guest/flow"
echo "tree: $(cat "$W/guest/commit") (git archive); smoke sha256 $(sha256sum tests/niri_swipe_places_smoke.py | cut -c1-16)"
export FLOW_SCREEN_LOCK_HELD=1
echo "=== branch build $(date -u +%TZ)"
tests/run_swipe_places_smoke.sh --out "$W/out-branch" --layer --displays 9>&-
echo "branch status $?"
echo "done $(date -u +%FT%TZ)"
