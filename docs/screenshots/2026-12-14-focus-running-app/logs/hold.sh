#!/bin/sh
# focus-running-app: install the branch, run its guest checks and mutants, put main back, all in one hold.
set -u
W=/home/floe/work-focusapp-20261214
MAIN=/nix/store/xilrss6djpim0qhzr538qp2vxl71z67j-nixos-system-floe-test-26.11.20261107.f4a03c0
NEW=$(readlink "$W/result")
cd "$W/flow"; export F008_EDITOR=$W/mousepad/bin/mousepad
eval "$(systemctl --user show-environment | grep -E '^(NIRI_SOCKET|WAYLAND_DISPLAY|XDG_RUNTIME_DIR|PATH)=' | sed 's/^/export /')"
exec 9>/tmp/floe-screen.lock
flock -w 2400 9 || { echo "no lock"; exit 9; }
now() { date -u +%FT%TZ; }
echo "$(now) lock taken; current $(readlink /run/current-system)"
install() {  # install SYSTEM LABEL
  sudo -n "$1/bin/switch-to-configuration" test > "$W/switch.log" 2>&1; rc=$?
  echo "$(now) focus-running-app: $2 running $1 (switch-to-configuration test rc $rc, boot default unchanged)" | sudo -n tee -a /etc/floe-test/installs.log
  for _ in $(seq 30); do systemctl --user is-active --quiet flow-shell && break; sleep 1; done
  sleep 6
}
install "$NEW" "branch focus-running-app@${COMMIT:-?}"
trap 'install "$MAIN" "main@f9cb103"; echo "$(now) done"' EXIT
py=$(sed -n 's/^export PYTHONPATH="\(.*\)"$/\1/p' "$(readlink -f "$(command -v flow-search)")")
grep -q "def focus_app" "$py/search.py" && echo "installed flow-search has focus_app ($py)" || { echo "the branch is NOT installed"; exit 1; }
echo "windows: $(niri msg -j windows | python3 -c 'import json,sys; print([w["app_id"] for w in json.load(sys.stdin)])')"
mkdir -p "$W/shots"
SHOTS1=x
for run in 1 2 3; do
  timeout 900 python3 tests/niri_search_installed_smoke.py ${SHOTS1:+--shots "$W/shots"} > "$W/smoke$run.log" 2>&1
  echo "$(now) smoke run $run rc=$?"; SHOTS1=
done

timeout 900 python3 tests/niri_search_installed_smoke.py --only real-apps --shots "$W/shots" > "$W/real.log" 2>&1
echo "$(now) real-apps rc=$?"
grep -v '^exec 9>/tmp/floe-screen.lock$' tests/run_search_installed_mutants.sh | grep -v '^flock -w 1800 9 || exit 9$' > "$W/mutants.sh"
timeout 3000 sh "$W/mutants.sh" > "$W/mutants.log" 2>&1
echo "$(now) mutants rc=$?"
