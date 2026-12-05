#!/bin/sh
# Runs tests/niri_flow_lock_smoke.py in the guest, in the Niri session's user, from the checkout's root. It locks the real session
# (with a test-only PAM service it installs and removes; never a real password) and ends it unlocked.
#
#   tests/run_flow_lock_smoke.sh WORK [smoke arguments]
#
# WORK is a folder of the run's own (it is created; delete it afterwards). Without --installed (or --lock), the lock is this
# checkout's: a wrapper in WORK runs session/flow_lock.py and a copy of session/lock.qml and FloeTheme.qml with the guest's
# Quickshell and swaylock, as the installed one does with the store's, and this checkout's flow-lock-pin on its PATH. With
# --installed, the installed flow-lock (and Search's Lock, loginctl lock-session and the shipped PIN service) are tested. python-dbusmock (the battery group) is built from the nixpkgs of the flake in
# FLOW_GUEST_FLAKE (default /etc/floe-test) unless FLOW_DBUSMOCK names its store path; FLOW_NIX (default "sudo -n nix") and
# FLOW_NIX_ARGS (for the UTM guest: "--option ssl-cert-file /etc/floe-test/host-trust.pem") apply as in run_microphone_smoke.sh.
# Holds /tmp/floe-screen.lock unless FLOW_SCREEN_LOCK_HELD is set.
set -eu
checkout=$(cd "$(dirname "$0")/.." && pwd)
[ $# -ge 1 ] || { echo "usage: $0 WORK [smoke arguments]" >&2; exit 2; }
work=$(mkdir -p "$1" && cd "$1" && pwd)
shift
mock=${FLOW_DBUSMOCK:-$(cd /tmp && ${FLOW_NIX:-sudo -n nix} build --no-link --print-out-paths \
    --inputs-from "${FLOW_GUEST_FLAKE:-/etc/floe-test}" nixpkgs#python3Packages.python-dbusmock ${FLOW_NIX_ARGS:-})}
[ -d "$mock" ] || { echo "no python-dbusmock at $mock" >&2; exit 1; }
closure=$(nix-store -qR "$mock")
FLOW_DBUSMOCK_PYTHON=$(echo "$closure" | grep -- '-python3-3' | head -1)/bin/python3
FLOW_DBUSMOCK_PYTHONPATH=$(for p in $closure; do for d in "$p"/lib/python3*/site-packages; do [ -d "$d" ] && printf '%s:' "$d"; done; done)
PYTHONPATH=$FLOW_DBUSMOCK_PYTHONPATH "$FLOW_DBUSMOCK_PYTHON" -c 'import dbusmock' || { echo "$FLOW_DBUSMOCK_PYTHON cannot import dbusmock" >&2; exit 1; }
export FLOW_DBUSMOCK_PYTHON FLOW_DBUSMOCK_PYTHONPATH
lock=
case " $* " in
    *" --installed "*|*" --lock "*) ;;
    *)
        mkdir -p "$work/lock" "$work/bin"
        cp "$checkout/session/lock.qml" "$checkout/session/FloeTheme.qml" "$work/lock/"
        # The lock asks flow-lock-pin (on its PATH, as the installed wrapper has it) whether a PIN is set: this checkout's.
        cat > "$work/bin/flow-lock-pin" <<PIN
#!/bin/sh
export PYTHONPATH="$checkout/session"
exec $(command -v python3) -S -P -m lock_pin "\$@"
PIN
        chmod +x "$work/bin/flow-lock-pin"
        cat > "$work/flow-lock" <<WRAPPER
#!/bin/sh
export PATH="$work/bin:\$PATH"
export PYTHONPATH="$checkout/session"
exec $(command -v python3) -S -P -m flow_lock --quickshell $(command -v quickshell) --qml $work/lock/lock.qml \\
  --swaylock $(command -v swaylock) --themes $checkout/design/generated -- "\$@"
WRAPPER
        chmod +x "$work/flow-lock"
        lock="--lock $work/flow-lock" ;;
esac
if [ -z "${FLOW_SCREEN_LOCK_HELD:-}" ]; then
    exec 9>/tmp/floe-screen.lock
    flock -w "${FLOW_LOCK_WAIT:-1800}" 9 || { echo "screen lock busy" >&2; exit 1; }
    echo "screen lock held; system $(readlink /run/current-system)"
fi
# shellcheck disable=SC2086
exec python3 "$checkout/tests/niri_flow_lock_smoke.py" --work "$work" $lock "$@"
