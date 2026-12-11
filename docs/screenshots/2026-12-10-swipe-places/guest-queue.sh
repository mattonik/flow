#!/usr/bin/env bash
# In the guest, under one hold of the screen lock: install the branch build, run the swipe smoke on it, then on a copy
# of its session Python with each part neutralised. Usage: guest-run.sh <work folder> <commit> [install|noinstall]
set -u
W=$1; COMMIT=$2; MODE=${3:-install}
exec 9>/tmp/floe-screen.lock
flock -w 1800 9 || { echo "The screen lock is busy" >&2; exit 9; }
echo "held $(date -u +%FT%TZ); current $(readlink /run/current-system)"
branch=$(readlink "$W/result-branch")
if false && [ "$(readlink /run/current-system)" != "$branch" ]; then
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
# A swipe that begins while a landing runs starts from where Niri is now and lands at once, beside that landing.
neutral landing-queue flow_controller.py 's|self.swipe_from = LANDING if self.lander is not None else self.began_on()|self.swipe_from = self.began_on()|' 'self.swipe_from = self.began_on()$'
echo "done $(date -u +%FT%TZ)"
