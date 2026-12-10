#!/usr/bin/env bash
# Run tests/niri_swipe_places_smoke.py in the guest, as the user, from a copy of the checkout: under the screen lock,
# with the installed shell stopped and started again afterwards, whatever happened. The real Flow state, settings,
# appearance, recovery markers and Niri include links are checksummed before and after, and must be the same.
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
    find ~/.local/state/flow -type f -print0 2>/dev/null | sort -z | xargs -0 -r sha256sum
    sha256sum ~/.config/flow-settings.ini ~/.config/floe-appearance.ini 2>/dev/null
    for link in ~/.config/flow/niri-*.kdl; do [ -L "$link" ] && echo "$link -> $(readlink "$link")"; done
    for marker in "$XDG_RUNTIME_DIR"/flow-recovery-*; do [ -f "$marker" ] && echo "$marker $(sha256sum < "$marker")"; done
}
# The installed shell keeps Niri's include links in line with the real settings; it does so again when it starts
# afterwards. Doing it first makes the links comparable (an install that added a link has not run the shell yet).
command -v flow-niri-appearance >/dev/null && flow-niri-appearance
before=$(sums)
# The installed controller's logind session, read before its shell stops: the smoke checks it is the graphical one.
for pid in $(pgrep -u "$(id -u)" -f -- '^[^ ]*/python3 -S -P -m flow_controller'); do
    FLOW_INSTALLED_CONTROLLER_SESSION=$(tr '\0' '\n' < "/proc/$pid/environ" | sed -n 's/^XDG_SESSION_ID=//p')
done
export FLOW_INSTALLED_CONTROLLER_SESSION="${FLOW_INSTALLED_CONTROLLER_SESSION:-}"
was_active=$(systemctl --user is-active flow-shell)
systemctl --user stop flow-shell
python3 tests/niri_swipe_places_smoke.py "$@" 9>&-
status=$?
# Read before the installed shell starts again: it would point Niri's links back from the real settings itself.
during=$(sums)
[ "$was_active" = active ] && systemctl --user start flow-shell
sleep 5
after=$(sums)
changed() {
    echo "The real Flow state, settings, appearance, markers or Niri links changed, $1:" >&2
    diff <(echo "$before") <(echo "$2") >&2
    status=1
}
[ "$before" = "$during" ] || changed "before the installed shell started again" "$during"
[ "$before" = "$after" ] || changed "after the installed shell started again" "$after"
if [ "$before" = "$during" ] && [ "$before" = "$after" ]; then
    echo "The real Flow state, settings, appearance, recovery markers and Niri links are unchanged, before and after the installed shell started again; flow-shell $(systemctl --user is-active flow-shell)"
fi
exit $status
