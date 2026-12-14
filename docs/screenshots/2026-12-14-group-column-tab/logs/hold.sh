#!/bin/sh
# Copies of the branch (its smoke keeps the Group walk's screenshots), and the branch with memberColumn's readingGroup
# removed, and the branch with the old 4 px between the columns (for its screenshots), each run with tests/run_focus_walk_smoke.sh in one hold of the screen lock.
W=/home/floe/work-groupcolumns-20261214/r2
exec 9>/tmp/floe-screen.lock
flock -w 7200 9 || { echo 'no lock'; exit 1; }
echo "hold $(date -u +%FT%TZ) system $(readlink /run/current-system)"
eval "$(systemctl --user show-environment | sed -n 's/^\(WAYLAND_DISPLAY\|NIRI_SOCKET\|XDG_RUNTIME_DIR\|DBUS_SESSION_BUS_ADDRESS\|DISPLAY\)=\(.*\)/export \1="\2"/p')"
systemctl --user stop flow-shell
rm -rf $W/shots-spacing4; mkdir $W/shots-spacing4
for run in branch:1 nocolumns:1 spacing4:1 branch:2 nocolumns:2 branch:3; do
  d=${run%%:*}; n=${run##*:}
  [ $d = branch ] && rm -rf $W/shots && mkdir $W/shots
  echo "=== $d $n $(date -u +%T)"
  sh $W/$d/tests/run_focus_walk_smoke.sh > $W/$d-$n.log 2>&1 9>&-; echo "rc=$?"
  grep -m1 'failed' -A3 $W/$d-$n.log
  [ $d = branch ] && cp -r $W/shots $W/shots-$n
done
systemctl --user start flow-shell
echo "done $(date -u +%T) flow-shell $(systemctl --user is-active flow-shell)"
