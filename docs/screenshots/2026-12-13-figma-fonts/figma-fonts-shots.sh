#!/bin/sh
# figma-fonts-shots.sh: what figma.com's page in Figma's place meets, without automation, on the installed build (with
# services.flow.figmaFonts.enable). Figma's launcher makes a profile of its own in this folder and opens
# https://www.figma.com/login (signed out); Firefox's web console, opened with Ctrl+Shift+K, fetches from Figma's font
# helper at the URL figma.com uses, typed with wtype after console.clear() drops the page's own lines, and grim
# takes the screen.
#   1-before: the launcher without its network.lna.skip-domains line: Firefox asks first, the request waiting.
#   2-after: the installed launcher, a font added under ~/.local/share/fonts: the page gets the helper's font list.
# The guest's network inspects TLS: its trust bundle (TRUST) goes into this profile only, with NSS's certutil (CERTUTIL).
# Run in the guest's Niri session, under the screen lock.
set -u
here=$(cd "$(dirname "$0")" && pwd)
: "${TRUST:?}" "${CERTUTIL:?}"
eval "$(systemctl --user show-environment | sed -n 's/^\(WAYLAND_DISPLAY\|NIRI_SOCKET\|XDG_RUNTIME_DIR\|DBUS_SESSION_BUS_ADDRESS\|XDG_SESSION_TYPE\|XDG_CURRENT_DESKTOP\)=\(.*\)$/export \1="\2"/p')"
font=$HOME/.local/share/fonts/flow-figma-fonts-shot.ttf
shot() {  # shot NAME LAUNCHER FETCH
    profile=$here/xdg/flow/figma-firefox
    rm -rf "$here/xdg"; mkdir -p "$profile"
    "$CERTUTIL" -N --empty-password -d "sql:$profile"
    python3 -I -c 'import re,sys; [open(f"{sys.argv[2]}/c{i:03}.pem","w").write(c+"\n") for i,c in enumerate(re.findall(r"-----BEGIN CERTIFICATE-----.*?-----END CERTIFICATE-----",open(sys.argv[1]).read(),re.S))]' "$TRUST" "$here/xdg"
    for c in "$here"/xdg/c*.pem; do "$CERTUTIL" -A -n "$(basename "$c")" -t C,, -i "$c" -d "sql:$profile"; done
    touch "$profile/user.js"  # not a first start: the launcher opens only the page given
    # A session of its own, so the whole of this Firefox ends with its process group (the launcher execs Firefox).
    XDG_DATA_HOME=$here/xdg setsid "$2" https://www.figma.com/login >/dev/null 2>&1 9>&- &
    pid=$!
    sleep 15
    # This Firefox's own window (the launcher execs it): another Figma window may be open beside it.
    id=$(niri msg -j windows | python3 -I -c 'import json,sys; print(next(w["id"] for w in json.load(sys.stdin) if w["pid"]==int(sys.argv[1])))' "$pid") || exit 1
    niri msg action focus-window --id "$id"; sleep 1
    wtype -M ctrl -M shift k -m shift -m ctrl; sleep 6
    wtype "$3"; sleep 1; wtype -k Return; sleep 8
    grim "$here/$1.png"
    # The next shot's launcher would hand its page to this Firefox if it still ran on the same profile.
    kill -- "-$pid"
    for _ in $(seq 60); do kill -0 -- "-$pid" 2>/dev/null || break; sleep 0.5; done
    kill -9 -- "-$pid" 2>/dev/null
    while kill -0 -- "-$pid" 2>/dev/null; do sleep 0.5; done
    rm -rf "$here/xdg"
}
sed "s/'user_pref(\"network.lna.skip-domains\", \"www.figma.com\");' //" "$(command -v flow-figma)" > "$here/flow-figma-no-skip"
chmod +x "$here/flow-figma-no-skip"
# The same request in both, as figma.com's page would make it to the helper's URL; the second clears the console once
# the answer is in, so only its result shows.
fetch() {
    printf '%s' 'console.clear(); fetch("http://127.0.0.1:44950/figma/font-files").then(r => r.json()).then(d => { '"$1"' const f = Object.keys(d.fontFiles); console.log(f.length + " font files, " + f.reduce((n, k) => n + d.fontFiles[k].length, 0) + " fonts"); const mine = f.find(k => k.includes("/.local/share/fonts/")); console.log(mine, JSON.stringify((d.fontFiles[mine] || []).map(x => x.family + " " + x.style))); }, e => console.log("failed:", e))'
}
shot 1-before-firefox-asks "$here/flow-figma-no-skip" "$(fetch '')"
mkdir -p "$(dirname "$font")"
cp "$(dirname "$(readlink -f "$(command -v firefox)")")/../lib/firefox/fonts/TwemojiMozilla.ttf" "$font"
shot 2-after-figma-gets-the-fonts "$(command -v flow-figma)" "$(fetch 'console.clear();')"
rm -f "$font" "$here/flow-figma-no-skip"
