#!/bin/sh
W=/home/floe/work-switcherkeys-20261214
exec 9>/tmp/floe-screen.lock
flock -w 7200 9 || { echo 'no lock'; exit 1; }
echo "hold $(date -u +%FT%TZ) system $(readlink /run/current-system)"
eval "$(systemctl --user show-environment | sed -n 's/^\(WAYLAND_DISPLAY\|NIRI_SOCKET\|XDG_RUNTIME_DIR\|DBUS_SESSION_BUS_ADDRESS\|DISPLAY\)=\(.*\)/export \1="\2"/p')"
systemctl --user stop flow-shell
for run in branch:1 no-reveal:1 branch:2 no-reveal:2 branch:3; do
  d=${run%%:*}; n=${run##*:}
  [ $d = branch ] && [ $n != 1 ] && rm -rf $W/shots && mkdir $W/shots
  echo "=== $d $n $(date -u +%T)"
  sh $W/$d/tests/run_focus_walk_smoke.sh > $W/$d-$n.log 2>&1 9>&-; echo "rc=$?"
  grep -m1 'Focus walk test failed' -A3 $W/$d-$n.log
done
systemctl --user start flow-shell
echo "done $(date -u +%T)"
