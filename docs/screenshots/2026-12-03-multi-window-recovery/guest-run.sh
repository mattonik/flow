#!/bin/sh
# One hold of the screen lock: install the branch, run the multi-window smoke, put back, install main, show the
# smoke's prepare fails on main, put back, leave main installed.
set -u
W=/home/floe/work-multiwindow-20261203
exec 9>/tmp/floe-screen.lock; flock -w 1800 9 || { echo "lock busy"; exit 9; }
install() { # tree-tar label
  echo "system before $2: $(readlink /run/current-system)"
  sudo -n rm -rf /etc/floe-test/flow.next && sudo -n mkdir /etc/floe-test/flow.next && sudo -n tar -x -C /etc/floe-test/flow.next -f $1 || return 1
  sudo -n rm -rf /etc/floe-test/flow && sudo -n mv /etc/floe-test/flow.next /etc/floe-test/flow || return 1
  (cd /etc/floe-test && sudo -n nixos-rebuild switch --flake .#floe-test --option ssl-cert-file /etc/floe-test/host-trust.pem > $W/switch-$3.log 2>&1) || { tail -5 $W/switch-$3.log; return 1; }
  sys=$(readlink /run/current-system)
  echo "$(date -u +%FT%TZ) multi-window recovery smoke: $2 installed $sys $3" | sudo -n tee -a /etc/floe-test/installs.log
  sleep 5; systemctl --user is-active flow-shell
}
smoke="python3 $W/tests/niri_multi_window_recovery_smoke.py"
install $W/branch.tar "claude/multi-window-recovery@e4fbed6" branch || exit 1
# Which code is installed: the tar's commit, and markers only the final code has, in the active system's closure.
echo "tar commit: $(cat $W/branch.commit)"
for marker in "its pin is not restored to its saved window" "id: recoveryLoginNotesText"; do
  echo "marker '$marker': $(grep -rlF "$marker" $(nix-store -qR /run/current-system | grep -E -- '-flow-(session-python|shell)$') 2>/dev/null | tr '\n' ' ')"
done
$smoke prepare $W/run --kate $W/kate && $smoke logout $W/run && $smoke check $W/run; r=$?
$smoke put-back $W/run || r=1
echo "branch run: $r"
mkdir -p $W/shots; cp $W/run/*.png $W/shots/ 2>/dev/null
# The background smoke, changed on this branch: a development shell from the branch's tree, installed shell stopped.
rm -rf $W/tree && mkdir $W/tree && tar -x -C $W/tree -f $W/branch.tar
sock=$(ls -t /run/user/1000/niri.wayland-1.*.sock | head -1)
systemctl --user stop flow-shell
(cd $W/tree && NIRI_SOCKET=$sock WAYLAND_DISPLAY=wayland-1 XDG_RUNTIME_DIR=/run/user/1000 DBUS_SESSION_BUS_ADDRESS=unix:path=/run/user/1000/bus FLOW_SHELL=$W/tree/session/shell.qml python3 tests/niri_background_smoke.py) > $W/background.log 2>&1; b=$?
systemctl --user start flow-shell; sleep 3; systemctl --user is-active flow-shell
echo "background smoke: $b"; grep -c '"ok": true' $W/background.log; grep '"ok": false' $W/background.log; tail -2 $W/background.log
rm -rf $W/tree
grep -q '"phase": "put back"' $W/run/record.json && rm -rf $W/run
install $W/main.tar "main@14c700c" main || exit 1
$smoke prepare $W/run-main --kate $W/kate; m=$?
$smoke put-back $W/run-main || m=put-back-failed
echo "main prepare: $m (expected 1)"
grep -q '"phase": "put back"' $W/run-main/record.json && rm -rf $W/run-main
echo "system after: $(readlink /run/current-system)"
