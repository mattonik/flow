#!/bin/sh
# Runs tests/niri_bluetooth_smoke.py against this checkout's shell (or FLOW_SHELL's), in the guest, in the Niri session's
# user, from the checkout's root. Stop the installed shell first (systemctl --user stop flow-shell): its panels sit where
# the development shell's do. Needs flow-pointer, wtype, grim, bluetoothctl, sudo -n, the hci_vhci module (this script
# loads it), a running bluetooth.service (hardware.bluetooth.enable in the installed Flow build), and an installed Flow:
# its flow-appmenu wrapper names the Python with PyGObject and pyatspi the test runs under, and the Bluetooth settings
# step opens the installed flow-bluetooth-settings. BlueZ's emulator, btvirt, is built from tests/btvirt.nix with the
# nixpkgs of the flake in FLOW_GUEST_FLAKE (default /etc/floe-test) unless FLOW_BTVIRT names the binary; FLOW_NIX
# (default "sudo -n nix") and FLOW_NIX_ARGS (for the UTM guest: "--option ssl-cert-file /etc/floe-test/host-trust.pem")
# apply as in run_microphone_smoke.sh. FLOW_SCREEN_LOCK_HELD: the caller holds the screen lock already. Extra arguments
# go to the test.
set -eu
checkout=$(cd "$(dirname "$0")/.." && pwd)
appmenu=$(command -v flow-appmenu) || { echo "flow-appmenu not found: install Flow" >&2; exit 1; }
eval "$(grep '^export GI_TYPELIB_PATH' "$appmenu")"
python=$(sed -n 's/^exec \([^ ]*python3\) .*/\1/p' "$appmenu")
[ -n "${GI_TYPELIB_PATH:-}" ] && [ -n "$python" ] \
    || { echo "$appmenu names no Python and GI_TYPELIB_PATH: its shape has changed" >&2; exit 1; }
if [ -z "${FLOW_BTVIRT:-}" ]; then
    flake=${FLOW_GUEST_FLAKE:-/etc/floe-test}
    btvirt=$(cd /tmp && ${FLOW_NIX:-sudo -n nix} build --no-link --print-out-paths --impure ${FLOW_NIX_ARGS:-} --expr \
        "(builtins.getFlake \"path:$flake\").inputs.nixpkgs.legacyPackages.\${builtins.currentSystem}.callPackage $checkout/tests/btvirt.nix {}")
    FLOW_BTVIRT=$btvirt/bin/btvirt
fi
[ -x "$FLOW_BTVIRT" ] || { echo "$FLOW_BTVIRT is not btvirt" >&2; exit 1; }
if [ -z "${FLOW_SCREEN_LOCK_HELD:-}" ]; then
    exec 9>/tmp/floe-screen.lock
    flock -w "${FLOW_LOCK_WAIT:-1800}" 9 || { echo "screen lock busy" >&2; exit 1; }
fi
sudo -n modprobe hci_vhci
export GI_TYPELIB_PATH FLOW_BTVIRT
FLOW_SHELL="${FLOW_SHELL:-$checkout/session/shell.qml}" exec "$python" "$checkout/tests/niri_bluetooth_smoke.py" "$@"
