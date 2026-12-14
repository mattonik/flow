#!/bin/sh
# Round 3: copies of 3e15e32, each neutralised copy changing one line of session/shell.qml (r3mut.py).
W=/home/floe/work-switcherkeys-20261214/r3
exec 9>/tmp/floe-screen.lock
flock -w 7200 9 || { echo 'no lock'; exit 1; }
echo "hold $(date -u +%FT%TZ) system $(readlink /run/current-system)"
eval "$(systemctl --user show-environment | sed -n 's/^\(WAYLAND_DISPLAY\|NIRI_SOCKET\|XDG_RUNTIME_DIR\|DBUS_SESSION_BUS_ADDRESS\|DISPLAY\)=\(.*\)/export \1="\2"/p')"
systemctl --user stop flow-shell
for run in branch:1 no-renamekeys:1 no-downfromcard:1 no-walkkey:1 no-cardarrows:1 no-scopekeys:1 no-restore:1 branch:2 no-desk:1 no-island:1 no-desksettings:1 no-panel:1 no-overview:1 branch:3; do
  d=${run%%:*}; n=${run##*:}
  [ $d = branch ] && rm -rf $W/shots && mkdir $W/shots
  echo "=== $d $n $(date -u +%T)"
  sh $W/$d/tests/run_focus_walk_smoke.sh > $W/$d-$n.log 2>&1 9>&-; echo "rc=$?"
  grep -m1 'Focus walk test failed' -A3 $W/$d-$n.log
done
systemctl --user start flow-shell
echo "done $(date -u +%T)"
