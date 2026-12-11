#!/bin/bash
# What Figma's profile prefs (modules/flow.nix, flow-figma; ADR-0022) buy: a Firefox of its own name and profile per
# variant, closed by closing its window (a clean quit) or by SIGTERM to its main process, started again without a URL,
# and the window title read. Run in the guest, holding /tmp/floe-screen.lock, with the Niri session up. The
# variants: shipped (page 3, welcome off), page1 (browser.startup.page 1), nowelcome (the welcome prefs left out).
set -u
eval "$(systemctl --user show-environment | grep -E '^(WAYLAND_DISPLAY|NIRI_SOCKET|XDG_RUNTIME_DIR|DBUS_SESSION_BUS_ADDRESS)=' | sed 's/^/export /')"
FF=$(grep -o '/nix/store/[^ ]*/bin/firefox' "$(command -v flow-figma)")
W=~/work-trial-apps-20261210/ffprobe; rm -rf "$W"; mkdir -p "$W"
title() { niri msg -j windows | python3 -c "import json,sys; print([w['title'] for w in json.load(sys.stdin) if w['app_id']=='$1'])"; }
wid() { niri msg -j windows | python3 -c "import json,sys; print(next((w['id'] for w in json.load(sys.stdin) if w['app_id']=='$1'),''))"; }
waitwin() { for _ in $(seq 60); do [ -n "$(wid $1)" ] && return 0; sleep 0.5; done; return 1; }
gone() { for _ in $(seq 100); do pgrep -f -- "--name $1 " >/dev/null || return 0; sleep 0.2; done; return 1; }
for variant in shipped page1 nowelcome; do
  for ending in close term; do
    id=probe-$variant-$ending; p=$W/$id; mkdir -p $p
    {
      [ $variant = page1 ] && echo 'user_pref("browser.startup.page", 1);' || echo 'user_pref("browser.startup.page", 3);'
      if [ $variant != nowelcome ]; then
        echo 'user_pref("browser.aboutwelcome.enabled", false);'
        echo 'user_pref("trailhead.firstrun.didSeeAboutWelcome", true);'
      fi
      echo 'user_pref("browser.startup.homepage_override.mstone", "ignore");'
      echo 'user_pref("browser.shell.checkDefaultBrowser", false);'
    } > $p/user.js
    setsid $FF --name $id --profile $p https://www.figma.com/ >/dev/null 2>&1 < /dev/null &
    waitwin $id; sleep 8; t1=$(title $id)
    if [ $ending = close ]; then niri msg action close-window --id "$(wid $id)"; else kill -TERM "$(pgrep -f -- "--name $id " | head -1)"; fi
    gone $id || echo "still running"
    setsid $FF --name $id --profile $p >/dev/null 2>&1 < /dev/null &
    waitwin $id; sleep 8; t2=$(title $id)
    echo "$variant $ending: first $t1 | after restart $t2"
    niri msg action close-window --id "$(wid $id)"; gone $id
  done
done
rm -rf "$W"
