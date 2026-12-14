#!/bin/sh
# Round 3: nocheck = readingGroup removed from memberColumn and the smoke's check_columns() call removed, so the walk
# itself meets the Group; flat = the branch's shell, its smoke reading only the outermost reading group (the card).
W=/home/floe/work-groupcolumns-20261214/r3
exec 9>/tmp/floe-screen.lock
flock -w 7200 9 || { echo 'no lock'; exit 1; }
echo "hold $(date -u +%FT%TZ) system $(readlink /run/current-system)"
eval "$(systemctl --user show-environment | sed -n 's/^\(WAYLAND_DISPLAY\|NIRI_SOCKET\|XDG_RUNTIME_DIR\|DBUS_SESSION_BUS_ADDRESS\|DISPLAY\)=\(.*\)/export \1="\2"/p')"
systemctl --user stop flow-shell
for run in nocheck:1 flat:1; do
  d=${run%%:*}; n=${run##*:}
  echo "=== $d $n $(date -u +%T)"
  sh $W/$d/tests/run_focus_walk_smoke.sh > $W/$d-$n.log 2>&1 9>&-; echo "rc=$?"
  grep -m1 'failed' -A3 $W/$d-$n.log
done
systemctl --user start flow-shell
echo "done $(date -u +%T) flow-shell $(systemctl --user is-active flow-shell)"
