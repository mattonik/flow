#!/bin/sh
# Runs the battery smoke on the unmodified tree, then once per neutralised behaviour (each on its own copy).
W=/home/floe/work-low-battery-20261204
exec 9>/tmp/floe-screen.lock
flock -w 1800 9 || exit 3
echo "system: $(readlink /run/current-system)"
export XDG_RUNTIME_DIR=/run/user/1000 WAYLAND_DISPLAY=wayland-1 DBUS_SESSION_BUS_ADDRESS=unix:path=/run/user/1000/bus
export NIRI_SOCKET=$(ls /run/user/1000/niri.wayland-1.*.sock)
export FLOW_NIX_ARGS="--option ssl-cert-file /etc/floe-test/host-trust.pem"
systemctl --user stop flow-shell; sleep 2
run() { # name
  echo "=== $1"; cd $W/m-$1
  FLOW_SCREEN_LOCK_HELD=1 FLOW_BATTERY_SHOTS=$W/shots-$1 FLOW_SHELL=$W/m-$1/session/shell.qml sh tests/run_battery_smoke.sh 2>&1 | grep -v "^warning:" | grep -E "Battery test failed|\"result\"|exit" ; echo "exit ${PIPESTATUS:-?}"
}
mut() { # name, python replace old, new
  rm -rf $W/m-$1; cp -r $W/c $W/m-$1
  python3 - "$W/m-$1/session/shell.qml" "$2" "$3" <<'PY'
import sys
p,old,new=sys.argv[1:]
s=open(p).read(); assert s.count(old)==1,old; open(p,'w').write(s.replace(old,new))
PY
  run $1
}
rm -rf $W/m-baseline; cp -r $W/c $W/m-baseline; run baseline
mut guard 'if (batteryLevel <= batteryWarned) return' 'if (batteryLevel <= 0) return'
mut reset 'batteryWarned = 0
            // Charging' 'batteryWarned = batteryWarned
            // Charging'
mut critical 'const critical = batteryLevel === 2' 'const critical = batteryLevel === 99'
mut level 'batteryLowPercent: 20' 'batteryLowPercent: 10'
mut takeback 'if (n.appName === batteryWarningApp) n.dismiss()' 'if (n.appName === "none") n.dismiss()'
systemctl --user start flow-shell
echo done
