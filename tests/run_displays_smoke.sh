#!/bin/sh
# Runs tests/niri_displays_smoke.py against this checkout's shell (or FLOW_SHELL's), in the guest, in the Niri session's user,
# from the checkout's root. It holds the screen lock the guest's tests share (unless FLOW_SCREEN_LOCK_HELD says the caller
# does), prints the installed system, stops the installed shell for the run and starts it again only if it was running.
# Needs grim, flow-pointer, quickshell and `sudo -n` (the EVDI check writes /sys/devices/evdi/add and remove_all).
# Extra arguments go to the test (--only CHECK).
set -u
checkout=$(cd "$(dirname "$0")/.." && pwd)
eval "$(systemctl --user show-environment | grep -E '^(NIRI_SOCKET|WAYLAND_DISPLAY|XDG_RUNTIME_DIR|DBUS_SESSION_BUS_ADDRESS)=' | sed 's/^/export /')"
if [ -z "${FLOW_SCREEN_LOCK_HELD:-}" ]; then
    exec 9>/tmp/floe-screen.lock
    flock -w "${FLOW_LOCK_WAIT:-1800}" 9 || { echo "screen lock busy" >&2; exit 1; }
fi
echo "installed system: $(readlink /run/current-system)"
was=$(systemctl --user is-active flow-shell)
[ "$was" = active ] && systemctl --user stop flow-shell
# A test that is killed outright leaves its EVDI device: one more than before is removed here. TERM reaches the test, which
# removes it itself.
evdi_before=$(cat /sys/devices/evdi/count 2>/dev/null || echo 0)
FLOW_SHELL="${FLOW_SHELL:-$checkout/session/shell.qml}" python3 "$checkout/tests/niri_displays_smoke.py" "$@" &
pid=$!
trap 'kill -TERM $pid 2>/dev/null' TERM INT HUP
wait $pid; rc=$?
while kill -0 $pid 2>/dev/null; do wait $pid; rc=$?; done
if [ "$evdi_before" = 0 ] && [ "$(cat /sys/devices/evdi/count 2>/dev/null || echo 0)" != 0 ]; then
    echo "removing the EVDI device the test left"
    echo 1 | sudo -n tee /sys/devices/evdi/remove_all >/dev/null
fi
[ "$was" = active ] && systemctl --user start flow-shell
exit $rc
