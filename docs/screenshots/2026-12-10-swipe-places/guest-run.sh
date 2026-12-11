#!/usr/bin/env bash
# In the guest, under one hold of the screen lock: install the branch build, run the swipe smoke on it, then on a copy
# of its session Python with each part neutralised. Usage: guest-run.sh <work folder> <commit> [install|noinstall]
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
neutral gesture-display spaces.py 's|    moved = next((b for b in began if b\[1\].get("active_window_id") not in|    moved = None and next((b for b in began if b[1].get("active_window_id") not in|' 'moved = None and next' --displays
# With two displays, a swipe whose display isn't known lands on the focused display anyway.
neutral ambiguous-lands spaces.py 's|if moved is None and len(active) > 1 and not queued:|if False:|' '^    if False:$' --displays
# With two displays, a swipe from a Layer on the focused display is never seen to move it: no focus-tiling first.
neutral layer-probe spaces.py 's|            probed = layer_to_probe(arg, workspace, workspaces, windows)|            probed = None  # neutralised|' 'probed = None  # neutralised' --displays
# With two displays, a swipe on the other display while a Layer has focus doesn't give the Layer its focus back.
neutral layer-refocus spaces.py 's|                command("action", "focus-window", "--id", probed\["id"\])|                pass  # neutralised|' 'pass  # neutralised' --displays
# A swipe from a Layer finds no space beneath it: Niri's snap stays.
neutral layer-beneath spaces.py 's|window = beneath if beneath in tiled else max(tiled, key=focus_time, default=None)|window = None|' '^        window = None$' --layer
# The space beneath a Layer is Niri's record of focus, not the controller's.
neutral layer-record spaces.py 's|window = beneath if beneath in tiled else max(|window = max(|' '^        window = max(' --layer
# A swipe that begins while a landing runs starts from where Niri is now and lands at once, beside that landing.
neutral landing-queue flow_controller.py 's|self.swipe_from = LANDING if self.lander is not None else self.began_on()|self.swipe_from = self.began_on()|' 'self.swipe_from = self.began_on()$'
# The runner finds no installed controller, so it reports no session for it: the smoke must refuse to run.
echo "=== installed-session neutralised"
sed 's|python3 -S -P -m flow_controller|python3 -S -P -m no_such_controller|' tests/run_swipe_places_smoke.sh > tests/run_swipe_places_smoke.neutral.sh
chmod +x tests/run_swipe_places_smoke.neutral.sh
echo "changed lines: $(grep -c no_such_controller tests/run_swipe_places_smoke.neutral.sh)"
tests/run_swipe_places_smoke.neutral.sh --out "$W/out-installed-session" 9>&-
echo "installed-session status $?"
rm tests/run_swipe_places_smoke.neutral.sh
echo "=== controller CPU"
python3 docs/screenshots/2026-12-10-swipe-places/controller-cpu.py "$PWD"
echo "done $(date -u +%FT%TZ)"
