#!/bin/sh
# Round 4: the copies copies.py makes from the branch's commit, each run with tests/run_focus_walk_smoke.sh in one hold
# of the screen lock, with the installed shell stopped (the smoke runs the copy's own shell.qml).
W=/home/floe/work-groupcolumns-r4-20261214
exec 9>/tmp/floe-screen.lock
flock -w 7200 9 || { echo 'no lock'; exit 1; }
echo "hold $(date -u +%FT%TZ) system $(readlink /run/current-system)"
eval "$(systemctl --user show-environment | sed -n 's/^\(WAYLAND_DISPLAY\|NIRI_SOCKET\|XDG_RUNTIME_DIR\|DBUS_SESSION_BUS_ADDRESS\|DISPLAY\)=\(.*\)/export \1="\2"/p')"
systemctl --user stop flow-shell
for run in branch:1 nocolumns:1 nocheck:1 flat:1 stack:1 width:1 spacing4:1 branch:2 branch:3; do
  d=${run%%:*}; n=${run##*:}
  echo "=== $d $n $(date -u +%T)"
  sh $W/$d/tests/run_focus_walk_smoke.sh > $W/$d-$n.log 2>&1 9>&-; echo "rc=$?"
  grep -m1 'failed' -A3 $W/$d-$n.log
done
systemctl --user start flow-shell
echo "done $(date -u +%T) flow-shell $(systemctl --user is-active flow-shell) system $(readlink /run/current-system)"
