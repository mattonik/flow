#!/usr/bin/env bash
# Run tests/niri_swipe_places_smoke.py in the guest, as the user, from a copy of the checkout: under the screen lock,
# with the installed shell stopped and started again afterwards, whatever happened. The real Flow state, settings,
# appearance, recovery markers and Niri include links are checksummed before and after, and must be the same (but
# for ADR-0020's daily log once the installed shell has started again).
# Arguments go to the smoke (--out DIR, --session DIR).
set -u
cd "$(dirname "$0")/.."
# FLOW_SCREEN_LOCK_HELD=1: the caller already holds the lock in another process.
if [ -z "${FLOW_SCREEN_LOCK_HELD:-}" ]; then
    exec 9>/tmp/floe-screen.lock
    flock -w 1800 9 || { echo "The screen lock is busy" >&2; exit 9; }
fi
eval "$(systemctl --user show-environment | grep -E '^(WAYLAND_DISPLAY|NIRI_SOCKET|DBUS_SESSION_BUS_ADDRESS|XDG_RUNTIME_DIR|DISPLAY)=' | sed 's/^/export /')"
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
    for link in ~/.config/flow/niri-*.kdl; do [ -L "$link" ] && echo "$link -> $(readlink "$link")"; done
    for marker in "$XDG_RUNTIME_DIR"/flow-recovery-*; do [ -f "$marker" ] && echo "$marker $(sha256sum < "$marker")"; done
}
# The installed shell keeps Niri's include links in line with the real settings; it does so again when it starts
# afterwards. Doing it first makes the links comparable (an install that added a link has not run the shell yet).
command -v flow-niri-appearance >/dev/null && flow-niri-appearance
before=$(sums trial)
before_shell=$(sums)
# The logind session the installed controller watches, asked before its shell stops: the smoke checks it.
FLOW_INSTALLED_CONTROLLER_SESSION=$(python3 -c 'import sys; sys.path.insert(0, "session"); import flow_controller
print(flow_controller.ask({"get": "stats"}).get("session") or "")' 2>/dev/null)
export FLOW_INSTALLED_CONTROLLER_SESSION
was_active=$(systemctl --user is-active flow-shell)
systemctl --user stop flow-shell
python3 tests/niri_swipe_places_smoke.py "$@" 9>&-
status=$?
# Read before the installed shell starts again: it would point Niri's links back from the real settings itself.
during=$(sums trial)
[ "$was_active" = active ] && systemctl --user start flow-shell
sleep 5
after=$(sums)
changed() {
    echo "The real Flow state, settings, appearance, markers or Niri links changed, $1:" >&2
    diff <(echo "$3") <(echo "$2") >&2
    status=1
}
[ "$before" = "$during" ] || changed "before the installed shell started again" "$during" "$before"
[ "$before_shell" = "$after" ] || changed "after the installed shell started again (but for the daily log)" "$after" \
    "$before_shell"
if [ "$before" = "$during" ] && [ "$before_shell" = "$after" ]; then
    echo "The real Flow state, settings, appearance, recovery markers and Niri links are unchanged" \
        "before the installed shell started again, and after it but for the daily log; flow-shell $(systemctl --user is-active flow-shell)"
fi
exit $status
