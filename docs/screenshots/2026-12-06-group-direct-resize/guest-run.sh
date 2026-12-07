#!/bin/sh
# One hold of /tmp/floe-screen.lock (taken by the caller): the direct resize smoke on main's build (checkout mode),
# its screenshots, the stack heights and group resize smokes, then this branch's build installed with
# switch-to-configuration test (no generation), the smoke on it (--installed), and main's build put back.
set -u
W=/home/floe/work-direct-resize-20261206
MAIN=/nix/store/lr8kz4q8y60m3hqbwky7g06z5x2ww0wq-nixos-system-floe-test-26.11.20261107.f4a03c0
SHA=$(cat $W/flow/.commit)
export XDG_RUNTIME_DIR=/run/user/$(id -u) WAYLAND_DISPLAY=wayland-1
export NIRI_SOCKET=$(ls /run/user/$(id -u)/niri.wayland-1.*.sock)
stamp() { date -u +%FT%TZ; }
echo "== $(stamp) current system $(readlink /run/current-system)"
[ "$(readlink /run/current-system)" = "$MAIN" ] || { echo "not main's build lr8kz4q8: stopping"; exit 1; }
cd $W/flow
echo "== $(stamp) direct resize smoke, development shell, branch $SHA"
python3 -B tests/niri_group_direct_resize_smoke.py; echo "exit $?"
echo "== $(stamp) guest mutants"
rm -rf $W/mut; mkdir -p $W/mut
python3 -B tests/direct_resize_guest_mutants.py $W/flow $W/mut; echo "exit $?"
rm -rf $W/mut
rm -rf $W/shots; mkdir -p $W/shots
echo "== $(stamp) screenshots, dark"
python3 -B tests/niri_group_direct_resize_smoke.py --shots $W/shots; echo "exit $?"
echo "== $(stamp) screenshots, light"
python3 -B tests/niri_group_direct_resize_smoke.py --shots $W/shots --light; echo "exit $?"
echo "== $(stamp) stack heights smoke"
python3 -B tests/niri_group_stack_heights_smoke.py 2>&1 | tail -4; echo "exit $?"
echo "== $(stamp) group resize smoke"
python3 -B tests/niri_group_resize_smoke.py 2>&1 | tail -4; echo "exit $?"
echo "== $(stamp) build of branch $SHA"
OUT=$(sudo -n nix build --no-link --print-out-paths "path:/etc/floe-test#nixosConfigurations.floe-test.config.system.build.toplevel" \
      --override-input flow "path:$W/flow" --option ssl-cert-file /etc/floe-test/host-trust.pem 2>$W/build.log) || { tail -20 $W/build.log; echo "build failed"; exit 1; }
echo "built $OUT"
sudo -n "$OUT/bin/switch-to-configuration" test >$W/switch-branch.log 2>&1; echo "switch exit $?"
echo "$(stamp) direct resize: claude/group-direct-resize@$SHA installed $OUT (switch-to-configuration test, no generation)" | sudo -n tee -a /etc/floe-test/installs.log
echo "== $(stamp) current system $(readlink /run/current-system)"
for i in $(seq 1 30); do systemctl --user is-active -q flow-shell && break; sleep 1; done
sleep 3
echo "niri binds: $(grep -c 'call" "desk" "resize"' /etc/niri/config.kdl)"
echo "== $(stamp) direct resize smoke, installed"
python3 -B tests/niri_group_direct_resize_smoke.py --installed; echo "exit $?"
echo "== $(stamp) main's build put back"
sudo -n "$MAIN/bin/switch-to-configuration" test >$W/switch-main.log 2>&1; echo "switch exit $?"
echo "$(stamp) direct resize: main's build put back, $MAIN (switch-to-configuration test)" | sudo -n tee -a /etc/floe-test/installs.log
for i in $(seq 1 30); do systemctl --user is-active -q flow-shell && break; sleep 1; done
echo "== $(stamp) current system $(readlink /run/current-system); flow-shell $(systemctl --user is-active flow-shell)"
