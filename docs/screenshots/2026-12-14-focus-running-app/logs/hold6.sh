#!/bin/sh
# focus-running-app on the merged commit (main bbf3e44 in): install the branch, run the search smoke, the real apps and
# the shortcuts sheet's check, then install main's build, all in one hold.
set -u
W=/home/floe/work-focusapp-20261215
MAIN=$(readlink "$W/result-main")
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
install "$NEW" "branch focus-running-app@bd1af9e"
trap 'install "$MAIN" "main@bbf3e44"; echo "$(now) current $(readlink /run/current-system)"; echo "$(now) windows after: $(niri msg -j windows | python3 -c "import json,sys; print([(w[\"app_id\"], w[\"title\"]) for w in json.load(sys.stdin)])")"; echo "$(now) done"' EXIT
cd "$W/flow"
py=$(sed -n 's/^export PYTHONPATH="\(.*\)"$/\1/p' "$(readlink -f "$(command -v flow-search)")")
grep -q "def focus_app" "$py/search.py" && echo "installed flow-search has focus_app" || { echo "the branch is NOT installed"; exit 1; }
grep -q "Shift+Enter for a new window" /etc/flow/shortcuts.json 2>/dev/null || grep -rq "Shift+Enter for a new window" "$(dirname "$(readlink -f /etc/flow/shell.qml)")/shortcuts.json" && echo "installed sheet has the new Search line" || echo "WARNING: installed sheet line not found"
mkdir -p "$W/shots" "$W/sheet"
for run in 1 2; do
  timeout 900 python3 tests/niri_search_installed_smoke.py $( [ $run = 1 ] && echo --shots "$W/shots" ) > "$W/h6-smoke$run.log" 2>&1
  echo "$(now) smoke run $run rc=$?"
done
timeout 600 python3 tests/niri_search_installed_smoke.py --only real-apps --shots "$W/shots" > "$W/h6-real.log" 2>&1
echo "$(now) real-apps rc=$?"
timeout 600 python3 tests/shortcuts_sheet_shots.py "$W/sheet" > "$W/h6-sheet.log" 2>&1
echo "$(now) shortcuts sheet rc=$?"
