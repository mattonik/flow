#!/bin/sh
# Runs tests/niri_microphone_smoke.py against this checkout's shell (or FLOW_SHELL's), in the guest, in the Niri
# session's user, from the checkout's root. Stop the installed shell first (systemctl --user stop flow-shell): its
# panels sit where the development shell's do. Needs flow-pointer, grim and pactl; the guest has no pactl, so it is
# built from the nixpkgs of the flake in FLOW_GUEST_FLAKE (default /etc/floe-test) unless FLOW_PACTL names a
# pulseaudio store path. FLOW_NIX (default "sudo -n nix") and FLOW_NIX_ARGS (for the UTM guest: "--option
# ssl-cert-file /etc/floe-test/host-trust.pem") apply as in run_device_island_smoke.sh. Extra arguments go to the test.
set -eu
checkout=$(cd "$(dirname "$0")/.." && pwd)
if ! command -v pactl >/dev/null; then
    pulse=${FLOW_PACTL:-$(cd /tmp && ${FLOW_NIX:-sudo -n nix} build --no-link --print-out-paths \
        --inputs-from "${FLOW_GUEST_FLAKE:-/etc/floe-test}" nixpkgs#pulseaudio ${FLOW_NIX_ARGS:-})}
    [ -x "$pulse/bin/pactl" ] || { echo "$pulse has no bin/pactl" >&2; exit 1; }
    PATH="$pulse/bin:$PATH"
    export PATH
fi
# FLOW_SCREEN_LOCK_HELD: the caller holds the lock already (a second open of the file would wait for it for ever).
if [ -z "${FLOW_SCREEN_LOCK_HELD:-}" ]; then
    exec 9>/tmp/floe-screen.lock
    flock -w "${FLOW_LOCK_WAIT:-1800}" 9 || { echo "screen lock busy" >&2; exit 1; }
fi
FLOW_SHELL="${FLOW_SHELL:-$checkout/session/shell.qml}" exec python3 "$checkout/tests/niri_microphone_smoke.py" "$@"
