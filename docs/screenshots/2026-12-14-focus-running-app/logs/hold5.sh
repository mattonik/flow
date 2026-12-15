#!/bin/sh
set -u
W=/home/floe/work-focusapp-20261214
MAIN=/nix/store/xilrss6djpim0qhzr538qp2vxl71z67j-nixos-system-floe-test-26.11.20261107.f4a03c0
NEW=$(readlink "$W/result")
export F008_EDITOR=$W/mousepad/bin/mousepad
eval "$(systemctl --user show-environment | grep -E '^(NIRI_SOCKET|WAYLAND_DISPLAY|XDG_RUNTIME_DIR|PATH)=' | sed 's/^/export /')"
exec 9>/tmp/floe-screen.lock
flock -w 2400 9 || { echo "no lock"; exit 9; }
now() { date -u +%FT%TZ; }
install() {
  sudo -n "$1/bin/switch-to-configuration" test > "$W/switch.log" 2>&1; rc=$?
  echo "$(now) focus-running-app: $2 running $1 (switch-to-configuration test rc $rc, boot default unchanged)" | sudo -n tee -a /etc/floe-test/installs.log
  for _ in $(seq 30); do systemctl --user is-active --quiet flow-shell && break; sleep 1; done
  sleep 6
}
echo "$(now) lock; current $(readlink /run/current-system)"
install "$NEW" "branch focus-running-app@e32fa9e"
trap 'install "$MAIN" "main@f9cb103"; echo "$(now) windows after: $(niri msg -j windows | python3 -c "import json,sys; print([(w[\"app_id\"], w[\"title\"]) for w in json.load(sys.stdin)])")"; echo "$(now) done"' EXIT
cd "$W/flow"
for i in 1 2; do
  timeout 600 python3 tests/niri_search_installed_smoke.py --only apps --only click --only focus-open --only real-apps > "$W/h5-control$i.log" 2>&1
  echo "$(now) control $i (apps, click, focus-open, real-apps) rc=$?"
done
grep -v '^exec 9>/tmp/floe-screen.lock$' tests/run_search_installed_mutants.sh | grep -v '^flock -w 1800 9 || exit 9$' > "$W/mutants.sh"
for c in apps click focus-open real-apps; do
  ONLY=$c timeout 1800 sh "$W/mutants.sh" > "$W/h5-mutants-$c.log" 2>&1; echo "$(now) mutants $c rc=$?"
done
