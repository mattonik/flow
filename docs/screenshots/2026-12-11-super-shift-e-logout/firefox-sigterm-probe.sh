#!/bin/sh
# What Firefox leaves in its profile when stopped by SIGTERM (as a scope stop sends it) and by SIGKILL: headless, a
# fresh profile each, about:blank, 12 s to start. A clean exit writes sessionstore.jsonlz4 and shutdown checkpoints
# into sessionCheckpoints.json; an unclean one leaves only sessionstore-backups/recovery*.jsonlz4.
# Headless only: no window, no Wayland display, so it says nothing of how a windowed Firefox handles the signal.
#
#   firefox-sigterm-probe.sh WORK_DIR
set -u
work=$1
mkdir -p "$work"
for how in TERM KILL; do
    profile=$work/p-$how
    rm -rf "$profile"; mkdir -p "$profile"
    setsid env HOME="$work" MOZ_CRASHREPORTER_DISABLE=1 firefox --headless --profile "$profile" about:blank \
        >/dev/null 2>&1 &
    sleep 12
    # The browser's own process, not the wrapper or a content process.
    main=$(ps -eo pid,args | grep -F -- "--profile $profile" | grep -v -e grep -e contentproc | awk '{print $1}' | tail -1)
    echo "== SIG$how to $(ps -o comm= -p "$main")"
    kill -"$how" "$main"
    sleep 8
    echo "sessionCheckpoints.json: $(cat "$profile/sessionCheckpoints.json" 2>/dev/null || echo none)"
    echo "sessionstore.jsonlz4: $([ -e "$profile/sessionstore.jsonlz4" ] && echo present || echo absent)"
    echo "sessionstore-backups: $(ls "$profile/sessionstore-backups" 2>/dev/null | tr '\n' ' ')"
done
echo "left running: $(ps -eo args | grep -F -- "--profile $work/p-" | grep -vc grep)"
rm -rf "$work"
