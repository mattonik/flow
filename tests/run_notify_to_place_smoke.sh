#!/usr/bin/env bash
# Run tests/niri_notify_to_place_smoke.py in the guest, as the user, from a copy of the checkout: under the screen lock,
# under dbus-run-session, with the installed shell stopped and started again afterwards, whatever happened. The real Flow
# state, settings and recovery markers are checksummed before and after, and must be the same (but for ADR-0020's
# daily log once the installed shell has started again).
#
# Everything under that private bus gets a runtime folder of its own (Wayland and PipeWire by their real paths). An app
# that asks the private bus for the accessibility bus starts a second at-spi-bus-launcher, which takes the session's
# at-spi/bus_0 in XDG_RUNTIME_DIR and deletes it when it exits: with the real folder, no screen reader or AT-SPI client
# could connect afterwards. The real at-spi folder is listed before and after, and must be the same.
#
#   tests/run_notify_to_place_smoke.sh OUT_DIR [--neutralise route|in-view|unread|seen|rest] [--measure]
set -u
cd "$(dirname "$0")/.."
out=${1:?Name the folder for the record and screenshots}; shift
# FLOW_SCREEN_LOCK_HELD=1: the caller already holds the lock in another process.
if [ -z "${FLOW_SCREEN_LOCK_HELD:-}" ]; then
    exec 9>/tmp/floe-screen.lock
    flock -w 1800 9 || { echo "The screen lock is busy" >&2; exit 9; }
fi
echo "system: $(readlink /run/current-system)"
eval "$(systemctl --user show-environment | grep -E '^(WAYLAND_DISPLAY|NIRI_SOCKET|XDG_RUNTIME_DIR|DISPLAY)=' | sed 's/^/export /')"
sums() {
    # With "trial", ADR-0020's daily log (~/.local/state/flow/trial) too. Once the installed shell has started again it
    # is left out: on a trial build the log records that start and its controller's (session/trial_log.py).
    if [ "${1:-}" = trial ]; then
        find ~/.local/state/flow -type f -print0 2>/dev/null | sort -z | xargs -0 -r sha256sum
    else
        find ~/.local/state/flow -path ~/.local/state/flow/trial -prune -o -type f -print0 2>/dev/null | sort -z \
            | xargs -0 -r sha256sum
    fi
    sha256sum ~/.config/flow-settings.ini ~/.config/floe-appearance.ini 2>/dev/null
    for marker in "$XDG_RUNTIME_DIR"/flow-recovery-*; do [ -f "$marker" ] && echo "$marker $(sha256sum < "$marker")"; done
    ls -l --time-style=+%s "$XDG_RUNTIME_DIR/at-spi" 2>&1
}
mkdir -p "$out"
before=$(sums trial)
before_shell=$(sums)
was_active=$(systemctl --user is-active flow-shell)
systemctl --user stop flow-shell
runtime=$(mktemp -d /tmp/flow-notify-runtime-XXXXXX)
case "$WAYLAND_DISPLAY" in /*) wayland=$WAYLAND_DISPLAY ;; *) wayland=$XDG_RUNTIME_DIR/$WAYLAND_DISPLAY ;; esac
XDG_RUNTIME_DIR=$runtime WAYLAND_DISPLAY=$wayland PIPEWIRE_RUNTIME_DIR=$XDG_RUNTIME_DIR \
    dbus-run-session -- python3 tests/niri_notify_to_place_smoke.py --out "$out" "$@" 9>&-
status=$?
# The document portal an app started may still have its FUSE mount there for a moment.
fusermount3 -uz "$runtime/doc" 2>/dev/null || fusermount -uz "$runtime/doc" 2>/dev/null
rm -rf "$runtime"
# Read before the installed shell starts again too: with the daily log, which records that start on a trial build.
during=$(sums trial)
[ "$was_active" = active ] && systemctl --user start flow-shell
sleep 5
after=$(sums)
changed() {
    echo "The real Flow state, settings or markers changed, $1:" >&2
    diff <(echo "$3") <(echo "$2") >&2
    status=1
}
[ "$before" = "$during" ] || changed "before the installed shell started again" "$during" "$before"
[ "$before_shell" = "$after" ] || changed "after the installed shell started again (but for the daily log)" "$after" \
    "$before_shell"
exit $status
