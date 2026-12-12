#!/bin/sh
# Show or hide the on-screen keyboard (wvkbd, ADR-0007): the first run starts it, later runs toggle it with SIGRTMIN.
# Run by Niri's Super+Shift+K and by the shell's Quick settings row; modules/flow.nix puts wvkbd, ps and flock on PATH.
#
# Both must find the same keyboard, so the PID file is keyed on the Wayland display the keyboard shows on, which Niri
# gives both. Not on XDG_SESSION_ID: the shell is a user service, and its id is whatever was last imported into the
# user manager, which can be another session's or one that has ended.
umask 077
display="$(printf '%s' "${WAYLAND_DISPLAY:-wayland-0}" | tr -c '[:alnum:]_.-' '_')"
pidfile="$XDG_RUNTIME_DIR/flow-keyboard-$display.pid"
exec 9>"$pidfile.lock"
flock -x 9
if [ -r "$pidfile" ]; then
    read -r keyboard_pid < "$pidfile" || true
    owner="$(ps -o uid= -p "$keyboard_pid" 2>/dev/null | tr -d '[:space:]')"
    process="$(ps -o comm= -p "$keyboard_pid" 2>/dev/null | tr -d '[:space:]')"
    if [ "$owner" = "$(id -u)" ] && [ "$process" = "wvkbd-mobintl" ]; then
        kill -RTMIN "$keyboard_pid"
        exit 0
    fi
fi
wvkbd-mobintl -L 200 -H 280 9>&- &
printf '%s\n' "$!" > "$pidfile"
