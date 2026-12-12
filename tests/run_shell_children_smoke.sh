#!/bin/sh
# Runs tests/niri_shell_children_smoke.py in the guest, in the Niri session's user, from the checkout's root. It holds the
# screen lock the guest's tests share (unless FLOW_SCREEN_LOCK_HELD says the caller does) and prints the installed system.
# Development mode (the default) runs this checkout's shell (or FLOW_SHELL's) with the installed shell stopped, and starts
# that again only if it was running. --installed stops and kills the installed shell itself and leaves it as it was.
set -u
checkout=$(cd "$(dirname "$0")/.." && pwd)
eval "$(systemctl --user show-environment | grep -E '^(NIRI_SOCKET|WAYLAND_DISPLAY|XDG_RUNTIME_DIR|DBUS_SESSION_BUS_ADDRESS)=' | sed 's/^/export /')"
if [ -z "${FLOW_SCREEN_LOCK_HELD:-}" ]; then
    exec 9>/tmp/floe-screen.lock
    flock -w "${FLOW_LOCK_WAIT:-1800}" 9 || { echo "screen lock busy" >&2; exit 1; }
fi
echo "installed system: $(readlink /run/current-system)"
case " $* " in
    *" --installed "*) python3 "$checkout/tests/niri_shell_children_smoke.py" "$@" 9>&-; exit $? ;;
esac
was=$(systemctl --user is-active flow-shell)
[ "$was" = active ] && systemctl --user stop flow-shell
FLOW_SHELL="${FLOW_SHELL:-$checkout/session/shell.qml}" python3 "$checkout/tests/niri_shell_children_smoke.py" "$@" 9>&- &
pid=$!
# Ctrl-C, a dropped ssh or timeout(1) end the test, not this script, so the installed shell is started again.
trap 'kill -TERM $pid 2>/dev/null' TERM INT HUP
wait $pid; rc=$?
while kill -0 $pid 2>/dev/null; do wait $pid; rc=$?; done
[ "$was" = active ] && systemctl --user start flow-shell
exit $rc
