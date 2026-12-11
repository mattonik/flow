#!/bin/sh
# Chromium in an app scope (as Flow starts the web apps), stopped as flow-logout stops it (systemctl stop: SIGTERM to
# the scope), then as Niri closes its window: what it records as its exit (profile.exit_type in Default/Preferences;
# "Crashed" brings its Restore pages? bubble at the next start).
#
#   chromium-sigterm-probe.sh WORK_DIR CHROMIUM
set -u
work=$1 chromium=$2
eval "$(systemctl --user show-environment | grep -E '^(NIRI_SOCKET|WAYLAND_DISPLAY|DBUS_SESSION_BUS_ADDRESS)=' | sed 's/^/export /')"
scope() { systemctl --user list-units --plain --no-legend --state=active,activating,deactivating "app-probe-chromium-*.scope" | awk '{print $1}'; }
ids() { niri msg -j windows | python3 -c "import json,sys; print(' '.join(str(w['id']) for w in json.load(sys.stdin) if w['app_id'].startswith('chrom')))"; }
for way in term close; do
    rm -rf "$work"; mkdir -p "$work"
    systemd-run --user --scope --quiet --collect --unit="app-probe-chromium-$way.scope" \
        "$chromium" --ozone-platform=wayland --user-data-dir="$work" --no-first-run --password-store=basic about:blank >/dev/null 2>&1 &
    sleep 25  # Chromium writes Preferences about 10 s after a change
    echo "== $way: $(echo $(ids) | wc -w) window(s)"
    case $way in
        term) systemctl --user stop "$(scope)" ;;
        close) for id in $(ids); do niri msg action close-window --id "$id"; done ;;
    esac
    for _ in $(seq 100); do [ -z "$(scope)" ] && break; sleep 0.1; done
    echo "  still running: ${scope:-$(scope)}"
    python3 -c "import json,sys; print('  exit_type:', json.load(open(sys.argv[1]))['profile'].get('exit_type'))" "$work/Default/Preferences"
done
rm -rf "$work"
