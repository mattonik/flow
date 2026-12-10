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
tests/run_swipe_places_smoke.sh --out "$W/out-branch" --layer --displays 9>&-
echo "branch status $?"
py=$(sed -n 's/^export PYTHONPATH="\(.*\)"$/\1/p' "$(command -v flow-controller)")
neutral() {  # neutral <name> <file> <sed expression> <grep for the change> <smoke arguments...>
    local name=$1 file=$2 expr=$3 check=$4; shift 4
    echo "=== $name neutralised"
    rm -rf "$W/$name" && cp -rL "$py" "$W/$name" && chmod -R u+w "$W/$name" && rm -rf "$W/$name/__pycache__"
    sed -i "$expr" "$W/$name/$file"
    echo "changed lines: $(grep -c -- "$check" "$W/$name/$file")"
    tests/run_swipe_places_smoke.sh --out "$W/out-$name" --session "$W/$name" "$@" 9>&-
    echo "$name status $?"
}
# The swipe is still read and its landing still started, but the landing does nothing: Niri's own snap stays.
neutral landing flow_controller.py 's|\["flow-spaces", "navigate",|["true", "navigate",|' '\["true", "navigate",' --layer --displays
# focus_space still runs, but focuses the app alone, as before: Niri scrolls only as far as that app needs.
neutral whole-space spaces.py 's|    for ident in \[\*ends, member\["id"\]\]:|    for ident in [member["id"]]:|' 'for ident in \[member\["id"\]\]:'
# No display's active window is seen to change: Niri's move on the display under the pointer isn't found.
neutral gesture-display spaces.py 's|moved = next((b for b in began if b\[1\].get("active_window_id") != b\[0\]\["id"\]), None)|moved = None|' '^    moved = None$' --displays
# With two displays, a swipe whose display isn't known lands on the focused display anyway.
neutral ambiguous-lands spaces.py 's|if moved is None and len(active) > 1:|if False:|' '^    if False:$' --displays
# A swipe from a Layer finds no space beneath it: Niri's snap stays.
neutral layer-beneath spaces.py 's|window = beneath if beneath in tiled else max(tiled, key=focus_time, default=None)|window = None|' '^        window = None$' --layer
# The space beneath a Layer is Niri's record of focus, not the controller's.
neutral layer-record spaces.py 's|window = beneath if beneath in tiled else max(|window = max(|' '^        window = max(' --layer
echo "=== controller CPU"
python3 docs/screenshots/2026-12-10-swipe-places/controller-cpu.py "$PWD"
echo "done $(date -u +%FT%TZ)"
