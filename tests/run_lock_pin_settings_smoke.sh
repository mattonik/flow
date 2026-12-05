#!/bin/sh
# Runs tests/niri_lock_pin_settings_smoke.py against this checkout's shell (or FLOW_SHELL's), in the guest, in the Niri session's
# user. It holds the screen lock the guest's tests share (unless FLOW_SCREEN_LOCK_HELD says the caller does), prints the
# installed system, stops the installed shell for the run and starts it again only if it was running. The test installs two
# test-only PAM services with `sudo -n` and removes them; it never types a real password.
#
#   tests/run_lock_pin_settings_smoke.sh WORK [--shots DIR]
#
# WORK is a folder of the run's own (it is created; delete it afterwards).
set -u
checkout=$(cd "$(dirname "$0")/.." && pwd)
[ $# -ge 1 ] || { echo "usage: $0 WORK [--shots DIR]" >&2; exit 2; }
work=$1
shift
eval "$(systemctl --user show-environment | grep -E '^(NIRI_SOCKET|WAYLAND_DISPLAY|XDG_RUNTIME_DIR|DBUS_SESSION_BUS_ADDRESS)=' | sed 's/^/export /')"
if [ -z "${FLOW_SCREEN_LOCK_HELD:-}" ]; then
    exec 9>/tmp/floe-screen.lock
    flock -w "${FLOW_LOCK_WAIT:-1800}" 9 || { echo "screen lock busy" >&2; exit 1; }
fi
echo "installed system: $(readlink /run/current-system)"
was=$(systemctl --user is-active flow-shell)
[ "$was" = active ] && systemctl --user stop flow-shell
FLOW_SHELL="${FLOW_SHELL:-$checkout/session/shell.qml}" python3 "$checkout/tests/niri_lock_pin_settings_smoke.py" --work "$work" "$@" &
pid=$!
trap 'kill -TERM $pid 2>/dev/null' TERM INT HUP
wait $pid; rc=$?
while kill -0 $pid 2>/dev/null; do wait $pid; rc=$?; done
[ "$was" = active ] && systemctl --user start flow-shell
exit $rc
