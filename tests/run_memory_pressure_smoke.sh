#!/bin/sh
# Runs tests/niri_memory_pressure_smoke.py (ADR-0019) in the guest, in the Niri session's user: it holds the screen lock the
# guest's tests share (unless FLOW_SCREEN_LOCK_HELD says the caller does), prints the installed system, stops the installed
# shell for the run (the shell under test takes the session's notification server) and starts it again only if it was running.
# It fills the guest's memory for a minute or two: nothing else should run meanwhile, which the lock sees to.
#
#   tests/run_memory_pressure_smoke.sh WORK [smoke arguments...]
#
# WORK is a folder of the run's own (it is created; delete it afterwards).
set -u
checkout=$(cd "$(dirname "$0")/.." && pwd)
[ $# -ge 1 ] || { echo "usage: $0 WORK [arguments...]" >&2; exit 2; }
work=$1
shift
eval "$(systemctl --user show-environment | grep -E '^(NIRI_SOCKET|WAYLAND_DISPLAY|XDG_RUNTIME_DIR|DBUS_SESSION_BUS_ADDRESS)=' | sed 's/^/export /')"
if [ -z "${FLOW_SCREEN_LOCK_HELD:-}" ]; then
    exec 9>/tmp/floe-screen.lock
    flock -w "${FLOW_LOCK_WAIT:-1800}" 9 || { echo "screen lock busy" >&2; exit 1; }
fi
echo "installed system: $(readlink /run/current-system)"
mkdir -p "$work"
was=$(systemctl --user is-active flow-shell)
[ "$was" = active ] && systemctl --user stop flow-shell
python3 "$checkout/tests/niri_memory_pressure_smoke.py" --work "$work" --checkout "$checkout" "$@" &
pid=$!
trap 'kill -TERM $pid 2>/dev/null' TERM INT HUP
wait $pid; rc=$?
while kill -0 $pid 2>/dev/null; do wait $pid; rc=$?; done
[ "$was" = active ] && systemctl --user start flow-shell
exit $rc
