W=/home/floe/work-taller-slow-20261213
exec 9>/tmp/floe-screen.lock; flock -w 1800 9 || exit 9
echo "system: $(readlink /run/current-system)"
eval "$(systemctl --user show-environment | grep -E '^(NIRI_SOCKET|WAYLAND_DISPLAY|XDG_RUNTIME_DIR|DBUS_SESSION_BUS_ADDRESS)=' | sed 's/^/export /')"
PY=$(grep -o '/nix/store/[^ ]*python3-[^ ]*/bin/python3' "$(command -v flow-spaces)")
export PYTHONPATH=$(grep -o 'PYTHONPATH="[^"]*"' "$(command -v flow-spaces)" | cut -d'"' -f2) FLOW_TRIAL_LOG=1
smoke="python3 $W/niri_trial_apps_smoke.py"
for try in 1 2 3; do
  if $smoke prepare $W/run --layout stack; then
    export GIO=$(grep -o "/nix/store/[^:]*glib[^:]*-bin/bin" "$(command -v flow-spaces)")/gio; $PY -P $W/launch.py ${TRIALS:-4}; rc=$?
    $smoke put-back $W/run; exit $rc
  fi
  echo "prepare failed (try $try)"; $smoke put-back $W/run; rm -rf $W/run
done
exit 1
