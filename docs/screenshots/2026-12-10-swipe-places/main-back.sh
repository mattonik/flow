#!/usr/bin/env bash
# Build main (the commit given) and put it back in the guest, under the screen lock; replace /etc/floe-test/flow with its tree.
set -u
W=$1; MAIN=$2
cd "$W/main"
O=(--option ssl-cert-file /etc/floe-test/host-trust.pem --option flake-registry '')
sudo -n nix flake update flow "${O[@]}" 2>&1 | tail -2
sudo -n nix build "${O[@]}" "path:$W/main#nixosConfigurations.floe-test.config.system.build.toplevel" -o "$W/result-main" 2>&1 | tail -3
main=$(readlink "$W/result-main") || exit 1
exec 9>/tmp/floe-screen.lock
flock -w 1800 9 || { echo "The screen lock is busy" >&2; exit 9; }
echo "held $(date -u +%FT%TZ); current $(readlink /run/current-system)"
sudo -n "$main/bin/switch-to-configuration" test || exit 1
sudo -n rm -rf /etc/floe-test/flow.next
sudo -n cp -r "$W/main/flow" /etc/floe-test/flow.next
sudo -n rm -rf /etc/floe-test/flow && sudo -n mv /etc/floe-test/flow.next /etc/floe-test/flow
echo "$(date -u +%FT%TZ) swipe places: main@$MAIN put back $main (switch-to-configuration test, no generation)" | sudo -n tee -a /etc/floe-test/installs.log
sleep 5
echo "now $(readlink /run/current-system); flow-shell $(systemctl --user is-active flow-shell)"
ls -d /etc/floe-test/flow* 
