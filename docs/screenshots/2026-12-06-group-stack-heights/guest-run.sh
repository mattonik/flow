#!/bin/sh
# One hold of the screen lock: the smoke's guest mutants, then the switcher's screenshots and its mutant with a
# development shell (the installed shell stopped and started again).
set -u
W=/home/floe/work-stack-heights-20261206
export XDG_RUNTIME_DIR=/run/user/1000 WAYLAND_DISPLAY=wayland-1 DBUS_SESSION_BUS_ADDRESS=unix:path=/run/user/1000/bus
export NIRI_SOCKET=$(ls /run/user/1000/niri.wayland-1.*.sock)
exec 9>/tmp/floe-screen.lock
flock -w 1800 9 || { echo lock busy; exit 1; }
echo "hold start $(date -u +%FT%TZ) $(readlink /run/current-system)"
cd $W/branch
echo "== smoke"; python3 -B tests/niri_group_stack_heights_smoke.py >/dev/null; echo "exit $?"
echo "== guest mutants"
python3 -B tests/stack_heights_guest_mutants.py $W/branch $W/mut no-unfix no-commit-wait direct-shares tabs-not-seen not-saved layout-no-heights add-keeps-niri no-projection
systemctl --user stop flow-shell
trap 'systemctl --user start flow-shell; echo "installed shell: $(systemctl --user is-active flow-shell)"; echo "hold end $(date -u +%FT%TZ)"' EXIT
rm -rf $W/shots
echo "== dark"; python3 -B tests/niri_group_stack_heights_smoke.py --shots $W/shots; echo "exit $?"
echo "== light"; python3 -B tests/niri_group_stack_heights_smoke.py --shots $W/shots --light; echo "exit $?"
echo "== switcher mutant"
python3 -B tests/stack_heights_guest_mutants.py $W/branch $W/mut switcher-widths-only
ls -la $W/shots
