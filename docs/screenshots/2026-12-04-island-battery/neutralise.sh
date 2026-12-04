#!/bin/sh
# Runs the battery smoke once per neutralised behaviour (each on its own copy of the tree), under one hold of the screen lock.
W=/home/floe/work-island-battery-20261204
exec 9>/tmp/floe-screen.lock
flock -w 1800 9 || exit 3
echo "system: $(readlink /run/current-system)"
export XDG_RUNTIME_DIR=/run/user/1000 WAYLAND_DISPLAY=wayland-1 DBUS_SESSION_BUS_ADDRESS=unix:path=/run/user/1000/bus
export NIRI_SOCKET=$(ls /run/user/1000/niri.wayland-1.*.sock)
export FLOW_NIX_ARGS="--option ssl-cert-file /etc/floe-test/host-trust.pem"
systemctl --user stop flow-shell; sleep 2
run() {
  echo "=== $1"; cd $W/m-$1
  FLOW_SCREEN_LOCK_HELD=1 FLOW_SHELL=$W/m-$1/session/shell.qml sh tests/run_battery_smoke.sh 2>&1 | grep -v "^warning:" | grep -E "Battery test failed|\"result\"" | cut -c1-400
}
mut() {
  rm -rf $W/m-$1; cp -r $W/c $W/m-$1; find $W/m-$1 -name __pycache__ -exec rm -rf {} + 2>/dev/null
  python3 - "$W/m-$1/session/shell.qml" "$2" "$3" <<'PY'
import sys
p,old,new=sys.argv[1:]
s=open(p).read(); assert s.count(old)==1,old; open(p,'w').write(s.replace(old,new))
PY
  run $1
}
mut visible 'visible: root.batteryAvailable
                // A fixed' 'visible: true
                // A fixed'
mut mark 'text: (root.batteryCharging ? "+" : "") +' 'text: "" +'
mut colour 'color: root.batteryLevel === 2 ? floeTheme.danger : root.batteryLevel === 1 ? floeTheme.warning : floeTheme.textPrimary' 'color: floeTheme.textPrimary'
mut warning 'root.batteryLevel === 1 ? floeTheme.warning : floeTheme.textPrimary' 'floeTheme.textPrimary'
mut danger 'color: root.batteryLevel === 2 ? floeTheme.danger : root.batteryLevel' 'color: root.batteryLevel'
mut budget 'room - 300 - (islandBattery.visible ? islandBattery.width : 0))' 'room - 300)'
mut width 'width: batteryWidest.width + 12; height: 44' 'width: implicitWidth + 12; height: 44'
mut a11y 'property string accessibleName: "Battery " + root.batteryStatus.replace("%", " percent").replace(" · ", ", ")' 'property string accessibleName: "Battery"'
systemctl --user start flow-shell
echo done
