#!/bin/sh
W=/home/floe/work-switcherkeys-20261214
exec 9>/tmp/floe-screen.lock
flock -w 7200 9 || { echo 'no lock'; exit 1; }
echo "hold $(date -u +%FT%TZ) system $(readlink /run/current-system)"
eval "$(systemctl --user show-environment | sed -n 's/^\(WAYLAND_DISPLAY\|NIRI_SOCKET\|XDG_RUNTIME_DIR\|DBUS_SESSION_BUS_ADDRESS\|DISPLAY\)=\(.*\)/export \1="\2"/p')"
systemctl --user stop flow-shell
for d in branch no-scopekeys no-restore no-panel no-desksettings no-overview; do
  echo "=== $d $(date -u +%T)"
  sh $W/$d/tests/run_focus_walk_smoke.sh > $W/$d.log 2>&1 9>&-; echo "rc=$?"
  tail -15 $W/$d.log
done
systemctl --user start flow-shell
echo "done $(date -u +%T)"
