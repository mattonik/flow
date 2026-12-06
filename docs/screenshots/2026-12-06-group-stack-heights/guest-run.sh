#!/bin/sh
# One hold of the screen lock: the stack heights smoke, its guest mutants, the switcher's screenshots (also with a
# simulated band) and the band's and switcher's mutants with a development shell (the installed shell stopped and
# started again), then the earlier Group smokes.
set -u
W=/home/floe/work-stack-heights-20261206
export XDG_RUNTIME_DIR=/run/user/1000 WAYLAND_DISPLAY=wayland-1 DBUS_SESSION_BUS_ADDRESS=unix:path=/run/user/1000/bus
export NIRI_SOCKET=$(ls /run/user/1000/niri.wayland-1.*.sock)
exec 9>/tmp/floe-screen.lock
flock -w 1800 9 || { echo lock busy; exit 1; }
echo "hold start $(date -u +%FT%TZ) $(readlink /run/current-system)"
cd $W/branch
echo "== smoke"; python3 -B tests/niri_group_stack_heights_smoke.py | tail -12; echo "exit $?"
echo "== guest mutants"
python3 -B tests/stack_heights_guest_mutants.py $W/branch $W/mut no-unfix no-commit-wait direct-shares tabs-not-seen not-saved layout-no-heights add-keeps-niri no-projection
systemctl --user stop flow-shell
trap 'rm -f /run/user/1000/flow-bands.json; systemctl --user start flow-shell; echo "installed shell: $(systemctl --user is-active flow-shell)"; echo "hold end $(date -u +%FT%TZ)"' EXIT
rm -rf $W/shots
for args in "" "--light" "--band" "--band --light"; do
  echo "== shots $args"; python3 -B tests/niri_group_stack_heights_smoke.py --shots $W/shots $args | tail -14; echo "exit $?"
done
echo "== development shell mutants"
python3 -B tests/stack_heights_guest_mutants.py $W/branch $W/mut switcher-widths-only no-band
mkdir -p $W/bin
printf '#!/bin/sh\nexec python3 -B %s/branch/session/spaces.py "$@"\n' $W > $W/bin/flow-spaces; chmod +x $W/bin/flow-spaces
export PATH=$W/bin:$PATH
for t in niri_group_resize_smoke niri_larger_group_smoke; do
  echo "== $t"; python3 -B tests/$t.py 2>&1 | tail -3
done
echo on | sudo -n tee /sys/class/drm/card1-Virtual-2/status >/dev/null; sudo -n udevadm trigger --action=change /sys/class/drm/card1; sleep 3
niri msg action focus-monitor Virtual-1 2>/dev/null
echo "== niri_move_reflow_smoke (Virtual-2 on)"; python3 -B tests/niri_move_reflow_smoke.py 2>&1 | tail -3
echo off | sudo -n tee /sys/class/drm/card1-Virtual-2/status >/dev/null; sudo -n udevadm trigger --action=change /sys/class/drm/card1; sleep 2
ls -la $W/shots
