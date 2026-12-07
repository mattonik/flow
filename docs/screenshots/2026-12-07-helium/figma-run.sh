#!/usr/bin/env bash
# Helium with software WebGL and no keyring prompt: Figma Community and figma.com's sign-in page, then memory.
set -u
W=$HOME/work-helium-20261207
eval "$(systemctl --user show-environment | grep -E '^(WAYLAND_DISPLAY|NIRI_SOCKET|XDG_RUNTIME_DIR|DISPLAY)=' | sed 's/^/export /')"
exec 9>/tmp/floe-screen.lock
flock -w 3600 9 || { echo "screen lock not free"; exit 1; }
echo "hold start $(date -u +%FT%TZ) $(readlink /run/current-system)"
systemctl --user reset-failed browser-smoke 2>/dev/null
rm -rf $W/profile-h5
systemd-run --user --unit=browser-smoke --slice=app.slice --setenv=HOME=$W/home $W/helium-result/bin/helium \
  --user-data-dir=$W/profile-h5 --no-first-run --no-default-browser-check --password-store=basic \
  --enable-unsafe-swiftshader --remote-debugging-port=9222 https://www.figma.com/community >/dev/null
sleep 45
curl -sf localhost:9222/json/list | jq -r '.[] | select(.type=="page") | "\(.title) | \(.url)"'
grim $W/shots/helium-figma-community.png
cg=/sys/fs/cgroup$(systemctl --user show browser-smoke -p ControlGroup --value)
echo "community: memory.current $(( $(cat $cg/memory.current) / 1048576 )) MiB, anon $(( $(awk '$1=="anon"{print $2}' $cg/memory.stat) / 1048576 )) MiB, processes $(wc -l < $cg/cgroup.procs)"
curl -sf -X PUT "localhost:9222/json/new?https://www.figma.com/files" >/dev/null; sleep 30
curl -sf localhost:9222/json/list | jq -r '.[] | select(.type=="page") | "\(.title) | \(.url)"'
grim $W/shots/helium-figma-files.png
echo "two figma tabs: memory.current $(( $(cat $cg/memory.current) / 1048576 )) MiB, anon $(( $(awk '$1=="anon"{print $2}' $cg/memory.stat) / 1048576 )) MiB, processes $(wc -l < $cg/cgroup.procs)"
systemctl --user stop browser-smoke; sleep 2; systemctl --user is-active browser-smoke
echo "hold end $(date -u +%FT%TZ) $(readlink /run/current-system)"
