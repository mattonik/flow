#!/bin/sh
# Runs tests/flow_lock_mutants.py in the guest: each neutralised copy of Flow's lock must fail its check in
# tests/niri_flow_lock_smoke.py. Takes the same python-dbusmock setup as run_flow_lock_smoke.sh and holds /tmp/floe-screen.lock
# unless FLOW_SCREEN_LOCK_HELD is set.
#
#   tests/run_flow_lock_mutants.sh WORK [--lock WRAPPER] [--only NAME,...]
#
# Without --lock the installed flow-lock's store paths are copied.
set -eu
checkout=$(cd "$(dirname "$0")/.." && pwd)
[ $# -ge 1 ] || { echo "usage: $0 WORK [--lock WRAPPER] [--only NAME,...]" >&2; exit 2; }
mock=${FLOW_DBUSMOCK:-$(cd /tmp && ${FLOW_NIX:-sudo -n nix} build --no-link --print-out-paths \
    --inputs-from "${FLOW_GUEST_FLAKE:-/etc/floe-test}" nixpkgs#python3Packages.python-dbusmock ${FLOW_NIX_ARGS:-})}
[ -d "$mock" ] || { echo "no python-dbusmock at $mock" >&2; exit 1; }
closure=$(nix-store -qR "$mock")
FLOW_DBUSMOCK_PYTHON=$(echo "$closure" | grep -- '-python3-3' | head -1)/bin/python3
FLOW_DBUSMOCK_PYTHONPATH=$(for p in $closure; do for d in "$p"/lib/python3*/site-packages; do [ -d "$d" ] && printf '%s:' "$d"; done; done)
export FLOW_DBUSMOCK_PYTHON FLOW_DBUSMOCK_PYTHONPATH
if [ -z "${FLOW_SCREEN_LOCK_HELD:-}" ]; then
    exec 9>/tmp/floe-screen.lock
    flock -w "${FLOW_LOCK_WAIT:-1800}" 9 || { echo "screen lock busy" >&2; exit 1; }
    echo "screen lock held; system $(readlink /run/current-system)"
fi
exec python3 "$checkout/tests/flow_lock_mutants.py" "$@"
