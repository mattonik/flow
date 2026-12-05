#!/bin/sh
# Runs tests/niri_ethernet_smoke.py against this checkout's shell (or FLOW_SHELL's), in the guest, in the Niri session's
# user, from the checkout's root. Stop the installed shell first (systemctl --user stop flow-shell): its panels sit where
# the development shell's do. Needs grim, nmcli, ip, netdevsim in the kernel and passwordless sudo. The test makes two netdevsim ports of its own
# (netdevsim ports eni4242np1 and eni4243np1, linked) for NetworkManager to manage and removes them afterwards; no other link is touched. Extra arguments go
# to the test.
set -eu
checkout=$(cd "$(dirname "$0")/.." && pwd)
if [ -z "${FLOW_SCREEN_LOCK_HELD:-}" ]; then
    exec 9>/tmp/floe-screen.lock
    flock -w "${FLOW_LOCK_WAIT:-1800}" 9 || { echo "screen lock busy" >&2; exit 1; }
fi
FLOW_SHELL="${FLOW_SHELL:-$checkout/session/shell.qml}" exec python3 "$checkout/tests/niri_ethernet_smoke.py" "$@"
