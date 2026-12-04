#!/usr/bin/env bash
# Runs inside the 1 GB clone (port 41223 only), after a fresh boot of main 51b3c16's build (generation 196):
# 512 MiB of zstd zram turned on by hand, then the same stages.sh as the first runs, then the windows closed so the
# next boot starts with an empty saved session.
set -u
W=/home/floe/work-1gb-measure-20261203; tag=$1
cd $W || exit 2
export $(systemctl --user show-environment | grep -E '^(NIRI_SOCKET|WAYLAND_DISPLAY|XDG_RUNTIME_DIR)=')
sys=$(readlink /run/current-system); echo "system $sys"
case $sys in *xx4dz8sr*) ;; *) echo "not main 51b3c16's build"; exit 3;; esac
[ -z "$(swapon --noheadings)" ] || { echo "swap already on"; swapon --show; exit 4; }
[ "$(niri msg windows | grep -c '^Window')" -eq 0 ] || { echo "windows open at login"; niri msg windows | grep 'App ID'; exit 5; }
# about 80 s after the session started
up=$(cut -d. -f1 /proc/uptime); start=$(systemctl --user show -p ActiveEnterTimestampMonotonic --value niri.service)
login=$(( start / 1000000 )); wait=$(( login + 80 - up )); [ $wait -gt 0 ] && sleep $wait
sudo -n modprobe zram num_devices=1 || exit 6
dev=$(sudo -n zramctl --find --algorithm zstd --size 512M) || exit 7
sudo -n mkswap $dev >/dev/null && sudo -n swapon $dev || exit 8
echo "zram $dev on at uptime $(cut -d' ' -f1 /proc/uptime) s, session started at $login s"
bash stages.sh $tag
cat /sys/block/${dev#/dev/}/mm_stat > $tag-zram.txt
# close every window, and move the saved session aside (automatic saving skips an empty workspace, so it would
# keep this run's windows), so the next boot reopens nothing
for id in $(niri msg windows | awk '/^Window ID/{sub(":","",$3); print $3}'); do niri msg action close-window --id $id; done
for i in $(seq 1 30); do [ "$(niri msg windows | grep -c '^Window')" -eq 0 ] && break; sleep 1; done
echo "windows left: $(niri msg windows | grep -c '^Window')"
[ -e ~/.local/state/flow/session.json ] && mv ~/.local/state/flow/session.json $W/$tag-session.json
