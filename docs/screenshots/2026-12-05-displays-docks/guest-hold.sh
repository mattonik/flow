#!/bin/sh
# One hold of the guest's screen lock: the smoke in the dark appearance, then the light one, then the neutralised copies.
W=/home/floe/work-displays-docks-20261205
exec 9>/tmp/floe-screen.lock
flock -w 3600 9 || exit 3
echo "hold start $(date -u +%FT%TZ), system: $(readlink /run/current-system)"
export FLOW_SCREEN_LOCK_HELD=1
cd $W/flow
FLOW_DISPLAYS_SHOTS=$W/shots-dark tests/run_displays_smoke.sh > $W/smoke-dark.log 2>&1; echo "dark rc=$?"
FLOW_DISPLAYS_LIGHT=1 FLOW_DISPLAYS_SHOTS=$W/shots-light tests/run_displays_smoke.sh > $W/smoke-light.log 2>&1; echo "light rc=$?"
sh docs/screenshots/2026-12-05-displays-docks/neutralise.sh > $W/neutralised.log 2>&1; echo "neutralise rc=$?"
echo "hold end $(date -u +%FT%TZ), system: $(readlink /run/current-system), evdi devices: $(cat /sys/devices/evdi/count), flow-shell: $(systemctl --user is-active flow-shell)"
