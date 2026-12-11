#!/bin/sh
# Whether a windowed Firefox with its default settings (browser.startup.page=1) gets its tabs back after it is ended
# as flow-logout ended it before (term: the app scope's stop, SIGTERM) and as it does now (close: Niri closes its
# window). A fresh profile opens two tabs (about:robots chosen, about:mozilla), is ended, and is started without
# them twice, ended the same way each time: the window's title shows what came back ("Gort! ..." is the tabs).
#
#   firefox-tabs-probe.sh WORK_DIR
set -u
work=$1
mkdir -p "$work"
eval "$(systemctl --user show-environment | grep -E '^(NIRI_SOCKET|WAYLAND_DISPLAY|DBUS_SESSION_BUS_ADDRESS)=' | sed 's/^/export /')"
ids() { niri msg -j windows | python3 -c "import json,sys; print(' '.join(str(w['id']) for w in json.load(sys.stdin) if w['app_id']=='$1'))"; }
titles() { niri msg -j windows | python3 -c "import json,sys; print([w['title'] for w in json.load(sys.stdin) if w['app_id']=='$1'])"; }
scope() { systemctl --user list-units --plain --no-legend --state=active,activating,deactivating "app-$1-*.scope" | awk '{print $1}'; }
start() {
    app=$1 profile=$2; shift 2
    systemd-run --user --scope --quiet --collect --unit="app-$app-$(date +%s%N).scope" \
        env MOZ_CRASHREPORTER_DISABLE=1 firefox --name "$app" --profile "$profile" "$@" >/dev/null 2>&1 &
    for _ in $(seq 150); do [ -n "$(ids "$app")" ] && break; sleep 0.1; done
    sleep 20  # Firefox writes its session (recovery.jsonlz4) about 15 s after it starts
}
end() {
    case $1 in
        term) systemctl --user stop --no-block "$(scope "$2")" ;;
        close) for id in $(ids "$2"); do niri msg action close-window --id "$id"; done ;;
    esac
    for _ in $(seq 300); do [ -z "$(scope "$2")" ] && break; sleep 0.1; done
}
for way in term close; do
    app=tabs-$way profile=$work/p-$way
    rm -rf "$profile"; mkdir -p "$profile"
    printf '%s\n' 'user_pref("browser.aboutwelcome.enabled", false);' \
        'user_pref("browser.startup.homepage_override.mstone", "ignore");' \
        'user_pref("datareporting.policy.dataSubmissionPolicyBypassNotification", true);' > "$profile/user.js"
    echo "== $way"
    start "$app" "$profile" about:robots about:mozilla
    echo " opened: $(titles "$app")"
    end "$way" "$app"
    for n in 1 2; do
        start "$app" "$profile"
        echo " start $n after it: $(titles "$app")"
        end "$way" "$app"
    done
done
rm -rf "$work"
