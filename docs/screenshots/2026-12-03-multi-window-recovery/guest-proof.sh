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
install $W/proof.tar "proof: claude/multi-window-recovery@ece4880 with b721a8e's smoke" proof || exit 1
$smoke prepare $W/run --kate $W/kate && $smoke logout $W/run && $smoke check $W/run; r=$?
$smoke put-back $W/run || r=put-back-failed
echo "proof run: $r (expected 1, at the relogin)"
grep -q '"phase": "put back"' $W/run/record.json && rm -rf $W/run
install $W/main.tar "main@14c700c" main || exit 1
echo "system after: $(readlink /run/current-system)"
