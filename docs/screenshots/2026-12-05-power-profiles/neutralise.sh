#!/bin/sh
# Runs the power profiles smoke once per neutralised behaviour (each on its own copy of the tree), under one hold of the screen lock.
# The copies keep every symbol: only what the behaviour does is undone.
W=/home/floe/work-power-profiles-20261205
exec 9>/tmp/floe-screen.lock
flock -w 1800 9 || exit 3
echo "system: $(readlink /run/current-system)"
export XDG_RUNTIME_DIR=/run/user/1000 WAYLAND_DISPLAY=wayland-1 DBUS_SESSION_BUS_ADDRESS=unix:path=/run/user/1000/bus
export NIRI_SOCKET=$(ls /run/user/1000/niri.wayland-1.*.sock)
export FLOW_NIX_ARGS="--option ssl-cert-file /etc/floe-test/host-trust.pem"
systemctl --user stop flow-shell; sleep 2
run() {
  echo "=== $1"; cd $W/m-$1
  FLOW_SCREEN_LOCK_HELD=1 FLOW_SHELL=$W/m-$1/session/shell.qml sh tests/run_power_profiles_smoke.sh 2>&1 | grep -v "^warning:" | grep -E "Power profiles test failed|\"result\"" | cut -c1-400
}
mut() {
  rm -rf $W/m-$1; cp -r $W/flow $W/m-$1; find $W/m-$1 -name __pycache__ -exec rm -rf {} + 2>/dev/null
  python3 - "$W/m-$1/session/shell.qml" "$2" "$3" <<'PY'
import sys
p,old,new=sys.argv[1:]
s=open(p).read(); assert s.count(old)==1,old; open(p,'w').write(s.replace(old,new))
PY
  run $1
}
mut visible 'visible: root.powerProfilesAnswered
                width' 'visible: true
                width'
mut click 'onClicked: PowerProfiles.profile = modelData.profile' 'onClicked: { }'
mut performance '.concat(PowerProfiles.hasPerformanceProfile ?' '.concat(true ?'
mut degraded '!powerProfilesAnswered || !PowerProfiles.hasPerformanceProfile ? "" :' 'true ? "" :'
mut selected 'selected: PowerProfiles.profile === modelData.profile' 'selected: modelData.profile === PowerProfile.Balanced'
mut arrows 'Keys.onRightPressed: { const n' 'Keys.onRightPressed: if (false) { const n'
mut a11y 'Accessible.name: "Power mode: " + modelData.label' 'Accessible.name: modelData.label'
mut reprobe 'function probePowerProfiles() { if (!powerProfilesProbe.running) powerProfilesProbe.running = true }' 'function probePowerProfiles() { }'
systemctl --user start flow-shell
echo done
