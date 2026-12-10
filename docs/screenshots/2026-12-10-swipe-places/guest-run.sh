#!/usr/bin/env bash
# In the guest, under one hold of the screen lock: install the branch build, run the swipe smoke on it, then on a copy
# of its session Python with the landing neutralised. Usage: guest-run.sh <work folder> <commit> [install|noinstall]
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
echo "now $(readlink /run/current-system)"
cd "$W/guest/flow"
export FLOW_SCREEN_LOCK_HELD=1
echo "=== branch build"
tests/run_swipe_places_smoke.sh --out "$W/out-branch" 9>&-
echo "branch status $?"
echo "=== landing neutralised"
py=$(sed -n 's/^export PYTHONPATH="\(.*\)"$/\1/p' "$(command -v flow-controller)")
rm -rf "$W/neutral" && cp -rL "$py" "$W/neutral" && chmod -R u+w "$W/neutral" && rm -rf "$W/neutral/__pycache__"
# The swipe is still read and its landing still started, but the landing does nothing: Niri's own snap stays.
sed -i 's|\["flow-spaces", "navigate", f"{direction}@{start}"\]|["true", "navigate", f"{direction}@{start}"]|' "$W/neutral/flow_controller.py"
grep -c '\["true", "navigate"' "$W/neutral/flow_controller.py"
tests/run_swipe_places_smoke.sh --out "$W/out-neutral" --session "$W/neutral" 9>&-
echo "neutral status $?"
echo "=== whole-space focus neutralised"
rm -rf "$W/neutral2" && cp -rL "$py" "$W/neutral2" && chmod -R u+w "$W/neutral2" && rm -rf "$W/neutral2/__pycache__"
# focus_space still runs, but focuses the app alone, as before: Niri scrolls only as far as that app needs.
sed -i 's|    for ident in \[\*ends, member\["id"\]\]:|    for ident in [member["id"]]:|' "$W/neutral2/spaces.py"
grep -c 'for ident in \[member\["id"\]\]:' "$W/neutral2/spaces.py"
tests/run_swipe_places_smoke.sh --out "$W/out-neutral2" --session "$W/neutral2" 9>&-
echo "neutral2 status $?"
