#!/bin/sh
# Runs the Ethernet smoke once per neutralised behaviour (each on its own copy of the tree), under one hold of the screen lock.
# The copies keep every symbol: only what the behaviour does is undone.
W=/home/floe/work-ethernet-20261205
exec 9>/tmp/floe-screen.lock
flock -w 1800 9 || exit 3
echo "system: $(readlink /run/current-system)"
export XDG_RUNTIME_DIR=/run/user/1000 WAYLAND_DISPLAY=wayland-1 DBUS_SESSION_BUS_ADDRESS=unix:path=/run/user/1000/bus
export NIRI_SOCKET=$(ls /run/user/1000/niri.wayland-1.*.sock)
systemctl --user stop flow-shell; sleep 2
run() {
  echo "=== $1"; cd $W/m-$1
  FLOW_SCREEN_LOCK_HELD=1 FLOW_SHELL=$W/m-$1/session/shell.qml sh tests/run_ethernet_smoke.sh 2>&1 | grep -E "Ethernet test failed|\"result\"" | cut -c1-420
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
mut type 'd.type === DeviceType.Wired && d.nmManaged' 'd.type === DeviceType.Wifi && d.nmManaged'
mut managed 'd.type === DeviceType.Wired && d.nmManaged' 'd.type === DeviceType.Wired'
mut cable 'return !d.hasLink ? "Cable unplugged"' 'return false ? "Cable unplugged"'
mut connected ': d.connected ? "Connected"' ': false ? "Connected"'
mut label 'text: "Ethernet · " + modelData.name' 'text: "Ethernet"'
mut norows 'id: ethernetRows
                model: root.wiredDevices' 'id: ethernetRows
                model: []'
mut hidden 'width: parent.width
                    text: "Ethernet ·' 'width: parent.width; visible: false
                    text: "Ethernet ·'
mut ipcstatus 'status: root.wiredStatus(d) }))' 'status: "Connected" }))'
systemctl --user start flow-shell
echo done
