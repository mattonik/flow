#!/bin/sh
# bare-freeze.sh: one hold; the kernel's freezer test through /sys/power/state, no lid device; pm_test back to none
# in a trap. Prints how long the write took (the freezer test holds 5 s, then thaws).
exec 9>/tmp/floe-screen.lock; flock -w 1800 9 || exit 9
echo "system at hold: $(readlink /run/current-system)"
cat /sys/power/pm_test; cat /sys/power/state; cat /sys/power/mem_sleep
grep -qw freezer /sys/power/pm_test || { echo "no freezer in pm_test"; exit 1; }
trap 'echo none | sudo -n tee /sys/power/pm_test >/dev/null; echo "pm_test after: $(cat /sys/power/pm_test)"' EXIT INT TERM HUP
cursor=$(sudo -n journalctl -n 0 --show-cursor -q | sed -n 's/^-- cursor: //p')
echo freezer | sudo -n tee /sys/power/pm_test >/dev/null
t0=$(date +%s.%N); b0=$(awk '{print $1}' /proc/uptime)
echo freeze | sudo -n tee /sys/power/state >/dev/null; rc=$?
t1=$(date +%s.%N)
echo "write rc $rc, took $(awk "BEGIN{print $t1 - $t0}") s"
sudo -n journalctl --after-cursor "$cursor" -k -q --no-pager | grep -E "PM:|Freezing|Restarting|suspend" | head -20
