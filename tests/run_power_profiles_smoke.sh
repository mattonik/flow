#!/bin/sh
# Runs tests/niri_power_profiles_smoke.py against this checkout's shell (or FLOW_SHELL's), in the guest, in the Niri session's
# user, from the checkout's root. Stop the installed shell first (systemctl --user stop flow-shell): its panels sit where
# the development shell's do. Needs grim, busctl, dbus-daemon, wtype and flow-pointer; python-dbusmock is built from the nixpkgs of the flake in
# FLOW_GUEST_FLAKE (default /etc/floe-test) unless FLOW_DBUSMOCK names its store path. FLOW_NIX (default "sudo -n nix")
# and FLOW_NIX_ARGS (for the UTM guest: "--option ssl-cert-file /etc/floe-test/host-trust.pem") apply as in
# run_microphone_smoke.sh. The system bus is not touched: the test starts a private bus with the mock. Extra arguments go to the test.
set -eu
checkout=$(cd "$(dirname "$0")/.." && pwd)
mock=${FLOW_DBUSMOCK:-$(cd /tmp && ${FLOW_NIX:-sudo -n nix} build --no-link --print-out-paths \
    --inputs-from "${FLOW_GUEST_FLAKE:-/etc/floe-test}" nixpkgs#python3Packages.python-dbusmock ${FLOW_NIX_ARGS:-})}
[ -d "$mock" ] || { echo "no python-dbusmock at $mock" >&2; exit 1; }
# Its closure holds its python and dbus-python: the python is the one that imports them.
closure=$(nix-store -qR "$mock")
FLOW_DBUSMOCK_PYTHON=$(echo "$closure" | grep -- '-python3-3' | head -1)/bin/python3
FLOW_DBUSMOCK_PYTHONPATH=$(for p in $closure; do for d in "$p"/lib/python3*/site-packages; do [ -d "$d" ] && printf '%s:' "$d"; done; done)
[ -x "$FLOW_DBUSMOCK_PYTHON" ] || { echo "no python at $FLOW_DBUSMOCK_PYTHON" >&2; exit 1; }
PYTHONPATH=$FLOW_DBUSMOCK_PYTHONPATH "$FLOW_DBUSMOCK_PYTHON" -c 'import dbusmock' || { echo "$FLOW_DBUSMOCK_PYTHON cannot import dbusmock" >&2; exit 1; }
export FLOW_DBUSMOCK_PYTHON FLOW_DBUSMOCK_PYTHONPATH
if [ -z "${FLOW_SCREEN_LOCK_HELD:-}" ]; then
    exec 9>/tmp/floe-screen.lock
    flock -w "${FLOW_LOCK_WAIT:-1800}" 9 || { echo "screen lock busy" >&2; exit 1; }
fi
FLOW_SHELL="${FLOW_SHELL:-$checkout/session/shell.qml}" exec python3 "$checkout/tests/niri_power_profiles_smoke.py" "$@"
