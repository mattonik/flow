#!/bin/sh
# How a windowed Firefox (on Niri, Wayland) leaves its profile when its app scope is stopped, as flow-logout did
# (systemctl stop: SIGTERM to every process in the scope), and when Niri closes its windows (niri msg action
# close-window, as the window's close button does). Each way: a fresh profile with two tabs, ended twice in a row,
# then started a third time to see what it opens. After each end: whether it shut down (the shutdown checkpoints in
# sessionCheckpoints.json, and sessionstore.jsonlz4, which only a quit writes) and how long its processes took to exit.
# "close-2" opens a second window first and closes both, one right after the other. "kill-main" sends SIGTERM to
# Firefox's main process only. A WAY ending in "-page3" sets browser.startup.page=3 (reopen the last session), as
# Figma's profile does, so the third start shows which windows a clean quit kept.
#
#   firefox-quit-probe.sh WORK_DIR [WAY...]     WAY: term, close, close-2, kill-main (default: all four)
set -u
work=$1; shift
ways=${*:-term close close-2 kill-main}
mkdir -p "$work"
eval "$(systemctl --user show-environment | grep -E '^(NIRI_SOCKET|WAYLAND_DISPLAY|DBUS_SESSION_BUS_ADDRESS)=' | sed 's/^/export /')"
# by_focus: in the order they last had focus, as flow-logout closes them (the one used last, last).
ids() { niri msg -j windows | python3 -c "import json,sys; print(' '.join(str(w['id']) for w in json.load(sys.stdin) if w['app_id']=='$1'))"; }
by_focus() {  # app id, field (id or title)
    niri msg -j windows | python3 -c "import json,sys; ws=[w for w in json.load(sys.stdin) if w['app_id']=='$1']; ws.sort(key=lambda w: ((w.get('focus_timestamp') or {}).get('secs', 0), (w.get('focus_timestamp') or {}).get('nanos', 0))); print(' '.join(str(w['id']) for w in ws) if '$2' == 'id' else [w['title'] for w in ws])"
}
titles() { niri msg -j windows | python3 -c "import json,sys; print([w['title'] for w in json.load(sys.stdin) if w['app_id']=='$1'])"; }
start() {  # app id, profile, args...
    app=$1 profile=$2; shift 2
    systemd-run --user --scope --quiet --collect --unit="app-$app-$(date +%s%N).scope" \
        env MOZ_CRASHREPORTER_DISABLE=1 firefox --name "$app" --profile "$profile" "$@" >/dev/null 2>&1 &
    for _ in $(seq 150); do [ -n "$(ids "$app")" ] && break; sleep 0.1; done
    sleep 6  # the session store's first write comes about 15 s after start, not needed here; the tabs load
}
scope() { systemctl --user list-units --plain --no-legend --state=active,activating,deactivating "app-$1-*.scope" | awk '{print $1}'; }
gone() {  # waits up to 30 s for the scope to empty; prints the seconds taken
    t0=$(date +%s%N)
    for _ in $(seq 300); do [ -z "$(scope "$1")" ] && break; sleep 0.1; done
    echo "$(( ($(date +%s%N) - t0) / 1000000 )) ms$( [ -n "$(scope "$1")" ] && echo ', STILL RUNNING')"
}
end() {  # way, app id
    case $1 in
        term) systemctl --user stop --no-block "$(scope "$2")" ;;
        kill-main) kill -TERM "$(pgrep -u "$(id -u)" -f -- "--name $2 " | head -1)" ;;
        close|close-2) echo "  closing in focus order: $(by_focus "$2" title)"
            for id in $(by_focus "$2" id); do niri msg action close-window --id "$id"; done
            t0=$(date +%s%N)
            for _ in $(seq 300); do [ -z "$(ids "$2")" ] && break; sleep 0.1; done
            echo "  windows gone after $(( ($(date +%s%N) - t0) / 1000000 )) ms" ;;
    esac
}
report() {
    echo "  sessionCheckpoints.json: $(cat "$1/sessionCheckpoints.json" 2>/dev/null || echo none)"
    echo "  sessionstore.jsonlz4: $([ -e "$1/sessionstore.jsonlz4" ] && echo present || echo absent)"
}
for want in $ways; do
    way=${want%-page3}
    app=probe-$want profile=$work/p-$want
    rm -rf "$profile"; mkdir -p "$profile"
    cat > "$profile/user.js" <<'JS'
user_pref("browser.aboutwelcome.enabled", false);
user_pref("datareporting.policy.dataSubmissionPolicyBypassNotification", true);
user_pref("browser.startup.homepage_override.mstone", "ignore");
user_pref("trailhead.firstrun.didSeeAboutWelcome", true);
JS
    [ "$want" != "$way" ] && echo 'user_pref("browser.startup.page", 3);' >> "$profile/user.js"
    echo "== $want"
    for round in 1 2; do
        start "$app" "$profile" about:robots about:mozilla
        [ "$way" = close-2 ] && { firefox --name "$app" --profile "$profile" --new-window about:license >/dev/null 2>&1; sleep 4; }
        echo " round $round: $(echo $(ids "$app") | wc -w) window(s) $(titles "$app"); ending by $way"
        end "$way" "$app"
        echo "  exited after $(gone "$app")"
        report "$profile"
    done
    start "$app" "$profile"
    sleep 3
    echo " third start: $(titles "$app")"
    systemctl --user stop "$(scope "$app")" 2>/dev/null; gone "$app" >/dev/null
done
rm -rf "$work"
