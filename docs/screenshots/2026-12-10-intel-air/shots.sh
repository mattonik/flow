set -u
eval $(systemctl --user show-environment | grep -E "^(NIRI_SOCKET|WAYLAND_DISPLAY|XDG_RUNTIME_DIR|DBUS_SESSION_BUS_ADDRESS)=" | sed "s/^/export /")
W=~/work-intelmac/shots; mkdir -p $W
exec 9>/tmp/floe-screen.lock
flock -w 900 9 || { echo "lock busy"; exit 1; }
echo "system: $(readlink /run/current-system)"
Q() { /nix/store/rnp95immrcprpwka9d1hjdw2vjs28nrw-quickshell-0.3.2/bin/quickshell ipc -p /etc/flow/shell.qml call desk "$@" >/dev/null; }
niri msg output Virtual-1 mode 1440x900@59.887; sleep 2
niri msg outputs | grep -E "Current mode|Logical size"
foot -T air-probe 9>&- & FPID=$!
sleep 3; grim $W/desktop.png
Q quick; sleep 1.5; grim $W/quick-settings.png; Q quick; sleep 1
Q menu; sleep 1.5; grim $W/desk.png; Q menu; sleep 1
Q search; sleep 1.5; grim $W/search.png; niri msg action spawn -- true; sleep 0.5
kill $FPID; sleep 1
niri msg output Virtual-1 mode 1280x800@119.997; sleep 2
niri msg outputs | grep -E "Current mode"
ls -la $W
