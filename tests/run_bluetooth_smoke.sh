#!/bin/sh
# Runs tests/niri_bluetooth_smoke.py against this checkout's shell (or FLOW_SHELL's), in the guest, in the Niri session's
# user, from the checkout's root. Stop the installed shell first (systemctl --user stop flow-shell): its panels sit where
# the development shell's do. Needs flow-pointer, grim, bluetoothctl, sudo -n, the hci_vhci module (this script loads it)
# and a running bluetooth.service (hardware.bluetooth.enable in the installed Flow build). FLOW_SCREEN_LOCK_HELD: the caller
# holds the screen lock already. Extra arguments go to the test.
set -eu
checkout=$(cd "$(dirname "$0")/.." && pwd)
if [ -z "${FLOW_SCREEN_LOCK_HELD:-}" ]; then
    exec 9>/tmp/floe-screen.lock
    flock -w "${FLOW_LOCK_WAIT:-1800}" 9 || { echo "screen lock busy" >&2; exit 1; }
fi
sudo -n modprobe hci_vhci
FLOW_SHELL="${FLOW_SHELL:-$checkout/session/shell.qml}" exec python3 "$checkout/tests/niri_bluetooth_smoke.py" "$@"
