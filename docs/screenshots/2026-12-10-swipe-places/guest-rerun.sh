#!/usr/bin/env bash
# The smoke again after its judge read below the Layer: the installed branch build, then the Layer-beneath neutralisation.
set -u
W=$1
exec 9>/tmp/floe-screen.lock
flock -w 1800 9 || { echo "The screen lock is busy" >&2; exit 9; }
echo "held $(date -u +%FT%TZ); current $(readlink /run/current-system)"
cd "$W/guest/flow"
export FLOW_SCREEN_LOCK_HELD=1
echo "=== branch build"
rm -rf "$W/out-branch"
tests/run_swipe_places_smoke.sh --out "$W/out-branch" --layer --displays 9>&-
echo "branch status $?"
echo "=== layer-beneath neutralised (the copy from guest-run.sh)"
rm -rf "$W/out-layer-beneath"
tests/run_swipe_places_smoke.sh --out "$W/out-layer-beneath" --session "$W/layer-beneath" --layer 9>&-
echo "layer-beneath status $?"
echo "done $(date -u +%FT%TZ)"
